import html
import io
import logging
import os
import re
import time
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote

import numpy as np
import pandas as pd
import requests

# ==============================================================================
# CONFIGURATION
# ==============================================================================

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# VuManChu Cipher B WaveTrend Parameters
WT_CHANNEL_LEN = 9   # n1
WT_AVG_LEN = 12      # n2
WT_SMA_LEN = 4       # wt2 smoothing
UPPER_THRESHOLD = 45.0
LOWER_THRESHOLD = -45.0

# VuManChu Cipher B Money Flow (RSI+MFI Area) Parameters
MFI_PERIOD = 60
MFI_MULTIPLIER = 150.0
MFI_POS_Y = 2.5

# RSI Parameters (Wilder's smoothing, matching TradingView defaults)
RSI_LEN = 14
RSI_UPPER = 70.0
RSI_LOWER = 30.0

# Stochastic RSI Parameters (matching TradingView defaults)
STOCH_RSI_LEN = 14
STOCH_K_LEN = 3
STOCH_D_LEN = 3
STOCH_UPPER = 80.0
STOCH_LOWER = 20.0

# Confluence Settings (4H only)
CONFLUENCE_WINDOW_HOURS = 12       # 3 closed candles on 4H
REQUIRE_FULL_CONFLUENCE = True     # True = all 3 core indicators must hit within window; False = alert on VuManChu ±45 cross
REQUIRE_VWAP_CROSS = False         # True = also require VuManChu VWAP (wt1 - wt2) to cross 0 in signal direction within window
REQUIRE_MFI_ALIGNED = False        # True = also require Money Flow on matching side of 0 (green for Buy, red for Short)

# Volume Profile (Fixed Range VAH / POC / VAL) Settings
VP_RANGE_MODE = "swing"            # "prev_week" (Mon-Sun UTC), "rolling" (last N candles), or "swing" (auto swing range)
VP_ROLLING_CANDLES = 180           # Lookback window for "rolling" and "swing" modes (180 x 4H = 30 days)
VP_BINS = 50                       # Horizontal price buckets across the range
VP_VALUE_AREA_PCT = 0.70           # 70% Value Area (TradingView standard)
REQUIRE_VP_FILTER = True           # True = require price at/beyond VAL (Buy) or VAH (Short) within buffer
VP_BUFFER_PCT = 1.5                # % buffer inside Value Area (allows near-VAL / near-VAH entries)
SEND_CHART_IMAGE = True            # True = attach dark-mode 4H Volume Profile + VuManChu chart snapshot to Telegram alerts
MIN_ALERT_SCORE = 62               # Minimum Setup Score to send Telegram alert (62 = B/A/A+ only; 78 = A/A+; 0 = all)

# Exchange & Rate Limit Settings (No API keys required)
BLOFIN_REQUEST_DELAY_SECONDS = 0.25
OKX_REQUEST_DELAY_SECONDS = 0.25
HTTP_HEADERS = {
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (compatible; VuManChuScanner/1.0)",
}

# Full Bitfunded watchlist (94 pairs: 72 Crypto + 22 TradFi / Pre-IPO)
# Format: (BASE_SYMBOL, Display Name) — edit anytime as Bitfunded adds/removes pairs
BITFUNDED_PAIRS: List[Tuple[str, str]] = [
    # --- Crypto (72) ---
    ("BTC", "Bitcoin"),
    ("ETH", "Ethereum"),
    ("LTC", "Litecoin"),
    ("BCH", "Bitcoin Cash"),
    ("FIL", "Filecoin"),
    ("TRX", "TRON"),
    ("LINK", "Chainlink"),
    ("DOT", "Polkadot"),
    ("XRP", "XRP"),
    ("DOGE", "Dogecoin"),
    ("ADA", "Cardano"),
    ("SHIB", "Shiba Inu"),
    ("SOL", "Solana"),
    ("BNB", "BNB"),
    ("AVAX", "Avalanche"),
    ("UNI", "Uniswap"),
    ("APT", "Aptos"),
    ("ARB", "Arbitrum"),
    ("AR", "Arweave"),
    ("ATOM", "Cosmos"),
    ("BEAMX", "Beam"),
    ("BOME", "BOOK OF MEME"),
    ("BONK", "Bonk"),
    ("CFX", "Conflux"),
    ("CHZ", "Chiliz"),
    ("COMP", "Compound"),
    ("ENA", "Ethena"),
    ("ENS", "Ethereum Name Service"),
    ("ETHFI", "ether.fi"),
    ("FET", "Fetch.ai"),
    ("FLOKI", "FLOKI"),
    ("GALA", "Gala"),
    ("GRT", "The Graph"),
    ("HBAR", "Hedera"),
    ("ICP", "Internet Computer"),
    ("IMX", "Immutable"),
    ("INJ", "Injective"),
    ("JASMY", "JasmyCoin"),
    ("JTO", "Jito"),
    ("JUP", "Jupiter"),
    ("LDO", "Lido DAO"),
    ("MINA", "Mina"),
    ("NEAR", "NEAR Protocol"),
    ("ONDO", "Ondo"),
    ("OP", "Optimism"),
    ("ORDI", "ORDI"),
    ("PENDLE", "Pendle"),
    ("PEPE", "Pepe"),
    ("PYTH", "Pyth Network"),
    ("SEI", "Sei"),
    ("STX", "Stacks"),
    ("SUI", "Sui"),
    ("TAO", "Bittensor"),
    ("TIA", "Celestia"),
    ("VET", "VeChain"),
    ("WIF", "dogwifhat"),
    ("WLD", "Worldcoin"),
    ("APE", "ApeCoin"),
    ("TRUMP", "Official Trump"),
    ("MELANIA", "Melania Meme"),
    ("HYPE", "Hyperliquid"),
    ("VIRTUAL", "Virtuals Protocol"),
    ("BRETT", "Brett"),
    ("WLFI", "World Liberty Financial"),
    ("PUMP", "Pump.fun"),
    ("LINEA", "Linea"),
    ("ASTER", "Aster"),
    ("RIVER", "River"),
    ("ZEC", "Zcash"),
    ("PIPPIN", "Pippin"),
    ("LIT", "Litentry"),
    ("XMR", "Monero"),
    # --- TradFi, Commodities, Stocks, ETFs & Pre-IPO (22) ---
    ("XAU", "Gold"),
    ("XAG", "Silver"),
    ("XPT", "Platinum"),
    ("COPPER", "Copper"),
    ("CL", "WTI Crude Oil"),
    ("BZ", "Brent Crude"),
    ("NATGAS", "Natural Gas"),
    ("TSLA", "Tesla"),
    ("HOOD", "Robinhood"),
    ("MSTR", "MicroStrategy"),
    ("AMZN", "Amazon"),
    ("AAPL", "Apple"),
    ("META", "Meta"),
    ("QQQ", "Nasdaq-100 ETF"),
    ("SPY", "S&P 500 ETF"),
    ("SPCX", "SpaceX"),
    ("OPENAI", "OpenAI"),
    ("NVDA", "Nvidia"),
    ("GOOGL", "Alphabet"),
    ("MSFT", "Microsoft"),
    ("NFLX", "Netflix"),
    ("ANT", "Anthropic"),
]

# Alternate base tickers used by exchanges for certain symbols
SYMBOL_ALIASES: Dict[str, List[str]] = {
    "BEAMX": ["BEAMX", "BEAM"],
    "SHIB": ["SHIB", "1000SHIB"],
    "BONK": ["BONK", "1000BONK"],
    "FLOKI": ["FLOKI", "1000FLOKI"],
    "PEPE": ["PEPE", "1000PEPE"],
}

# Verified TradingView chart overrides (longest-history native TradFi + 1000-prefixed Binance perps).
# All other pairs default to BINANCE:<SYMBOL>USDT.P (verified 72/72 crypto + 3/3 Pre-IPO perps).
TRADINGVIEW_SYMBOL_OVERRIDES: Dict[str, str] = {
    # 1000-prefixed Binance USDT perpetuals
    "SHIB": "BINANCE:1000SHIBUSDT.P",
    "BONK": "BINANCE:1000BONKUSDT.P",
    "FLOKI": "BINANCE:1000FLOKIUSDT.P",
    "PEPE": "BINANCE:1000PEPEUSDT.P",
    # Native Metals & Energy (decades of history)
    "XAU": "OANDA:XAUUSD",
    "XAG": "OANDA:XAGUSD",
    "XPT": "OANDA:XPTUSD",
    "COPPER": "OANDA:XCUUSD",
    "CL": "TVC:USOIL",
    "BZ": "TVC:UKOIL",
    "NATGAS": "OANDA:NATGASUSD",
    # Native US Stocks & ETFs
    "TSLA": "NASDAQ:TSLA",
    "HOOD": "NASDAQ:HOOD",
    "MSTR": "NASDAQ:MSTR",
    "AMZN": "NASDAQ:AMZN",
    "AAPL": "NASDAQ:AAPL",
    "META": "NASDAQ:META",
    "QQQ": "NASDAQ:QQQ",
    "SPY": "AMEX:SPY",
    "NVDA": "NASDAQ:NVDA",
    "GOOGL": "NASDAQ:GOOGL",
    "MSFT": "NASDAQ:MSFT",
    "NFLX": "NASDAQ:NFLX",
}


def resolve_tradingview_symbol(symbol: str) -> str:
    """Resolve the preferred longest-history TradingView chart symbol for a Bitfunded pair."""
    return TRADINGVIEW_SYMBOL_OVERRIDES.get(symbol, f"BINANCE:{symbol}USDT.P")


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def fetch_blofin_instruments() -> Dict[str, str]:
    """
    Fetch BloFin's live USDT perpetual instrument IDs (free public endpoint, no API key).
    Maps normalized base symbol (e.g. 'BONK') -> exact BloFin instId (e.g. '1000BONK-USDT').
    """
    url = "https://openapi.blofin.com/api/v1/market/instruments"
    try:
        resp = requests.get(url, headers=HTTP_HEADERS, timeout=15)
        resp.raise_for_status()
        payload = resp.json()
        if str(payload.get("code")) != "0":
            logger.warning(f"BloFin instruments API warning: {payload.get('msg')}")
            return {}

        inst_map: Dict[str, str] = {}
        for item in payload.get("data", []):
            inst_id = (item.get("instId") or "").upper()
            if not inst_id.endswith("-USDT"):
                continue
            state = (item.get("state") or "live").lower()
            if state not in ("live", ""):
                continue

            base = inst_id[:-5]  # Strip '-USDT'
            inst_map[base] = inst_id
            # Also map 1000-prefixed contracts (e.g. 1000BONK-USDT -> BONK) unless exact base exists
            if base.startswith("1000") and len(base) > 4:
                unprefixed = base[4:]
                inst_map.setdefault(unprefixed, inst_id)

        logger.info(f"Loaded {len(inst_map)} live BloFin USDT perpetual instruments.")
        return inst_map
    except Exception as exc:
        logger.warning(f"Could not preload BloFin instruments (will probe candidates directly): {exc}")
        return {}


def _parse_closed_candles(raw_rows: List) -> Optional[pd.DataFrame]:
    """Parse exchange candle arrays (BloFin/OKX format) into a sorted closed-candle OHLCV DataFrame."""
    closed_rows = []
    for r in raw_rows:
        if len(r) < 9 or str(r[8]) != "1":
            continue
        vol_base = float(r[6]) if r[6] not in (None, "") else 0.0
        vol_contracts = float(r[5]) if r[5] not in (None, "") else 0.0
        volume = vol_base if vol_base > 0.0 else vol_contracts
        closed_rows.append(
            [int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), volume]
        )

    if len(closed_rows) < 40:
        return None

    df = pd.DataFrame(closed_rows, columns=["timestamp", "open", "high", "low", "close", "volume"])
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    df.set_index("timestamp", inplace=True)
    df.sort_index(inplace=True)
    df.dropna(inplace=True)
    return df


