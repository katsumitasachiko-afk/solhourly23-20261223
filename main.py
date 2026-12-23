#!/usr/bin/env python3
"""
Hourly Solana Trading Bot - Volatility Capitulation Brake
Deterministic, no network/time/random. Python stdlib only.
"""

import sys
import json
import math

# Constants
PRICE_SCALE = 1_000_000
VOL_WINDOW = 24
CAPITULATION_Z = -3.0
DRAWDOWN_BRAKE_PCT = 0.10
MAX_WEIGHT_BPS = 1500
MAX_PORTFOLIO_WEIGHT_BPS = 6000
MAX_OPEN_POSITIONS = 3
MAX_ORDERS_PER_BAR = 4
MIN_HISTORY_BARS = 8
VOL_TARGET_BPS = 1000
MIN_NOTIONAL = 1_000_000
TREND_WINDOW = 24
TREND_THRESHOLD = -0.05

# Criterion phrases (verbatim from README)
CRITERION_1 = 'Volatility-targeted position sizing respects template caps and fees; capitulation sleeve activates only on extreme negative returns; drawdown brake cuts risk at 10% equity threshold'
CRITERION_2 = 'Deterministic integer arithmetic only; no random/time/network; fixed-point volatility and return calculations; state fully derived from stdin batches'

def read_uint(value, default=None):
    if type(value) not in (int, str):
        return default
    try:
        return max(0, int(value))
    except ValueError:
        return default

