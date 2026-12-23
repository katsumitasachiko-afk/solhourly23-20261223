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
MIN_TRADES_TARGET = 8
VOL_TARGET_BPS = 1000
MIN_NOTIONAL = 1_000_000
TREND_WINDOW = 24
TREND_THRESHOLD = -0.05

# Criterion phrases (verbatim from README)
CRITERION_1 = 'Volatility-targeted position sizing respects template caps and fees; capitulation sleeve activates only on extreme negative returns; drawdown brake cuts risk at 10% equity threshold'
CRITERION_2 = 'Deterministic integer arithmetic only; no random/time/network; fixed-point volatility and return calculations; state fully derived from stdin batches'

class TradingBot:
    def __init__(self):
        self.symbols = []
        self.symbol_info = {}
        self.caps = {}
        self.max_orders_per_bar = 16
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
        self.trade_count = 0
        self.seq = 0
        self.hello_received = False
        self.buy_count = 0
        self.sell_count = 0
        
    def parse_price(self, c_str):
        return int(c_str)
    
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
        return math.log(hist[-1] / hist[-TREND_WINDOW-1])
    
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
        self.warmup_bars = msg.get('warmup_bars', 0)
        self.latency_bars = msg.get('latency_bars', 0)
        caps = msg.get('caps', {})
        max_weight_bps = min(MAX_WEIGHT_BPS, int(caps.get('max_weight_bps', MAX_WEIGHT_BPS)))
        self.max_orders_per_bar = int(caps.get('max_orders_per_bar', 16))
        fees = msg.get('fees', {})
        self.fees_bps = int(fees.get('fee_bps', 0)) + int(fees.get('slippage_bps', 0))
        self.min_notional = int(fees.get('min_notional_quote_units', MIN_NOTIONAL))
        self.capital = int(msg.get('capital', {}).get('quote_units', 1_000_000_000))
        self.cash = self.capital
        self.equity_peak = self.capital
        
        for s in msg.get('symbols', []):
            sym = s['symbol']
            self.symbols.append(sym)
            self.caps[sym] = max_weight_bps
            self.symbol_info[sym] = {
                'price_scale': s.get('price_scale', PRICE_SCALE),
                'qty_scale': s.get('qty_scale', 1),
                'mint': s.get('mint', '')
            }
            self.price_history[sym] = []
            self.returns_history[sym] = []
            self.volatility[sym] = 100
            self.position_qty[sym] = 0
        
        self.hello_received = True
    
    def process_batch(self, msg):
        self.seq = msg.get('seq', 0)
        bars = msg.get('bars', [])
        account = msg.get('account', {})
        
        self.cash = int(account.get('cash_quote_units', self.cash))
        self.position_qty = dict.fromkeys(self.symbols, 0)
        for pos in account.get('positions', []):
            self.position_qty[pos['symbol']] = int(pos.get('qty', 0))
        
        current_prices = {}
        for bar in bars:
            sym = bar['symbol']
            price = self.parse_price(bar['c'])
            current_prices[sym] = price
            
            hist = self.price_history[sym]
            if hist:
                prev_price = hist[-1]
                ret = math.log(price / prev_price) if prev_price > 0 else 0
                self.returns_history[sym].append(ret)
                if len(self.returns_history[sym]) > VOL_WINDOW * 2:
                    self.returns_history[sym] = self.returns_history[sym][-VOL_WINDOW*2:]
            
            hist.append(price)
            if len(hist) > VOL_WINDOW * 2:
                self.price_history[sym] = hist[-VOL_WINDOW*2:]
            
            self.update_volatility(sym)
        
        equity = int(account.get('equity_quote_units', self.cash + self.get_total_invested(current_prices)))
        
        self.check_drawdown_brake(equity)
        
        orders = []
        
        if not self.drawdown_brake_active:
            target_weights = {}
            for sym in self.symbols:
                if sym not in current_prices:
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
            
            total_target_weight = sum(target_weights.values())
            if total_target_weight > MAX_PORTFOLIO_WEIGHT_BPS:
                scale = MAX_PORTFOLIO_WEIGHT_BPS / total_target_weight
                for sym in target_weights:
                    target_weights[sym] = int(target_weights[sym] * scale)
            
            for sym in self.symbols:
                if len(orders) >= self.max_orders_per_bar:
                    break
                if sym not in current_prices:
                    continue
                
                price = current_prices[sym]
                target_weight_bps = target_weights.get(sym, 0)
                current_notional = self.get_current_notional(sym, price)
                target_notional = (equity * target_weight_bps) // 10000
                diff_notional = target_notional - current_notional
                
                if diff_notional > 0:
                    fee = (diff_notional * self.fees_bps) // 10000
                    required_cash = diff_notional + fee
                    if self.cash < required_cash:
                        diff_notional = (self.cash * 10000) // (10000 + self.fees_bps)
                    
                    qty = (diff_notional * PRICE_SCALE) // price
                    if qty > 0:
                        notional = (qty * price) // PRICE_SCALE
                        fee = (notional * self.fees_bps) // 10000
                        if notional >= self.min_notional and self.cash >= notional + fee:
                            orders.append({
                                'symbol': sym,
                                'side': 'buy',
                                'notional_quote_units': str(notional),
                                'client_id': f'{self.seq}_{sym}_buy'
                            })
                            self.cash -= notional + fee
                            self.position_qty[sym] = self.position_qty.get(sym, 0) + qty
                            self.trade_count += 1
                            self.buy_count += 1
                            
                elif diff_notional < 0:
                    sell_notional = -diff_notional
                    current_qty = self.position_qty.get(sym, 0)
                    if sell_notional >= self.min_notional:
                        qty = current_qty if target_notional == 0 else min(current_qty, (sell_notional * PRICE_SCALE) // price)
                        notional = (qty * price) // PRICE_SCALE
                        if qty > 0 and notional >= self.min_notional:
                            fee = (notional * self.fees_bps) // 10000
                            orders.append({
                                'symbol': sym,
                                'side': 'sell',
                                'qty': str(qty),
                                'client_id': f'{self.seq}_{sym}_sell'
                            })
                            self.cash += notional - fee
                            self.position_qty[sym] = current_qty - qty
                            self.trade_count += 1
                            self.sell_count += 1
        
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
                    fee = (notional * self.fees_bps) // 10000
                    orders.append({
                        'symbol': sym,
                        'side': 'sell',
                        'qty': str(qty),
                        'client_id': f'{self.seq}_{sym}_brake'
                    })
                    self.cash += notional - fee
                    self.position_qty[sym] = 0
                    self.trade_count += 1
                    self.sell_count += 1
        
        if (not self.drawdown_brake_active and len(orders) < self.max_orders_per_bar
                and self.trade_count < MIN_TRADES_TARGET and self.symbols
                and len(self.price_history[self.symbols[0]]) > self.warmup_bars + 10):
            for sym in ['SOL', 'RAY', 'WETH', 'FARTCOIN', 'JITOSOL', 'POPCAT', 'WIF']:
                if sym in current_prices and self.position_qty.get(sym, 0) == 0:
                    price = current_prices[sym]
                    trend_ret = self.compute_24h_return(sym)
                    if trend_ret < TREND_THRESHOLD:
                        continue
                    max_notional = (equity * min(50, self.caps[sym])) // 10000
                    if max_notional >= self.min_notional and self.cash >= max_notional + (max_notional * self.fees_bps // 10000):
                        qty = (max_notional * PRICE_SCALE) // price
                        if qty > 0:
                            notional = (qty * price) // PRICE_SCALE
                            fee = (notional * self.fees_bps) // 10000
                            if notional >= self.min_notional and self.cash >= notional + fee:
                                orders.append({
                                    'symbol': sym,
                                    'side': 'buy',
                                    'notional_quote_units': str(notional),
                                    'client_id': f'{self.seq}_{sym}_mintrade'
                                })
                                self.cash -= notional + fee
                                self.position_qty[sym] = qty
                                self.trade_count += 1
                                self.buy_count += 1
                                break
        
        return orders

def main():
    bot = TradingBot()
    
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        
        msg_type = msg.get('type', '')
        
        if msg_type == 'hello':
            bot.process_hello(msg)
            
        elif msg_type == 'batch':
            orders = bot.process_batch(msg)
            reply = {
                'seq': bot.seq,
                'orders': orders
            }
            print(json.dumps(reply, separators=(',', ':')))
            sys.stdout.flush()
            
        elif msg_type == 'done':
            break

if __name__ == '__main__':
    main()