def fetch_blofin_ohlc(inst_id: str, bar: str = "4H", limit: int = 200) -> Optional[pd.DataFrame]:
    """Fetch confirmed closed OHLC candles directly from BloFin's public market API (no API key)."""
    url = "https://openapi.blofin.com/api/v1/market/candles"
    params = {"instId": inst_id, "bar": bar, "limit": limit}
    try:
        resp = requests.get(url, params=params, headers=HTTP_HEADERS, timeout=15)
        if resp.status_code == 429:
            logger.warning(f"BloFin rate limited (429) on {inst_id}. Sleeping 10s...")
            time.sleep(10)
            return None
        resp.raise_for_status()
        payload = resp.json()
        if str(payload.get("code")) != "0":
            return None
        return _parse_closed_candles(payload.get("data", []))
    except Exception as exc:
        logger.debug(f"BloFin OHLC failed for {inst_id} ({bar}): {exc}")
        return None


def fetch_okx_ohlc(inst_id: str, bar: str = "4H", limit: int = 200) -> Optional[pd.DataFrame]:
    """Fallback: fetch confirmed closed OHLC candles from OKX's public market API (no API key)."""
    url = "https://www.okx.com/api/v5/market/candles"
    params = {"instId": inst_id, "bar": bar, "limit": limit}
    try:
        resp = requests.get(url, params=params, headers=HTTP_HEADERS, timeout=15)
        if resp.status_code == 429:
            logger.warning(f"OKX rate limited (429) on {inst_id}. Sleeping 5s...")
            time.sleep(5)
            return None
        resp.raise_for_status()
        payload = resp.json()
        if str(payload.get("code")) != "0":
            return None
        return _parse_closed_candles(payload.get("data", []))
    except Exception as exc:
        logger.debug(f"OKX OHLC failed for {inst_id} ({bar}): {exc}")
        return None


def fetch_pair_4h_ohlc(
    symbol: str,
    blofin_instruments: Dict[str, str],
) -> Tuple[Optional[pd.DataFrame], Optional[str], Optional[str]]:
    """
    Fetch 4H closed candles for a Bitfunded pair.
    Tries BloFin first (using preloaded instrument map + 1000-prefix/alias fallbacks),
    then falls back to OKX perpetual swaps if BloFin doesn't carry the contract.
    Returns (df, tv_symbol, source_exchange).
    """
    aliases = SYMBOL_ALIASES.get(symbol, [symbol])
    blofin_candidates: List[str] = []

    # 1. Prefer exact match from BloFin's live instruments list
    for alias in aliases:
        mapped = blofin_instruments.get(alias)
        if mapped and mapped not in blofin_candidates:
            blofin_candidates.append(mapped)

    # 2. Always include direct candidates (handles TradFi/new pairs hidden from /instruments)
    for alias in aliases:
        direct = f"{alias}-USDT"
        if direct not in blofin_candidates:
            blofin_candidates.append(direct)

    tv_symbol = resolve_tradingview_symbol(symbol)

    for inst_id in blofin_candidates:
        df = fetch_blofin_ohlc(inst_id, bar="4H", limit=200)
        if df is not None:
            return df, tv_symbol, "blofin"
        time.sleep(BLOFIN_REQUEST_DELAY_SECONDS)

    # 3. Fallback to OKX USDT perpetual swap (covers extra TradFi / pre-IPO pairs if missing on BloFin)
    for alias in aliases:
        okx_inst_id = f"{alias}-USDT-SWAP"
        df = fetch_okx_ohlc(okx_inst_id, bar="4H", limit=200)
        if df is not None:
            return df, tv_symbol, "okx"
        time.sleep(OKX_REQUEST_DELAY_SECONDS)

    return None, None, None


def calculate_vumanchu_wt(
    df: pd.DataFrame,
    n1: int = WT_CHANNEL_LEN,
    n2: int = WT_AVG_LEN,
    sma_len: int = WT_SMA_LEN,
) -> pd.DataFrame:
    out = df.copy()
    ap = (out["high"] + out["low"] + out["close"]) / 3.0
    esa = ap.ewm(span=n1, adjust=False).mean()
    d = (ap - esa).abs().ewm(span=n1, adjust=False).mean()
    denom = 0.015 * d.replace(0, np.nan)
    ci = (ap - esa) / denom
    out["wt1"] = ci.ewm(span=n2, adjust=False).mean()
    out["wt2"] = out["wt1"].rolling(window=sma_len).mean()
    # VuManChu Cipher B yellow VWAP oscillator line (oscillates around 0)
    out["wt_vwap"] = out["wt1"] - out["wt2"]
    return out


def calculate_vumanchu_mfi(
    df: pd.DataFrame,
    period: int = MFI_PERIOD,
    multiplier: float = MFI_MULTIPLIER,
    pos_y: float = MFI_POS_Y,
) -> pd.Series:
    """Calculate VuManChu Cipher B Money Flow (RSI+MFI Area) around the 0 neutral line."""
    candle_range = (df["high"] - df["low"]).replace(0.0, np.nan)
    body_ratio = ((df["close"] - df["open"]) / candle_range).fillna(0.0)
    return (body_ratio * multiplier).rolling(window=period, min_periods=period).mean() - pos_y


def wilder_rma(series: pd.Series, length: int) -> pd.Series:
    """Wilder's Running Moving Average (matches TradingView's ta.rma)."""
    values = series.to_numpy(dtype=float)
    rma = np.full(len(values), np.nan, dtype=float)

    valid_indices = np.flatnonzero(~np.isnan(values))
    if len(valid_indices) < length:
        return pd.Series(rma, index=series.index)

    start_pos = int(valid_indices[0])
    seed_end = start_pos + length
    if seed_end > len(values) or np.isnan(values[start_pos:seed_end]).any():
        return pd.Series(rma, index=series.index)

    rma[seed_end - 1] = float(np.mean(values[start_pos:seed_end]))
    alpha = 1.0 / length
    for i in range(seed_end, len(values)):
        rma[i] = alpha * values[i] + (1.0 - alpha) * rma[i - 1]

    return pd.Series(rma, index=series.index)


def calculate_rsi(close: pd.Series, length: int = RSI_LEN) -> pd.Series:
    """Calculate Wilder's RSI (matches TradingView's ta.rsi)."""
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)

    avg_gain = wilder_rma(gain, length)
    avg_loss = wilder_rma(loss, length)

    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))

    # Handle flat or monotonically rising windows cleanly
    both_zero = (avg_gain == 0.0) & (avg_loss == 0.0)
    only_gain = (avg_gain > 0.0) & (avg_loss == 0.0)
    rsi = rsi.mask(both_zero, 50.0).mask(only_gain, 100.0)
    return rsi


def calculate_stoch_rsi(
    rsi: pd.Series,
    stoch_len: int = STOCH_RSI_LEN,
    k_len: int = STOCH_K_LEN,
    d_len: int = STOCH_D_LEN,
) -> Tuple[pd.Series, pd.Series]:
    """Calculate Stochastic RSI K and D lines (matches TradingView defaults)."""
    rsi_min = rsi.rolling(window=stoch_len, min_periods=stoch_len).min()
    rsi_max = rsi.rolling(window=stoch_len, min_periods=stoch_len).max()
    denom = (rsi_max - rsi_min).replace(0.0, np.nan)

    raw_stoch = 100.0 * (rsi - rsi_min) / denom
    stoch_k = raw_stoch.rolling(window=k_len, min_periods=k_len).mean()
    stoch_d = stoch_k.rolling(window=d_len, min_periods=d_len).mean()
    return stoch_k, stoch_d


