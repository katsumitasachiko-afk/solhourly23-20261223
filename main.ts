import { createInterface } from 'node:readline';

// Volatility Capitulation Brake. Keep account and order units exact.
const PRICE_SCALE = 1_000_000n;
const BPS = 10_000n;
const MIN_NOTIONAL = 1_000_000n;
const MAX_WEIGHT = 1500;
const MAX_PORTFOLIO_WEIGHT = 6000;
const MAX_POSITIONS = 3;
const MAX_ORDERS = 4;
const MIN_HISTORY = 8;
const HISTORY_LIMIT = 48;
const TREND_WINDOW = 24;

const isRecord = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const min = (a, b) => a < b ? a : b;
const symbolOrder = (a, b) => a < b ? -1 : a > b ? 1 : 0;

function readUint(value, fallback = null) {
  if (typeof value === 'number' && Number.isSafeInteger(value)) {
    return BigInt(Math.max(0, value));
  }
  if (typeof value === 'string' && /^[+-]?\d+$/.test(value.trim())) {
    const parsed = BigInt(value);
    return parsed < 0n ? 0n : parsed;
  }
  return fallback;
}

function logPrice(price) {
  const number = Number(price);
  if (Number.isFinite(number)) return Math.log(number);
  const digits = price.toString();
  return Math.log(Number(digits.slice(0, 16))) + (digits.length - 16) * Math.LN10;
}

class TradingBot {
  caps = new Map();
  maxPositions = MAX_POSITIONS;
  maxOrders = MAX_ORDERS;
  minNotional = MIN_NOTIONAL;
  feesBps = 0n;
  warmup = 0n;
  latency = 1n;
  history = new Map();
  peak = 0n;
  brake = false;
  batch = 0n;
  entries = new Map();
  lastHoldings = new Set();

  hello(msg) {
    this.warmup = readUint(msg.warmup_bars, 0n);
    const latency = readUint(msg.latency_bars, 1n);
    this.latency = latency > 0n ? latency : 1n;
    const rows = Array.isArray(msg.caps) ? msg.caps : [msg.caps];
    let globalWeight = MAX_WEIGHT;
    let maxOrders = BigInt(MAX_ORDERS);
    let maxPositions = BigInt(MAX_POSITIONS);
    const symbolCaps = new Map();
    for (const row of rows) {
      if (!isRecord(row)) continue;
      maxOrders = min(maxOrders, readUint(row.max_orders_per_bar, maxOrders));
      maxPositions = min(maxPositions, readUint(row.max_open_positions, maxPositions));
      const weight = Number(min(BigInt(MAX_WEIGHT), readUint(row.max_weight_bps, BigInt(MAX_WEIGHT))));
      if (typeof row.symbol === 'string' && row.symbol) {
        symbolCaps.set(row.symbol, min(weight, symbolCaps.get(row.symbol) ?? MAX_WEIGHT));
      } else if (row.symbol == null) {
        globalWeight = min(weight, globalWeight);
      }
    }
    this.maxOrders = Number(maxOrders);
    this.maxPositions = Number(maxPositions);
    const fees = msg.fees;
    if (isRecord(fees)) {
      this.feesBps = readUint(fees.fee_bps, readUint(fees.taker_bps, 0n)) + readUint(fees.slippage_bps, 0n);
      this.minNotional = readUint(fees.min_notional_quote_units, MIN_NOTIONAL);
    } else {
      this.feesBps = readUint(fees, 0n);
      this.minNotional = MIN_NOTIONAL;
    }
    this.peak = readUint(isRecord(msg.capital) ? msg.capital.quote_units : msg.capital, 1_000_000_000n);
    this.caps.clear();
    if (Array.isArray(msg.symbols)) {
      for (const item of msg.symbols) {
        const symbol = isRecord(item) ? item.symbol : item;
        if (typeof symbol === 'string' && symbol) {
          this.caps.set(symbol, min(globalWeight, symbolCaps.get(symbol) ?? MAX_WEIGHT));
        }
      }
    }
  }

