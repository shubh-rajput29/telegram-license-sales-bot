# Telegram License Sales Bot

A production-style Telegram commerce bot for selling digital license tokens with QR payment flow, automatic payment verification, license delivery, cashback rewards, admin dashboards, and operational safety tooling.

The project is built around a real order lifecycle: a customer selects a token package, receives a payment QR, the background verifier watches pending payments, the bot updates the order state, rewards are recorded, and admins can manage revenue, users, orders, announcements, and support from Telegram commands.

![Block diagram](docs/images/block-diagram.svg)

## Why This Project Matters

This is more than a basic Telegram bot. It demonstrates practical backend engineering in a compact Python codebase:

- asynchronous Telegram workflows with `python-telegram-bot`
- independent background worker for payment verification
- SQLite WAL mode and connection pooling for concurrent bot and worker access
- QR/payment image generation with reusable templates
- admin dashboards for orders, revenue, pending payments, exports, and users
- cashback and redemption logic with revenue protection rules
- Telethon integration for downstream license delivery
- GoLogin profile creation workflow
- security-conscious repository cleanup for public GitHub upload

## Domain Flow

```mermaid
flowchart LR
    A["User opens /start"] --> B["Selects token package"]
    B --> C["Bot creates order"]
    C --> D["QR/payment screen sent"]
    D --> E["Auto verifier checks payment"]
    E -->|verified| F["Order marked verified"]
    F --> G["License delivery queued"]
    G --> H["Cashback/revenue updated"]
    E -->|expired/cancelled| I["Order closed and points restored"]
    H --> J["Admin dashboards"]
```

## Project Structure

```text
.
├── shubh.py                         # Main Telegram bot and command wiring
├── auto_verify_service.py           # Background payment verification worker
├── auto_verify_bot_integration.py   # Bot-side auto-verification notifications
├── license_handler.py               # Telethon-based license delivery integration
├── gologin_commands.py              # Optional GoLogin profile creation flow
├── cashback_commands.py             # User/admin cashback commands
├── cashback_callbacks.py            # Cashback callback query handling
├── cashback_admin_commands.py       # Admin cashback notification helpers
├── admin_revenue_command.py         # Revenue status command
├── revenue_protection.py            # Cashback budget/revenue guardrails
├── secure_session_manager.py        # Telethon/session safety helpers
├── advanced_cache.py                # In-memory TTL/LRU cache utilities
├── pricing_keyboard.py              # Token package keyboard builder
├── db/
│   ├── functions.py                 # SQLite access layer and migrations
│   ├── cashback_functions.py        # Cashback persistence helpers
│   ├── async_db.py                  # Optional async database helpers
│   ├── schema.sql                   # Fresh local schema with no production data
│   └── README.md                    # Database setup notes
├── docs/
│   ├── ARCHITECTURE.md              # Component and workflow explanation
│   ├── SECURITY.md                  # Public upload and secret handling checklist
│   ├── SCREENSHOTS.md               # Screenshots worth adding before GitHub upload
│   └── images/                      # README diagrams and screenshots
├── payment_template.png             # Payment image template asset
├── payment_template_extended.png    # Extended payment image template asset
├── fonts/                           # Font asset used by generated payment images
├── requirements.txt
├── .env.example
├── .gitignore
├── bot                              # Start/stop/restart/status control script
└── start_bot.sh                     # Compatibility wrapper for foreground launch
```

## Features

| Area | What it does |
| --- | --- |
| Storefront | Presents token packages and starts the order flow from `/start`. |
| Payment flow | Creates pending orders, shows QR/payment information, tracks expiry, and stores payment metadata. |
| Auto verification | Runs a separate worker that checks pending payments and marks successful orders without blocking the bot. |
| License delivery | Queues downstream license creation/delivery through the Telethon integration. |
| Cashback | Tracks points, history, redemptions, admin adjustments, and cashback leaderboards. |
| Revenue protection | Limits cashback exposure when daily cashback budget thresholds are reached. |
| Admin operations | Supports pending orders, order lookup, user lookup, revenue, exports, announcements, config, and chat support. |
| Security controls | Keeps real `.env`, sessions, logs, and production databases out of Git. |
| Performance helpers | Uses connection pooling, WAL mode, caching, safe message sending, and background jobs. |

## Quick Start

```bash
git clone <your-repo-url>
cd <repo>
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Fill `.env` with local credentials:

```env
BOT_TOKEN="replace_with_botfather_token"
ADMIN_IDS="123456789"
USER_TOKEN="replace_with_payment_api_token"
BRAND_NAME="LicenseHub"
SUPPORT_USERNAME="YourSupportUsername"

TELETHON_API_ID="123456"
TELETHON_API_HASH="replace_with_api_hash"
TELETHON_PHONE="+910000000000"
TARGET_BOT_USERNAME="ExampleTargetBot"

