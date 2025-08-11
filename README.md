# Pump Sniper Bot - Multi-source

This project is a pump-sniper notifier bot that aggregates data from multiple public APIs
(Birdeye, DexScreener, GeckoTerminal, CoinGecko) to detect tokens with significant
short-term growth and notify a Telegram chat with buy/sell ranges and useful links.

## Files included
- `main.py` - main bot script
- `requirements.txt` - Python dependencies
- `render.yaml` - Render.com worker configuration
- `README.md` - this file

## Setup (short)
1. Create a Telegram bot with @BotFather and get the `BOT_TOKEN`.
2. Get your chat id (use @userinfobot) and set `CHAT_ID`.
3. Create a GitHub repo and upload the files.
4. On Render.com create a new service from the GitHub repo (it will detect `render.yaml`).
5. Add environment variables in Render settings: `BOT_TOKEN` and `CHAT_ID` (and optional ones).
6. Deploy and monitor logs.

## Environment variables (recommended)
- `BOT_TOKEN` (required)
- `CHAT_ID` (required)
- `POLL_INTERVAL` (optional, default 300 seconds)
- `MIN_VOLUME_USD` (optional, default 50000)
- `MIN_CHANGE_PCT` (optional, default 10)
- `MAX_POSTS_PER_RUN` (optional, default 5)

## Notes & safety
- This tool provides signals but does not guarantee profit. DYOR.
- Public APIs can change; check logs if data stops coming.
- Do not hardcode secrets into the repository. Use Render environment variables.