  updateHistory(prices) {
    for (const [symbol, price] of prices) {
      const history = this.history.get(symbol) ?? { logs: [], returns: [] };
      const { logs, returns } = history;
      const log = logPrice(price);
      if (logs.length) {
        returns.push(log - logs[logs.length - 1]);
        if (returns.length > HISTORY_LIMIT) returns.shift();
      }
      logs.push(log);
      if (logs.length > HISTORY_LIMIT) logs.shift();
      this.history.set(symbol, history);
    }
  }

  targetWeight(symbol) {
    const { logs, returns } = this.history.get(symbol);
    const trend = logs.length > TREND_WINDOW ? logs[logs.length - 1] - logs[logs.length - 1 - TREND_WINDOW] : 0;
    if (trend < -0.05) return 0;

    let vol = 100;
    if (returns.length >= 2) {
      let variance = returns[0] * returns[0];
      for (const r of returns.slice(1)) variance = 0.055 * (r * r) + (1 - 0.055) * variance;
      vol = Math.floor(Math.sqrt(Math.max(variance, 1e-10)) * 10000);
    }
    if (vol <= 0) return 0;
    const cap = this.caps.get(symbol);
    let weight = min(Math.floor(10_000_000 / vol), cap);
    if (weight < 50) return 0;

    const latest = returns[returns.length - 1];
    if (returns.length >= 20 && latest < -0.03) {
      const mean = returns.reduce((sum, r) => sum + r, 0) / returns.length;
      const variance = returns.reduce((sum, r) => sum + (r - mean) ** 2, 0) / returns.length;
      const z = (latest - mean) / Math.sqrt(Math.max(variance, 1e-12));
      if (z <= -3) weight = min(weight * 2, cap);
    }
    return weight;
  }

