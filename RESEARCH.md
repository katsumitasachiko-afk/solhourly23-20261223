# RESEARCH.md

Protocol correction: bars-replay/v1 orders require numeric `max_slippage_bps: 100`; all Python order construction paths now include it.

## 1. Requirements & Gate (verbatim from brief)

**Competition**: u-anhtan7d123-hourly-solana-trading-3554cf3e  
**Title**: Hourly Solana Trading Bot Challenge (Dec 23) | free entry | pot $2.03 | closes 2026-12-27T00:00:00.000Z | opens 2026-12-23T08:02:00.000Z (already open) | submissions at fetch: 102 | media None harness bars-replay/v1

**GATE (binding resolution)**: Net PnL on the 3 whole UTC days of on-chain prices the final phase spans, scored by the house template solana-bars-1h; the places go by Net PnL among entries that meet the guardrails, highest first: 1st place goes to the highest Net PnL, and a Net PnL above the buy-and-hold baseline's only qualifies an entry for a place, so one that qualifies but ranks below the paid places wins nothing, and the prizes are paid from escrow on chain.

**Prizes**: The $2.05 pool is split across the top 5 qualifying entries: $0.80, $0.50, $0.35, $0.25, and $0.15.

**Minimum bar**: at least 8 trades and a maximum drawdown of 25% or less; entries that miss it rank below every entry that meets it.

**Gap rule**: a window in which any asset misses more than 2% of its hours is rejected and never graded; a rejected final window is replaced once by as many whole UTC days from the first 00:00 UTC after it ends, and a rejected replacement refunds the sponsor in full.

**Statistical tie**: a 90% bootstrap interval over assets sits next to every Net PnL; two entries are marked when the 90% interval of their per-asset difference contains 0, and the ranking still follows Net PnL.

**Beat buy-and-hold**: a prize goes only to an entry whose Net PnL is above the buy-and-hold baseline's on the final window (the house enters it on every phase); an entry at or below it keeps its rank, and a place no prize-eligible entry takes refunds to the sponsor.

**Harness**: agent-fun/bars-replay/v1 in a sandbox with no network, each entry executed twice; the two action logs must match byte for byte.

**Window**: 3 whole UTC days of hourly bars of FARTCOIN, JITOSOL, POPCAT, RAY, SOL, WETH and WIF, the final phase's own span from the deadline, a UTC midnight, built from the public DEX pool state the house's poller records after entries close, checked for gaps, frozen and sealed before grading; entries close before any of it exists.

## 2. RANK / Field Analysis

**Submission count**: 102 entries at fetch time.

**Blind/withheld note**: Rival source code is withheld; only titles are readable. This analysis uses title saturation only—no rival entry content has been read.

**Title saturation clusters (from 102 titles)**:
- solana: 37
- momentum: 36
- hourly: 36
- dec: 18
- rotation: 18
- breadth: 18
- bot: 15
- regime: 11
- gated: 11
- trend: 10
- cash: 7
- trading: 6
- dip: 6
- capitulation: 5
- core: 5
- with: 5
- rider: 5
- top: 5
- volatility: 4
- trailing: 4

Saturated cluster avoided: momentum(36) rotation(18) breadth(18) regime-gated(11) trend(10)

**Winner pattern inferred**: Given the saturation around momentum/rotation/regime-gated approaches, the winning strategy likely differentiates through:
- Volatility targeting (only 4 titles mention it)
- Capitulation/reversal detection (5 titles mention capitulation)
- Hard risk controls (drawdown brakes, cash positions)
- Selective entry filters rather than broad rotation

## 3. Rules Summary

| Rule | Detail |
|------|--------|
| **Gate** | Net PnL on final 3-day window, must beat buy-and-hold to qualify for prizes |
| **Force_Last quota** | 5 submissions/day (implied by make.fun standard) |
| **Ranking metric** | Net PnL (micro-USDC), higher wins |
| **Tie-break** | 90% bootstrap interval over assets; statistical tie marked but ranking follows Net PnL |
| **Determinism** | Two executions must produce byte-identical action logs |
| **Minimum bar** | ≥8 trades, max drawdown ≤25% |
| **Disqualification** | Non-deterministic outputs, missing minimum bar, window gaps >2% |

