#!/usr/bin/env python3
# main.py
"""
Multi-source Pump Sniper Bot
- Sources: Birdeye (Solana public), DexScreener (multi-chain public), CoinGecko (market data)
- Filters tokens by change% and volume, computes buy/sell zones, posts to Telegram
- Uses environment variables for credentials and settings
"""

import os
import time
import logging
from typing import List, Dict, Any, Optional
import requests

# Telegram (python-telegram-bot is also okay; using requests to call sendMessage keeps requirements minimal)
from telegram import Bot, ParseMode

# ---------- Configuration from environment ----------
BOT_TOKEN = os.getenv("BOT_TOKEN")              # Telegram bot token (required)
CHAT_ID = os.getenv("CHAT_ID")                  # Telegram chat id (required)
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "300"))   # seconds between polls (default 300s = 5min)
MIN_VOLUME_USD = float(os.getenv("MIN_VOLUME_USD", "50000"))  # threshold 24h volume USD
MIN_CHANGE_PCT = float(os.getenv("MIN_CHANGE_PCT", "10"))     # threshold percent change 24h
MAX_POSTS_PER_RUN = int(os.getenv("MAX_POSTS_PER_RUN", "5"))  # max tokens to send per run

# Optional API keys (place in environment if available)
DEXTOOLS_API_KEY = os.getenv("DEXTOOLS_API_KEY")  # optional (if you have)
COINGECKO_API_URL = os.getenv("COINGECKO_API_URL", "https://api.coingecko.com/api/v3")

if not BOT_TOKEN or not CHAT_ID:
    raise SystemExit("BOT_TOKEN and CHAT_ID environment variables must be set. See README.")

bot = Bot(token=BOT_TOKEN)

# Logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("pump-sniper")

# ---------- Helpers ----------
def calculate_zones(price: float) -> Dict[str, float]:
    """Return buy_low, buy_high, sell_low, sell_high as simple multipliers"""
    buy_low = round(price * 0.92, 8)
    buy_high = round(price * 0.97, 8)
    sell_low = round(price * 1.10, 8)
    sell_high = round(price * 1.25, 8)
    return {"buy_low": buy_low, "buy_high": buy_high, "sell_low": sell_low, "sell_high": sell_high}

def format_message(token: Dict[str, Any]) -> str:
    zones = token.get("zones", {})
    parts = [
        "🚀 *پامپ جدید شناسایی شد!*",
        "",
        f"🪙 *توکن:* `{token.get('symbol','-')}`",
        f"📊 *رشد 24h:* +{round(token.get('change',0),2)}%",
        f"💰 *حجم 24h:* ${int(token.get('volume',0)):,}",
        "",
        f"📉 *Buy Zone:* `{zones.get('buy_low')} ~ {zones.get('buy_high')}`",
        f"📈 *Sell Zone:* `{zones.get('sell_low')} ~ {zones.get('sell_high')}`",
        "",
        f"🌐 *شبکه:* {token.get('chain')}",
        f"🛒 *خرید/فروش در:* {token.get('dex')}",
        f"📊 *چارت:* {token.get('chart')}",
        "",
        f"🔗 *آدرس/شناسه:* `{token.get('address')}`",
    ]
    return "\n".join(parts)

# ---------- Fetchers (public APIs) ----------
def fetch_birdeye_sol(limit: int = 10) -> List[Dict[str, Any]]:
    """Fetch moving tokens from Birdeye (Solana). Public endpoint used without API key."""
    url = "https://public-api.birdeye.so/public/token/moving"
    params = {"direction": "up", "sort_by": "volume_24h", "limit": limit}
    try:
        r = requests.get(url, params=params, timeout=15)
        r.raise_for_status()
        data = r.json().get("data", []) or []
    except Exception as e:
        logger.warning("Birdeye fetch failed: %s", e)
        return []

    results = []
    for item in data:
        try:
            price = float(item.get("price_usd") or 0)
            change = float(item.get("price_change_24h") or 0)
            volume = float(item.get("volume_24h_quote") or 0)
            symbol = item.get("symbol") or item.get("name") or "UNKNOWN"
            address = item.get("address") or item.get("mint") or ""
            if change >= MIN_CHANGE_PCT and volume >= MIN_VOLUME_USD:
                results.append({
                    "symbol": symbol,
                    "address": address,
                    "price": price,
                    "change": change,
                    "volume": volume,
                    "chain": "Solana",
                    "dex": "Jupiter / Birdeye",
                    "chart": f"https://birdeye.so/token/{address}?chain=solana" if address else "https://birdeye.so"
                })
        except Exception:
            continue
    return results

