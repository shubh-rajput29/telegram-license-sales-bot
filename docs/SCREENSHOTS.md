# Screenshot Guide

The codebase is ready to publish without screenshots, but the GitHub presentation will look much stronger with a few real Telegram captures. Use demo data only.

## Recommended Screenshots

| Screenshot | Why it helps |
| --- | --- |
| `/start` storefront | Shows the user-facing token package experience. |
| QR/payment screen | Demonstrates the core payment flow and generated payment template. |
| `/pending` admin dashboard | Shows operational control over pending payments. |
| `/orders` or `/order <order_id>` | Shows order tracking and support workflow. |
| `/autoverifystatus` | Shows the background worker story. |
| `/revenuestatus` | Shows cashback budget and revenue protection. |
| `/points` or `/history` | Shows the customer reward experience. |
| `docs/images/block-diagram.svg` | Shows the source-controlled block diagram used by the README. |

## Capture Rules

- Use a test bot and demo payment/order data.
- Hide or blur real user IDs, phone numbers, payment URLs, UPI IDs, tokens, and order IDs.
- Do not show `.env`, logs, database files, provider dashboards, or Telethon sessions.
- Prefer light, readable Telegram screenshots with the full message visible.
- Keep filenames simple, for example `start-storefront.png`, `payment-qr.png`, and `admin-pending.png`.

## Suggested Folder

Place final screenshots under:

```text
docs/images/
```

Then update the README with image links such as:

```markdown
![Start storefront](docs/images/start-storefront.png)
```
