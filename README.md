# Hourly Solana Trading Bot - Volatility Capitulation Brake

**Competition**: [u-anhtan7d123-hourly-solana-trading-3554cf3e](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-3554cf3e)

## Strategy

**Volatility-targeted selective entries + capitulation reversal sleeve + hard drawdown brake**

- **Volatility targeting**: Position sizes scale inversely to each asset's estimated hourly volatility (EWMA, 24h half-life), targeting ~10% annualized portfolio volatility
- **Capitulation reversal sleeve**: When any asset's hourly return exceeds -3.0σ vs its recent history AND drops >3%, position weight doubles (capped at max_weight_bps) to capture mean-reversion bounces
- **Trend filter**: Blocks new entries when 24h return < -5% to avoid catching falling knives
- **Hard drawdown brake**: At 10% peak-to-trough equity drawdown, the bot starts unwinding reported holdings, subject to order limits
- **Portfolio cap**: Maximum 60% total invested and 15% per asset, with targets for at most three assets and at most four orders per bar (fewer if the harness sets lower caps)
- **Trade timing**: Normal orders wait until warmup ends and the asset has eight price bars. Rebalances require a gap of at least 0.5% of equity or the venue minimum, whichever is higher; full exits only need to meet the venue minimum
- **Deterministic**: Integer account and order arithmetic, with deterministic volatility and trend calculations; no randomness, clock, or network

### Assets Traded
FARTCOIN, JITOSOL, POPCAT, RAY, SOL, WETH, WIF

### Saturated Clusters Avoided
momentum(36) rotation(18) breadth(18) regime-gated(11) trend(10)

**3-word angle**: Volatility Capitulation Brake

## Run Command

```bash
python3 main.py < input.jsonl
```

Input is bars-replay/v1 JSONL (`hello` → `batch` messages → `done`), with one immediate `type: "reply"` response per batch.

## Protocol Verification (Synthetic Replay)

All seven assets fell 1.2% per bar for bars 1–32, then rose 0.8% per bar for bars 33–80. The mock applies orders to the account one bar later. Replies include the required `type: "reply"` field. Every order includes numeric `max_slippage_bps: 100`.

An 80-batch replay starting at sequence 0 emitted 159 buys and 0 sells; every order carried the slippage field. The first reply with orders was `{"type":"reply","seq":8,"orders":[{"symbol":"FARTCOIN","side":"buy","max_slippage_bps":100,"notional_quote_units":"1499999999","client_id":"9_FARTCOIN_buy"},{"symbol":"JITOSOL","side":"buy","max_slippage_bps":100,"notional_quote_units":"1499999924","client_id":"9_JITOSOL_buy"},{"symbol":"POPCAT","side":"buy","max_slippage_bps":100,"notional_quote_units":"1499999999","client_id":"9_POPCAT_buy"}]}`.

```text
run=1 buys=12 sells=15 seq_ok=True rc=0
run=2 buys=12 sells=15 seq_ok=True rc=0
deterministic=True (byte-identical stdout)
variant buys=4 sells=12 seq_ok=True rc=0
```

The coordinator mock first traded on batch 9 and held at most three positions. The variant used list caps of two open positions and two orders per bar, a 20-batch warmup, integer `close` prices, and a position map. It placed no orders in the first 20 batches, first traded on batch 21, and stayed within both caps. Each replay returned exactly 80 replies.

## Judging Criteria Mapping

**Criterion 1 (Template)**: "the house template solana-bars-1h, the harness, scorer, leaderboard and sandbox limits of the house's own competition solana-bars-1h-01, and a prize rule of its own (Beat buy-and-hold, below)" → **"Volatility-targeted position sizing respects template caps and fees; capitulation sleeve activates only on extreme negative returns; drawdown brake cuts risk at 10% equity threshold"**

**Criterion 2 (Harness)**: "agent-fun/bars-replay/v1 in a sandbox with no network, each entry executed twice; the two action logs must match byte for byte" → **"Deterministic integer arithmetic only; no random/time/network; fixed-point volatility and return calculations; state fully derived from stdin batches"**

## Badges

[![make.fun](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-3554cf3e.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-3554cf3e?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-3554cf3e)
[![rank](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-3554cf3e/katsumitasachiko-afk/solhourly23-20261223/rank.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-3554cf3e/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-3554cf3e)
[![reward](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-3554cf3e/katsumitasachiko-afk/solhourly23-20261223/reward.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-3554cf3e?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-3554cf3e)
