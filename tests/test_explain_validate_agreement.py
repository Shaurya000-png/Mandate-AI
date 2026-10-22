from datetime import datetime, timezone, timedelta
from decimal import Decimal
import pytest

from mandatemcp.models import Mandate, MandateStatus
from mandatemcp.mandate import (
    sign_mandate,
    validate_mandate,
    explain_mandate,
)


@pytest.fixture
def secret():
    return "test_agreement_secret_key_9999"


@pytest.fixture
def merchant_id():
    return "merchant_razorpay_store_01"


def create_base_mandate(secret, merchant_id, status=MandateStatus.ACTIVE, cap=Decimal("1500.00")):
    now = datetime.now(timezone.utc)
    mandate = Mandate(
        mandate_id="mandate_agreement_test",
        agent_id="agreement_tester_agent",
        merchant_id=merchant_id,
        spend_cap=cap,
        currency="INR",
        issued_at=now,
        expires_at=now + timedelta(hours=1),
        status=status,
    )
    if status == MandateStatus.ACTIVE:
        sign_mandate(mandate, secret=secret)
    return mandate


class TestExplainValidateAgreement:
    """
    Cross-checks that validate_mandate (the live checkout gatekeeper) and
    explain_mandate (the read-only diagnostic inspector) always produce
    100% agreeing pass/fail verdicts across all possible scenario states.
    """

    def _assert_agreement(self, mandate, amount, current_time=None, secret=None, expected_merchant_id=None):
        val_res = validate_mandate(
            mandate=mandate,
            requested_amount=amount if amount is not None else Decimal("100.00"),
            current_time=current_time,
            secret=secret,
            expected_merchant_id=expected_merchant_id,
        )
        exp_res = explain_mandate(
            mandate=mandate,
            requested_amount=amount,
            current_time=current_time,
            secret=secret,
            expected_merchant_id=expected_merchant_id,
        )

        expected_validity = val_res.is_valid
        actual_verdict = exp_res["overall_verdict"] == "VALID"
        assert expected_validity == actual_verdict, (
            f"Disagreement detected!\n"
            f"validate_mandate.is_valid = {expected_validity} (reason: {val_res.reason})\n"
            f"explain_mandate.verdict = {exp_res['overall_verdict']} (checks: {exp_res['checks']})"
        )

    def test_scenario_valid_in_cap(self, secret, merchant_id):
        m = create_base_mandate(secret, merchant_id)
        self._assert_agreement(m, Decimal("1000.00"), secret=secret, expected_merchant_id=merchant_id)

    def test_scenario_exact_boundary(self, secret, merchant_id):
        m = create_base_mandate(secret, merchant_id, cap=Decimal("1500.00"))
        self._assert_agreement(m, Decimal("1500.00"), secret=secret, expected_merchant_id=merchant_id)

    def test_scenario_over_cap(self, secret, merchant_id):
        m = create_base_mandate(secret, merchant_id, cap=Decimal("1500.00"))
        self._assert_agreement(m, Decimal("1500.01"), secret=secret, expected_merchant_id=merchant_id)

    def test_scenario_tampered_signature(self, secret, merchant_id):
        m = create_base_mandate(secret, merchant_id)
        m.signature = "a" * 64
        self._assert_agreement(m, Decimal("500.00"), secret=secret, expected_merchant_id=merchant_id)

    def test_scenario_tampered_cap_after_sign(self, secret, merchant_id):
        m = create_base_mandate(secret, merchant_id, cap=Decimal("1000.00"))
        m.spend_cap = Decimal("5000.00")
        self._assert_agreement(m, Decimal("2000.00"), secret=secret, expected_merchant_id=merchant_id)

    def test_scenario_expired_mandate(self, secret, merchant_id):
        m = create_base_mandate(secret, merchant_id)
        future = m.expires_at + timedelta(seconds=5)
        self._assert_agreement(m, Decimal("500.00"), current_time=future, secret=secret, expected_merchant_id=merchant_id)

    def test_scenario_wrong_merchant(self, secret, merchant_id):
        m = create_base_mandate(secret, merchant_id)
        self._assert_agreement(m, Decimal("500.00"), secret=secret, expected_merchant_id="some_different_merchant")

    def test_scenario_revoked_status(self, secret, merchant_id):
        m = create_base_mandate(secret, merchant_id)
        m.status = MandateStatus.REVOKED
        self._assert_agreement(m, Decimal("500.00"), secret=secret, expected_merchant_id=merchant_id)

    def test_scenario_pending_status(self, secret, merchant_id):
        m = create_base_mandate(secret, merchant_id, status=MandateStatus.PENDING)
        self._assert_agreement(m, Decimal("500.00"), secret=secret, expected_merchant_id=merchant_id)

    def test_scenario_executed_status(self, secret, merchant_id):
        m = create_base_mandate(secret, merchant_id)
        m.status = MandateStatus.EXECUTED
        self._assert_agreement(m, Decimal("500.00"), secret=secret, expected_merchant_id=merchant_id)

    def test_scenario_negative_amount(self, secret, merchant_id):
        m = create_base_mandate(secret, merchant_id)
        self._assert_agreement(m, Decimal("-50.00"), secret=secret, expected_merchant_id=merchant_id)

    def test_scenario_none_mandate(self, secret, merchant_id):
        self._assert_agreement(None, Decimal("500.00"), secret=secret, expected_merchant_id=merchant_id)