def calculate_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate VuManChu WaveTrend + VWAP + Money Flow, RSI(14), and Stochastic RSI."""
    out = calculate_vumanchu_wt(df)
    out["mfi"] = calculate_vumanchu_mfi(out)
    out["rsi"] = calculate_rsi(out["close"], length=RSI_LEN)
    out["stoch_k"], out["stoch_d"] = calculate_stoch_rsi(
        out["rsi"],
        stoch_len=STOCH_RSI_LEN,
        k_len=STOCH_K_LEN,
        d_len=STOCH_D_LEN,
    )
    return out


def _indicator_window_status(
    mask: pd.Series,
    values: pd.Series,
    timeframe_hours: int,
) -> Dict:
    """Summarize whether an indicator is currently in the zone or hit earlier in the lookback window."""
    current_val = float(values.iloc[-1])
    if bool(mask.iloc[-1]):
        return {"hit": True, "in_zone": True, "current": current_val, "hit_value": current_val, "hours_ago": 0}
    if bool(mask.any()):
        last_pos = int(np.flatnonzero(mask.to_numpy(dtype=bool))[-1])
        candles_ago = (len(mask) - 1) - last_pos
        return {
            "hit": True,
            "in_zone": False,
            "current": current_val,
            "hit_value": float(values.iloc[last_pos]),
            "hours_ago": candles_ago * timeframe_hours,
        }
    return {"hit": False, "in_zone": False, "current": current_val, "hit_value": None, "hours_ago": None}


def _zero_line_cross_mask(series: pd.Series, is_short: bool) -> pd.Series:
    """Return boolean mask for candles crossing the 0 neutral line in the signal direction."""
    prev_series = series.shift(1)
    if is_short:
        return (prev_series >= 0.0) & (series < 0.0)
    return (prev_series <= 0.0) & (series > 0.0)


def _zero_line_status(
    series: pd.Series,
    cross_window_mask: pd.Series,
    is_short: bool,
    timeframe_hours: int,
) -> Dict:
    """Summarize a zero-oscillating indicator (VWAP or Money Flow) vs the 0 neutral line."""
    curr_val = series.iloc[-1]
    prev_val = series.iloc[-2] if len(series) >= 2 else np.nan
    if pd.isna(curr_val):
        return {
            "current": None,
            "above_zero": None,
            "aligned": False,
            "slope": "flat",
            "crossed_now": False,
            "crossed_in_window": False,
            "cross_hours_ago": None,
        }

    curr_f = float(curr_val)
    if pd.isna(prev_val):
        slope = "flat"
    elif curr_f > float(prev_val):
        slope = "rising"
    elif curr_f < float(prev_val):
        slope = "falling"
    else:
        slope = "flat"

    crossed_now = bool(cross_window_mask.iloc[-1])
    crossed_in_window = bool(cross_window_mask.any())
    cross_hours_ago = None
    if crossed_in_window:
        last_pos = int(np.flatnonzero(cross_window_mask.to_numpy(dtype=bool))[-1])
        cross_hours_ago = ((len(cross_window_mask) - 1) - last_pos) * timeframe_hours

    return {
        "current": curr_f,
        "above_zero": curr_f > 0.0,
        "aligned": (curr_f < 0.0) if is_short else (curr_f > 0.0),
        "slope": slope,
        "crossed_now": crossed_now,
        "crossed_in_window": crossed_in_window,
        "cross_hours_ago": cross_hours_ago,
    }


def _select_vp_range(closed: pd.DataFrame, mode: str = VP_RANGE_MODE) -> Tuple[pd.DataFrame, str]:
    """Select the candle window for Fixed Range Volume Profile according to VP_RANGE_MODE."""
    if mode == "prev_week" and isinstance(closed.index, pd.DatetimeIndex):
        last_ts = closed.index[-1]
        curr_week_start = (last_ts - pd.Timedelta(days=last_ts.weekday())).normalize()
        prev_week_start = curr_week_start - pd.Timedelta(days=7)
        prev_week_df = closed[(closed.index >= prev_week_start) & (closed.index < curr_week_start)]
        if len(prev_week_df) >= 6 and float(prev_week_df["volume"].sum()) > 0.0:
            return prev_week_df, "Prev Week"
        fallback = closed.iloc[-min(len(closed), 42):]
        return fallback, "Last 7D"

    if mode == "swing":
        lookback = closed.iloc[-min(len(closed), VP_ROLLING_CANDLES):]
        high_pos = int(np.argmax(lookback["high"].to_numpy(dtype=float)))
        low_pos = int(np.argmin(lookback["low"].to_numpy(dtype=float)))
        anchor_pos = min(high_pos, low_pos)
        # Ensure at least 18 closed 4H candles (~3 days) so the Value Area is meaningful
        max_anchor = max(0, len(lookback) - 18)
        anchor_pos = min(anchor_pos, max_anchor)
        swing_df = lookback.iloc[anchor_pos:]
        days = max(1, round(len(swing_df) * 4 / 24))
        return swing_df, f"{days}D Swing"

    # Default / "rolling" mode
    rolling_df = closed.iloc[-min(len(closed), VP_ROLLING_CANDLES):]
    days = max(1, round(len(rolling_df) * 4 / 24))
    return rolling_df, f"{days}D Rolling"


def calculate_volume_profile(
    closed: pd.DataFrame,
    mode: str = VP_RANGE_MODE,
    num_bins: int = VP_BINS,
    value_area_pct: float = VP_VALUE_AREA_PCT,
) -> Optional[Dict]:
    """
    Compute Fixed Range Volume Profile (VAL, POC, VAH) over the selected range.
    Distributes each candle's volume proportionally across price bins overlapping [low, high],
    then expands outward from the POC until 70% of total volume is captured.
    """
    if "volume" not in closed.columns or len(closed) < 6:
        return None

    range_df, label = _select_vp_range(closed, mode=mode)
    if len(range_df) < 6:
        return None

    lows = range_df["low"].to_numpy(dtype=float)
    highs = range_df["high"].to_numpy(dtype=float)
    closes = range_df["close"].to_numpy(dtype=float)
    vols = range_df["volume"].to_numpy(dtype=float)

    price_min = float(np.nanmin(lows))
    price_max = float(np.nanmax(highs))
    total_vol = float(np.nansum(vols))
    if not np.isfinite(price_min) or not np.isfinite(price_max) or price_max <= price_min or total_vol <= 0.0:
        return None

    bin_edges = np.linspace(price_min, price_max, num_bins + 1)
    bin_vols = np.zeros(num_bins, dtype=float)

    for lo, hi, cl, vol in zip(lows, highs, closes, vols):
        if not np.isfinite(vol) or vol <= 0.0:
            continue
        if hi <= lo:
            idx = int(np.searchsorted(bin_edges, cl, side="right") - 1)
            idx = max(0, min(num_bins - 1, idx))
            bin_vols[idx] += vol
            continue

        overlaps = np.minimum(bin_edges[1:], hi) - np.maximum(bin_edges[:-1], lo)
        overlaps = np.maximum(overlaps, 0.0)
        span = float(overlaps.sum())
        if span > 0.0:
            bin_vols += vol * (overlaps / span)

    profile_total = float(bin_vols.sum())
    if profile_total <= 0.0:
        return None

    poc_idx = int(np.argmax(bin_vols))
    poc = 0.5 * (float(bin_edges[poc_idx]) + float(bin_edges[poc_idx + 1]))

    low_idx = poc_idx
    high_idx = poc_idx
    cum_vol = float(bin_vols[poc_idx])
    target_vol = profile_total * value_area_pct

    while cum_vol < target_vol and (low_idx > 0 or high_idx < num_bins - 1):
        up_vol = float(bin_vols[high_idx + 1]) if high_idx + 1 < num_bins else -1.0
        down_vol = float(bin_vols[low_idx - 1]) if low_idx - 1 >= 0 else -1.0
        if up_vol >= down_vol:
            high_idx += 1
            cum_vol += up_vol
        else:
            low_idx -= 1
            cum_vol += down_vol

    return {
        "val": float(bin_edges[low_idx]),
        "poc": poc,
        "vah": float(bin_edges[high_idx + 1]),
        "label": label,
        "candles": len(range_df),
        "anchor_ts": range_df.index[0],
        "end_ts": range_df.index[-1],
        "range_low": price_min,
        "range_high": price_max,
        "bin_edges": bin_edges,
        "bin_vols": bin_vols,
        "low_idx": low_idx,
        "high_idx": high_idx,
        "poc_idx": poc_idx,
    }


def _evaluate_vp_position(
    price: float,
    vp: Optional[Dict],
    is_short: bool,
    buffer_pct: float = VP_BUFFER_PCT,
) -> Optional[Dict]:
    """Evaluate where price sits relative to VAH/VAL and whether it passes the At-or-Beyond filter."""
    if vp is None:
        return None

    val = vp["val"]
    poc = vp["poc"]
    vah = vp["vah"]
    if val <= 0.0 or vah <= 0.0:
        return None

    if is_short:
        threshold = vah * (1.0 - buffer_pct / 100.0)
        passes = price >= threshold
        pct_from_vah = ((price - vah) / vah) * 100.0
        if price > vah:
            zone = "beyond"
            position_text = f"Above VAH ({pct_from_vah:+.1f}%)"
            beyond_pct = pct_from_vah
        elif price >= threshold:
            zone = "near"
            position_text = f"Near VAH ({pct_from_vah:+.1f}%)"
            beyond_pct = 0.0
        elif price >= val:
            zone = "inside"
            position_text = f"Inside Value Area ({pct_from_vah:+.1f}% to VAH)"
            beyond_pct = 0.0
        else:
            zone = "opposite"
            pct_from_val = ((price - val) / val) * 100.0
            position_text = f"Below VAL ({pct_from_val:+.1f}%)"
            beyond_pct = 0.0
    else:
        threshold = val * (1.0 + buffer_pct / 100.0)
        passes = price <= threshold
        pct_from_val = ((price - val) / val) * 100.0
        if price < val:
            zone = "beyond"
            position_text = f"Below VAL ({pct_from_val:+.1f}%)"
            beyond_pct = abs(pct_from_val)
        elif price <= threshold:
            zone = "near"
            position_text = f"Near VAL ({pct_from_val:+.1f}%)"
            beyond_pct = 0.0
        elif price <= vah:
            zone = "inside"
            position_text = f"Inside Value Area ({pct_from_val:+.1f}% to VAL)"
            beyond_pct = 0.0
        else:
            zone = "opposite"
            pct_from_vah = ((price - vah) / vah) * 100.0
            position_text = f"Above VAH ({pct_from_vah:+.1f}%)"
            beyond_pct = 0.0

    return {
        "val": val,
        "poc": poc,
        "vah": vah,
        "label": vp["label"],
        "candles": vp["candles"],
        "anchor_ts": vp["anchor_ts"],
        "end_ts": vp["end_ts"],
        "range_low": vp["range_low"],
        "range_high": vp["range_high"],
        "bin_edges": vp["bin_edges"],
        "bin_vols": vp["bin_vols"],
        "low_idx": vp["low_idx"],
        "high_idx": vp["high_idx"],
        "poc_idx": vp["poc_idx"],
        "passes": passes,
        "zone": zone,
        "beyond_pct": beyond_pct,
        "position_text": position_text,
    }


def _linear_scale(value: float, start: float, full: float, max_pts: float) -> float:
    """Smoothly map value in [start, full] onto [0.0, max_pts], clamped at both ends."""
    if full == start:
        return max_pts if value >= full else 0.0
    ratio = (value - start) / (full - start)
    return max(0.0, min(1.0, ratio)) * max_pts


def _detect_fractal_divergence(
    closed: pd.DataFrame,
    osc_col: str,
    is_short: bool,
    recent_bars: int = 6,
    min_sep: int = 5,
    max_sep: int = 60,
) -> bool:
    """
    Detect a confirmed regular 5-bar fractal divergence on `osc_col` (matches VuManChu fractals):
    - Buy (bullish):  Price Lower Low  + Oscillator Higher Low
    - Short (bearish): Price Higher High + Oscillator Lower High
    Requires the newer confirmed pivot to fall within `recent_bars` of the latest closed bar.
    """
    n = len(closed)
    if n < min_sep + 6 or osc_col not in closed.columns:
        return False

    osc = closed[osc_col].to_numpy(dtype=float)
    price = closed["high" if is_short else "low"].to_numpy(dtype=float)

    pivots: List[int] = []
    start_i = max(2, n - (max_sep + recent_bars + 4))
    for i in range(start_i, n - 2):
        window = osc[i - 2 : i + 3]
        if np.isnan(window).any():
            continue
        if is_short:
            if window[0] < window[2] and window[1] < window[2] and window[2] > window[3] and window[2] > window[4]:
                pivots.append(i)
        else:
            if window[0] > window[2] and window[1] > window[2] and window[2] < window[3] and window[2] < window[4]:
                pivots.append(i)

    if len(pivots) < 2:
        return False

    curr_piv = pivots[-1]
    # A 5-bar fractal confirms 2 candles after the pivot; require it to be recent
    if (n - 1) - curr_piv > recent_bars + 2:
        return False

    for prev_piv in reversed(pivots[:-1]):
        sep = curr_piv - prev_piv
        if sep < min_sep:
            continue
        if sep > max_sep:
            break
        if is_short:
            if price[curr_piv] > price[prev_piv] and osc[curr_piv] < osc[prev_piv]:
                return True
        else:
            if price[curr_piv] < price[prev_piv] and osc[curr_piv] > osc[prev_piv]:
                return True
    return False


def _detect_reversal_status(
    closed: pd.DataFrame,
    is_short: bool,
    lookback_candles: int,
    timeframe_hours: int,
) -> Dict:
    """Detect WaveTrend cross/curl and confirmed regular WT / RSI divergences."""
    wt1 = closed["wt1"]
    wt2 = closed["wt2"]
    prev_wt1 = wt1.shift(1)
    prev_wt2 = wt2.shift(1)

    if is_short:
        cross_mask = (prev_wt1 >= prev_wt2) & (wt1 < wt2)
    else:
        cross_mask = (prev_wt1 <= prev_wt2) & (wt1 > wt2)

    recent_cross = cross_mask.iloc[-lookback_candles:]
    wt_cross_now = bool(recent_cross.iloc[-1])
    wt_cross_in_window = bool(recent_cross.any())
    wt_cross_hours_ago = None
    if wt_cross_in_window:
        last_pos = int(np.flatnonzero(recent_cross.to_numpy(dtype=bool))[-1])
        wt_cross_hours_ago = ((len(recent_cross) - 1) - last_pos) * timeframe_hours

    wt_curling = False
    if len(closed) >= 2 and not pd.isna(wt1.iloc[-1]) and not pd.isna(wt1.iloc[-2]):
        curr_vwap = float(closed["wt_vwap"].iloc[-1])
        prev_vwap = float(closed["wt_vwap"].iloc[-2])
        if is_short:
            wt_curling = (float(wt1.iloc[-1]) < float(wt1.iloc[-2])) and (curr_vwap < prev_vwap)
        else:
            wt_curling = (float(wt1.iloc[-1]) > float(wt1.iloc[-2])) and (curr_vwap > prev_vwap)

    recent_div_bars = max(lookback_candles + 3, 6)
    wt_div = _detect_fractal_divergence(closed, "wt2", is_short, recent_bars=recent_div_bars)
    rsi_div = _detect_fractal_divergence(closed, "rsi", is_short, recent_bars=recent_div_bars)

    return {
        "wt_cross_now": wt_cross_now,
        "wt_cross_in_window": wt_cross_in_window,
        "wt_cross_hours_ago": wt_cross_hours_ago,
        "wt_curling": wt_curling,
        "wt_div": wt_div,
        "rsi_div": rsi_div,
    }


def calculate_setup_score(
    wt_status: Dict,
    rsi_status: Dict,
    stoch_status: Dict,
    vwap_status: Dict,
    mfi_status: Dict,
    vp_status: Optional[Dict],
    reversal_status: Optional[Dict],
    is_short: bool,
) -> Tuple[int, str, Dict]:
    """
    Calculate a strict, continuous 0-100% Setup Confluence Score + Grade (A+ / A / B / C)
    across 5 weighted pillars (eliminating free participation points):
      1. Oscillator Depth (30 pts): continuous linear depth beyond barriers + in-zone freshness
      2. VWAP Confirmation (15 pts): rewards zero-line cross & aligned slope; 0 if fighting
      3. Money Flow Alignment (15 pts): strict penalty when wrong side of 0 and sloping against
      4. Reversal Structure (20 pts): WaveTrend cross/curl (10) + WT/RSI divergence (10)
      5. Volume Profile Precision (20 pts): tight VAL/VAH sweet spot, tapering on overextension
    """
    # 1. Oscillator Depth (0-30 pts: WT 12 + RSI 9 + Stoch 9)
    wt_pts = 0.0
    if wt_status["hit"]:
        wt_extreme = wt_status["hit_value"] if wt_status["hit_value"] is not None else wt_status["current"]
        wt_depth_val = max(abs(wt_extreme), abs(wt_status["current"]))
        wt_pts = _linear_scale(wt_depth_val, 45.0, 70.0, 10.0) + (2.0 if wt_status["in_zone"] else 0.0)

    rsi_pts = 0.0
    if rsi_status["hit"]:
        rsi_val = rsi_status["hit_value"] if rsi_status["hit_value"] is not None else rsi_status["current"]
        rsi_excess = (rsi_val - RSI_UPPER) if is_short else (RSI_LOWER - rsi_val)
        rsi_pts = _linear_scale(rsi_excess, 0.0, 12.0, 7.0) + (2.0 if rsi_status["in_zone"] else 0.0)

    stoch_pts = 0.0
    if stoch_status["hit"]:
        stoch_val = stoch_status["hit_value"] if stoch_status["hit_value"] is not None else stoch_status["current"]
        stoch_excess = (stoch_val - STOCH_UPPER) if is_short else (STOCH_LOWER - stoch_val)
        stoch_pts = _linear_scale(stoch_excess, 0.0, 15.0, 7.0) + (2.0 if stoch_status["in_zone"] else 0.0)

    osc_pts = round(wt_pts + rsi_pts + stoch_pts)

    # 2. Market Cipher VWAP Confirmation (0-15 pts)
    desired_slope = "falling" if is_short else "rising"
    vwap_pts = 0
    if vwap_status["current"] is not None:
        if vwap_status["crossed_now"] or vwap_status["crossed_in_window"]:
            vwap_pts = 15
        elif vwap_status["aligned"] and vwap_status["slope"] == desired_slope:
            vwap_pts = 10
        elif vwap_status["aligned"]:
            vwap_pts = 6
        elif vwap_status["slope"] == desired_slope:
            vwap_pts = 5

    # 3. Market Cipher Money Flow Alignment (0-15 pts)
    mfi_pts = 0
    if mfi_status["current"] is not None:
        if mfi_status["aligned"] and (
            mfi_status["crossed_now"] or mfi_status["crossed_in_window"] or mfi_status["slope"] == desired_slope
        ):
            mfi_pts = 15
        elif mfi_status["aligned"]:
            mfi_pts = 10
        elif mfi_status["slope"] == desired_slope:
            mfi_pts = 4

    # 4. Reversal Trigger: WT Cross/Curl (0-10) + WT/RSI Divergence (0-10) = 0-20 pts
    rev_pts = 0
    if reversal_status is not None:
        if reversal_status["wt_cross_in_window"]:
            rev_pts += 10
        elif reversal_status["wt_curling"]:
            rev_pts += 4

        if reversal_status["wt_div"] and reversal_status["rsi_div"]:
            rev_pts += 10
        elif reversal_status["wt_div"] or reversal_status["rsi_div"]:
            rev_pts += 7

    # 5. Volume Profile Precision (0-20 pts)
    if vp_status is not None:
        if vp_status["zone"] == "near" or (vp_status["zone"] == "beyond" and vp_status["beyond_pct"] <= 1.5):
            vp_pts = 20
        elif vp_status["zone"] == "beyond":
            # Smooth linear decay from 20 pts at 1.5% down to 4 pts at 6.5%+ (penalizes runaway extension)
            vp_pts = round(max(4.0, 20.0 - (vp_status["beyond_pct"] - 1.5) * 3.2))
        elif vp_status["zone"] == "inside":
            vp_pts = 4
        else:
            vp_pts = 0
    else:
        vp_pts = 8

    score = max(0, min(100, int(osc_pts + vwap_pts + mfi_pts + rev_pts + vp_pts)))
    if score >= 90:
        grade = "A+"
    elif score >= 78:
        grade = "A"
    elif score >= 62:
        grade = "B"
    else:
        grade = "C"

    breakdown = {
        "osc": int(osc_pts),
        "vwap": int(vwap_pts),
        "mfi": int(mfi_pts),
        "rev": int(rev_pts),
        "vp": int(vp_pts),
    }
    return score, grade, breakdown


def build_setup_opinion(
    wt_status: Dict,
    rsi_status: Dict,
    stoch_status: Dict,
    vwap_status: Dict,
    mfi_status: Dict,
    vp_status: Optional[Dict],
    reversal_status: Dict,
    setup_score: int,
    setup_grade: str,
    is_short: bool,
) -> str:
    """Generate a concise, trader-grade 2-sentence opinion explaining why this is a Buy or Short Watch."""
    wt_val = wt_status["hit_value"] if wt_status["hit_value"] is not None else wt_status["current"]
    rsi_val = rsi_status["hit_value"] if rsi_status["hit_value"] is not None else rsi_status["current"]
    deep_ext = abs(wt_val) >= 60.0 or (is_short and rsi_val >= 75.0) or (not is_short and rsi_val <= 25.0)

    # Sentence 1: Core setup thesis (extremes + Volume Profile location + reversal structure)
    if is_short:
        lead = "Deep overbought stretch" if deep_ext else "Overbought push"
    else:
        lead = "Deep oversold washout" if deep_ext else "Oversold pullback"

    vp_phrase = ""
    if vp_status is not None:
        lvl_name = "VAH" if is_short else "VAL"
        if vp_status["zone"] == "near":
            vp_phrase = f" rejecting right at {vp_status['label']} {lvl_name}" if is_short else f" testing {vp_status['label']} {lvl_name}"
        elif vp_status["zone"] == "beyond" and vp_status["beyond_pct"] <= 2.0:
            vp_phrase = f" sweeping just {'above' if is_short else 'below'} {vp_status['label']} {lvl_name} (SFP zone)"
        elif vp_status["zone"] == "beyond":
            vp_phrase = f" extended {vp_status['beyond_pct']:.1f}% {'above' if is_short else 'below'} {lvl_name}"

    rev_parts: List[str] = []
    if reversal_status["wt_cross_in_window"]:
        rev_parts.append(f"{'bearish' if is_short else 'bullish'} WT cross")
    elif reversal_status["wt_curling"]:
        rev_parts.append("WT curling")

    if reversal_status["wt_div"] and reversal_status["rsi_div"]:
        rev_parts.append("WT + RSI divergence")
    elif reversal_status["wt_div"]:
        rev_parts.append("WT divergence")
    elif reversal_status["rsi_div"]:
        rev_parts.append("RSI divergence")

    rev_phrase = f" with {' & '.join(rev_parts)}" if rev_parts else ""
    sentence_1 = f"{lead}{vp_phrase}{rev_phrase}."

    # Sentence 2: Market Cipher momentum verdict + honest caution/action note
    desired_slope = "falling" if is_short else "rising"
    vwap_good = vwap_status["crossed_now"] or vwap_status["crossed_in_window"] or (
        vwap_status["aligned"] and vwap_status["slope"] == desired_slope
    )
    mfi_good = bool(mfi_status["aligned"])
    cautions: List[str] = []

    if not reversal_status["wt_cross_in_window"]:
        cautions.append("no WT cross yet")
    if not mfi_good and mfi_status["current"] is not None:
        mfi_side = "green" if mfi_status["current"] > 0 else "red"
        cautions.append(f"Money Flow still {mfi_side}")
    if vp_status is not None and vp_status["zone"] == "beyond" and vp_status["beyond_pct"] > 3.5:
        cautions.append("extended past range (don't blindly fade)")

    if setup_grade in ("A+", "A") and vwap_good and mfi_good:
        sentence_2 = (
            f"VWAP & Money Flow confirm {'downside' if is_short else 'upside'} momentum — "
            f"high-conviction {'short' if is_short else 'long'} setup."
        )
    elif cautions:
        sentence_2 = f"Caution: {', '.join(cautions[:2])} — wait for clean 4H confirmation before entry."
    elif vwap_good:
        sentence_2 = f"VWAP is turning {'down' if is_short else 'up'} cleanly; watch for continuation on the next 4H close."
    else:
        sentence_2 = f"Momentum is starting to stabilize — monitor for a clean {'rejection' if is_short else 'reclaim'} trigger."

    return f"{sentence_1} {sentence_2}"


def _evaluate_direction_snapshot(
    slice_df: pd.DataFrame,
    vp: Optional[Dict],
    is_short: bool,
    lookback_candles: int,
    timeframe_hours: int,
) -> Dict:
    """Evaluate indicators, reversal structure, and strict setup score for a single closed-candle snapshot."""
    curr = slice_df.iloc[-1]
    window = slice_df.iloc[-lookback_candles:]

    vwap_cross_mask = _zero_line_cross_mask(slice_df["wt_vwap"], is_short).iloc[-lookback_candles:]
    mfi_cross_mask = _zero_line_cross_mask(slice_df["mfi"], is_short).iloc[-lookback_candles:]

    if is_short:
        wt_mask = (window["wt1"] > UPPER_THRESHOLD) | (window["wt2"] > UPPER_THRESHOLD)
        stoch_mask = window["stoch_k"] > STOCH_UPPER
        rsi_mask = window["rsi"] > RSI_UPPER
        wt_extreme_series = window[["wt1", "wt2"]].max(axis=1)
        mfi_aligned = (not pd.isna(curr["mfi"])) and (float(curr["mfi"]) < 0.0)
    else:
        wt_mask = (window["wt1"] < LOWER_THRESHOLD) | (window["wt2"] < LOWER_THRESHOLD)
        stoch_mask = window["stoch_k"] < STOCH_LOWER
        rsi_mask = window["rsi"] < RSI_LOWER
        wt_extreme_series = window[["wt1", "wt2"]].min(axis=1)
        mfi_aligned = (not pd.isna(curr["mfi"])) and (float(curr["mfi"]) > 0.0)

    vp_status = _evaluate_vp_position(float(curr["close"]), vp, is_short, buffer_pct=VP_BUFFER_PCT)
    vp_ok = True if vp_status is None else vp_status["passes"]

    core_all = bool(wt_mask.any()) and bool(stoch_mask.any()) and bool(rsi_mask.any())
    if REQUIRE_VP_FILTER:
        core_all = core_all and vp_ok
    if REQUIRE_VWAP_CROSS:
        core_all = core_all and bool(vwap_cross_mask.any())
    if REQUIRE_MFI_ALIGNED:
        core_all = core_all and mfi_aligned

    wt_status = _indicator_window_status(wt_mask, wt_extreme_series, timeframe_hours)
    stoch_status = _indicator_window_status(stoch_mask, window["stoch_k"], timeframe_hours)
    rsi_status = _indicator_window_status(rsi_mask, window["rsi"], timeframe_hours)
    vwap_status = _zero_line_status(slice_df["wt_vwap"], vwap_cross_mask, is_short, timeframe_hours)
    mfi_status = _zero_line_status(slice_df["mfi"], mfi_cross_mask, is_short, timeframe_hours)
    reversal_status = _detect_reversal_status(slice_df, is_short, lookback_candles, timeframe_hours)
    setup_score, setup_grade, score_breakdown = calculate_setup_score(
        wt_status, rsi_status, stoch_status, vwap_status, mfi_status, vp_status, reversal_status, is_short
    )

    return {
        "core_all": core_all,
        "vp_ok": vp_ok,
        "vwap_crossed_window": bool(vwap_cross_mask.any()),
        "mfi_aligned": mfi_aligned,
        "wt_status": wt_status,
        "stoch_status": stoch_status,
        "rsi_status": rsi_status,
        "vwap_status": vwap_status,
        "mfi_status": mfi_status,
        "vp_status": vp_status,
        "reversal_status": reversal_status,
        "setup_score": setup_score,
        "setup_grade": setup_grade,
        "score_breakdown": score_breakdown,
    }


def check_confluence_signals(
    df: pd.DataFrame,
    timeframe_hours: int = 4,
    drop_last_unconfirmed: bool = False,
) -> List[Dict]:
    """
    Detect BUY WATCH and SHORT WATCH signals on closed candles using a rolling lookback window.
    - When REQUIRE_FULL_CONFLUENCE is True: fires once on the first closed candle where all 3
      core indicators (VuManChu ±45, Stoch RSI 20/80, RSI 30/70), Volume Profile, and
      MIN_ALERT_SCORE are satisfied (so setups upgrading from C -> B/A fire once without spam).
    - Optional filters REQUIRE_VWAP_CROSS and REQUIRE_MFI_ALIGNED can tighten triggers further.
    """
    lookback_candles = max(1, CONFLUENCE_WINDOW_HOURS // timeframe_hours)

    closed = df.iloc[:-1] if drop_last_unconfirmed else df
    if len(closed) < lookback_candles + 2:
        return []

    curr = closed.iloc[-1]
    prev = closed.iloc[-2]
    required_cols = ("wt1", "wt2", "wt_vwap", "rsi", "stoch_k")
    if any(pd.isna(curr[col]) for col in required_cols):
        return []

    prev_closed = closed.iloc[:-1]
    curr_vp = calculate_volume_profile(closed, mode=VP_RANGE_MODE)
    prev_vp = calculate_volume_profile(prev_closed, mode=VP_RANGE_MODE)

    signals: List[Dict] = []

    configs = [
        ("BUY WATCH", False),
        ("SHORT WATCH", True),
    ]

    for direction, is_short in configs:
        curr_snap = _evaluate_direction_snapshot(closed, curr_vp, is_short, lookback_candles, timeframe_hours)
        prev_snap = _evaluate_direction_snapshot(prev_closed, prev_vp, is_short, lookback_candles, timeframe_hours)

        curr_score_ok = curr_snap["setup_score"] >= MIN_ALERT_SCORE
        prev_score_ok = prev_snap["setup_score"] >= MIN_ALERT_SCORE

        if is_short:
            wt_crossed = (
                (not pd.isna(prev["wt1"]) and prev["wt1"] <= UPPER_THRESHOLD and curr["wt1"] > UPPER_THRESHOLD)
                or (not pd.isna(prev["wt2"]) and prev["wt2"] <= UPPER_THRESHOLD and curr["wt2"] > UPPER_THRESHOLD)
            )
        else:
            wt_crossed = (
                (not pd.isna(prev["wt1"]) and prev["wt1"] >= LOWER_THRESHOLD and curr["wt1"] < LOWER_THRESHOLD)
                or (not pd.isna(prev["wt2"]) and prev["wt2"] >= LOWER_THRESHOLD and curr["wt2"] < LOWER_THRESHOLD)
            )

        if REQUIRE_FULL_CONFLUENCE:
            curr_ready = curr_snap["core_all"] and curr_score_ok
            prev_ready = prev_snap["core_all"] and prev_score_ok
            triggered = curr_ready and not prev_ready
        else:
            triggered = wt_crossed and curr_score_ok
            if REQUIRE_VP_FILTER:
                triggered = triggered and curr_snap["vp_ok"]
            if REQUIRE_VWAP_CROSS:
                triggered = triggered and curr_snap["vwap_crossed_window"]
            if REQUIRE_MFI_ALIGNED:
                triggered = triggered and curr_snap["mfi_aligned"]

        if not triggered:
            continue

        opinion = build_setup_opinion(
            curr_snap["wt_status"],
            curr_snap["rsi_status"],
            curr_snap["stoch_status"],
            curr_snap["vwap_status"],
            curr_snap["mfi_status"],
            curr_snap["vp_status"],
            curr_snap["reversal_status"],
            curr_snap["setup_score"],
            curr_snap["setup_grade"],
            is_short,
        )

        confluence_count = sum(
            int(s["hit"]) for s in (curr_snap["wt_status"], curr_snap["stoch_status"], curr_snap["rsi_status"])
        )
        signals.append(
            {
                "direction": direction,
                "price": float(curr["close"]),
                "wt1": float(curr["wt1"]),
                "wt2": float(curr["wt2"]),
                "wt_status": curr_snap["wt_status"],
                "stoch_status": curr_snap["stoch_status"],
                "rsi_status": curr_snap["rsi_status"],
                "vwap_status": curr_snap["vwap_status"],
                "mfi_status": curr_snap["mfi_status"],
                "vp_status": curr_snap["vp_status"],
                "reversal_status": curr_snap["reversal_status"],
                "setup_score": curr_snap["setup_score"],
                "setup_grade": curr_snap["setup_grade"],
                "score_breakdown": curr_snap["score_breakdown"],
                "setup_opinion": opinion,
                "confluence_count": confluence_count,
            }
        )

    return signals


def send_telegram_message(text: str) -> bool:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logger.error("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID.")
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        return True
    except Exception as exc:
        logger.error(f"Failed to send Telegram alert: {exc}")
        return False


def _plain_text_length(html_text: str) -> int:
    """Estimate Telegram's parsed plain-text caption length (limit: 1024 chars)."""
    return len(html.unescape(re.sub(r"<[^>]+>", "", html_text)))


