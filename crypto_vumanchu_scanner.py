ATION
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
import os
import time
import logging
from typing import Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd
import requests

# ==============================================================================
# CONFIGUR
# Scanning & Rate Limit Settings
UNIVERSE_SIZE = 100
REQUEST_DELAY_SECONDS = 2.5 if COINGECKO_API_KEY else 6.0

# Stablecoins and wrapped tokens to exclude from alerts
EXCLUDED_SYMBOLS: Set[str] = {
    "usdt", "usdc", "dai", "fdusd", "usde", "tusd", "usdd", "pyusd", "frax",
    "lusd", "gusd", "usdp", "wbtc", "weth", "steth", "wsteth", "cbeth", "reth",
    "wbeth", "weeth", "susde", "usds", "bsc-usd"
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


def fetch_top_100_coins() -> List[Dict]:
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

        filtered = [
            {
                "id": c["id"],
                "symbol": c["symbol"].upper(),
                "name": c["name"],
                "price": c.get("current_price", 0.0),
            }
            for c in coins
            if c.get("symbol", "").lower() not in EXCLUDED_SYMBOLS
        ]
        logger.info(f"Fetched {len(filtered)} tradable coins (from top {len(coins)}).")
        return filtered
    except Exception as exc:
        logger.error(f"Failed to fetch top 100 coins from CoinGecko: {exc}")
        return []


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
    return out


def check_cross_signals(df: pd.DataFrame) -> List[Tuple[str, str, float, float, float]]:
    if len(df) < 4:
        return []

    prev = df.iloc[-3]
    curr = df.iloc[-2]

    if pd.isna(prev["wt1"]) or pd.isna(curr["wt1"]) or pd.isna(prev["wt2"]) or pd.isna(curr["wt2"]):
        return []

    signals = []

    wt1_short = prev["wt1"] <= UPPER_THRESHOLD and curr["wt1"] > UPPER_THRESHOLD
    wt2_short = prev["wt2"] <= UPPER_THRESHOLD and curr["wt2"] > UPPER_THRESHOLD
    if wt1_short or wt2_short:
        wave = "Both (wt1 & wt2)" if (wt1_short and wt2_short) else ("wt1" if wt1_short else "wt2")
        signals.append(("SHORT WATCH", wave, float(curr["wt1"]), float(curr["wt2"]), float(curr["close"])))

    wt1_buy = prev["wt1"] >= LOWER_THRESHOLD and curr["wt1"] < LOWER_THRESHOLD
    wt2_buy = prev["wt2"] >= LOWER_THRESHOLD and curr["wt2"] < LOWER_THRESHOLD
    if wt1_buy or wt2_buy:
        wave = "Both (wt1 & wt2)" if (wt1_buy and wt2_buy) else ("wt1" if wt1_buy else "wt2")
        signals.append(("BUY WATCH", wave, float(curr["wt1"]), float(curr["wt2"]), float(curr["close"])))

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


def format_alert(
    coin: Dict,
    timeframe: str,
    direction: str,
    wave: str,
    wt1: float,
    wt2: float,
    price: float,
    candle_time: str,
) -> str:
    emoji = "🔴" if "SHORT" in direction else "🟢"
    threshold_text = "+45" if "SHORT" in direction else "-45"
    price_str = f"${price:,.4f}" if price < 10 else f"${price:,.2f}"

    return (
        f"{emoji} <b>{direction} ({timeframe})</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"<b>Coin:</b> {coin['name']} ({coin['symbol']})\n"
        f"<b>Price:</b> {price_str}\n"
        f"<b>Trigger:</b> {wave} crossed {threshold_text}\n"
        f"<b>wt1 (Light Blue):</b> {wt1:.2f}\n"
        f"<b>wt2 (Dark Blue):</b> {wt2:.2f}\n"
        f"<b>Candle Closed:</b> {candle_time} UTC"
    )


def run_scanner() -> None:
    logger.info("Starting VuManChu Cipher B Top 100 Crypto Scanner (single run)...")

    coins = fetch_top_100_coins()
    if not coins:
        logger.error("Coin list is empty. Exiting scan.")
        return

    logger.info(f"Scanning {len(coins)} coins...")
    alerts_sent = 0

    for idx, coin in enumerate(coins, start=1):
        coin_id = coin["id"]
        symbol = coin["symbol"]

        # --- 4H Timeframe ---
        df_4h_raw = fetch_ohlc_dataframe(coin_id, days=30)
        if df_4h_raw is not None:
            df_4h = calculate_vumanchu_wt(df_4h_raw)
            candle_time_4h = df_4h.index[-2].strftime("%Y-%m-%d %H:%M")
            for direction, wave, wt1, wt2, close_price in check_cross_signals(df_4h):
                msg = format_alert(coin, "4H", direction, wave, wt1, wt2, close_price, candle_time_4h)
                if send_telegram_message(msg):
                    alerts_sent += 1
                    logger.info(f"ALERT SENT: {symbol} 4H {direction} ({wave})")
        time.sleep(REQUEST_DELAY_SECONDS)

        # --- 1H Timeframe ---
        df_30m_raw = fetch_ohlc_dataframe(coin_id, days=2)
        if df_30m_raw is not None:
            df_1h_resampled = resample_to_timeframe(df_30m_raw, "1h")
            df_1h = calculate_vumanchu_wt(df_1h_resampled)
            candle_time_1h = df_1h.index[-2].strftime("%Y-%m-%d %H:%M")
            for direction, wave, wt1, wt2, close_price in check_cross_signals(df_1h):
                msg = format_alert(coin, "1H", direction, wave, wt1, wt2, close_price, candle_time_1h)
                if send_telegram_message(msg):
                    alerts_sent += 1
                    logger.info(f"ALERT SENT: {symbol} 1H {direction} ({wave})")
        time.sleep(REQUEST_DELAY_SECONDS)

        if idx % 20 == 0:
            logger.info(f"Progress: {idx}/{len(coins)} coins scanned...")

    logger.info(f"Scan cycle complete. Total alerts sent: {alerts_sent}")


if __name__ == "__main__":
    run_scanner()
