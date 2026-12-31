import html
import os
import time
import logging
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import quote

import numpy as np
import pandas as pd
import requests

# ==============================================================================
# CONFIGURATION
# ==============================================================================

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
COINGECKO_API_KEY = os.getenv("COINGECKO_API_KEY", "")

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

# Scanning, Exchange & Rate Limit Settings
BLOFIN_EXCHANGE_ID = "blofin"
BITFUNDED_ONLY = True              # Restrict scan to coins tradeable on Bitfunded
UNIVERSE_SIZE = 100
REQUEST_DELAY_SECONDS = 2.5 if COINGECKO_API_KEY else 6.0
BLOFIN_REQUEST_DELAY_SECONDS = 0.25

# Known crypto pairs listed on Bitfunded (edit anytime as Bitfunded adds/removes coins)
BITFUNDED_SYMBOLS: Set[str] = {
    # Majors & GitBook Major Crypto Assets
    "btc", "eth", "bnb", "xrp", "sol", "trx", "hype", "zec", "doge", "ada", "ltc", "bch",
    # AI & Data-Driven
    "ai", "jasmy", "grt", "mina", "fet", "icp",
    # Meme & Community
    "melania", "trump", "wif", "bonk", "pepe", "myro", "floki", "bome", "shib", "brett",
    # DeFi
    "snx", "ethfi", "rune", "bake", "ldo", "crv", "comp", "ondo", "dydx", "uni", "mkr",
    # Metaverse & Gaming
    "pixel", "gala", "ilv", "imx", "theta", "ape", "virtual", "wlfi",
    # RWA & Oracles
    "vet", "pyth", "jto", "rose", "op", "link", "coti",
    # Layer 1 & Protocols
    "fil", "dot", "om", "sui", "near", "beam", "beamx", "atom", "cfx", "chz", "zil", "avax",
    # Cross-Chain & Interop
    "zeta", "ton", "tia", "arb",
    # Emerging L2, Infra & Specialized
    "sei", "ankr", "ar", "lpt", "ens", "jup", "ordi", "apt", "pendle", "tao", "stx", "saga",
    "ena", "pump", "linea",
}

