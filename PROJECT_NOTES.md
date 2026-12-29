# VuManChu Crypto Scanner — Project Notes

## Goal
An automated Python cryptocurrency scanner scheduled via GitHub Actions that monitors the top 100 coins from CoinGecko, calculates VuManChu Cipher B Divergences (`wt1` and `wt2`) across 1-hour and 4-hour timeframes, and sends +45 / -45 momentum crossover alerts to Telegram.

## Current Stack & Files
- **Main Script:** `crypto_vumanchu_scanner.py`
- **Scheduler:** GitHub Actions workflow (`.github/workflows/*.yml`)
- **Market Data:** CoinGecko Demo API (top 100 coins)
- **Notifications:** Telegram Bot API
- **OS / Dev Environment:** Windows (multi-monitor setup)

## Trading Rules & Logic
- **Indicator:** VuManChu Cipher B Divergences (`wt1`, `wt2`)
- **Timeframes:** 1h and 4h
- **Alert Triggers:** Crossovers at `+45` (overbought / bearish cross) and `-45` (oversold / bullish cross)
- **Charting Context:** Used alongside TradingView (logarithmic charts), Stochastic RSI, RSI divergence, Bitcoin Open Interest, and Swing Failure Patterns (SFPs).

## How to Work With Me (For the AI Agent)
- I am learning Python and Pine Script from scratch—explain *why* a change works, not just the final code.
- Always show clear diffs and keep changes minimal and readable.
- Never hardcode API keys or Telegram tokens (always use GitHub Secrets / environment variables).
