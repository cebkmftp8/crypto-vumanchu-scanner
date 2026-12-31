# VuManChu Crypto Scanner — Project Notes

## Goal
An automated Python scanner scheduled via GitHub Actions that scans the exact **94 Bitfunded trading pairs** (72 crypto + 22 TradFi/commodities/stocks/pre-IPO) directly via public exchange perpetual feeds (no CoinGecko or market-data API keys needed), calculates 3-indicator momentum confluence (**VuManChu WaveTrend**, **Stochastic RSI**, and **RSI(14)**) plus **VuManChu VWAP & Money Flow** neutral-zone context on the **4-hour** timeframe, and sends compact Telegram alerts with iOS-app and web TradingView links.

## Current Stack & Files
- **Main Script:** `crypto_vumanchu_scanner.py`
- **Scheduler:** GitHub Actions workflow (`.github/workflows/scanner.yml`, runs every 4 hours at `:02` on `00, 04, 08, 12, 16, 20 UTC` — 2 minutes after each 4H candle close — plus manual `workflow_dispatch`)
- **Market Data (Zero API Keys Required):**
  - **Bitfunded Watchlist (`BITFUNDED_PAIRS`):** Exact 94 pairs tradeable on Bitfunded (72 crypto + 22 TradFi/commodities/stocks/pre-IPO)
  - **BloFin Public Market API (Primary):** Preloads live USDT perpetual instruments and fetches 200 confirmed closed 4H OHLC candles (matches TradingView `BLOFIN:<PAIR>.P` charts directly, handles `1000`-prefixed contracts automatically)
  - **OKX Public Market API (Automatic Fallback):** Covers any pair missing on BloFin via `OKX:<PAIR>.P` perpetual swap candles
- **Notifications:** Telegram Bot API (HTML format, compact alert with coin-first header, iOS Universal Link `/symbols/.../?exchange=...` + web chart link, core indicator readings, and Market Cipher VWAP / Money Flow neutral-zone status)
- **OS / Dev Environment:** Windows (multi-monitor setup) + iOS (Telegram + TradingView mobile app)

## Trading Rules & Logic
- **Core Indicators & Barriers:**
  - **VuManChu Cipher B WaveTrend (`wt1`, `wt2`; `n1=9, n2=12, sma=4`):** `< -45` (Buy Watch) / `> +45` (Short Watch)
  - **Stochastic RSI (`14, 14, K=3, D=3`, using `K` line):** `< 20` (Buy Watch) / `> 80` (Short Watch)
  - **RSI (`14`, Wilder's smoothing matching TradingView):** `< 30` (Buy Watch) / `> 70` (Short Watch)
- **Market Cipher B VWAP & Money Flow (Neutral-Zone Context + Optional Filters):**
  - **VuManChu VWAP (`wt1 - wt2`):** Oscillates around `0` (neutral); alerts show value, above/below `0`, slope (`↑`/`↓`), and recent zero-line crosses.
  - **VuManChu Money Flow (`SMA(((close - open) / (high - low)) * 150, 60) - 2.5`):** Green above `0`, red below `0`; alerts show value, side of `0`, slope, and recent zero-line crosses.
  - Optional toggles `REQUIRE_VWAP_CROSS` and `REQUIRE_MFI_ALIGNED` default to `False` (info-only) so 4H alerts stay steady rather than getting starved by the slower 60-candle (10-day) Money Flow SMA.
- **Confluence Rule:** `CONFLUENCE_WINDOW_HOURS = 12` (`3` closed candles on 4H) with `REQUIRE_FULL_CONFLUENCE = True` by default—fires once on the first closed 4H candle where all 3 core indicators have hit their barriers within the last 12 hours (catches lagging indicators without repeat spam).
- **Timeframe:** 4H only
- **Manual Charting Context:** Used alongside TradingView (logarithmic charts), VuManChu VWAP & Money Flow, RSI divergences, Bitcoin Open Interest, and Swing Failure Patterns (SFPs).

## How to Work With Me (For the AI Agent)
- I am learning Python and Pine Script from scratch—explain *why* a change works, not just the final code.
- Always show clear diffs and keep changes minimal and readable.
- Never hardcode API keys or Telegram tokens (always use GitHub Secrets / environment variables).
