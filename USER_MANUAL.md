# POS Till Control — User Manual

## 1. Overview
**POS Till Control** locks POS selling to physically registered computers (**POS Tills**).
- Cashiers are **not** tied to a specific till — any cashier can work on any registered till.
- Only **1 shift** can be open on a till at a time, and **1 shift** per cashier across all tills.
- An unregistered or disabled computer **cannot** open a shift, sell, process returns, take layaway deposits, or record cash movements.
- Normal back-office `Sales Invoice` entries (where `Is POS` is unticked and no `POS Profile` / `POS Till` is set) continue to work normally.

---

## 2. Initial Setup (ERP Administrator / Manager)

### Create `POS Till` Records
1. In ERPNext Desk, search for **POS Till** → click **New**.
2. Fill in the required fields:
   - **Till Code** (`till_code`): Unique permanent ID (e.g. `CEN-T01`). *Cannot be renamed or deleted once created.*
   - **Till Number** (`till_number`): Short till number (e.g. `1`, `2`). *Must be unique within the same Cost Center.*
   - **Cost Center** (`cost_center`): Branch / Cost Center this till belongs to.
   - **Company** (`company`): Company name.
   - **POS Profile** (`pos_profile`): The POS Profile linked to this till.
   - **Disabled**: Leave unticked for active tills.
3. Click **Save**.

> **Note:** You cannot change a till's **Cost Center**, **Company**, or **POS Profile** while it has an open shift. Close the shift first.

---

## 3. Registering a POS Computer (Supervisor Only)

Only users with **POS Supervisor**, **Branch Manager**, or **System Manager** role can register a computer.

1. Open `/pos` on the till computer and log in as a Supervisor.
2. If the computer is unregistered (or its registration was revoked), the **Unregistered POS Terminal** screen appears automatically.
3. Select the **POS Till** from the dropdown (e.g. `CEN-T01 (#1) — Central / Till 1 Central`).
4. Click **Register This Terminal**.
   - The server generates a secure random token, stores only its SHA-256 hash on `POS Till`, and saves the token in that browser.
5. Log out and let the **Cashier** log in to start selling.

### Re-registering or Replacing a Computer
- If a till PC breaks or browser data is cleared, open `/pos` on the replacement PC as a Supervisor and register it to the same `POS Till`.
- If the till still has an open shift, tick **Force re-register even if another PC or open shift is active** (if authorized).
- **The old computer is immediately revoked** and blocked on its next request.

### Disabling a Till
- Open the `POS Till` record in Desk and tick **Disabled** → **Save**.
- New sales, returns, and shift opens on that till are immediately blocked.
- If a shift was already open when disabled, the cashier or supervisor can still **close the shift** so cash is reconciled.

---

## 4. Cashier Daily Workflow

### Opening a Shift
1. Log in at `/pos` on a registered till computer.
2. Enter the opening float amounts and open the shift.
3. The system automatically binds the shift to that till (`custom_pos_till`) and your user (`custom_pos_cashier`).
4. **Rules:**
   - If **another cashier** already has an open shift on that till, you cannot open a new shift until their shift is closed.
   - If **you** already have an open shift on a different till, you must close that shift first.

### Selling, Returns & Layaways
- **Sales:** Proceed normally; the server automatically stamps `POS Till`, `Till Number`, `POS Profile`, and `Cashier` onto every invoice and receipt.
- **Returns:** Process returns on the current till — the refund is recorded against the **till and shift physically paying out the refund**, not the original till where the item was bought.
- **Drafts:** Resuming a held draft automatically updates it to the current till and open shift.

### Closing a Shift
1. Ensure all **offline queued invoices** are synced first — the system **blocks shift closing** while unsynced offline sales remain in the browser queue.
2. Count the drawer, enter closing amounts, and submit **Close Shift**.

---

## 5. Offline Selling & Sync
- If internet drops during an open shift on a **registered** computer, sales are saved safely in the browser's offline queue with `offline_id`, `custom_pos_till`, and `custom_device_timestamp`.
- **If your session expires while offline:** Sync pauses automatically without losing queued sales. Log back in when online and sync resumes without duplicates.
- **If the till was disabled or re-registered while offline sales were queued:** A Supervisor can review and post those queued sales using the quarantined sync override (`sync_quarantined_offline_invoice`), which flags them (`Synced After Till Revoked`) for audit.

---

## 6. Supervisor Closing Another Cashier's Shift
If a cashier leaves mid-day or overnight without closing their shift:
1. A **POS Supervisor** / **Branch Manager** opens the closing shift dialog on that till.
2. The server verifies the supervisor role, closes the open shift, and records **Closed By Supervisor** on `POS Closing Shift` for audit.

---

## 7. Reporting — `Till Sales and Variance`
1. In ERPNext Desk, open **Till Sales and Variance** report.
2. Filter by **Company**, **Cost Center**, **POS Till**, **Cashier**, and **From / To Date**.
3. Review per-till and per-cashier:
   - Invoice Count, Gross Sales, Returns, Net Sales
   - Expected Cash, Counted Cash, and Cash Variance

---

## 8. Common Messages & Fixes

| Message | Cause | What to Do |
|---|---|---|
| `This terminal is not registered to a POS Till` | New browser, cleared browser data, or private window | Supervisor logs in on `/pos` and registers the terminal |
| `Till device token is invalid or has been revoked` | Another PC was registered to this till | Supervisor re-registers this PC if it should own the till |
| `POS Till ... is disabled` | Till is marked Disabled in Desk | Re-enable the till in Desk (or close shift if winding down) |
| `POS Till ... already has an open shift` | Previous cashier didn't close shift | Previous cashier or Supervisor closes the open shift first |
| `Cashier ... already has an open shift` | Cashier forgot to close shift on another till | Close the open shift on the other till first |
| `Cannot close shift while X offline invoice(s) are still unsynced` | Offline sales still in queue | Reconnect to internet, let sync finish, then close shift |
