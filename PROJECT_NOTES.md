# VuManChu Crypto Scanner — Project Notes

## Goal
An automated Python scanner scheduled via GitHub Actions that scans the exact **94 Bitfunded trading pairs** (72 crypto + 22 TradFi/commodities/stocks/pre-IPO) directly via public exchange perpetual feeds (no CoinGecko or market-data API keys needed), calculates 3-indicator momentum confluence (**VuManChu WaveTrend**, **Stochastic RSI**, and **RSI(14)**) plus **VuManChu VWAP & Money Flow** neutral-zone context on the **4-hour** timeframe, and sends compact Telegram alerts with iOS-app and web TradingView links.

## Current Stack & Files
- **Main Script:** `crypto_vumanchu_scanner.py`
- **Scheduler:** GitHub Actions workflow (`.github/workflows/scanner.yml`, runs every 4 hours at `:02` on `00, 04, 08, 12, 16, 20 UTC` — 2 minutes after each 4H candle close — plus manual `workflow_dispatch`)
- **Market Data (Zero API Keys Required):**
  - **Bitfunded Watchlist (`BITFUNDED_PAIRS`):** Exact 94 pairs tradeable on Bitfunded (72 crypto + 22 TradFi/commodities/stocks/pre-IPO)
  - **BloFin Public Market API (Primary):** Preloads live USDT perpetual instruments and fetches 200 confirmed closed 4H OHLC candles for scanning & PNG snapshots (handles `1000`-prefixed contracts automatically)
  - **OKX Public Market API (Automatic Fallback):** Covers any pair missing on BloFin via OKX perpetual swap candles
  - **TradingView Chart Links (`resolve_tradingview_symbol`):** Maps all 72 crypto pairs + 3 Pre-IPO perps (`SPCX`, `OPENAI`, `ANT`) to **`BINANCE` USDT perpetuals** (2019+ history, including `1000`-prefixed contracts), 12 US stocks/ETFs to native **`NASDAQ:` / `AMEX:`**, and 7 metals/energy contracts to native **`OANDA:` / `TVC:`** for maximum historical chart depth.
- **Notifications:** Telegram Bot API (`sendPhoto` with HTML caption + automatic `sendMessage` fallback; dark-mode 4H chart snapshot showing candles, shaded Fixed Range Volume Profile, `VAH`/`POC`/`VAL`, and synced VuManChu Cipher B panel, plus coin-first header, iOS Universal Link `/symbols/.../?exchange=...` + web chart link, core indicator readings, Market Cipher VWAP / Money Flow neutral-zone status, exact VP anchor range timestamps, and plain-English Why Buy/Short opinion)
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
- **Fixed Range Volume Profile (`VAH`, `POC`, `VAL`):**
  - Built directly from BloFin/OKX 4H candle volume (`VP_BINS = 50`, `70%` Value Area).
  - Supports three range modes via `VP_RANGE_MODE`: `"swing"` (default — auto-anchored from the major swing high/low within the last 30 days / `180` 4H candles), `"prev_week"` (completed Mon–Sun UTC week), and `"rolling"` (`VP_ROLLING_CANDLES = 180` / 30 days).
  - **Hard Filter (`REQUIRE_VP_FILTER = True`, `VP_BUFFER_PCT = 1.5`):** Requires price to be at/below `VAL + 1.5%` for Buy Watch or at/above `VAH - 1.5%` for Short Watch, filtering out mid-range Value Area chop while catching SFP sweeps.
  - **4-Panel Chart Snapshot (`SEND_CHART_IMAGE = True`):** Renders a dark-mode 4-panel 4H PNG (`matplotlib`) with: (1) Candlesticks + shaded Swing Fixed Range Volume Profile (`VAL`/`POC`/`VAH`), (2) VuManChu Cipher B (`9/12/4`, `±45`, Money Flow, Buy/Sell dots & WT `Bull`/`Bear` divergences), (3) Stochastic RSI (`14/14/3/3`, `80/50/20` bands), and (4) RSI Divergence (`14`, `70/50/30` dotted bands & pivot `5/5` `Bull`/`Bear` divergences). Supports on-demand test alerts via `workflow_dispatch` (`send_test_alert: true`).
- **Strict Setup Confluence Score (`0–100%`, Grades `A+` `≥90` / `A` `78–89` / `B` `62–77` / `C` `<62`):**
  - Continuous, anti-inflation 5-pillar model: Oscillator Depth (`30`), VWAP Confirmation (`15`), Money Flow Alignment (`15`), Reversal Structure (`20` — WT cross/curl + confirmed 5-bar fractal WT/RSI divergences), and Volume Profile Precision (`20`, tapering smoothly on overextension).
  - **Minimum Score Filter (`MIN_ALERT_SCORE = 62`):** Mutes weak `C` setups (`< 62%`) while edge-triggering once if a setup upgrades from `C` to `B`/`A`/`A+`.
  - **Setup Opinion (`💡 Why Buy` / `💡 Why Short`):** Each Telegram alert includes a concise 2-sentence plain-English thesis explaining the setup's confluence strengths and any remaining caution (e.g., missing WT cross, opposing Money Flow, or range overextension).
- **Confluence Rule:** `CONFLUENCE_WINDOW_HOURS = 12` (`3` closed candles on 4H) with `REQUIRE_FULL_CONFLUENCE = True` by default—fires once on the first closed 4H candle where all 3 core indicators have hit their barriers within the last 12 hours (and Volume Profile passes).
- **Timeframe:** 4H only
- **Manual Charting Context:** Used alongside TradingView (logarithmic charts), VuManChu VWAP & Money Flow, Fixed Range Volume Profile, RSI divergences, Bitcoin Open Interest, and Swing Failure Patterns (SFPs).

## How to Work With Me (For the AI Agent)
- I am learning Python and Pine Script from scratch—explain *why* a change works, not just the final code.
- Always show clear diffs and keep changes minimal and readable.
- Never hardcode API keys or Telegram tokens (always use GitHub Secrets / environment variables).
