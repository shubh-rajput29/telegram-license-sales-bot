# Architecture

This project is a Python-based Telegram commerce system for selling and delivering digital license tokens. The main design choice is to keep the Telegram bot responsive while payment verification, delivery, rewards, and operational reporting happen through separate modules and background jobs.

## Runtime Components

| Component | Responsibility |
| --- | --- |
| `shubh.py` | Main Telegram bot application. Owns storefront, order creation, payment UI, callbacks, admin commands, chat support, cleanup jobs, and startup validation. |
| `auto_verify_service.py` | Independent worker that polls pending orders and verifies payments without blocking Telegram polling. |
| `auto_verify_bot_integration.py` | Bot-side notification bridge for orders verified by the worker. |
| `license_handler.py` | Telethon integration for downstream license delivery and target-bot communication. |
| `db/functions.py` | SQLite access layer, table creation, migrations, connection pooling, and query helpers. |
| `db/cashback_functions.py` | Cashback points, redemption, and reward persistence helpers. |
| `cashback_commands.py` | User/admin cashback command handlers. |
| `revenue_protection.py` | Cashback budget and daily revenue guardrails. |
| `gologin_commands.py` | Optional GoLogin profile creation workflow. |
| `secure_session_manager.py` | Session file validation, permissions, monitoring, and cleanup helpers. |
| `advanced_cache.py` | In-memory TTL/LRU cache used by high-frequency bot paths. |

## High-Level Flow

```mermaid
flowchart TD
    TG["Telegram User/Admin"] --> BOT["shubh.py"]
    BOT --> DB[("SQLite database")]
    BOT --> QR["Payment image/QR generation"]
    WORKER["auto_verify_service.py"] --> DB
    WORKER --> PAY["Payment provider API"]
    BOT --> CASHBACK["cashback/revenue modules"]
    BOT --> QUEUE["message_to_sent_queue"]
    LICENSE["license_handler.py"] --> QUEUE
    LICENSE --> TARGET["Target license bot"]
    CASHBACK --> DB
    QUEUE --> DB
```

## Order Lifecycle

1. User opens `/start`.
2. Bot displays token packages from the pricing configuration.
3. User selects a package.
4. Bot creates a pending order in `orders`.
5. Bot sends QR/payment details and stores Telegram message IDs for later cleanup.
6. `auto_verify_service.py` polls pending orders that are old enough to verify and still inside the verification window.
7. Successful payment updates `order_status`, `payment_verified_at`, `license_keys`, `auto_verified`, and notification flags.
8. Bot notification logic informs the user/admin and cleans up stale payment messages.
9. Delivery information is queued for the Telethon license handler.
10. Cashback history, user points, and revenue dashboards are updated from order data.

## Data Model

Important tables from `db/schema.sql`:

| Table | Purpose |
| --- | --- |
| `orders` | Core payment/order state, selected licenses, verification metadata, message cleanup fields, and cashback fields. |
| `users` | Basic Telegram identity cache and activity tracking. |
| `message_to_sent_queue` | Queue for downstream license delivery messages. |
| `user_cashback_points` | Current and lifetime cashback balances. |
| `cashback_history` | Auditable cashback awards, redemptions, restorations, and manual adjustments. |
| `system_settings` | Runtime configuration stored in SQLite. |
| `bot_message_cleanup` | Durable message cleanup tracking. |
| `isnew_check_queue` | Queue for target-bot checks after qualifying purchases. |
| `user_pricing_status` | Cached pricing status returned by the target bot. |
| `blocked_users` | Bot protection and abuse-control state. |

## Concurrency Model

- The bot and worker share SQLite.
- SQLite connections use WAL mode and busy timeouts to reduce lock contention.
- `db/functions.py` maintains a small connection pool for repeated bot operations.
- The payment worker runs separately from Telegram polling, so external API latency does not block user commands.
- Background jobs are scheduled through `python-telegram-bot` JobQueue where available.

## Operational Jobs

The main bot schedules or coordinates several recurring tasks:

- auto-verification notification checks
- inactive-user reminders
- hourly revenue summaries
- message cleanup
- startup cleanup for expired orders
- optional maintenance restart logic, currently disabled in code

## Failure Handling

- Pending orders can expire after the verification window.
- Cashback points redeemed on expired orders can be restored.
- Payment verification attempts are counted and retried with delays.
- Admins can inspect pending orders and individual orders.
- Runtime credentials are validated before polling starts.
- Logs are rotated so local runtime files do not grow without bound.

## Public Repository Boundary

The repository should contain source code, docs, schemas, templates, and example environment values only. Runtime data belongs outside Git:

- `.env`
- Telethon `.session` files
- production SQLite files
- logs and PID files
- exports/uploads
- customer/payment data
