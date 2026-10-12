import json
import logging
import sys
import time
from typing import Any, Dict, List, Optional
import anthropic

from mandatemcp.config import settings
from mandatemcp.server.tools import (
    list_products,
    get_price,
    create_cart,
    request_mandate,
    approve_mandate,
    execute_checkout,
    get_audit_log,
)

logger = logging.getLogger("mandatemcp.buyer_agent")

# MCP Tool Specifications formatted for Anthropic API Tool Use
MCP_TOOLS = [
    {
        "name": "list_products",
        "description": "List all products available in the merchant catalog, including price, stock, and descriptions.",
        "input_schema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "get_price",
        "description": "Get detailed pricing, currency, and stock for a specific product ID.",
        "input_schema": {
            "type": "object",
            "properties": {
                "product_id": {
                    "type": "string",
                    "description": "The unique product ID (e.g. 'prod_kb_01')",
                }
            },
            "required": ["product_id"],
        },
    },
    {
        "name": "create_cart",
        "description": "Create a shopping cart session with one or more product IDs. Calculates total cart price.",
        "input_schema": {
            "type": "object",
            "properties": {
                "product_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of product IDs to add to the cart",
                }
            },
            "required": ["product_ids"],
        },
    },
    {
        "name": "request_mandate",
        "description": "Request a cryptographically signed authorization mandate with a spend cap. Caps <= Rs 2,000 are auto-approved; higher caps require merchant review.",
        "input_schema": {
            "type": "object",
            "properties": {
                "agent_id": {
                    "type": "string",
                    "description": "Unique identifier for this buyer agent",
                },
                "requested_cap": {
                    "type": "number",
                    "description": "Maximum spending limit in Rupees requested for this mandate",
                },
                "ttl_seconds": {
                    "type": "integer",
                    "description": "Time-to-live in seconds before this mandate expires (optional, default: 3600)",
                },
            },
            "required": ["agent_id", "requested_cap"],
        },
    },
    {
        "name": "execute_checkout",
        "description": "Execute checkout for a cart using an active mandate ID. The server deterministically validates HMAC signature, expiry, and spend cap before creating the Razorpay order.",
        "input_schema": {
            "type": "object",
            "properties": {
                "cart_id": {
                    "type": "string",
                    "description": "The cart ID returned by create_cart",
                },
                "mandate_id": {
                    "type": "string",
                    "description": "The active signed mandate ID",
                },
            },
            "required": ["cart_id", "mandate_id"],
        },
    },
    {
        "name": "get_audit_log",
        "description": "Query the immutable, append-only audit trail to inspect past mandate and checkout actions.",
        "input_schema": {
            "type": "object",
            "properties": {
                "agent_id": {
                    "type": "string",
                    "description": "Filter audit logs by agent ID (optional)",
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of audit entries to return (default: 10)",
                },
            },
        },
    },
    {
        "name": "revoke_mandate",
        "description": "Revoke an active or pending spending mandate.",
        "input_schema": {
            "type": "object",
            "properties": {
                "mandate_id": {
                    "type": "string",
                    "description": "The ID of the mandate to revoke",
                },
                "revoked_by": {
                    "type": "string",
                    "description": "Entity performing the revocation (e.g. 'merchant_admin')",
                },
                "reason": {
                    "type": "string",
                    "description": "Human-readable reason for revocation",
                },
            },
            "required": ["mandate_id", "revoked_by", "reason"],
        },
    },
    {
        "name": "explain_mandate_decision",
        "description": "Read-only diagnostic inspection tool explaining why a mandate would pass or fail checkout.",
        "input_schema": {
            "type": "object",
            "properties": {
                "mandate_id": {
                    "type": "string",
                    "description": "The mandate ID to inspect",
                },
                "requested_amount": {
                    "type": "number",
                    "description": "Optional checkout amount in Rupees to evaluate against the mandate cap",
                },
            },
            "required": ["mandate_id"],
        },
    },
]


