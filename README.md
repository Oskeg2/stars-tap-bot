# Stars Tap Bot

Telegram tap bot with an internal balance, hourly tap limit, upgrades, and admin-reviewed withdrawal requests.

## Features

- 0.01 internal ⭐ per tap at level 1.
- 1,000 taps per UTC clock hour; counter resets at :00.
- Tap-power upgrades increase the internal reward. First upgrade costs 5.00 internal ⭐; each next upgrade costs more.
- Available balance is separated from funds reserved for pending withdrawal requests.
- Withdrawal requests start at 15.00 internal ⭐; users enter a custom amount.
- Admins can approve or reject requests using buttons, or inspect pending requests with /requests.

## Important: Stars and payouts

The bot tracks **internal project credits denominated as ⭐**, not actual Telegram Stars. Fractional 0.01 Telegram Star transfers are not supported. Approving a request records the admin decision and deducts the reserved internal balance; it does **not** send Telegram Stars or make a payment automatically. The administrator must fulfill any real payout separately, if funds and a compliant payout method are available. Do not present internal credits as guaranteed cash or guaranteed Telegram Stars.

## Run locally

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. Copy .env.example to .env.
3. Set BOT_TOKEN and your numeric Telegram user ID in ADMIN_IDS.
4. Install and run:

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   python bot.py
   ```

The SQLite database is created automatically at tapbot.db (or DB_PATH).

## Run with Docker

```bash
docker build -t stars-tap-bot .
docker run -d --name stars-tap-bot --restart unless-stopped \
  --env-file .env -v "$PWD/data:/app/data" \
  -e DB_PATH=/app/data/tapbot.db stars-tap-bot
```

## Admin commands

- /requests — list pending withdrawal requests.
- Inline buttons on admin notifications — approve or reject.
- /cancel — cancel the current user flow.

## Configuration

| Variable | Purpose |
|---|---|
| BOT_TOKEN | Token from BotFather (required) |
| ADMIN_IDS | Comma-separated numeric Telegram admin IDs |
| DB_PATH | SQLite database path (default tapbot.db) |

## Current limitations

Starter implementation: no automatic real-Star payouts, payment-provider integration, referrals, or Telegram Mini App. Test with a separate bot and test accounts before inviting users. For a production multi-instance deployment, migrate SQLite to PostgreSQL and add transactional locking.