  processBatch(msg) {
    this.batch++;
    const account = isRecord(msg.account) ? msg.account : {};
    const reportedCash = readUint(account.cash_quote_units);
    let cash = reportedCash ?? 0n;
    const positions = account.positions;
    const hasPositions = isRecord(positions) || Array.isArray(positions);
    const rows = Array.isArray(positions)
      ? positions.filter(isRecord).map(pos => [pos.symbol, pos])
      : isRecord(positions) ? Object.entries(positions) : [];
    const holdings = new Map();
    for (const [symbol, position] of rows) {
      if (!this.caps.has(symbol)) continue;
      const qty = readUint(isRecord(position) ? position.qty : position);
      if (qty !== null) holdings.set(symbol, qty);
    }
    if (hasPositions) {
      this.lastHoldings = new Set([...holdings].filter(([, qty]) => qty > 0n).map(([symbol]) => symbol));
      for (const [symbol, batch] of this.entries) {
        if (this.lastHoldings.has(symbol) || this.batch - batch >= this.latency) this.entries.delete(symbol);
      }
    }
    // An outgoing sell does not free a slot until the account confirms it.
    const occupied = new Set([...this.lastHoldings, ...this.entries.keys()]);
    let openSlots = Math.max(0, this.maxPositions - occupied.size);

    const prices = new Map();
    if (Array.isArray(msg.bars)) {
      for (const bar of msg.bars) {
        if (!isRecord(bar) || !this.caps.has(bar.symbol)) continue;
        for (const key of ['c', 'close', 'close_quote_units']) {
          const price = readUint(bar[key]);
          if (price) {
            prices.set(bar.symbol, price);
            break;
          }
        }
      }
    }
    this.updateHistory(prices);

    let equity = readUint(account.equity_quote_units);
    let canCheckDrawdown = equity !== null;
    if (equity === null && reportedCash !== null) {
      equity = cash;
      canCheckDrawdown = hasPositions;
      for (const [symbol, qty] of holdings) {
        if (!qty) continue;
        const price = prices.get(symbol);
        if (price === undefined) canCheckDrawdown = false;
        else equity += qty * price / PRICE_SCALE;
      }
    }
    equity ??= this.peak;
    if (canCheckDrawdown) {
      if (equity > this.peak) this.peak = equity;
      if (this.peak > 0n && (this.peak - equity) * 10n >= this.peak) this.brake = true;
    }

    const orders = [];
    const sell = (symbol, qty, suffix) => {
      orders.push({ symbol, side: 'sell', qty: String(qty), client_id: `${this.batch}_${symbol}_${suffix}` });
    };
    if (this.brake) {
      for (const symbol of this.caps.keys()) {
        if (orders.length >= this.maxOrders) break;
        const price = prices.get(symbol);
        const qty = holdings.get(symbol) ?? 0n;
        if (price && qty > 0n && qty * price / PRICE_SCALE >= this.minNotional) sell(symbol, qty, 'brake');
      }
      return orders;
    }
    if (this.batch <= this.warmup) return orders;

    const ready = [...prices.keys()].filter(symbol => this.history.get(symbol).logs.length >= MIN_HISTORY);
    const ranked = ready.map(symbol => [symbol, this.targetWeight(symbol)])
      .filter(([, weight]) => weight > 0)
      .sort(([a, aw], [b, bw]) => bw - aw || symbolOrder(a, b))
      .slice(0, this.maxPositions);
    const totalWeight = ranked.reduce((sum, [, weight]) => sum + weight, 0);
    const targets = new Map(ranked.map(([symbol, weight]) => [symbol, totalWeight > MAX_PORTFOLIO_WEIGHT
      ? Math.floor(weight * MAX_PORTFOLIO_WEIGHT / totalWeight) : weight]));
    const halfPercent = (equity + 199n) / 200n;
    const rebalanceMin = this.minNotional > halfPercent ? this.minNotional : halfPercent;

    ready.sort((a, b) => Number(targets.has(a)) - Number(targets.has(b)) || symbolOrder(a, b));
    for (const symbol of ready) {
      if (orders.length >= this.maxOrders) break;
      const price = prices.get(symbol);
      const held = holdings.get(symbol) ?? 0n;
      const target = equity * BigInt(targets.get(symbol) ?? 0) / BPS;
      const diff = target - held * price / PRICE_SCALE;
      if (diff > 0n && diff >= rebalanceMin) {
        const opening = held === 0n;
        if (opening && (!openSlots || occupied.has(symbol))) continue;
        const budget = cash < diff + diff * this.feesBps / BPS ? cash * BPS / (BPS + this.feesBps) : diff;
        const qty = budget * PRICE_SCALE / price;
        const notional = qty * price / PRICE_SCALE;
        const cost = notional + notional * this.feesBps / BPS;
        if (qty <= 0n || notional <= 0n || notional < rebalanceMin || cost > cash) continue;
        orders.push({ symbol, side: 'buy', notional_quote_units: String(notional), client_id: `${this.batch}_${symbol}_buy` });
        cash -= cost;
        if (opening) {
          openSlots--;
          this.entries.set(symbol, this.batch);
        }
      } else if (diff < 0n && -diff >= (target === 0n ? this.minNotional : rebalanceMin)) {
        const qty = target === 0n ? held : min(held, -diff * PRICE_SCALE / price);
        if (qty > 0n && qty * price / PRICE_SCALE >= this.minNotional) sell(symbol, qty, 'sell');
      }
    }
    return orders;
  }
}

async function main() {
  const bot = new TradingBot();
  const lines = createInterface({ input: process.stdin, crlfDelay: Infinity, terminal: false });
  try {
    for await (const line of lines) {
      let msg;
      try { msg = JSON.parse(line); } catch { continue; }
      if (!isRecord(msg)) continue;
      if (msg.type === 'done') break;
      if (msg.type === 'hello') {
        try { bot.hello(msg); } catch { /* Hello is silent. */ }
      } else if (msg.type === 'batch') {
        let orders;
        try { orders = bot.processBatch(msg); } catch { orders = []; }
        const reply = JSON.stringify({ seq: msg.seq ?? null, orders });
        await new Promise((resolve, reject) => {
          process.stdout.write(`${reply}\n`, error => error ? reject(error) : resolve());
        });
      }
    }
  } finally {
    lines.close();
    process.stdin.pause();
  }
}

await main();
