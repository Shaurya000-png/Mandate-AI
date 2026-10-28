from agent.buyer_agent import BuyerAgent, ToolDispatcher
from mandatemcp.models import AuditAction, MandateStatus


class TestBuyerAgentRunner:
    def test_tool_dispatcher_catalog_and_mandate(self):
        # Dispatch list_products
        products_res = ToolDispatcher.dispatch("list_products", {})
        assert "products" in products_res
        assert len(products_res["products"]) >= 6

        # Dispatch request_mandate
        mandate_res = ToolDispatcher.dispatch(
            "request_mandate",
            {"agent_id": "test_agent_dispatcher", "requested_cap": 1200.00},
        )
        assert mandate_res["status"] == MandateStatus.ACTIVE.value
        assert mandate_res["signature"] != ""

    def test_buyer_agent_autonomous_engine_trace(self):
        agent = BuyerAgent(agent_id="test_autonomous_runner", gemini_api_key="", anthropic_api_key="")
        trace = agent.run_conversation(
            user_prompt="Buy the headphones within authorized limits.",
            auto_merchant_approval=True,
        )
        assert len(trace) >= 6
        step_names = [step["step"] for step in trace]
        assert "discovery" in step_names
        assert "initial_mandate" in step_names
        assert "rejected_checkout" in step_names
        assert "revised_mandate" in step_names
        assert "successful_checkout" in step_names
        assert "audit_log" in step_names

    def test_buyer_agent_backend_initialization(self):
        # Fallback / deterministic initialization
        agent_det = BuyerAgent(agent_id="test_det", gemini_api_key="", anthropic_api_key="")
        assert agent_det.backend == "deterministic"

        # Explicit backend selection
        agent_gem = BuyerAgent(agent_id="test_gem", gemini_api_key="mock_gemini_key", anthropic_api_key="")
        assert agent_gem.backend in ("gemini", "deterministic")
