import html
import logging
import os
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
VP_RANGE_MODE = "prev_week"        # "prev_week" (Mon-Sun UTC), "rolling" (last N candles), or "swing" (auto swing range)
VP_ROLLING_CANDLES = 180           # Used when VP_RANGE_MODE == "rolling" (180 x 4H = 30 days)
VP_BINS = 50                       # Horizontal price buckets across the range
VP_VALUE_AREA_PCT = 0.70           # 70% Value Area (TradingView standard)
REQUIRE_VP_FILTER = True           # True = require price at/beyond VAL (Buy) or VAH (Short) within buffer
VP_BUFFER_PCT = 1.5                # % buffer inside Value Area (allows near-VAL / near-VAH entries)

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

    for inst_id in blofin_candidates:
        df = fetch_blofin_ohlc(inst_id, bar="4H", limit=200)
        if df is not None:
            tv_ticker = f"{inst_id.replace('-', '')}.P"
            return df, f"BLOFIN:{tv_ticker}", "blofin"
        time.sleep(BLOFIN_REQUEST_DELAY_SECONDS)

    # 3. Fallback to OKX USDT perpetual swap (covers extra TradFi / pre-IPO pairs if missing on BloFin)
    for alias in aliases:
        okx_inst_id = f"{alias}-USDT-SWAP"
        df = fetch_okx_ohlc(okx_inst_id, bar="4H", limit=200)
        if df is not None:
            return df, f"OKX:{alias}USDT.P", "okx"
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
        "passes": passes,
        "zone": zone,
        "beyond_pct": beyond_pct,
        "position_text": position_text,
    }


def calculate_setup_score(
    wt_status: Dict,
    rsi_status: Dict,
    stoch_status: Dict,
    vwap_status: Dict,
    mfi_status: Dict,
    vp_status: Optional[Dict],
    is_short: bool,
) -> Tuple[int, str]:
    """
    Calculate a transparent 0-100% Setup Confluence Score + Grade (A+ / A / B / C)
    across all 6 strategy pillars: WaveTrend (20), RSI (15), Stoch RSI (15),
    VWAP (15), Money Flow (15), and Volume Profile VAH/VAL (20).
    """
    score = 0

    # 1. VuManChu WaveTrend (0-20 pts)
    if wt_status["hit"]:
        score += 10
        score += 5 if wt_status["in_zone"] else 2
        wt_extreme = wt_status["hit_value"] if wt_status["hit_value"] is not None else wt_status["current"]
        if abs(wt_extreme) >= 60.0 or abs(wt_status["current"]) >= 60.0:
            score += 5

    # 2. RSI (14) (0-15 pts)
    if rsi_status["hit"]:
        score += 8
        if rsi_status["in_zone"]:
            score += 4
        rsi_val = rsi_status["hit_value"] if rsi_status["hit_value"] is not None else rsi_status["current"]
        if (is_short and rsi_val >= 75.0) or (not is_short and rsi_val <= 25.0):
            score += 3

    # 3. Stochastic RSI (K) (0-15 pts)
    if stoch_status["hit"]:
        score += 8
        if stoch_status["in_zone"]:
            score += 4
        stoch_val = stoch_status["hit_value"] if stoch_status["hit_value"] is not None else stoch_status["current"]
        if (is_short and stoch_val >= 90.0) or (not is_short and stoch_val <= 10.0):
            score += 3

    # 4. Market Cipher VWAP (0-15 pts)
    desired_slope = "falling" if is_short else "rising"
    if vwap_status["current"] is not None:
        if vwap_status["crossed_now"] or vwap_status["crossed_in_window"]:
            score += 15
        elif vwap_status["slope"] == desired_slope:
            score += 10
        elif vwap_status["aligned"]:
            score += 5

    # 5. Market Cipher Money Flow (0-15 pts)
    if mfi_status["current"] is not None:
        if mfi_status["aligned"] and (
            mfi_status["crossed_now"] or mfi_status["crossed_in_window"] or mfi_status["slope"] == desired_slope
        ):
            score += 15
        elif mfi_status["aligned"] or mfi_status["slope"] == desired_slope:
            score += 10

    # 6. Volume Profile VAH / VAL (0-20 pts)
    if vp_status is not None:
        if vp_status["zone"] == "near" or (vp_status["zone"] == "beyond" and vp_status["beyond_pct"] <= 3.0):
            score += 20
        elif vp_status["zone"] == "beyond":
            score += 14
        elif vp_status["zone"] == "inside":
            score += 5
    else:
        score += 10

    score = max(0, min(100, int(score)))
    if score >= 85:
        grade = "A+"
    elif score >= 75:
        grade = "A"
    elif score >= 60:
        grade = "B"
    else:
        grade = "C"
    return score, grade


