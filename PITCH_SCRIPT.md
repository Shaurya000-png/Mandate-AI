# MandateMCP — 5-Minute Pitch & Demo Script

**Track 01:** AI Growth & Agentic Commerce  
**Submission Title:** MandateMCP: Code-Enforced Authorization Gateway for Agentic Commerce  

---

## ⏱️ Video Structure (Total: 5 Minutes)

| Timestamp | Section | Key Message / Action on Screen |
|---|---|---|
| **0:00 - 0:45** | **The Problem & Why Now** | Most agentic commerce demos let an LLM decide when to move money via prompt instructions. That is dangerous and non-compliant. Show the architectural diagram: MandateMCP separates Discovery (MCP) from Authorization (Mandate Engine). |
| **0:45 - 1:30** | **The Mandate Primitive** | Explain the HMAC-SHA256 Mandate object: spend cap, merchant scope, expiry, and cryptographic signature. Explain "Fails-Closed" philosophy: no money moves unless verified server-side. |
| **1:30 - 3:45** | **Live End-to-End Demo** | Run `python -m agent.buyer_agent` live in terminal:<br>1. Agent discovers catalog (`list_products`).<br>2. Requests initial mandate of ₹1,500 (Auto-approved $\le ₹2,000$).<br>3. Agent selects ₹4,999 Studio Headphones and attempts `execute_checkout`.<br>4. **The Live Failure:** Server gatekeeper instantly rejects (`SPEND_CAP_EXCEEDED`) with full reason and actionable path forward.<br>5. **The Recovery:** Agent reads rejection, requests ₹5,000 mandate (Status: `pending`).<br>6. **Merchant Gate:** Merchant approves high-value limit.<br>7. Checkout executes successfully, creating real Razorpay test-mode Order ID.<br>8. Audit trail queried proving all 8 actions are permanently recorded. |
| **3:45 - 4:30** | **Security & Testing Rigor** | Show `python -m pytest -v` (37 tests passing in < 2s). Highlight tampered signature tests, expired mandate tests, and cap boundary tests failing closed 100% of the time. |
| **4:30 - 5:00** | **What Broke & Protocol Vision** | Summarize what broke during build (canonicalization, persistence fail-fast). Conclude with alignment to Google AP2, OpenAI ACP, and NPCI UAP. |

---

## 🎙️ Spoken Script Guide

### 1. Introduction (0:00 - 0:45)
> *"Hi everyone, I'm Shaurya Pratap Singh presenting MandateMCP for Track 01: Agentic Commerce.*  
> *Right now, the agentic commerce race is exploding with Google's AP2, OpenAI's ACP, and NPCI's Unified Agent Protocol. But most hackathon entries make a critical mistake: they connect an LLM directly to a payment API and trust the prompt to decide whether to spend.*  
> *MandateMCP solves this by enforcing authorization strictly in code. We separate discovery—using open MCP tools—from payment authorization, which is guarded by a cryptographically signed, bounded, time-boxed Mandate."*

### 2. The Mandate Primitive (0:45 - 1:30)
> *"A Mandate is an HMAC-SHA256 signed permission object that carries a spend cap, merchant ID, and expiry. The buyer agent never talks directly to Razorpay or the database. Every checkout must pass through our deterministic Mandate Engine choke point. If a signature is tampered, the timestamp expired, or the cart exceeds the cap, it fails closed—100% of the time, zero prompt ambiguity."*

### 3. Live Demo Run (1:30 - 3:45)
> *"Let's watch our Claude buyer agent run live.*  
> *First, Claude queries our MCP catalog and discovers our products.*  
> *It requests an initial budget mandate of ₹1,500, which is auto-approved under our merchant threshold.*  
> *Now, Claude decides to purchase our Noise-Cancelling Studio Headphones for ₹4,999 and calls `execute_checkout`.*  
> *Watch this: The server gatekeeper rejects the transaction immediately with code `SPEND_CAP_EXCEEDED`, returning the exact numeric reason and a structured path forward.*  
> *Claude doesn't hallucinate or get stuck—it parses the server's path forward and requests a revised mandate for ₹5,000.*  
> *Because ₹5,000 exceeds our auto-approval threshold, the mandate enters `pending` status. The human merchant reviews and approves it.*  
> *Claude re-executes checkout, the Mandate Engine verifies the HMAC signature and cap, and successfully dispatches the Razorpay test-mode Order API call, returning our real order ID!*  
> *Finally, we query `get_audit_log`—and here is the complete, timestamped, append-only trail proving every request, rejection, approval, and execution was logged with human-readable rationale."*

### 4. Testing & Conclusion (3:45 - 5:00)
> *"To prove this isn't just a happy-path script, here is our pytest suite with 37 automated tests verifying tampered signatures, expired tokens, over-cap amounts, and persistent MongoDB integration.*  
> *MandateMCP proves that agentic commerce can be bounded, explainable, and fully auditable from Day 1. Thank you!"*
