# VuManChu Crypto Scanner — Project Notes

## Goal
An automated Python cryptocurrency scanner scheduled via GitHub Actions that filters the top 100 CoinGecko coins down to active **BloFin USDT perpetuals** (excluding stablecoins and wrapped/pegged tokens), calculates 3-indicator momentum confluence (**VuManChu WaveTrend**, **Stochastic RSI**, and **RSI(14)**) across 1-hour and 4-hour timeframes, and sends compact Telegram alerts with clickable TradingView `BLOFIN:<SYMBOL>USDT.P` links.

## Current Stack & Files
- **Main Script:** `crypto_vumanchu_scanner.py`
- **Scheduler:** GitHub Actions workflow (`.github/workflows/*.yml`, runs hourly at `:02`; 4H scans only run on 4H close hours `00, 04, 08, 12, 16, 20 UTC` during scheduled runs, or both 1H & 4H on manual runs)
- **Market Data:**
  - **CoinGecko API:** Top 100 market-cap ranking, live `stablecoins` category exclusion (catches `RLUSD` and future stablecoins automatically), active BloFin perpetual ticker discovery, and 4H OHLC fallback
  - **BloFin Public Market API:** 200 confirmed closed OHLC candles for both `1H` and `4H` (matches TradingView `BLOFIN` charts directly)
- **Notifications:** Telegram Bot API (HTML format, compact alert with clickable TradingView link and current indicator readings)
- **OS / Dev Environment:** Windows (multi-monitor setup)

## Trading Rules & Logic
- **Indicators & Barriers:**
  - **VuManChu Cipher B WaveTrend (`wt1`, `wt2`; `n1=9, n2=12, sma=4`):** `< -45` (Buy Watch) / `> +45` (Short Watch)
  - **Stochastic RSI (`14, 14, K=3, D=3`, using `K` line):** `< 20` (Buy Watch) / `> 80` (Short Watch)
  - **RSI (`14`, Wilder's smoothing matching TradingView):** `< 30` (Buy Watch) / `> 70` (Short Watch)
- **Confluence Rule:** `CONFLUENCE_WINDOW_HOURS = 12` (`12` closed candles on 1H, `3` closed candles on 4H) with `REQUIRE_FULL_CONFLUENCE = True` by default—fires once on the first closed candle where all 3 indicators have hit their barriers within the last 12 hours (catches lagging indicators without repeat spam). Flipping `REQUIRE_FULL_CONFLUENCE = False` falls back to VuManChu `±45` alerts with indicator checkmarks.
- **Timeframes:** 1h and 4h
- **Manual Charting Context:** Used alongside TradingView (logarithmic charts), VuManChu VWAP & Money Flow, RSI divergences, Bitcoin Open Interest, and Swing Failure Patterns (SFPs).

## How to Work With Me (For the AI Agent)
- I am learning Python and Pine Script from scratch—explain *why* a change works, not just the final code.
- Always show clear diffs and keep changes minimal and readable.
- Never hardcode API keys or Telegram tokens (always use GitHub Secrets / environment variables).