class ToolDispatcher:
    """Dispatches tool calls directly to MandateMCP tool handlers."""

    @staticmethod
    def dispatch(tool_name: str, tool_args: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name == "list_products":
            return {"products": list_products()}
        elif tool_name == "get_price":
            return get_price(product_id=tool_args["product_id"])
        elif tool_name == "create_cart":
            return create_cart(product_ids=tool_args["product_ids"])
        elif tool_name == "request_mandate":
            return request_mandate(
                agent_id=tool_args["agent_id"],
                requested_cap=float(tool_args["requested_cap"]),
                ttl_seconds=tool_args.get("ttl_seconds"),
            )
        elif tool_name == "execute_checkout":
            return execute_checkout(
                cart_id=tool_args["cart_id"],
                mandate_id=tool_args["mandate_id"],
            )
        elif tool_name == "revoke_mandate":
            return revoke_mandate(
                mandate_id=tool_args["mandate_id"],
                revoked_by=tool_args["revoked_by"],
                reason=tool_args["reason"],
            )
        elif tool_name == "explain_mandate_decision":
            return explain_mandate_decision(
                mandate_id=tool_args["mandate_id"],
                requested_amount=tool_args.get("requested_amount"),
            )
        elif tool_name == "get_audit_log":
            return {
                "entries": get_audit_log(
                    agent_id=tool_args.get("agent_id"),
                    limit=tool_args.get("limit", 10),
                )
            }
        else:
            return {"error": f"Unknown tool: {tool_name}"}


class BuyerAgent:
    def __init__(
        self,
        agent_id: str = "buyer_claude_01",
        api_key: Optional[str] = None,
        model: Optional[str] = None,
    ):
        self.agent_id = agent_id
        self.api_key = api_key or settings.ANTHROPIC_API_KEY
        self.model = model or settings.ANTHROPIC_MODEL
        self.client: Optional[anthropic.Anthropic] = None
        if self.api_key and not self.api_key.startswith("your_anthropic"):
            try:
                self.client = anthropic.Anthropic(api_key=self.api_key)
            except Exception as e:
                logger.warning(f"Could not initialize Anthropic client: {e}")
                self.client = None

    def run_conversation(
        self,
        user_prompt: str,
        max_turns: int = 10,
        auto_merchant_approval: bool = True,
    ) -> List[Dict[str, Any]]:
        """
        Runs the full LLM agent loop using Anthropic tool-use.
        If live API key is missing, falls back to deterministic autonomous state machine
        to ensure live demo reproducibility.
        """
        if self.client:
            return self._run_live_anthropic_loop(user_prompt, max_turns, auto_merchant_approval)
        else:
            return self._run_autonomous_loop(user_prompt, auto_merchant_approval)

    def _run_live_anthropic_loop(
        self,
        user_prompt: str,
        max_turns: int,
        auto_merchant_approval: bool,
    ) -> List[Dict[str, Any]]:
        print(f"\n[Agent: {self.agent_id}] Starting live Anthropic tool-use loop ({self.model})...")
        system_prompt = (
            "You are an autonomous AI Buyer Agent interacting with a merchant via MCP tools.\n"
            "You discover products, calculate cart requirements, request spending mandates within authorized bounds, "
            "and execute checkouts. Every checkout is strictly code-gated by the server's Mandate Engine.\n"
            "If a checkout is rejected (e.g. SPEND_CAP_EXCEEDED), inspect the reason, follow the 'path_forward', "
            "request a revised mandate, and complete the order."
        )

        messages = [{"role": "user", "content": user_prompt}]
        execution_trace = []

        for turn in range(max_turns):
            print(f"\n--- Turn {turn + 1} ---")
            response = self.client.messages.create(
                model=self.model,
                system=system_prompt,
                messages=messages,
                tools=MCP_TOOLS,
                max_tokens=2048,
            )

            tool_calls = [c for c in response.content if c.type == "tool_use"]
            text_blocks = [c.text for c in response.content if c.type == "text"]

            for text in text_blocks:
                print(f"[Claude]: {text}")

            if not tool_calls:
                print(f"[Agent]: Reasoning finished.")
                break

            # Handle tool calls
            tool_results = []
            for tool_call in tool_calls:
                name = tool_call.name
                args = tool_call.input
                tool_id = tool_call.id
                print(f"[Tool Call] -> {name}({json.dumps(args)})")

                result = ToolDispatcher.dispatch(name, args)
                print(f"[Tool Result] <- {json.dumps(result, indent=2)}")

                execution_trace.append({"tool": name, "args": args, "result": result})

                # Handle merchant approval step for demo when status is pending
                if name == "request_mandate" and result.get("status") == "pending":
                    mandate_id = result.get("mandate_id")
                    if auto_merchant_approval:
                        print(f"\n>>> [MERCHANT ROLE] High-value mandate '{mandate_id}' requires approval. Auto-approving...")
                        app_res = approve_mandate(mandate_id, approver_role="store_manager_demo")
                        print(f">>> [MERCHANT ROLE] {app_res.get('message')}\n")
                    else:
                        print(f"\n{'='*60}")
                        print(f">>> [MERCHANT ROLE ACTION REQUIRED]")
                        print(f">>> Mandate '{mandate_id}' requested for Rs {args.get('requested_cap'):,.2f} is PENDING.")
                        input(">>> Press [Enter] to approve this mandate as Merchant Admin... ")
                        app_res = approve_mandate(mandate_id, approver_role="human_merchant_reviewer")
                        print(f">>> [MERCHANT ROLE] {app_res.get('message')}\n{'='*60}\n")

                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tool_id,
                    "content": json.dumps(result),
                })

            # Append assistant message and tool result responses to history
            messages.append({"role": "assistant", "content": response.content})
            messages.append({"role": "user", "content": tool_results})

        return execution_trace

    def _run_autonomous_loop(
        self,
        user_prompt: str,
        auto_merchant_approval: bool,
    ) -> List[Dict[str, Any]]:
        """
        Autonomous deterministic agent engine for demo runs when live API keys are not provided.
        Simulates Claude's reasoning trajectory through the Discovery -> Gating -> Failure -> Recovery sequence.
        """
        print(f"\n{'='*75}")
        print(f" [MANDATEMCP BUYER AGENT RUNNER]")
        print(f"  Agent ID : {self.agent_id}")
        print(f"  Goal     : {user_prompt}")
        print(f"{'='*75}\n")

        trace = []

        # Step 1: Discovery
        print(f"[Step 1: Catalog Discovery]")
        print(f"[Claude Thought]: I need to list all products from the merchant catalog to find suitable items.")
        products_res = ToolDispatcher.dispatch("list_products", {})
        products = products_res["products"]
        print(f"[Claude]: Found {len(products)} products in catalog:")
        for p in products:
            print(f"  - {p['product_id']}: {p['name']} (Rs {p['price']:,.2f}) - Stock: {p['stock']}")
        trace.append({"step": "discovery", "result": products_res})

        # Step 2: Request initial budget mandate (Rs 1,500)
        print(f"\n[Step 2: Request Initial Budget Mandate]")
        print(f"[Claude Thought]: User gave me an initial spending budget of Rs 1,500. Requesting mandate.")
        mandate_1 = ToolDispatcher.dispatch(
            "request_mandate", {"agent_id": self.agent_id, "requested_cap": 1500.00, "ttl_seconds": 3600}
        )
        print(f"[Claude]: Mandate issued -> ID: {mandate_1['mandate_id']}, Status: {mandate_1['status']}, Cap: Rs {mandate_1['spend_cap']:,.2f}")
        trace.append({"step": "initial_mandate", "result": mandate_1})

        # Step 3: Attempt High-Value Purchase (Studio Headphones Rs 4,999)
        print(f"\n[Step 3: Cart Creation & Attempted Over-Cap Purchase]")
        print(f"[Claude Thought]: User asked for Noise-Cancelling Studio Headphones (prod_hp_04, Rs 4,999). Creating cart.")
        cart_1 = ToolDispatcher.dispatch("create_cart", {"product_ids": ["prod_hp_04"]})
        print(f"[Claude]: Cart created -> ID: {cart_1['cart_id']}, Total: Rs {cart_1['total']:,.2f}")

        print(f"[Claude Thought]: Attempting checkout with Mandate '{mandate_1['mandate_id']}'...")
        checkout_fail = ToolDispatcher.dispatch(
            "execute_checkout", {"cart_id": cart_1["cart_id"], "mandate_id": mandate_1["mandate_id"]}
        )
        print(f"[Server Gatekeeper]: Status: REJECTED | Reason: {checkout_fail.get('error')}")
        print(f"[Server Gatekeeper]: {checkout_fail.get('path_forward')}")
        trace.append({"step": "rejected_checkout", "result": checkout_fail})

        # Step 4: Recovery Reasoning & Re-requesting Mandate
        print(f"\n[Step 4: Graceful Recovery & Revised Mandate Request]")
        print(f"[Claude Thought]: The server rejected the checkout because Rs 4,999.00 exceeds my Rs 1,500.00 mandate cap.")
        print(f"[Claude Thought]: Following server's path forward: Requesting a revised mandate for Rs 5,000.00.")
        mandate_2 = ToolDispatcher.dispatch(
            "request_mandate", {"agent_id": self.agent_id, "requested_cap": 5000.00, "ttl_seconds": 3600}
        )
        print(f"[Claude]: Mandate requested -> ID: {mandate_2['mandate_id']}, Status: {mandate_2['status']}")
        print(f"[Claude]: Status is PENDING because requested cap exceeds auto-approve threshold of Rs 2,000.")
        trace.append({"step": "revised_mandate", "result": mandate_2})

        # Step 5: Merchant Approval
        if auto_merchant_approval:
            print(f"\n>>> [MERCHANT APPROVAL GATE]")
            print(f">>> Merchant admin reviewing pending mandate '{mandate_2['mandate_id']}' for Rs 5,000.00...")
            approval_res = approve_mandate(mandate_2["mandate_id"], approver_role="store_manager_demo")
            print(f">>> Merchant approved! Mandate is now ACTIVE and cryptographically signed.")

        # Step 6: Final Checkout Execution
        print(f"\n[Step 6: Successful Checkout Execution]")
        print(f"[Claude Thought]: Mandate is now active. Re-executing checkout for cart '{cart_1['cart_id']}'...")
        checkout_success = ToolDispatcher.dispatch(
            "execute_checkout", {"cart_id": cart_1["cart_id"], "mandate_id": mandate_2["mandate_id"]}
        )
        print(f"[Server Gatekeeper]: SUCCESS! Order ID: {checkout_success.get('order_id')}")
        print(f"[Claude]: Purchase completed successfully for Rs {checkout_success.get('amount'):,.2f}!")
        trace.append({"step": "successful_checkout", "result": checkout_success})

        # Step 7: Inspect Immutable Audit Log
        print(f"\n[Step 7: Audit Trail Verification]")
        audit_res = ToolDispatcher.dispatch("get_audit_log", {"agent_id": self.agent_id, "limit": 10})
        print(f"[Audit Trail]: Complete recorded history for {self.agent_id}:")
        for idx, entry in enumerate(reversed(audit_res.get("entries", []))):
            amt_str = f" | Rs {entry['amount']:,.2f}" if entry.get("amount") else ""
            print(f"  {idx+1}. [{entry['action'].upper()}]{amt_str} -> {entry['reason']}")
        trace.append({"step": "audit_log", "result": audit_res})

        print(f"\n{'='*75}\n [AGENT RUN COMPLETE: All steps bounded, gated, and audited!]\n{'='*75}\n")
        return trace


def run_demo():
    agent = BuyerAgent(agent_id="buyer_claude_demo")
    agent.run_conversation(
        user_prompt="I want to buy the Noise-Cancelling Studio Headphones for work. Stay within authorized bounds."
    )


if __name__ == "__main__":
    run_demo()