# Fallback stablecoins, pegged assets, and wrapped tokens to exclude from alerts
# (supplemented automatically at runtime by CoinGecko's live "stablecoins" category)
EXCLUDED_SYMBOLS: Set[str] = {
    "usdt", "usdc", "dai", "fdusd", "usde", "tusd", "usdd", "pyusd", "frax",
    "lusd", "gusd", "usdp", "rlusd", "usdg", "usd1", "usds", "susds", "susde",
    "usdy", "usdtb", "usd0", "usdf", "ousd", "bfusd", "eurc", "eurcv", "gho",
    "crvusd", "bsc-usd", "xaut", "paxg",
    "wbtc", "weth", "steth", "wsteth", "cbeth", "reth", "wbeth", "weeth",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def get_coingecko_headers() -> Dict[str, str]:
    headers = {"Accept": "application/json"}
    if COINGECKO_API_KEY:
        headers["x-cg-demo-api-key"] = COINGECKO_API_KEY
    return headers


def fetch_stablecoin_ids() -> Set[str]:
    """Fetch CoinGecko's live stablecoins category IDs so new stablecoins (e.g. RLUSD) are excluded automatically."""
    url = "https://api.coingecko.com/api/v3/coins/markets"
    params = {
        "vs_currency": "usd",
        "category": "stablecoins",
        "per_page": 250,
        "page": 1,
        "sparkline": "false",
    }
    try:
        resp = requests.get(url, params=params, headers=get_coingecko_headers(), timeout=15)
        resp.raise_for_status()
        coins = resp.json()
        stable_ids = {c["id"] for c in coins if c.get("id")}
        logger.info(f"Loaded {len(stable_ids)} live stablecoin IDs from CoinGecko.")
        return stable_ids
    except Exception as exc:
        logger.warning(f"Failed to fetch live stablecoins category (falling back to EXCLUDED_SYMBOLS): {exc}")
        return set()


def fetch_blofin_perpetual_tickers() -> Tuple[Dict[str, Tuple[str, str]], Dict[str, Tuple[str, str]]]:
    """Fetch active BloFin USDT perpetual pairs via CoinGecko and map them to (instId, TradingView symbol)."""
    url = f"https://api.coingecko.com/api/v3/derivatives/exchanges/{BLOFIN_EXCHANGE_ID}"
    params = {"include_tickers": "unexpired"}
    try:
        resp = requests.get(url, params=params, headers=get_coingecko_headers(), timeout=20)
        resp.raise_for_status()
        data = resp.json()

        by_coin_id: Dict[str, Tuple[str, str]] = {}
        by_symbol: Dict[str, Tuple[str, str]] = {}

        for ticker in data.get("tickers", []):
            if ticker.get("contract_type") != "perpetual":
                continue
            if (ticker.get("target") or "").upper() != "USDT":
                continue

            base = (ticker.get("base") or "").upper()
            if not base:
                continue

            inst_id = ticker.get("symbol") or f"{base}-USDT"
            tv_symbol = f"BLOFIN:{base}USDT.P"
            pair_info = (inst_id, tv_symbol)

            coin_id = ticker.get("coin_id")
            if coin_id:
                # Prefer standard contract (e.g. PEPE) over 1000-prefixed contract if both exist
                if coin_id not in by_coin_id or not base.startswith("1000"):
                    by_coin_id[coin_id] = pair_info
            by_symbol[base] = pair_info

        logger.info(f"Loaded {len(by_symbol)} active BloFin USDT perpetual tickers from CoinGecko.")
        return by_coin_id, by_symbol
    except Exception as exc:
        logger.error(f"Failed to fetch BloFin perpetual tickers from CoinGecko: {exc}")
        return {}, {}


def fetch_top_100_coins() -> List[Dict]:
    stablecoin_ids = fetch_stablecoin_ids()
    time.sleep(REQUEST_DELAY_SECONDS)

    blofin_by_id, blofin_by_symbol = fetch_blofin_perpetual_tickers()
    if not blofin_by_id and not blofin_by_symbol:
        logger.error("Could not load BloFin market list. Aborting scan to avoid unverified/DeFi coins.")
        return []
    time.sleep(REQUEST_DELAY_SECONDS)

    url = "https://api.coingecko.com/api/v3/coins/markets"
    params = {
        "vs_currency": "usd",
        "order": "market_cap_desc",
        "per_page": UNIVERSE_SIZE,
        "page": 1,
        "sparkline": "false",
    }
    try:
        resp = requests.get(url, params=params, headers=get_coingecko_headers(), timeout=15)
        resp.raise_for_status()
        coins = resp.json()

        filtered = []
        skipped_stables = 0
        skipped_not_on_bitfunded = 0
        skipped_not_on_blofin = 0

        for c in coins:
            coin_id = c.get("id", "")
            symbol = c.get("symbol", "").upper()

            if coin_id in stablecoin_ids or symbol.lower() in EXCLUDED_SYMBOLS:
                skipped_stables += 1
                continue

            if BITFUNDED_ONLY and symbol.lower() not in BITFUNDED_SYMBOLS:
                skipped_not_on_bitfunded += 1
                continue

            pair_info = blofin_by_id.get(coin_id) or blofin_by_symbol.get(symbol)
            if not pair_info:
                skipped_not_on_blofin += 1
                continue

            inst_id, tv_symbol = pair_info
            filtered.append(
                {
                    "id": coin_id,
                    "symbol": symbol,
                    "name": c["name"],
                    "price": c.get("current_price", 0.0),
                    "inst_id": inst_id,
                    "tv_symbol": tv_symbol,
                }
            )

        scope = "Bitfunded + BloFin" if BITFUNDED_ONLY else "BloFin-listed"
        logger.info(
            f"Fetched {len(filtered)} {scope} coins from top {len(coins)} "
            f"(skipped {skipped_stables} stablecoins/excluded, "
            f"{skipped_not_on_bitfunded} not on Bitfunded, "
            f"{skipped_not_on_blofin} not on BloFin)."
        )
        return filtered
    except Exception as exc:
        logger.error(f"Failed to fetch top {UNIVERSE_SIZE} coins from CoinGecko: {exc}")
        return []


def fetch_blofin_ohlc(inst_id: str, bar: str, limit: int = 200) -> Optional[pd.DataFrame]:
    """
    Fetch confirmed closed OHLC candles directly from BloFin's public market API.
    Gives 200 candles of history for both 1H and 4H (matching TradingView BLOFIN charts),
    avoiding CoinGecko's 1H candle-limit issue.
    """
    url = "https://openapi.blofin.com/api/v1/market/candles"
    params = {"instId": inst_id, "bar": bar, "limit": limit}
    try:
        resp = requests.get(url, params=params, timeout=15)
        if resp.status_code == 429:
            logger.warning(f"BloFin rate limited (429) on {inst_id}. Sleeping 10s...")
            time.sleep(10)
            return None
        resp.raise_for_status()
        payload = resp.json()
        if str(payload.get("code")) != "0":
            logger.warning(f"BloFin API error for {inst_id} ({bar}): {payload.get('msg')}")
            return None

        raw_rows = payload.get("data", [])
        # Keep only confirmed closed candles (index 8 == "1") and sort oldest -> newest
        closed_rows = [
            [int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])]
            for r in raw_rows
            if len(r) >= 9 and str(r[8]) == "1"
        ]
        if len(closed_rows) < 40:
            return None

        df = pd.DataFrame(closed_rows, columns=["timestamp", "open", "high", "low", "close"])
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        df.set_index("timestamp", inplace=True)
        df.sort_index(inplace=True)
        df.dropna(inplace=True)
        return df
    except Exception as exc:
        logger.error(f"Error fetching BloFin OHLC for {inst_id} ({bar}): {exc}")
        return None


