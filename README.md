# MandateMCP

**Razorpay AI Buildathon 2026 — Track 01: AI Growth & Agentic Commerce**

> An agent-readable merchant catalog with mandate-gated checkout, built on Razorpay test-mode APIs. Demonstrates that authorization for an AI buyer agent can be enforced deterministically in code, not asserted by a language model, and that every money action stays explainable, bounded, and auditable end-to-end.

---

## 🏗️ Architecture Overview

```
Buyer agent (Claude + MCP client)
       │
       ▼ [MCP Tool Calls]
┌─────────────────────────────────────────────────────────────┐
│ MandateMCP Server                                           │
│                                                             │
│   ┌─────────────────────┐       ┌────────────────────────┐  │
│   │    Tool Handlers    │ ----> │     Mandate Engine     │  │
│   │ (Catalog & Cart)    │       │ (Signs, Caps, Expiry)  │  │
│   └─────────────────────┘       └────────────────────────┘  │
│              │                              │               │
│              ▼                              ▼               │
│   ┌──────────────────────────────────────────────────────┐  │
│   │           Audit Logger (Timestamped log)             │  │
│   └──────────────────────────────────────────────────────┘  │
└──────────────┬──────────────────────────────┬───────────────┘
               │                              │ (Only if valid)
               ▼                              ▼
          Data Store                Razorpay Test-Mode
   (Products, Mandates, Logs)           Orders API
```

---

## 🚀 Setup & Execution

### 1. Prerequisites
- **Python 3.11+**
- **MongoDB**: Choose one of the following:
  - **Option A (Docker)**: Run `docker compose up -d` to launch the local containerized MongoDB service on port `27017`.
  - **Option B (Native Local MongoDB)**: Ensure your local `mongod` service is running on `mongodb://localhost:27017/`.
  - **Option C (MongoDB Atlas)**: Set `MONGODB_URI` in `.env` to your cloud connection string.

### 2. Installation
```bash
# Clone the repository
git clone <repo-url>
cd mandatemcp

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
```

### 3. Running the MCP Server
```bash
python -m mandatemcp.server.tools
```
*On launch, the server outputs a loud banner confirming whether live persistent MongoDB is active.*

---

## 🧪 Testing & Fail-Closed Security Verification

Run the full automated test suite (34 unit & integration tests):

```bash
python -m pytest -v
```

### Mandate Guarantees Enforced:
- ✅ **Authentic Mandates:** Accepted within spend cap and before expiry.
- ❌ **Tampered Signatures:** Rejected if signature or payload (cap, agent, dates) was modified in memory or DB.
- ❌ **Over-Cap Spending:** Rejected immediately with a human-readable reason and actionable recovery path.
- ❌ **Expired Mandates:** Rejected when $t > \text{expires\_at}$.
- ❌ **Pending/Revoked Status:** Blocked from checkout until approved.
- ❌ **Double-Spending Prevention:** Status transitions to `EXECUTED` upon checkout completion.

---

## 📁 Repository Structure

```
mandatemcp/
├── .env.example
├── .env
├── .gitignore
├── requirements.txt
├── docker-compose.yml
├── README.md
├── mandatemcp/
│   ├── __init__.py
│   ├── config.py             # Configuration & persistence mode flags
│   ├── models.py             # Pydantic schemas (Product, Cart, Mandate, AuditEntry)
│   ├── db.py                 # MongoDB driver + loud banner logging + product seeder
│   ├── mandate.py            # HMAC-SHA256 signing, validation & fail-closed engine
│   ├── audit.py              # Append-only audit logger
│   ├── razorpay_client.py    # Razorpay test-mode Orders API wrapper & paise conversion
│   └── server/
│       ├── __init__.py
│       └── tools.py          # FastMCP server tools (list_products, create_cart, request_mandate, execute_checkout, get_audit_log)
└── tests/
    ├── __init__.py
    ├── conftest.py           # Test suite isolation fixtures
    ├── test_mandate.py       # Fail-closed unit tests (HMAC, expiry, cap, tampering)
    ├── test_catalog_tools.py # Catalog & cart tools integration tests
    ├── test_checkout_gating.py # Mandate-gated checkout execution tests
    └── test_live_mongo_integration.py # Full audit stream lifecycle tests
```
