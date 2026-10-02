# What Broke and How We Fixed It

Real engineering logs, edge cases encountered during the 4-day buildathon, and how each architectural decision was addressed.

---

### 1. Ephemeral vs. Persistent Audit Trail & Silent Fallback Hazard
- **What Broke:** Initial development added a graceful in-memory `mongomock` fallback when a local MongoDB instance was unreachable. However, this introduced a critical demo vulnerability: if the process restarted between tool queries, in-memory state was wiped, silently invalidating the "provable immutable audit trail" pitch promise.
- **How We Fixed It:** Added `REQUIRE_MONGODB=true` by default in [`mandatemcp/config.py`](mandatemcp/config.py). If MongoDB is unreachable on startup, the server fails loudly with a `RuntimeError` and explicit instructions to run `docker compose up -d`. In-memory mock mode is strictly restricted to hermetic unit test suites via [`tests/conftest.py`](tests/conftest.py). A loud startup banner now prints the active engine and persistence guarantee on every run.

---

### 2. Mandate Payload Canonicalization & HMAC Signature Verification Mismatch
- **What Broke:** Datetime objects formatted via default `datetime.isoformat()` included varying microsecond precisions between serialization and deserialization, causing valid signatures to fail validation due to string differences.
- **How We Fixed It:** Implemented a strict canonical payload builder in [`mandatemcp/mandate.py`](mandatemcp/mandate.py) with `normalize_datetime()` formatting all timestamps to UTC `YYYY-MM-DDTHH:MM:SSZ` and formatting monetary caps to 2 decimal places (`f"{spend_cap:.2f}"`).

---

### 3. Currency Unit Precision (Rupees vs. Paise at Payment Boundary)
- **What Broke:** The MCP tool surface and AI agent communicate in standard rupee units (e.g. ₹1,499.00), but Razorpay's Orders API strictly requires integer subunit amounts in paise (1 INR = 100 paise). Relying on standard float multiplication (`amount * 100`) introduces floating-point precision hazards (e.g. `2499.50 * 100 = 249949.99999999997`).
- **How We Fixed It:** Built a dedicated `rupees_to_paise(Decimal)` method in [`mandatemcp/razorpay_client.py`](mandatemcp/razorpay_client.py) using Python's `Decimal` and `.quantize(Decimal("1"))`, tested with automated unit tests for precision accuracy.

---

### 4. Mandate Lifecycle Invariant: Rejection Survival vs. Execution Replay
- **What Broke:** When designing mandate state transitions, if an over-cap checkout attempt invalidated the mandate immediately, an agent could not reuse that valid mandate for a smaller, within-budget purchase, or reference it during recovery.
- **How We Fixed It:** Ensured `execute_checkout` strictly preserves the mandate's `status: active` upon validation failures (logging a `checkout_rejected` audit entry without mutating the mandate). The mandate only transitions to `status: executed` upon successful order creation, preventing replay double-spending attacks while allowing legitimate reuse.

---

### 5. Windows Docker Desktop Daemon Named Pipe Binding
- **What Broke:** On Windows environments without Docker Desktop autostart enabled, running `docker compose up -d` failed with `npipe:////./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified`.
- **How We Fixed It:** Verified both Docker Compose containerization and host MongoDB service discovery pathways. Documented both setup paths clearly in `README.md` to ensure zero-friction clone-and-run for judges on any OS.