def fetch_dexscreener(chains: List[str]) -> List[Dict[str, Any]]:
    """
    Fetch trending pools from DexScreener (public).
    chains example: ['ethereum', 'bsc', 'solana'] but dexscreener uses chain slugs like 'bsc', 'ethereum', 'solana'
    """
    base = "https://api.dexscreener.com/latest/dex/search"
    results = []
    for chain in chains:
        try:
            r = requests.get(base, params={"q": "", "network": chain}, timeout=15)
            r.raise_for_status()
            data = r.json().get("pairs", []) or []
        except Exception as e:
            logger.warning("DexScreener fetch failed for %s: %s", chain, e)
            continue

        for p in data:
            try:
                price = float(p.get("priceUsd") or 0)
                change = float(p.get("priceChange") or 0)
                volume = float(p.get("liquidityUsd") or 0)  # fallback, fields vary by response
                base_sym = p.get("baseToken", {}).get("symbol") or p.get("pairName") or "UNK"
                pair_id = p.get("pairAddress") or p.get("pair") or p.get("dexId") or ""
                if change >= MIN_CHANGE_PCT and volume >= MIN_VOLUME_USD:
                    dex_name = p.get("dexName") or chain
                    chart = p.get("url") or ""
                    results.append({
                        "symbol": base_sym,
                        "address": pair_id,
                        "price": price,
                        "change": change,
                        "volume": volume,
                        "chain": chain.upper() if chain else "UNKNOWN",
                        "dex": dex_name,
                        "chart": chart or f"https://dexscreener.com/{chain}/{pair_id}"
                    })
            except Exception:
                continue
    return results

def fetch_geckoterminal(chain: str, page: int = 1) -> List[Dict[str, Any]]:
    """Fetch pools from GeckoTerminal (network slug: 'bsc' or 'eth')"""
    url = f"https://api.geckoterminal.com/api/v2/networks/{chain}/pools"
    try:
        r = requests.get(url, params={"page": page}, timeout=15)
        r.raise_for_status()
        payload = r.json()
        pools = payload.get("data", []) or []
    except Exception as e:
        logger.warning("GeckoTerminal fetch failed for %s: %s", chain, e)
        return []

    results = []
    for pool in pools:
        try:
            attr = pool.get("attributes", {})
            token_symbol = attr.get("token_symbol") or attr.get("asset_symbol") or "UNK"
            price_usd = float(attr.get("base_token_price_usd") or 0)
            change_pct = float(attr.get("price_percent_change_24h") or 0)
            volume_usd = float(attr.get("volume_usd") or 0)
            pool_id = pool.get("id") or ""
            if change_pct >= MIN_CHANGE_PCT and volume_usd >= MIN_VOLUME_USD:
                dex = "PancakeSwap" if chain == "bsc" else "Uniswap"
                chart = f"https://www.geckoterminal.com/{chain}/pools/{pool_id}"
                results.append({
                    "symbol": token_symbol,
                    "address": pool_id,
                    "price": price_usd,
                    "change": change_pct,
                    "volume": volume_usd,
                    "chain": "BSC" if chain == "bsc' else 'ETH",
                    "dex": dex,
                    "chart": chart
                })
        except Exception:
            continue
    return results

def fetch_coingecko_extra(symbols: List[str]) -> Dict[str, Any]:
    """Optional: fetch market data from CoinGecko for extra verification"""
    results = {}
    try:
        for sym in symbols:
            r = requests.get(f"{COINGECKO_API_URL}/search", params={"query": sym}, timeout=10)
            r.raise_for_status()
            data = r.json()
            coins = data.get("coins", []) or []
            if coins:
                coin_id = coins[0].get("id")
                if coin_id:
                    info = requests.get(f"{COINGECKO_API_URL}/coins/{coin_id}", timeout=10).json()
                    market_data = info.get("market_data", {})
                    results[sym] = {"market_cap": market_data.get("market_cap", {}).get("usd"), "coingecko_id": coin_id}
    except Exception as e:
        logger.warning("CoinGecko extra fetch failed: %s", e)
    return results

# ---------- Main polling & posting ----------
def run_polling():
    posted = set()
    while True:
        try:
            logger.info("Polling sources...")
            sol = fetch_birdeye_sol(limit=10)
            dexs = fetch_dexscreener(["bsc", "ethereum", "solana"])
            g_bsc = fetch_geckoterminal("bsc")
            g_eth = fetch_geckoterminal("eth")
            combined = sol + dexs + g_bsc + g_eth
            logger.info("Found %d candidates", len(combined))

            sent = 0
            for token in combined:
                addr = str(token.get("address") or "")
                if not addr or addr in posted:
                    continue
                price = token.get("price") or 0.0
                if price <= 0:
                    continue
                token["zones"] = calculate_zones(price)
                msg = format_message(token)
                try:
                    bot.send_message(chat_id=CHAT_ID, text=msg, parse_mode=ParseMode.MARKDOWN)
                    logger.info("Sent %s (%s)", token.get("symbol"), addr)
                    posted.add(addr)
                    sent += 1
                except Exception as e:
                    logger.warning("Failed to send Telegram message: %s", e)
                if sent >= MAX_POSTS_PER_RUN:
                    break
        except Exception as e:
            logger.exception("Unexpected error in main loop: %s", e)
        logger.info("Sleeping %s seconds...", POLL_INTERVAL)
        time.sleep(POLL_INTERVAL)

if __name__ == "__main__":
    logger.info("Starting multi-source pump-sniper bot...")
    run_polling()