def fetch_ohlc_dataframe(coin_id: str, days: int = 30) -> Optional[pd.DataFrame]:
    url = f"https://api.coingecko.com/api/v3/coins/{coin_id}/ohlc"
    params = {"vs_currency": "usd", "days": days}
    try:
        resp = requests.get(url, params=params, headers=get_coingecko_headers(), timeout=15)
        if resp.status_code == 429:
            logger.warning(f"Rate limited (429) on {coin_id}. Sleeping 30s...")
            time.sleep(30)
            return None
        resp.raise_for_status()
        data = resp.json()
        if not data or len(data) < 25:
            return None

        df = pd.DataFrame(data, columns=["timestamp", "open", "high", "low", "close"])
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        df.set_index("timestamp", inplace=True)
        for col in ["open", "high", "low", "close"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df.dropna(inplace=True)
        return df
    except Exception as exc:
        logger.error(f"Error fetching OHLC for {coin_id} (days={days}): {exc}")
        return None


def resample_to_timeframe(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    return (
        df.resample(rule)
        .agg({"open": "first", "high": "max", "low": "min", "close": "last"})
        .dropna()
    )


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


def check_confluence_signals(
    df: pd.DataFrame,
    timeframe_hours: int,
    drop_last_unconfirmed: bool = False,
) -> List[Dict]:
    """
    Detect BUY WATCH and SHORT WATCH signals on closed candles using a rolling lookback window.
    - When REQUIRE_FULL_CONFLUENCE is True: fires once on the first closed candle where all 3
      core indicators (VuManChu ±45, Stoch RSI 20/80, RSI 30/70) have hit within CONFLUENCE_WINDOW_HOURS.
    - Optional filters REQUIRE_VWAP_CROSS and REQUIRE_MFI_ALIGNED can tighten triggers further;
      when False, VWAP and Money Flow are reported as neutral-zone context in Telegram alerts.
    """
    lookback_candles = max(1, CONFLUENCE_WINDOW_HOURS // timeframe_hours)

    # BloFin candles are already filtered to confirmed closed candles; drop last only for unconfirmed feeds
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


def _build_tradingview_urls(tv_symbol: str, timeframe: str) -> Tuple[str, str]:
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
    price = signal["price"]
    price_str = f"${price:,.4f}" if price < 10 else f"${price:,.2f}"

    tv_symbol = coin.get("tv_symbol", f"BLOFIN:{coin['symbol']}USDT.P")
    tv_app_url, tv_web_url = _build_tradingview_urls(tv_symbol, timeframe)
    coin_name = html.escape(coin["name"])
    coin_symbol = html.escape(coin["symbol"])

    wt_text = f"wt1 {signal['wt1']:.2f} | wt2 {signal['wt2']:.2f}"
    stoch_text = f"{signal['stoch_status']['current']:.2f}"
    rsi_text = f"{signal['rsi_status']['current']:.2f}"

    wt_line = _format_reading_line("VuManChu", wt_text, signal["wt_status"], show_plus=is_short)
    stoch_line = _format_reading_line("Stoch RSI (K)", stoch_text, signal["stoch_status"])
    rsi_line = _format_reading_line(f"RSI ({RSI_LEN})", rsi_text, signal["rsi_status"])
    vwap_line = _format_zero_line_status("VWAP", signal["vwap_status"], is_short)
    mfi_line = _format_zero_line_status("Money Flow", signal["mfi_status"], is_short)

    return (
        f"{emoji} <b>{direction} ({timeframe})</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"<b>Coin:</b> {coin_name} ({coin_symbol})\n"
        f'<b>Chart:</b> <a href="{tv_app_url}">📱 App ({html.escape(tv_symbol)})</a> | '
        f'<a href="{tv_web_url}">🖥️ {timeframe} Web</a>\n'
        f"<b>Price:</b> {price_str}\n"
        f"──────────────────\n"
        f"<b>Current Readings:</b>\n"
        f"{wt_line}\n"
        f"{stoch_line}\n"
        f"{rsi_line}\n"
        f"──────────────────\n"
        f"<b>Market Cipher (vs 0 Neutral):</b>\n"
        f"{vwap_line}\n"
        f"{mfi_line}"
    )


def run_scanner() -> None:
    universe_label = "Bitfunded Top 100" if BITFUNDED_ONLY else "BloFin Top 100"
    logger.info(f"Starting 4H VuManChu + Stoch RSI + RSI Confluence Scanner ({universe_label})...")

    coins = fetch_top_100_coins()
    if not coins:
        logger.error("Coin list is empty. Exiting scan.")
        return

    logger.info(
        f"Scanning {len(coins)} coins on 4H "
        f"(full_confluence={REQUIRE_FULL_CONFLUENCE}, "
        f"vwap_filter={REQUIRE_VWAP_CROSS}, mfi_filter={REQUIRE_MFI_ALIGNED})..."
    )
    alerts_sent = 0

    for idx, coin in enumerate(coins, start=1):
        coin_id = coin["id"]
        symbol = coin["symbol"]
        inst_id = coin["inst_id"]

        # --- 4H Timeframe ---
        df_4h_raw = fetch_blofin_ohlc(inst_id, bar="4H", limit=200)
        drop_unconfirmed_4h = False
        delay_4h = BLOFIN_REQUEST_DELAY_SECONDS

        # Graceful fallback to CoinGecko 4H if BloFin candles temporarily fail
        if df_4h_raw is None:
            df_4h_raw = fetch_ohlc_dataframe(coin_id, days=30)
            drop_unconfirmed_4h = True
            delay_4h = REQUEST_DELAY_SECONDS

        if df_4h_raw is not None:
            df_4h = calculate_indicators(df_4h_raw)
            for signal in check_confluence_signals(
                df_4h, timeframe_hours=4, drop_last_unconfirmed=drop_unconfirmed_4h
            ):
                msg = format_alert(coin, "4H", signal)
                if send_telegram_message(msg):
                    alerts_sent += 1
                    logger.info(
                        f"ALERT SENT: {symbol} 4H {signal['direction']} "
                        f"({signal['confluence_count']}/3)"
                    )
        time.sleep(delay_4h)

        if idx % 20 == 0:
            logger.info(f"Progress: {idx}/{len(coins)} coins scanned...")

    logger.info(f"Scan cycle complete. Total alerts sent: {alerts_sent}")


if __name__ == "__main__":
    run_scanner()