STRICT_SESSION_SECURITY="true"
SESSION_MONITORING_ENABLED="true"
SESSION_CHECK_INTERVAL="5"
SESSION_ENCRYPTION_SEED="replace_with_random_private_seed"
LOG_LEVEL="INFO"
```

Start the bot and worker in the background:

```bash
chmod +x bot start_bot.sh
./bot start
```

Useful runtime commands:

```bash
./bot status
./bot restart
./bot stop
./bot logs
./bot check
```

`./bot` creates runtime folders, validates required environment variables, creates `db/database.db` from `db/schema.sql` when missing, starts `auto_verify_service.py`, and manages `shubh.py`. `./start_bot.sh` is kept as a foreground compatibility wrapper.

## Local Validation

Run these checks before pushing changes:

```bash
python3 -m compileall -q .
python3 -c "import sqlite3, pathlib, tempfile; p=tempfile.NamedTemporaryFile(delete=True); conn=sqlite3.connect(p.name); conn.executescript(pathlib.Path('db/schema.sql').read_text()); conn.close(); print('schema ok')"
```

Or use the project helper:

```bash
./bot check
```

## Command Reference

User-facing commands:

| Command | Purpose |
| --- | --- |
| `/start` | Open storefront and token package selection. |
| `/points` | Show current cashback points. |
| `/rewards` | Alias for cashback points. |
| `/history` | Show cashback and purchase reward history. |

Admin-facing commands:

| Command | Purpose |
| --- | --- |
| `/today` | Daily revenue and order view. |
| `/pending` | Pending payment queue with admin actions. |
| `/orders` | Browse recent orders. |
| `/order <order_id>` | Inspect one order. |
| `/user <user_id or @username>` | Open a user dashboard. |
| `/sales` | Sales analytics dashboard. |
| `/topbuyers` | Highest-spend users. |
| `/export` | Export order data. |
| `/announce <message>` | Broadcast an announcement. |
| `/announce_price` | Send pricing/package announcement. |
| `/chat`, `/endchat`, `/chats`, `/switchchat` | Two-way admin support chat workflow. |
| `/config` | Runtime pricing/config management. |
| `/addspend` | Add manual spend for revenue/accounting adjustments. |
| `/addcashback`, `/resetpoints`, `/togglecashback` | Cashback administration. |
| `/cashbackstats`, `/cashbackleaderboard`, `/cashbackusers` | Cashback reporting. |
| `/revenuestatus` | Revenue protection and cashback budget status. |
| `/autoverifystatus` | Auto-verification worker status. |
| `/security` | Bot protection and security status. |

## Main Workflow

1. User starts the bot and chooses a token package.
2. Bot creates a pending order in SQLite and sends a QR/payment screen.
3. The auto-verification worker polls eligible pending orders.
4. Verified payments update order state and trigger notification/delivery flow.
5. Cashback points, redemption history, and revenue dashboards update from the same order data.
6. Admins can intervene with order lookup, pending order tools, support chat, export, announcements, and runtime pricing configuration.

## Reliability And Scaling Notes

- SQLite is configured with WAL mode, busy timeouts, and a connection pool for concurrent bot and worker access.
- Payment verification is separated from the Telegram polling process, so slow provider checks do not block user/admin commands.
- Orders include expiry/cancellation fields, verification attempts, notification flags, and cashback restoration fields.
- Background jobs handle auto-verification notifications, inactive-user reminders, revenue summaries, and cleanup.
- Runtime files are intentionally ignored so the public repo stays source-only.

## Screenshots To Add

The project already includes a source-controlled architecture diagram. Add these real Telegram screenshots before publishing the final GitHub version:

- `/start` storefront with token package buttons
- generated QR/payment screen
- admin `/pending` dashboard
- admin `/orders` or `/order <order_id>` lookup
- `/autoverifystatus` worker status
- `/revenuestatus` revenue protection view
- customer `/points` or `/history` reward screen

See [docs/SCREENSHOTS.md](docs/SCREENSHOTS.md) for exact capture guidance.

## Public Upload Checklist

- Keep `.env` out of Git.
- Keep Telethon `.session` files out of Git.
- Keep production `*.db`, `*.db-wal`, and `*.db-shm` files out of Git.
- Keep logs, PID files, uploads, exports, and private backups out of Git.
- Use `.env.example` for documentation, not real credentials.
- Re-run local validation before creating a commit.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Security](docs/SECURITY.md)
- [Database](db/README.md)
- [Screenshot Guide](docs/SCREENSHOTS.md)

## Repository Status

The repository is prepared as a source-only public project. It includes code, schema, docs, templates, and environment examples, but no real credentials, sessions, production database, payment data, or customer data.
