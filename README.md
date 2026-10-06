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

## 🚀 Setup & Clone-and-Run

### 1. Prerequisites
- **Python 3.11+**
- **MongoDB**: Start containerized Mongo via `docker compose up -d` or use a local/cloud Mongo URI.

### 2. Installation & Configuration
```bash
# Clone the repository
git clone <repo-url>
cd mandatemcp

# Install dependencies
pip install -r requirements.txt

# Configure environment variables
cp .env.example .env
```

### 3. Run the Automated Test Suite (37 Tests)
```bash
python -m pytest -v
```

### 4. Run the End-to-End Buyer Agent Demo
```bash
python -m agent.buyer_agent
```
*If `ANTHROPIC_API_KEY` is provided in `.env`, the agent calls Claude 3.5 Sonnet live with tool-calling. If not set, the agent runs the autonomous demo engine through the exact same discovery, over-cap failure, merchant approval, and checkout sequence.*

---

## 🛡️ Mandate Engine & Fail-Closed Security

The mandate engine ([`mandatemcp/mandate.py`](mandatemcp/mandate.py)) acts as a deterministic choke point before Razorpay Orders API:
- ✅ **Authentic Mandates:** Allowed within spend cap and before expiration.
- ❌ **Tampered Signatures:** Rejected if signature or payload (spend cap, agent ID, merchant ID, dates) was manipulated in memory or DB.
- ❌ **Over-Cap Spending:** Rejected immediately with a non-generic reason and actionable recovery path (`path_forward`).
- ❌ **Expired Mandates:** Rejected when $t > \text{expires\_at}$.
- ❌ **Pending/Revoked Status:** Blocked from checkout until approved by merchant.
- ❌ **Replay Prevention:** Mandate status transitions to `EXECUTED` upon successful checkout.

---

## 📄 Key Project Documentation

- 🛠️ [**What Broke and How We Fixed It**](WHAT_BROKE_AND_HOW_WE_FIXED_IT.md): Real engineering obstacles, canonicalization challenges, and persistence solutions.
- 🎙️ [**5-Minute Pitch & Demo Script**](PITCH_SCRIPT.md): Complete video guide with timestamps, talking points, and live demo narrative.

---

## 📁 Repository Layout

```
mandatemcp/
├── .env.example
├── .gitignore
├── requirements.txt
├── docker-compose.yml
├── README.md
├── WHAT_BROKE_AND_HOW_WE_FIXED_IT.md
├── PITCH_SCRIPT.md
├── mandatemcp/
│   ├── __init__.py
│   ├── config.py             # Settings, thresholds, and persistence configuration
│   ├── models.py             # Pydantic schemas (Product, Cart, Mandate, AuditEntry)
│   ├── db.py                 # MongoDB driver + persistence banner + product seeder
│   ├── mandate.py            # HMAC-SHA256 signing, validation & fail-closed engine
│   ├── audit.py              # Append-only audit logger
│   ├── razorpay_client.py    # Razorpay test-mode SDK wrapper & paise conversion
│   └── server/
│       ├── __init__.py
│       └── tools.py          # FastMCP server tools (list_products, create_cart, request_mandate, execute_checkout, get_audit_log)
├── agent/
│   ├── __init__.py
│   └── buyer_agent.py        # Anthropic API tool-use loop & interactive demo runner
└── tests/
    ├── __init__.py
    ├── conftest.py           # Pytest fixtures and test isolation settings
    ├── test_mandate.py       # HMAC signing, tamper detection, and fail-closed unit tests
    ├── test_catalog_tools.py # MCP catalog & cart tool tests
    ├── test_checkout_gating.py # Mandate-gated checkout & status survival tests
    ├── test_live_mongo_integration.py # Real MongoDB audit trail lifecycle tests
    └── test_agent_runner.py  # Buyer agent execution & tool dispatcher tests
```