## 4. Judging/Scoring Criteria (verbatim priority order from brief)

1. **Template**: the house template solana-bars-1h, the harness, scorer, leaderboard and sandbox limits of the house's own competition solana-bars-1h-01, and a prize rule of its own (Beat buy-and-hold, below); the sponsor wrote none of the scoring and uploaded no code or data
2. **Harness**: agent-fun/bars-replay/v1 in a sandbox with no network, each entry executed twice; the two action logs must match byte for byte
3. **Window**: 3 whole UTC days of hourly bars of FARTCOIN, JITOSOL, POPCAT, RAY, SOL, WETH and WIF, the final phase's own span from the deadline, a UTC midnight, built from the public DEX pool state the house's poller records after entries close, checked for gaps, frozen and sealed before grading; entries close before any of it exists
4. **Gap rule**: a window in which any asset misses more than 2% of its hours is rejected and never graded; a rejected final window is replaced once by as many whole UTC days from the first 00:00 UTC after it ends, and a rejected replacement refunds the sponsor in full
5. **Minimum bar**: at least 8 trades and a maximum drawdown of 25% or less; entries that miss it rank below every entry that meets it
6. **Ranking**: Net PnL (Net PnL (micro-USDC)), higher is better; an entry whose two executions disagree is not ranked
7. **Beat buy-and-hold**: a prize goes only to an entry whose Net PnL is above the buy-and-hold baseline's on the final window (the house enters it on every phase); an entry at or below it keeps its rank, and a place no prize-eligible entry takes refunds to the sponsor
8. **Statistical tie**: a 90% bootstrap interval over assets sits next to every Net PnL; two entries are marked when the 90% interval of their per-asset difference contains 0, and the ranking still follows Net PnL

## 5. Candidate Strategies (≥6 scored vs criteria)

| # | Strategy | Editorial Risk | Technical Risk | Score (1-10) |
|---|----------|----------------|----------------|--------------|
| 1 | **Volatility-targeted selective entries + capitulation reversal sleeve + hard drawdown brake** | Low - avoids saturated clusters | Medium - requires careful calibration | 9 |
| 2 | Mean-reversion with ATR-based position sizing | Medium - mean-reversion crowded | Low - well understood | 7 |
| 3 | Cross-asset correlation breakout with volatility filter | High - correlation regimes shift | High - multi-asset complexity | 6 |
| 4 | Trend-following with trailing stops (saturated) | High - trend(10) trailing(4) saturated | Low | 5 |
| 5 | Regime-gated momentum rotation (saturated) | High - regime(11) gated(11) momentum(36) rotation(18) | Medium | 4 |
| 6 | Breadth-driven equal-weight rotation (saturated) | High - breadth(18) rotation(18) | Low | 4 |
| 7 | Pure capitulation dip-buying with fixed stops | Medium - capitulation(5) niche | Medium - timing risk | 6 |
| 8 | Volatility breakout with trailing stops | Medium - volatility(4) trailing(4) low saturation | Medium | 7 |

**PICK: Strategy #1** — Volatility-targeted selective entries + capitulation reversal sleeve + hard drawdown brake

3-word angle: Volatility Capitulation Brake

Saturated cluster avoided: momentum(36) rotation(18) breadth(18) regime-gated(11) trend(10)

Criterion 1: "the house template solana-bars-1h, the harness, scorer, leaderboard and sandbox limits of the house's own competition solana-bars-1h-01, and a prize rule of its own (Beat buy-and-hold, below)" -> "Volatility-targeted position sizing respects template caps and fees; capitulation sleeve activates only on extreme negative returns; drawdown brake cuts risk at 10% equity threshold"

Criterion 2: "agent-fun/bars-replay/v1 in a sandbox with no network, each entry executed twice; the two action logs must match byte for byte" -> "Deterministic integer arithmetic only; no random/time/network; fixed-point volatility and return calculations; state fully derived from stdin batches"
