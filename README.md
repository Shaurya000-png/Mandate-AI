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
│   ├── config.py             # Environment configuration & thresholds
│   ├── models.py             # Pydantic schemas (Product, Cart, Mandate, AuditEntry)
│   ├── db.py                 # MongoDB connection, mongomock fallback, CRUD & product seeder
│   ├── mandate.py            # HMAC-SHA256 signing, validation & fail-closed engine
│   ├── audit.py              # Append-only audit logger
│   └── server/
│       ├── __init__.py
│       └── tools.py          # FastMCP server tools (list_products, get_price, create_cart, request_mandate, get_audit_log)
└── tests/
    ├── __init__.py
    ├── test_mandate.py       # Standalone fail-closed unit tests (HMAC, expiry, cap, tampering)
    └── test_catalog_tools.py # Catalog & cart tools integration tests
```

---

## 🧪 Testing & Verification

Run the full test suite:

```bash
python -m pytest -v
```

### Mandate Fail-Closed Guarantees Tested
- ✅ **Authentic Mandates:** Accepted within spend cap and before expiry.
- ❌ **Tampered Signatures:** Rejected if signature or payload (cap, agent, expiry) is manipulated.
- ❌ **Over-Cap Spending:** Rejected immediately with a clear reason and actionable path forward.
- ❌ **Expired Mandates:** Rejected at $t > \text{expiry}$.
- ❌ **Pending/Revoked Status:** Blocked from checkout.
- ❌ **Merchant Mismatch:** Blocked if scope does not match.

---

## 🚀 Next Steps (Day 2)
1. Implement `execute_checkout` tool handler gated strictly by `mandate.py` validation.
2. Wire real Razorpay test-mode Orders API creation (`razorpay_client.py`).
3. Connect complete audit log write events on execution and rejections.