def check_confluence_signals(
    df: pd.DataFrame,
    timeframe_hours: int = 4,
    drop_last_unconfirmed: bool = False,
) -> List[Dict]:
    """
    Detect BUY WATCH and SHORT WATCH signals on closed candles using a rolling lookback window.
    - When REQUIRE_FULL_CONFLUENCE is True: fires once on the first closed candle where all 3
      core indicators (VuManChu ±45, Stoch RSI 20/80, RSI 30/70) have hit within CONFLUENCE_WINDOW_HOURS.
    - When REQUIRE_VP_FILTER is True: also requires price to be at/beyond VAL (Buy) or VAH (Short)
      within VP_BUFFER_PCT on the active Fixed Range Volume Profile.
    - Optional filters REQUIRE_VWAP_CROSS and REQUIRE_MFI_ALIGNED can tighten triggers further;
      when False, VWAP and Money Flow are reported as neutral-zone context in Telegram alerts.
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

    curr_window = closed.iloc[-lookback_candles:]
    prev_window = closed.iloc[-(lookback_candles + 1):-1]

    curr_vp = calculate_volume_profile(closed, mode=VP_RANGE_MODE)
    prev_vp = calculate_volume_profile(closed.iloc[:-1], mode=VP_RANGE_MODE)

    signals: List[Dict] = []

    configs = [
        ("BUY WATCH", False),
        ("SHORT WATCH", True),
    ]

    for direction, is_short in configs:
        vwap_cross_full = _zero_line_cross_mask(closed["wt_vwap"], is_short)
        mfi_cross_full = _zero_line_cross_mask(closed["mfi"], is_short)
        curr_vwap_cross_mask = vwap_cross_full.iloc[-lookback_candles:]
        prev_vwap_cross_mask = vwap_cross_full.iloc[-(lookback_candles + 1):-1]
        curr_mfi_cross_mask = mfi_cross_full.iloc[-lookback_candles:]

        curr_vp_status = _evaluate_vp_position(float(curr["close"]), curr_vp, is_short, buffer_pct=VP_BUFFER_PCT)
        prev_vp_status = _evaluate_vp_position(float(prev["close"]), prev_vp, is_short, buffer_pct=VP_BUFFER_PCT)
        curr_vp_ok = True if curr_vp_status is None else curr_vp_status["passes"]
        prev_vp_ok = True if prev_vp_status is None else prev_vp_status["passes"]

        if is_short:
            curr_wt_mask = (curr_window["wt1"] > UPPER_THRESHOLD) | (curr_window["wt2"] > UPPER_THRESHOLD)
            prev_wt_mask = (prev_window["wt1"] > UPPER_THRESHOLD) | (prev_window["wt2"] > UPPER_THRESHOLD)
            curr_stoch_mask = curr_window["stoch_k"] > STOCH_UPPER
            prev_stoch_mask = prev_window["stoch_k"] > STOCH_UPPER
            curr_rsi_mask = curr_window["rsi"] > RSI_UPPER
            prev_rsi_mask = prev_window["rsi"] > RSI_UPPER
            wt_extreme_series = curr_window[["wt1", "wt2"]].max(axis=1)
            wt_crossed = (
                (not pd.isna(prev["wt1"]) and prev["wt1"] <= UPPER_THRESHOLD and curr["wt1"] > UPPER_THRESHOLD)
                or (not pd.isna(prev["wt2"]) and prev["wt2"] <= UPPER_THRESHOLD and curr["wt2"] > UPPER_THRESHOLD)
            )
            curr_mfi_aligned = (not pd.isna(curr["mfi"])) and (float(curr["mfi"]) < 0.0)
            prev_mfi_aligned = (not pd.isna(prev["mfi"])) and (float(prev["mfi"]) < 0.0)
        else:
            curr_wt_mask = (curr_window["wt1"] < LOWER_THRESHOLD) | (curr_window["wt2"] < LOWER_THRESHOLD)
            prev_wt_mask = (prev_window["wt1"] < LOWER_THRESHOLD) | (prev_window["wt2"] < LOWER_THRESHOLD)
            curr_stoch_mask = curr_window["stoch_k"] < STOCH_LOWER
            prev_stoch_mask = prev_window["stoch_k"] < STOCH_LOWER
            curr_rsi_mask = curr_window["rsi"] < RSI_LOWER
            prev_rsi_mask = prev_window["rsi"] < RSI_LOWER
            wt_extreme_series = curr_window[["wt1", "wt2"]].min(axis=1)
            wt_crossed = (
                (not pd.isna(prev["wt1"]) and prev["wt1"] >= LOWER_THRESHOLD and curr["wt1"] < LOWER_THRESHOLD)
                or (not pd.isna(prev["wt2"]) and prev["wt2"] >= LOWER_THRESHOLD and curr["wt2"] < LOWER_THRESHOLD)
            )
            curr_mfi_aligned = (not pd.isna(curr["mfi"])) and (float(curr["mfi"]) > 0.0)
            prev_mfi_aligned = (not pd.isna(prev["mfi"])) and (float(prev["mfi"]) > 0.0)

        curr_all = bool(curr_wt_mask.any()) and bool(curr_stoch_mask.any()) and bool(curr_rsi_mask.any())
        prev_all = bool(prev_wt_mask.any()) and bool(prev_stoch_mask.any()) and bool(prev_rsi_mask.any())

        if REQUIRE_VP_FILTER:
            curr_all = curr_all and curr_vp_ok
            prev_all = prev_all and prev_vp_ok
        if REQUIRE_VWAP_CROSS:
            curr_all = curr_all and bool(curr_vwap_cross_mask.any())
            prev_all = prev_all and bool(prev_vwap_cross_mask.any())
        if REQUIRE_MFI_ALIGNED:
            curr_all = curr_all and curr_mfi_aligned
            prev_all = prev_all and prev_mfi_aligned

        if REQUIRE_FULL_CONFLUENCE:
            triggered = curr_all and not prev_all
        else:
            triggered = wt_crossed
            if REQUIRE_VP_FILTER:
                triggered = triggered and curr_vp_ok
            if REQUIRE_VWAP_CROSS:
                triggered = triggered and bool(curr_vwap_cross_mask.any())
            if REQUIRE_MFI_ALIGNED:
                triggered = triggered and curr_mfi_aligned

        if not triggered:
            continue

        wt_status = _indicator_window_status(curr_wt_mask, wt_extreme_series, timeframe_hours)
        stoch_status = _indicator_window_status(curr_stoch_mask, curr_window["stoch_k"], timeframe_hours)
        rsi_status = _indicator_window_status(curr_rsi_mask, curr_window["rsi"], timeframe_hours)
        vwap_status = _zero_line_status(closed["wt_vwap"], curr_vwap_cross_mask, is_short, timeframe_hours)
        mfi_status = _zero_line_status(closed["mfi"], curr_mfi_cross_mask, is_short, timeframe_hours)
        setup_score, setup_grade = calculate_setup_score(
            wt_status, rsi_status, stoch_status, vwap_status, mfi_status, curr_vp_status, is_short
        )

        confluence_count = sum(int(s["hit"]) for s in (wt_status, stoch_status, rsi_status))
        signals.append(
            {
                "direction": direction,
                "price": float(curr["close"]),
                "wt1": float(curr["wt1"]),
                "wt2": float(curr["wt2"]),
                "wt_status": wt_status,
                "stoch_status": stoch_status,
                "rsi_status": rsi_status,
                "vwap_status": vwap_status,
                "mfi_status": mfi_status,
                "vp_status": curr_vp_status,
                "setup_score": setup_score,
                "setup_grade": setup_grade,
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


def _format_price(price: float) -> str:
    if price < 0.0001:
        return f"${price:,.8f}"
    if price < 0.01:
        return f"${price:,.6f}"
    if price < 10:
        return f"${price:,.4f}"
    return f"${price:,.2f}"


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
    score_icon = "⭐️" if score >= 75 else ("✅" if score >= 60 else "⚠️")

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
        vp_block = (
            f"\n──────────────────\n"
            f"<b>Volume Profile ({html.escape(vp['label'])}):</b>\n"
            f"📍 {html.escape(vp['position_text'])}\n"
            f"VAL {_format_price(vp['val'])} | POC {_format_price(vp['poc'])} | VAH {_format_price(vp['vah'])}"
        )
    else:
        vp_block = ""

    return (
        f"{emoji} <b>{header_asset} — {direction}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f'<b>Chart:</b> <a href="{tv_app_url}">📱 App ({html.escape(tv_symbol)})</a> | '
        f'<a href="{tv_web_url}">🖥️ Web</a>\n'
        f"<b>Price:</b> {price_str}\n"
        f"<b>Setup Score:</b> {score_icon} {score}% ({grade})\n"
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
    )


def run_scanner() -> None:
    logger.info(
        f"Starting 4H VuManChu + Stoch RSI + RSI Scanner "
        f"({len(BITFUNDED_PAIRS)} Bitfunded pairs — direct BloFin/OKX public feeds)..."
    )

    blofin_instruments = fetch_blofin_instruments()
    logger.info(
        f"Scanning {len(BITFUNDED_PAIRS)} pairs on 4H "
        f"(full_confluence={REQUIRE_FULL_CONFLUENCE}, "
        f"vp_mode={VP_RANGE_MODE}, vp_filter={REQUIRE_VP_FILTER} ±{VP_BUFFER_PCT}%, "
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
            if send_telegram_message(msg):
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


if __name__ == "__main__":
    run_scanner()