def send_telegram_photo(image_bytes: bytes, caption: str, filename: str = "chart.png") -> bool:
    """Send a PNG chart snapshot with HTML caption via Telegram Bot API, falling back cleanly if needed."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logger.error("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID.")
        return False

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    fits_caption = _plain_text_length(caption) <= 1024
    photo_caption = caption if fits_caption else caption.splitlines()[0]

    try:
        resp = requests.post(
            url,
            data={
                "chat_id": TELEGRAM_CHAT_ID,
                "caption": photo_caption,
                "parse_mode": "HTML",
            },
            files={"photo": (filename, image_bytes, "image/png")},
            timeout=20,
        )
        resp.raise_for_status()
        if not fits_caption:
            return send_telegram_message(caption)
        return True
    except Exception as exc:
        logger.warning(f"Failed to send Telegram photo ({exc}); falling back to text alert.")
        return send_telegram_message(caption)


def _format_price(price: float) -> str:
    abs_p = abs(price)
    if abs_p < 0.0001:
        return f"${price:,.8f}"
    if abs_p < 0.01:
        return f"${price:,.6f}"
    if abs_p < 10:
        return f"${price:,.4f}"
    return f"${price:,.2f}"


def _format_vp_range(vp: Dict) -> str:
    anchor_ts = vp.get("anchor_ts")
    end_ts = vp.get("end_ts")
    if anchor_ts is None or end_ts is None:
        return ""
    return f"{anchor_ts.strftime('%b %d %H:%M')} → {end_ts.strftime('%b %d %H:%M UTC')}"


def _find_wt_divergence_segments(
    plot_df: pd.DataFrame,
    ob_min: float = UPPER_THRESHOLD,
    os_max: float = LOWER_THRESHOLD,
    r_lo: int = 5,
    r_hi: int = 60,
) -> Tuple[List[Tuple[int, int, float, float]], List[Tuple[int, int, float, float]]]:
    """Find confirmed 5-bar fractal WaveTrend regular bullish & bearish divergence segments for charting."""
    osc = plot_df["wt2"].to_numpy(dtype=float)
    lows = plot_df["low"].to_numpy(dtype=float)
    highs = plot_df["high"].to_numpy(dtype=float)
    n = len(plot_df)

    bots: List[int] = []
    tops: List[int] = []
    for i in range(2, n - 2):
        w = osc[i - 2 : i + 3]
        if np.isnan(w).any():
            continue
        if w[0] > w[2] and w[1] > w[2] and w[2] < w[3] and w[2] < w[4] and w[2] <= os_max:
            bots.append(i)
        if w[0] < w[2] and w[1] < w[2] and w[2] > w[3] and w[2] > w[4] and w[2] >= ob_min:
            tops.append(i)

    bull_segs: List[Tuple[int, int, float, float]] = []
    for k in range(1, len(bots)):
        p1, p2 = bots[k - 1], bots[k]
        if r_lo <= (p2 - p1) <= r_hi and lows[p2] < lows[p1] and osc[p2] > osc[p1]:
            bull_segs.append((p1, p2, float(osc[p1]), float(osc[p2])))

    bear_segs: List[Tuple[int, int, float, float]] = []
    for k in range(1, len(tops)):
        p1, p2 = tops[k - 1], tops[k]
        if r_lo <= (p2 - p1) <= r_hi and highs[p2] > highs[p1] and osc[p2] < osc[p1]:
            bear_segs.append((p1, p2, float(osc[p1]), float(osc[p2])))

    return bull_segs, bear_segs


def _find_rsi_divergence_segments(
    plot_df: pd.DataFrame,
    lb_l: int = 5,
    lb_r: int = 5,
    r_lo: int = 5,
    r_hi: int = 60,
) -> Tuple[List[Tuple[int, int, float, float]], List[Tuple[int, int, float, float]]]:
    """Find confirmed RSI regular bullish & bearish divergence segments (matches TradingView lbL=5, lbR=5, 5-60)."""
    osc = plot_df["rsi"].to_numpy(dtype=float)
    lows = plot_df["low"].to_numpy(dtype=float)
    highs = plot_df["high"].to_numpy(dtype=float)
    n = len(plot_df)

    pl_indices: List[int] = []
    ph_indices: List[int] = []
    for i in range(lb_l, n - lb_r):
        win = osc[i - lb_l : i + lb_r + 1]
        if np.isnan(win).any():
            continue
        if osc[i] == np.min(win) and int(np.sum(win == osc[i])) == 1:
            pl_indices.append(i)
        if osc[i] == np.max(win) and int(np.sum(win == osc[i])) == 1:
            ph_indices.append(i)

    bull_segs: List[Tuple[int, int, float, float]] = []
    for k in range(1, len(pl_indices)):
        p1, p2 = pl_indices[k - 1], pl_indices[k]
        if r_lo <= (p2 - p1) <= r_hi and lows[p2] < lows[p1] and osc[p2] > osc[p1]:
            bull_segs.append((p1, p2, float(osc[p1]), float(osc[p2])))

    bear_segs: List[Tuple[int, int, float, float]] = []
    for k in range(1, len(ph_indices)):
        p1, p2 = ph_indices[k - 1], ph_indices[k]
        if r_lo <= (p2 - p1) <= r_hi and highs[p2] > highs[p1] and osc[p2] < osc[p1]:
            bear_segs.append((p1, p2, float(osc[p1]), float(osc[p2])))

    return bull_segs, bear_segs


def render_alert_chart(df: pd.DataFrame, coin: Dict, signal: Dict) -> Optional[bytes]:
    """
    Render a dark-mode 4-panel 4H chart PNG:
      - Panel 1: Candlesticks + shaded Fixed Range Volume Profile + VAH / POC / VAL & anchor
      - Panel 2: Synced VuManChu Cipher B (Money Flow, WT1/WT2, VWAP, ±45, Buy/Sell dots & WT Divergences)
      - Panel 3: Stochastic RSI (14, 14, 3, 3 — bands 80 / 50 / 20)
      - Panel 4: RSI Divergence (14 — bands 70 / 50 / 30, pivot 5/5 Bull/Bear divergences)
    Returns PNG bytes in memory, or None if matplotlib is unavailable or rendering fails.
    """
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.patches as patches
        import matplotlib.pyplot as plt
        from matplotlib.ticker import FuncFormatter
    except Exception as exc:
        logger.warning(f"Chart rendering skipped (matplotlib unavailable): {exc}")
        return None

    try:
        bg = "#131722"
        grid = "#232836"
        text_color = "#d1d4dc"
        muted = "#787b86"
        up_color = "#26a69a"
        down_color = "#ef5350"
        vah_color = "#f23645"
        poc_color = "#ff9800"
        val_color = "#089981"
        vp_va_color = "#3b82f6"
        vp_out_color = "#334155"
        anchor_color = "#64748b"

        vp = signal.get("vp_status")
        is_short = "SHORT" in signal["direction"]
        tv_symbol = coin.get("tv_symbol", f"BINANCE:{coin['symbol']}USDT.P")
        display_ticker = tv_symbol.split(":", 1)[1] if ":" in tv_symbol else tv_symbol

        # Show ~22 candles of lead-in context before the Volume Profile anchor
        if vp is not None and vp.get("anchor_ts") is not None:
            anchor_full = int(df.index.get_indexer([vp["anchor_ts"]], method="nearest")[0])
            start_idx = max(0, anchor_full - 22)
        else:
            start_idx = max(0, len(df) - 100)
        plot_df = df.iloc[start_idx:]
        n = len(plot_df)
        if n < 10:
            return None

        xs = np.arange(n)
        opens = plot_df["open"].to_numpy(dtype=float)
        highs = plot_df["high"].to_numpy(dtype=float)
        lows = plot_df["low"].to_numpy(dtype=float)
        closes = plot_df["close"].to_numpy(dtype=float)

        fig, (ax1, ax2, ax3, ax4) = plt.subplots(
            4,
            1,
            figsize=(10.6, 11.4),
            dpi=150,
            gridspec_kw={"height_ratios": [2.4, 1.05, 0.85, 0.95], "hspace": 0.10},
        )
        fig.patch.set_facecolor(bg)
        right_pad = max(14.0, n * 0.22)
        tick_idx = np.linspace(0, n - 1, min(6, n), dtype=int)

        for ax in (ax1, ax2, ax3, ax4):
            ax.set_facecolor(bg)
            ax.grid(True, color=grid, linestyle="-", linewidth=0.55, alpha=0.8)
            for spine in ax.spines.values():
                spine.set_color(grid)
            ax.yaxis.tick_right()
            ax.tick_params(axis="y", colors=muted, labelsize=8.0)
            ax.tick_params(axis="x", colors=muted, labelsize=8.0)
            ax.set_xlim(-2, n + right_pad)
            ax.set_xticks(tick_idx)

        plot_low = float(np.nanmin(lows))
        plot_high = float(np.nanmax(highs))
        if vp is not None:
            plot_low = min(plot_low, vp["range_low"], vp["val"])
            plot_high = max(plot_high, vp["range_high"], vp["vah"])
        price_span = max(plot_high - plot_low, abs(plot_high) * 0.01, 1e-12)

        y_lo = max(plot_low * 0.5, plot_low - price_span * (0.18 if not is_short else 0.10))
        y_hi = plot_high + price_span * (0.18 if is_short else 0.10)

        # --- Panel 1: Candlesticks + Fixed Range Volume Profile ---
        anchor_x: Optional[int] = None
        if vp is not None and vp.get("anchor_ts") is not None:
            anchor_x = int(plot_df.index.get_indexer([vp["anchor_ts"]], method="nearest")[0])

            ax1.add_patch(
                patches.Rectangle(
                    (anchor_x - 0.5, vp["range_low"]),
                    (n - 1 - anchor_x) + 1.0,
                    vp["range_high"] - vp["range_low"],
                    facecolor="#1e293b",
                    edgecolor="none",
                    alpha=0.25,
                    zorder=1,
                )
            )
            ax1.add_patch(
                patches.Rectangle(
                    (anchor_x - 0.5, vp["val"]),
                    (n - 1 - anchor_x) + 1.0,
                    vp["vah"] - vp["val"],
                    facecolor="#2563eb",
                    edgecolor="none",
                    alpha=0.07,
                    zorder=1,
                )
            )

            ax1.axvline(anchor_x, color=anchor_color, linestyle="--", linewidth=1.1, alpha=0.85, zorder=2)
            ax1.text(
                anchor_x + max(0.8, n * 0.01),
                y_hi - (y_hi - y_lo) * 0.04,
                f"Anchor: {vp['anchor_ts'].strftime('%b %d %H:%M UTC')}",
                color="#cbd5e1",
                fontsize=8.2,
                fontweight="bold",
                va="top",
                ha="left",
                bbox=dict(boxstyle="round,pad=0.25", facecolor="#1e293b", edgecolor="#475569", alpha=0.9),
                zorder=7,
                parse_math=False,
            )

            bin_vols = vp.get("bin_vols")
            bin_edges = vp.get("bin_edges")
            if bin_vols is not None and bin_edges is not None and len(bin_vols) > 0:
                max_vol = float(np.max(bin_vols))
                if max_vol > 0.0:
                    max_bar_width = max(8.0, (n - anchor_x) * 0.27)
                    bin_step = float(bin_edges[1] - bin_edges[0])
                    bin_h = bin_step * 0.86
                    for b in range(len(bin_vols)):
                        w = (float(bin_vols[b]) / max_vol) * max_bar_width
                        y0 = float(bin_edges[b]) + bin_step * 0.07
                        if b == vp["poc_idx"]:
                            col, alp = poc_color, 0.72
                        elif vp["low_idx"] <= b <= vp["high_idx"]:
                            col, alp = vp_va_color, 0.48
                        else:
                            col, alp = vp_out_color, 0.35
                        ax1.add_patch(
                            patches.Rectangle(
                                (anchor_x, y0), w, bin_h, facecolor=col, edgecolor="none", alpha=alp, zorder=3
                            )
                        )

            line_end = n + right_pad * 0.14
            ax1.hlines(vp["vah"], anchor_x, line_end, colors=vah_color, linestyles="--", linewidth=1.3, zorder=6)
            ax1.hlines(vp["poc"], anchor_x, line_end, colors=poc_color, linestyles="-", linewidth=1.5, zorder=6)
            ax1.hlines(vp["val"], anchor_x, line_end, colors=val_color, linestyles="--", linewidth=1.3, zorder=6)

            pills = sorted(
                [
                    (vp["val"], "VAL", val_color),
                    (vp["poc"], "POC", poc_color),
                    (vp["vah"], "VAH", vah_color),
                ],
                key=lambda item: item[0],
            )
            min_sep = (y_hi - y_lo) * 0.07
            pill_ys = [p[0] for p in pills]
            for i in range(1, len(pill_ys)):
                if pill_ys[i] - pill_ys[i - 1] < min_sep:
                    pill_ys[i] = pill_ys[i - 1] + min_sep
            if pill_ys[-1] > y_hi - min_sep * 0.4:
                shift = pill_ys[-1] - (y_hi - min_sep * 0.4)
                pill_ys = [py - shift for py in pill_ys]

            tag_x = n + right_pad * 0.06
            for (true_y, lbl, col), draw_y in zip(pills, pill_ys):
                ax1.text(
                    tag_x,
                    draw_y,
                    f" {lbl} {_format_price(true_y)} ",
                    color="#ffffff",
                    fontsize=8.0,
                    fontweight="bold",
                    va="center",
                    ha="left",
                    bbox=dict(boxstyle="round,pad=0.22", facecolor=col, edgecolor="none"),
                    zorder=8,
                    parse_math=False,
                )

        min_body = price_span * 0.0025
        for i in range(n):
            c = up_color if closes[i] >= opens[i] else down_color
            ax1.plot([i, i], [lows[i], highs[i]], color=c, linewidth=0.9, zorder=4)
            body_lo = min(opens[i], closes[i])
            body_h = max(abs(closes[i] - opens[i]), min_body)
            ax1.add_patch(
                patches.Rectangle((i - 0.32, body_lo), 0.64, body_h, facecolor=c, edgecolor=c, linewidth=0.5, zorder=5)
            )

        curr_price = float(closes[-1])
        marker_offset = (y_hi - y_lo) * 0.032
        text_offset = (y_hi - y_lo) * 0.062
        if is_short:
            ax1.scatter([n - 1], [highs[-1] + marker_offset], marker="v", s=70, color=down_color, zorder=9)
            ax1.text(
                n - 1,
                highs[-1] + text_offset,
                f"SHORT WATCH\n{_format_price(curr_price)}",
                color=down_color,
                fontsize=7.9,
                fontweight="bold",
                ha="center",
                va="bottom",
                zorder=9,
                parse_math=False,
            )
        else:
            ax1.scatter([n - 1], [lows[-1] - marker_offset], marker="^", s=70, color=up_color, zorder=9)
            ax1.text(
                n - 1,
                lows[-1] - text_offset,
                f"BUY WATCH\n{_format_price(curr_price)}",
                color=up_color,
                fontsize=7.9,
                fontweight="bold",
                ha="center",
                va="top",
                zorder=9,
                parse_math=False,
            )

        ax1.set_ylim(y_lo, y_hi)
        ax1.yaxis.set_major_formatter(FuncFormatter(lambda y, _: _format_price(y)))
        ax1.set_xticklabels([])

        # --- Panel 2: VuManChu Cipher B (+45 / 0 / -45 + Buy/Sell Dots + WT Divergences) ---
        wt1 = plot_df["wt1"].to_numpy(dtype=float)
        wt2 = plot_df["wt2"].to_numpy(dtype=float)
        vwap = plot_df["wt_vwap"].to_numpy(dtype=float)
        mfi = plot_df["mfi"].to_numpy(dtype=float)

        mfi_scaled = np.where(np.isnan(mfi), 0.0, mfi * 2.2)
        ax2.fill_between(xs, 0, np.where(mfi_scaled >= 0, mfi_scaled, 0), color="#10b981", alpha=0.22, label="MFI (+)")
        ax2.fill_between(xs, 0, np.where(mfi_scaled < 0, mfi_scaled, 0), color="#ef4444", alpha=0.22, label="MFI (-)")
        ax2.fill_between(xs, 0, np.nan_to_num(wt1, nan=0.0), color="#38bdf8", alpha=0.18)
        ax2.plot(xs, wt1, color="#7dd3fc", linewidth=1.2, label="WT1")
        ax2.plot(xs, wt2, color="#2563eb", linewidth=1.2, label="WT2")
        ax2.plot(xs, vwap, color="#facc15", linewidth=1.15, alpha=0.95, label="VWAP")

        ax2.axhline(UPPER_THRESHOLD, color=down_color, linestyle="--", linewidth=0.85, alpha=0.75)
        ax2.axhline(0.0, color=muted, linestyle="-", linewidth=0.75, alpha=0.7)
        ax2.axhline(LOWER_THRESHOLD, color=up_color, linestyle="--", linewidth=0.85, alpha=0.75)

        wt_bulls, wt_bears = _find_wt_divergence_segments(plot_df)
        for p1, p2, v1, v2 in wt_bulls:
            ax2.plot([p1, p2], [v1, v2], color="#22c55e", linewidth=2.0, zorder=7)
            ax2.text(
                p2, v2 - 9, "Bull", color="#ffffff", fontsize=6.8, fontweight="bold", ha="center", va="top",
                bbox=dict(boxstyle="round,pad=0.18", facecolor="#16a34a", edgecolor="none"), zorder=8, parse_math=False,
            )
        for p1, p2, v1, v2 in wt_bears:
            ax2.plot([p1, p2], [v1, v2], color="#ef4444", linewidth=2.0, zorder=7)
            y_off = -11 if (p2 < n * 0.45 and v2 > UPPER_THRESHOLD) else 9
            va_dir = "top" if y_off < 0 else "bottom"
            ax2.text(
                p2, v2 + y_off, "Bear", color="#ffffff", fontsize=6.8, fontweight="bold", ha="center", va=va_dir,
                bbox=dict(boxstyle="round,pad=0.18", facecolor="#dc2626", edgecolor="none"), zorder=8, parse_math=False,
            )

        for i in range(1, n):
            if np.isnan(wt1[i - 1]) or np.isnan(wt2[i - 1]) or np.isnan(wt1[i]) or np.isnan(wt2[i]):
                continue
            if wt1[i - 1] <= wt2[i - 1] and wt1[i] > wt2[i] and wt2[i] <= LOWER_THRESHOLD:
                ax2.scatter([i], [wt2[i]], s=42, color="#22c55e", edgecolor="#ffffff", linewidth=0.7, zorder=9)
            elif wt1[i - 1] >= wt2[i - 1] and wt1[i] < wt2[i] and wt2[i] >= UPPER_THRESHOLD:
                ax2.scatter([i], [wt2[i]], s=42, color="#ef4444", edgecolor="#ffffff", linewidth=0.7, zorder=9)

        wt_abs_max = float(
            np.nanmax(
                np.abs(
                    np.concatenate(
                        [
                            np.nan_to_num(wt1, nan=0.0),
                            np.nan_to_num(wt2, nan=0.0),
                            np.array([75.0]),
                        ]
                    )
                )
            )
        )
        wt_ylim_lo = max(92.0, min(130.0, wt_abs_max + 18.0))
        wt_ylim_hi = max(106.0, min(138.0, wt_abs_max + 24.0))
        ax2.set_ylim(-wt_ylim_lo, wt_ylim_hi)
        ax2.set_yticks([LOWER_THRESHOLD, 0.0, UPPER_THRESHOLD])
        ax2.set_xticklabels([])
        ax2.legend(
            loc="upper left", ncol=5, frameon=True, facecolor="#1b202d",
            edgecolor=grid, labelcolor=text_color, fontsize=7.2,
        )
        ax2.text(
            n + right_pad * 0.06, UPPER_THRESHOLD, f" +{int(UPPER_THRESHOLD)}",
            color=down_color, fontsize=7.8, va="center", ha="left", fontweight="bold", parse_math=False,
        )
        ax2.text(
            n + right_pad * 0.06, LOWER_THRESHOLD, f" {int(LOWER_THRESHOLD)}",
            color=up_color, fontsize=7.8, va="center", ha="left", fontweight="bold", parse_math=False,
        )

        # --- Panel 3: Stochastic RSI (14, 14, K=3, D=3 — Bands 80 / 50 / 20) ---
        sk = plot_df["stoch_k"].to_numpy(dtype=float)
        sd = plot_df["stoch_d"].to_numpy(dtype=float)
        ax3.axhspan(STOCH_LOWER, STOCH_UPPER, color="#2196f3", alpha=0.09, zorder=1)
        ax3.axhline(STOCH_UPPER, color=muted, linestyle="--", linewidth=0.85, alpha=0.8)
        ax3.axhline(50.0, color=muted, linestyle=":", linewidth=0.75, alpha=0.55)
        ax3.axhline(STOCH_LOWER, color=muted, linestyle="--", linewidth=0.85, alpha=0.8)
        sk_lbl = f"Stoch K ({sk[-1]:.1f})" if not np.isnan(sk[-1]) else "Stoch K"
        sd_lbl = f"Stoch D ({sd[-1]:.1f})" if not np.isnan(sd[-1]) else "Stoch D"
        ax3.plot(xs, sk, color="#2962ff", linewidth=1.35, label=sk_lbl)
        ax3.plot(xs, sd, color="#ff6d00", linewidth=1.25, label=sd_lbl)
        ax3.set_ylim(-6, 106)
        ax3.set_yticks([STOCH_LOWER, 50.0, STOCH_UPPER])
        ax3.set_xticklabels([])
        ax3.legend(
            loc="upper left", ncol=2, frameon=True, facecolor="#1b202d",
            edgecolor=grid, labelcolor=text_color, fontsize=7.2,
        )
        ax3.text(n + right_pad * 0.06, STOCH_UPPER, f" {int(STOCH_UPPER)}", color=muted, fontsize=7.6, va="center", ha="left", fontweight="bold", parse_math=False)
        ax3.text(n + right_pad * 0.06, STOCH_LOWER, f" {int(STOCH_LOWER)}", color=muted, fontsize=7.6, va="center", ha="left", fontweight="bold", parse_math=False)

        # --- Panel 4: RSI Divergence (14 — Bands 70 / 50 / 30, Pivot 5/5) ---
        rsi_arr = plot_df["rsi"].to_numpy(dtype=float)
        ax4.axhspan(RSI_LOWER, RSI_UPPER, color="#2196f3", alpha=0.09, zorder=1)
        ax4.axhline(RSI_UPPER, color=muted, linestyle=":", linewidth=0.9, alpha=0.85)
        ax4.axhline(50.0, color=muted, linestyle=":", linewidth=0.8, alpha=0.6)
        ax4.axhline(RSI_LOWER, color=muted, linestyle=":", linewidth=0.9, alpha=0.85)
        rsi_lbl = f"RSI ({RSI_LEN}): {rsi_arr[-1]:.1f}" if not np.isnan(rsi_arr[-1]) else f"RSI ({RSI_LEN})"
        ax4.plot(xs, rsi_arr, color="#2962ff", linewidth=1.55, label=rsi_lbl)

        rsi_bulls, rsi_bears = _find_rsi_divergence_segments(plot_df, lb_l=5, lb_r=5, r_lo=5, r_hi=60)
        for p1, p2, v1, v2 in rsi_bulls:
            ax4.plot([p1, p2], [v1, v2], color="#22c55e", linewidth=2.2, zorder=7)
            ax4.text(
                p2, max(12.0, v2 - 6.0), " Bull ", color="#ffffff", fontsize=7.0, fontweight="bold",
                ha="center", va="top", bbox=dict(boxstyle="round,pad=0.20", facecolor="#16a34a", edgecolor="none"),
                zorder=8, parse_math=False,
            )
        for p1, p2, v1, v2 in rsi_bears:
            ax4.plot([p1, p2], [v1, v2], color="#ef4444", linewidth=2.2, zorder=7)
            y_off = -7.0 if (p2 < n * 0.35 and v2 > 70.0) else 6.0
            va_dir = "top" if y_off < 0 else "bottom"
            ax4.text(
                p2, min(88.0, v2 + y_off), " Bear ", color="#ffffff", fontsize=7.0, fontweight="bold",
                ha="center", va=va_dir, bbox=dict(boxstyle="round,pad=0.20", facecolor="#dc2626", edgecolor="none"),
                zorder=8, parse_math=False,
            )

        ax4.set_ylim(5, 95)
        ax4.set_yticks([RSI_LOWER, 50.0, RSI_UPPER])
        ax4.set_xticklabels([plot_df.index[i].strftime("%b %d") for i in tick_idx])
        ax4.legend(
            loc="upper left", ncol=1, frameon=True, facecolor="#1b202d",
            edgecolor=grid, labelcolor=text_color, fontsize=7.2,
        )
        ax4.text(n + right_pad * 0.06, RSI_UPPER, f" {int(RSI_UPPER)}", color=muted, fontsize=7.6, va="center", ha="left", fontweight="bold", parse_math=False)
        ax4.text(n + right_pad * 0.06, RSI_LOWER, f" {int(RSI_LOWER)}", color=muted, fontsize=7.6, va="center", ha="left", fontweight="bold", parse_math=False)

        if anchor_x is not None:
            for ax in (ax2, ax3, ax4):
                ax.axvline(anchor_x, color=anchor_color, linestyle="--", linewidth=0.9, alpha=0.5)

        # Header & subtitle
        vp_tag = f"{vp['label']} VP + Full Confluence" if vp is not None else "Full Confluence"
        fig.suptitle(
            f"{display_ticker} (4H) — {signal['direction']}  |  "
            f"Score {signal['setup_score']}% ({signal['setup_grade']})  |  {vp_tag}",
            color=text_color,
            fontsize=11.0,
            fontweight="bold",
            x=0.03,
            y=0.975,
            ha="left",
            parse_math=False,
        )
        if vp is not None:
            subtitle = (
                f"Range: {_format_vp_range(vp)}  |  "
                f"VAL {_format_price(vp['val'])}  •  POC {_format_price(vp['poc'])}  •  VAH {_format_price(vp['vah'])}"
            )
            ax1.set_title(subtitle, color=muted, fontsize=8.6, loc="left", pad=8, parse_math=False)

        plt.subplots_adjust(left=0.03, right=0.91, top=0.925, bottom=0.045, hspace=0.10)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", facecolor=bg)
        plt.close(fig)
        buf.seek(0)
        return buf.getvalue()
    except Exception as exc:
        logger.warning(f"Failed to render alert chart for {coin.get('symbol')}: {exc}")
        return None


def _format_reading_line(label: str, current_text: str, status: Dict, show_plus: bool = False) -> str:
    if status["in_zone"]:
        return f"✅ <b>{label}:</b> {current_text} (in zone)"
    if status["hit"]:
        hit_val = status["hit_value"]
        hit_str = f"{hit_val:+.2f}" if show_plus else f"{hit_val:.2f}"
        return f"🕒 <b>{label}:</b> {current_text} (hit {hit_str}, {status['hours_ago']}h ago)"
    return f"❌ <b>{label}:</b> {current_text}"


def _format_zero_line_status(label: str, status: Dict, is_short: bool) -> str:
    val = status["current"]
    if val is None:
        return f"⚪ <b>{label}:</b> N/A"

    if val > 0.0:
        dot = "🟢"
        zone = "above 0"
    elif val < 0.0:
        dot = "🔴"
        zone = "below 0"
    else:
        dot = "🟡"
        zone = "at 0"

    slope_map = {"rising": "rising ↑", "falling": "falling ↓", "flat": "flat →"}
    slope_str = slope_map.get(status["slope"], "flat →")
    cross_dir = "below" if is_short else "above"

    if status["crossed_now"]:
        detail = f"crossed {cross_dir} 0 {'↓' if is_short else '↑'}"
    elif status["crossed_in_window"]:
        detail = f"{zone}, crossed {cross_dir} 0 {status['cross_hours_ago']}h ago"
    else:
        detail = f"{zone}, {slope_str}"

    return f"{dot} <b>{label}:</b> {val:+.2f} ({detail})"


def _build_tradingview_urls(tv_symbol: str, timeframe: str = "4H") -> Tuple[str, str]:
    """
    Build both an iOS/mobile Universal Link (/symbols/.../?exchange=...) and a desktop 4H chart URL.
    TradingView's iOS app intercepts /symbols/ URLs when Telegram opens links in Safari.
    """
    if ":" in tv_symbol:
        exchange, ticker = tv_symbol.split(":", 1)
    else:
        exchange, ticker = "BLOFIN", tv_symbol

    interval_map = {"1H": "60", "4H": "240", "1D": "D"}
    interval = interval_map.get(timeframe, "240")

    app_url = f"https://www.tradingview.com/symbols/{quote(ticker, safe='.')}/?exchange={quote(exchange, safe='')}"
    web_url = f"https://www.tradingview.com/chart/?symbol={quote(tv_symbol, safe='')}&interval={interval}"
    return app_url, web_url


def format_alert(coin: Dict, timeframe: str, signal: Dict) -> str:
    direction = signal["direction"]
    is_short = "SHORT" in direction
    emoji = "🔴" if is_short else "🟢"
    price_str = _format_price(signal["price"])

    tv_symbol = coin.get("tv_symbol", f"BLOFIN:{coin['symbol']}USDT.P")
    tv_app_url, tv_web_url = _build_tradingview_urls(tv_symbol, timeframe)
    coin_name = html.escape(coin["name"])
    coin_symbol = html.escape(coin["symbol"])
    header_asset = f"{coin_name} ({coin_symbol})" if coin_name.upper() != coin_symbol.upper() else coin_symbol

    score = signal["setup_score"]
    grade = signal["setup_grade"]
    score_icon = "⭐️" if score >= 78 else ("✅" if score >= 62 else "⚠️")

    bd = signal.get("score_breakdown")
    if bd is not None:
        mc_pts = bd["vwap"] + bd["mfi"]
        breakdown_line = f"<i>Osc {bd['osc']}/30 · MC {mc_pts}/30 · Rev {bd['rev']}/20 · VP {bd['vp']}/20</i>\n"
    else:
        breakdown_line = ""

    wt_text = f"wt1 {signal['wt1']:.2f} | wt2 {signal['wt2']:.2f}"
    stoch_text = f"{signal['stoch_status']['current']:.2f}"
    rsi_text = f"{signal['rsi_status']['current']:.2f}"

    wt_line = _format_reading_line("VuManChu", wt_text, signal["wt_status"], show_plus=is_short)
    stoch_line = _format_reading_line("Stoch RSI (K)", stoch_text, signal["stoch_status"])
    rsi_line = _format_reading_line(f"RSI ({RSI_LEN})", rsi_text, signal["rsi_status"])
    vwap_line = _format_zero_line_status("VWAP", signal["vwap_status"], is_short)
    mfi_line = _format_zero_line_status("Money Flow", signal["mfi_status"], is_short)

    vp = signal.get("vp_status")
    if vp is not None:
        range_str = _format_vp_range(vp)
        range_line = f"📅 Range: {html.escape(range_str)}\n" if range_str else ""
        vp_block = (
            f"\n──────────────────\n"
            f"<b>Volume Profile ({html.escape(vp['label'])}):</b>\n"
            f"{range_line}"
            f"📍 {html.escape(vp['position_text'])}\n"
            f"VAL {_format_price(vp['val'])} | POC {_format_price(vp['poc'])} | VAH {_format_price(vp['vah'])}"
        )
    else:
        vp_block = ""

    opinion = signal.get("setup_opinion", "")
    if opinion:
        opinion_title = "Why Short" if is_short else "Why Buy"
        opinion_block = f"\n──────────────────\n💡 <b>{opinion_title}:</b> {html.escape(opinion)}"
    else:
        opinion_block = ""

    return (
        f"{emoji} <b>{header_asset} — {direction}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f'<b>Chart:</b> <a href="{tv_app_url}">📱 App ({html.escape(tv_symbol)})</a> | '
        f'<a href="{tv_web_url}">🖥️ Web</a>\n'
        f"<b>Price:</b> {price_str}\n"
        f"<b>Setup Score:</b> {score_icon} {score}% ({grade})\n"
        f"{breakdown_line}"
        f"──────────────────\n"
        f"<b>Current Readings:</b>\n"
        f"{wt_line}\n"
        f"{stoch_line}\n"
        f"{rsi_line}\n"
        f"──────────────────\n"
        f"<b>Market Cipher (vs 0 Neutral):</b>\n"
        f"{vwap_line}\n"
        f"{mfi_line}"
        f"{vp_block}"
        f"{opinion_block}"
    )


def run_scanner() -> None:
    logger.info(
        f"Starting 4H VuManChu + Stoch RSI + RSI Scanner "
        f"({len(BITFUNDED_PAIRS)} Bitfunded pairs — direct BloFin/OKX public feeds)..."
    )

    blofin_instruments = fetch_blofin_instruments()
    logger.info(
        f"Scanning {len(BITFUNDED_PAIRS)} pairs on 4H "
        f"(full_confluence={REQUIRE_FULL_CONFLUENCE}, min_score={MIN_ALERT_SCORE}, "
        f"vp_mode={VP_RANGE_MODE}, vp_filter={REQUIRE_VP_FILTER} ±{VP_BUFFER_PCT}%, "
        f"chart_image={SEND_CHART_IMAGE}, "
        f"vwap_filter={REQUIRE_VWAP_CROSS}, mfi_filter={REQUIRE_MFI_ALIGNED})..."
    )

    alerts_sent = 0
    counts = {"blofin": 0, "okx": 0}
    missing_pairs: List[str] = []

    for idx, (symbol, display_name) in enumerate(BITFUNDED_PAIRS, start=1):
        df_4h_raw, tv_symbol, source = fetch_pair_4h_ohlc(symbol, blofin_instruments)
        if df_4h_raw is None or tv_symbol is None or source is None:
            missing_pairs.append(symbol)
            continue

        counts[source] += 1
        df_4h = calculate_indicators(df_4h_raw)
        coin = {"symbol": symbol, "name": display_name, "tv_symbol": tv_symbol}

        for signal in check_confluence_signals(df_4h, timeframe_hours=4, drop_last_unconfirmed=False):
            msg = format_alert(coin, "4H", signal)
            chart_png = render_alert_chart(df_4h, coin, signal) if SEND_CHART_IMAGE else None
            if chart_png is not None:
                sent = send_telegram_photo(chart_png, msg, filename=f"{symbol.lower()}_4h.png")
            else:
                sent = send_telegram_message(msg)

            if sent:
                alerts_sent += 1
                logger.info(
                    f"ALERT SENT: {symbol} ({source.upper()}) {signal['direction']} "
                    f"— Score {signal['setup_score']}% ({signal['setup_grade']})"
                )

        time.sleep(BLOFIN_REQUEST_DELAY_SECONDS)

        if idx % 20 == 0:
            logger.info(f"Progress: {idx}/{len(BITFUNDED_PAIRS)} pairs scanned...")

    logger.info(
        f"Scan cycle complete. Scanned {counts['blofin']} via BloFin, "
        f"{counts['okx']} via OKX fallback. Total alerts sent: {alerts_sent}"
    )
    if missing_pairs:
        logger.warning(f"Pairs unavailable on BloFin/OKX ({len(missing_pairs)}): {', '.join(missing_pairs)}")


def run_test_alert() -> None:
    """Send a single live 4-panel Telegram test alert using the highest-scoring major pair right now."""
    logger.info("Running TEST ALERT mode (fetching live 4H data for top majors)...")
    blofin_instruments = fetch_blofin_instruments()
    candidates = [
        ("BTC", "Bitcoin"),
        ("ETH", "Ethereum"),
        ("SOL", "Solana"),
        ("XRP", "XRP"),
        ("DOGE", "Dogecoin"),
        ("ADA", "Cardano"),
        ("AVAX", "Avalanche"),
        ("LINK", "Chainlink"),
        ("SUI", "Sui"),
    ]

    best: Optional[Tuple[int, pd.DataFrame, Dict, Dict]] = None
    lookback_candles = max(1, CONFLUENCE_WINDOW_HOURS // 4)

    for symbol, display_name in candidates:
        df_4h_raw, tv_symbol, source = fetch_pair_4h_ohlc(symbol, blofin_instruments)
        if df_4h_raw is None or tv_symbol is None:
            continue
        df_4h = calculate_indicators(df_4h_raw)
        vp = calculate_volume_profile(df_4h, mode=VP_RANGE_MODE)
        curr = df_4h.iloc[-1]
        coin = {"symbol": symbol, "name": display_name, "tv_symbol": tv_symbol}

        for direction, is_short in (("BUY WATCH", False), ("SHORT WATCH", True)):
            snap = _evaluate_direction_snapshot(df_4h, vp, is_short, lookback_candles, 4)
            opinion = build_setup_opinion(
                snap["wt_status"],
                snap["rsi_status"],
                snap["stoch_status"],
                snap["vwap_status"],
                snap["mfi_status"],
                snap["vp_status"],
                snap["reversal_status"],
                snap["setup_score"],
                snap["setup_grade"],
                is_short,
            )
            signal = {
                "direction": direction,
                "price": float(curr["close"]),
                "wt1": float(curr["wt1"]),
                "wt2": float(curr["wt2"]),
                "wt_status": snap["wt_status"],
                "stoch_status": snap["stoch_status"],
                "rsi_status": snap["rsi_status"],
                "vwap_status": snap["vwap_status"],
                "mfi_status": snap["mfi_status"],
                "vp_status": snap["vp_status"],
                "reversal_status": snap["reversal_status"],
                "setup_score": snap["setup_score"],
                "setup_grade": snap["setup_grade"],
                "score_breakdown": snap["score_breakdown"],
                "setup_opinion": opinion,
                "confluence_count": sum(
                    int(st["hit"]) for st in (snap["wt_status"], snap["stoch_status"], snap["rsi_status"])
                ),
            }
            if best is None or signal["setup_score"] > best[0]:
                best = (signal["setup_score"], df_4h, coin, signal)
        time.sleep(BLOFIN_REQUEST_DELAY_SECONDS)

    if best is None:
        logger.error("TEST ALERT failed: could not fetch 4H data for any candidate pair.")
        return

    score, df_4h, coin, signal = best
    msg = f"🧪 <b>[TEST ALERT — 4-Panel Preview]</b>\n{format_alert(coin, '4H', signal)}"
    chart_png = render_alert_chart(df_4h, coin, signal) if SEND_CHART_IMAGE else None
    if chart_png is not None:
        sent = send_telegram_photo(chart_png, msg, filename=f"test_{coin['symbol'].lower()}_4h.png")
    else:
        sent = send_telegram_message(msg)

    if sent:
        logger.info(
            f"TEST ALERT SENT: {coin['symbol']} ({coin['tv_symbol']}) {signal['direction']} "
            f"— Score {score}% ({signal['setup_grade']})"
        )
    else:
        logger.error("TEST ALERT failed to send to Telegram.")


if __name__ == "__main__":
    if os.getenv("SEND_TEST_ALERT", "").strip().lower() == "true":
        run_test_alert()
    else:
        run_scanner()