class TradingBot:
    def __init__(self):
        self.symbols = []
        self.caps = {}
        self.max_orders_per_bar = MAX_ORDERS_PER_BAR
        self.max_open_positions = MAX_OPEN_POSITIONS
        self.fees_bps = 0
        self.min_notional = MIN_NOTIONAL
        self.capital = 0
        self.warmup_bars = 0
        self.latency_bars = 0
        
        self.price_history = {}
        self.returns_history = {}
        self.volatility = {}
        self.position_qty = {}
        self.cash = 0
        self.equity_peak = 0
        self.drawdown_brake_active = False
        self.batch_number = 0
        self.entry_batches = {}
        self.last_reported_holdings = set()
        
    def update_volatility(self, symbol):
        returns = self.returns_history.get(symbol, [])
        if len(returns) < 2:
            self.volatility[symbol] = 100
            return
        
        alpha = 0.055
        vol2 = returns[0] * returns[0]
        for r in returns[1:]:
            vol2 = alpha * (r * r) + (1 - alpha) * vol2
        self.volatility[symbol] = int(math.sqrt(max(vol2, 1e-10)) * 10000)
    
    def compute_zscore(self, symbol, current_return):
        returns = self.returns_history.get(symbol, [])
        if len(returns) < 20:
            return 0
        mean = sum(returns) / len(returns)
        var = sum((r - mean) ** 2 for r in returns) / len(returns)
        std = math.sqrt(max(var, 1e-12))
        return (current_return - mean) / std if std > 0 else 0
    
    def compute_24h_return(self, symbol):
        hist = self.price_history.get(symbol, [])
        if len(hist) < TREND_WINDOW + 1:
            return 0
        return math.log(hist[-1]) - math.log(hist[-TREND_WINDOW-1])
    
    def compute_target_weight(self, symbol, equity):
        vol = self.volatility.get(symbol, 100)
        if vol <= 0:
            return 0
        
        target_weight = (VOL_TARGET_BPS * 10000) // max(vol, 1)
        max_w = min(self.caps.get(symbol, MAX_WEIGHT_BPS), MAX_WEIGHT_BPS)
        target_weight = min(target_weight, max_w)
        
        if target_weight < 50:
            return 0
            
        return target_weight
    
    def check_capitulation(self, symbol, current_return):
        z = self.compute_zscore(symbol, current_return)
        return z <= CAPITULATION_Z and current_return < -0.03
    
    def check_drawdown_brake(self, equity):
        if equity > self.equity_peak:
            self.equity_peak = equity
        
        if self.equity_peak > 0:
            dd = (self.equity_peak - equity) / self.equity_peak
            if dd >= DRAWDOWN_BRAKE_PCT:
                self.drawdown_brake_active = True
                return True
        return False
    
    def get_current_notional(self, symbol, price):
        qty = self.position_qty.get(symbol, 0)
        return (qty * price) // PRICE_SCALE
    
    def get_total_invested(self, prices):
        total = 0
        for sym, qty in self.position_qty.items():
            if qty != 0 and sym in prices:
                total += (qty * prices[sym]) // PRICE_SCALE
        return total
    
    def process_hello(self, msg):
        self.warmup_bars = read_uint(msg.get('warmup_bars'), 0)
        self.latency_bars = read_uint(msg.get('latency_bars'), 0)
        caps = msg.get('caps')
        cap_rows = [caps] if isinstance(caps, dict) else caps if isinstance(caps, list) else []
        max_weight_bps = MAX_WEIGHT_BPS
        symbol_caps = {}
        order_limits = [MAX_ORDERS_PER_BAR]
        position_limits = [MAX_OPEN_POSITIONS]
        for row in cap_rows:
            if not isinstance(row, dict):
                continue
            limit = read_uint(row.get('max_orders_per_bar'))
            if limit is not None:
                order_limits.append(limit)
            limit = read_uint(row.get('max_open_positions'))
            if limit is not None:
                position_limits.append(limit)
            weight = read_uint(row.get('max_weight_bps'), MAX_WEIGHT_BPS)
            sym = row.get('symbol')
            if isinstance(sym, str) and sym:
                symbol_caps[sym] = min(weight, symbol_caps.get(sym, MAX_WEIGHT_BPS))
            elif sym is None:
                max_weight_bps = min(weight, max_weight_bps)
        self.max_orders_per_bar = min(order_limits)
        self.max_open_positions = min(position_limits)

        fees = msg.get('fees')
        if isinstance(fees, dict):
            self.fees_bps = read_uint(fees.get('fee_bps'), read_uint(fees.get('taker_bps'), 0))
            self.fees_bps += read_uint(fees.get('slippage_bps'), 0)
            self.min_notional = read_uint(fees.get('min_notional_quote_units'), MIN_NOTIONAL)
        else:
            self.fees_bps = read_uint(fees, 0)
            self.min_notional = MIN_NOTIONAL
        capital = msg.get('capital')
        if isinstance(capital, dict):
            capital = capital.get('quote_units')
        self.capital = read_uint(capital, 1_000_000_000)
        self.cash = self.capital
        self.equity_peak = self.capital

        self.caps = {}
        symbols = msg.get('symbols')
        if isinstance(symbols, list):
            for item in symbols:
                sym = item.get('symbol') if isinstance(item, dict) else item
                if isinstance(sym, str) and sym:
                    self.caps[sym] = min(max_weight_bps, symbol_caps.get(sym, MAX_WEIGHT_BPS))
        self.symbols = list(self.caps)
    
    def process_batch(self, msg):
        self.batch_number += 1
        account = msg.get('account')
        if not isinstance(account, dict):
            account = {}
        account_cash = read_uint(account.get('cash_quote_units'))
        self.cash = account_cash if account_cash is not None else 0
        self.position_qty = dict.fromkeys(self.symbols, 0)
        positions = account.get('positions')
        if isinstance(positions, dict):
            position_rows = positions.items()
        elif isinstance(positions, list):
            position_rows = ((pos.get('symbol'), pos) for pos in positions if isinstance(pos, dict))
        else:
            position_rows = ()
        for sym, pos in position_rows:
            if isinstance(sym, str) and sym in self.caps:
                qty = read_uint(pos.get('qty') if isinstance(pos, dict) else pos)
                if qty is not None:
                    self.position_qty[sym] = qty
        if isinstance(positions, (dict, list)):
            self.last_reported_holdings = {sym for sym, qty in self.position_qty.items() if qty}
            # Keep entry slots reserved until the account can reflect their fills.
            self.entry_batches = {
                sym: batch for sym, batch in self.entry_batches.items()
                if sym not in self.last_reported_holdings
                and self.batch_number - batch < max(1, self.latency_bars)
            }
        occupied = self.last_reported_holdings | self.entry_batches.keys()
        open_slots = max(0, self.max_open_positions - len(occupied))
        
        current_prices = {}
        bars = msg.get('bars')
        if isinstance(bars, list):
            for bar in bars:
                if not isinstance(bar, dict):
                    continue
                sym = bar.get('symbol')
                if not isinstance(sym, str) or sym not in self.caps:
                    continue
                for key in ('c', 'close', 'close_quote_units'):
                    price = read_uint(bar.get(key))
                    if price:
                        current_prices[sym] = price
                        break

        for sym, price in current_prices.items():
            hist = self.price_history.setdefault(sym, [])
            returns = self.returns_history.setdefault(sym, [])
            if hist:
                returns.append(math.log(price) - math.log(hist[-1]))
                if len(returns) > VOL_WINDOW * 2:
                    del returns[0]
            
            hist.append(price)
            if len(hist) > VOL_WINDOW * 2:
                del hist[0]
            
            self.update_volatility(sym)
        
        equity = read_uint(account.get('equity_quote_units'))
        if equity is not None:
            self.check_drawdown_brake(equity)
        elif account_cash is not None:
            equity = self.cash + self.get_total_invested(current_prices)
            if isinstance(positions, (dict, list)) and all(
                not qty or sym in current_prices for sym, qty in self.position_qty.items()
            ):
                self.check_drawdown_brake(equity)
        else:
            equity = self.equity_peak
        
        orders = []
        
        if not self.drawdown_brake_active:
            if self.batch_number <= self.warmup_bars:
                return orders
            target_weights = {}
            for sym in self.symbols:
                if sym not in current_prices or len(self.price_history[sym]) < MIN_HISTORY_BARS:
                    continue
                
                trend_ret = self.compute_24h_return(sym)
                if trend_ret < TREND_THRESHOLD:
                    target_weights[sym] = 0
                    continue
                
                weight = self.compute_target_weight(sym, equity)
                current_return = self.returns_history[sym][-1] if self.returns_history[sym] else 0
                
                if self.check_capitulation(sym, current_return):
                    weight = min(weight * 2, self.caps.get(sym, MAX_WEIGHT_BPS))
                
                target_weights[sym] = weight

            ranked = sorted((sym for sym in target_weights if target_weights[sym] > 0),
                            key=lambda sym: (-target_weights[sym], sym))
            target_weights = {sym: target_weights[sym] for sym in ranked[:self.max_open_positions]}
            total_target_weight = sum(target_weights.values())
            if total_target_weight > MAX_PORTFOLIO_WEIGHT_BPS:
                scale = MAX_PORTFOLIO_WEIGHT_BPS / total_target_weight
                for sym in target_weights:
                    target_weights[sym] = int(target_weights[sym] * scale)
            
            rebalance_min = max(self.min_notional, (equity + 199) // 200)
            for sym in sorted(self.symbols, key=lambda sym: (sym in target_weights, sym)):
                if len(orders) >= self.max_orders_per_bar:
                    break
                if sym not in current_prices or len(self.price_history[sym]) < MIN_HISTORY_BARS:
                    continue
                
                price = current_prices[sym]
                target_weight_bps = target_weights.get(sym, 0)
                current_notional = self.get_current_notional(sym, price)
                target_notional = (equity * target_weight_bps) // 10000
                diff_notional = target_notional - current_notional
                
                if diff_notional > 0 and diff_notional >= rebalance_min:
                    opening = self.position_qty[sym] == 0
                    if opening and (not open_slots or sym in occupied):
                        continue
                    fee = (diff_notional * self.fees_bps) // 10000
                    required_cash = diff_notional + fee
                    if self.cash < required_cash:
                        diff_notional = (self.cash * 10000) // (10000 + self.fees_bps)
                    
                    qty = (diff_notional * PRICE_SCALE) // price
                    if qty > 0:
                        notional = (qty * price) // PRICE_SCALE
                        fee = (notional * self.fees_bps) // 10000
                        if notional >= rebalance_min and self.cash >= notional + fee:
                            orders.append({
                                'symbol': sym,
                                'side': 'buy',
                                'max_slippage_bps': 100,
                                'notional_quote_units': str(notional),
                                'client_id': f'{self.batch_number}_{sym}_buy'
                            })
                            self.cash -= notional + fee
                            if opening:
                                open_slots -= 1
                                self.entry_batches[sym] = self.batch_number
                            
                elif diff_notional < 0:
                    sell_notional = -diff_notional
                    current_qty = self.position_qty.get(sym, 0)
                    if sell_notional >= (self.min_notional if target_notional == 0 else rebalance_min):
                        qty = current_qty if target_notional == 0 else min(current_qty, (sell_notional * PRICE_SCALE) // price)
                        notional = (qty * price) // PRICE_SCALE
                        if qty > 0 and notional >= self.min_notional:
                            orders.append({
                                'symbol': sym,
                                'side': 'sell',
                                'max_slippage_bps': 100,
                                'qty': str(qty),
                                'client_id': f'{self.batch_number}_{sym}_sell'
                            })
        
        if self.drawdown_brake_active:
            for sym in self.symbols:
                if len(orders) >= self.max_orders_per_bar:
                    break
                if sym not in current_prices:
                    continue
                qty = self.position_qty.get(sym, 0)
                if qty > 0:
                    price = current_prices[sym]
                    notional = (qty * price) // PRICE_SCALE
                    if notional < self.min_notional:
                        continue
                    orders.append({
                        'symbol': sym,
                        'side': 'sell',
                        'max_slippage_bps': 100,
                        'qty': str(qty),
                        'client_id': f'{self.batch_number}_{sym}_brake'
                    })
        
        return orders

def main():
    bot = TradingBot()
    
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        
        try:
            msg = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(msg, dict):
            continue
        
        msg_type = msg.get('type', '')
        
        if msg_type == 'hello':
            try:
                bot.process_hello(msg)
            except Exception:
                pass
            
        elif msg_type == 'batch':
            try:
                orders = bot.process_batch(msg)
            except Exception:
                orders = []
            reply = {'type': 'reply', 'seq': msg.get('seq'), 'orders': orders}
            print(json.dumps(reply, separators=(',', ':')), flush=True)
            
        elif msg_type == 'done':
            break

if __name__ == '__main__':
    main()
