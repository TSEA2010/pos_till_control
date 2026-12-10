# POS Till Control

Standalone Frappe/ERPNext patch app for **POSNext** (and `pos_addons`) that enforces hardware/browser till registration and server-side till control.

## Features
- **`POS Till` DocType**: `till_code` (unique, record name, no rename, no delete), `till_number` (unique per `Cost Center`), `cost_center`, `company`, `pos_profile`, `disabled`, `device_token_hash` (hidden SHA-256).
- **Supervisor Device Registration**: Issues a 256-bit random token once to the browser and stores only its hash on the server; re-registering revokes the old token immediately.
- **Server-Side Enforcement**: Blocks unregistered or disabled tills on shift open, POS invoicing (`Sales Invoice`, `POS Invoice`), returns, deposits/layaways, and cash movements while keeping back-office non-POS invoicing unaffected.
- **Concurrency-Safe Shift Locking**: Enforces 1 open shift per `POS Till` and 1 open shift per cashier using `SELECT ... FOR UPDATE`.
- **Idempotency & Offline Quarantine**: Deduplicates online retries and offline syncs via `custom_client_request_id` / `custom_offline_id`, and routes offline sales synced after till revocation/disable into a supervisor-reviewable state.
- **Reporting**: `Till Sales and Variance` Script Report grouped by `POS Till`, `Cost Center`, `POS Profile`, and cashier, reconciled against `GL Entry`.

## Documentation
- See [USER_MANUAL.md](USER_MANUAL.md) for setup, supervisor registration, cashier workflows, offline handling, and troubleshooting.

## Installation
```bash
bench get-app <repo-url>
bench --site <your-site> install-app pos_till_control
bench --site <your-site> migrate
```
