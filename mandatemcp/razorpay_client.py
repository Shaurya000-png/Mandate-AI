import logging
from decimal import Decimal
from typing import Any, Dict, Optional
import razorpay

from mandatemcp.config import settings

logger = logging.getLogger("mandatemcp.razorpay")


class RazorpayClientWrapper:
    def __init__(
        self,
        key_id: Optional[str] = None,
        key_secret: Optional[str] = None,
    ):
        self.key_id = key_id or settings.RAZORPAY_KEY_ID
        self.key_secret = key_secret or settings.RAZORPAY_KEY_SECRET
        self._client: Optional[razorpay.Client] = None
        self._init_client()

    def _init_client(self):
        if self.key_id and self.key_secret and not self.key_id.startswith("rzp_test_placeholder"):
            try:
                self._client = razorpay.Client(auth=(self.key_id, self.key_secret))
                logger.info(f"Initialized Razorpay client with Key ID: {self.key_id[:8]}...")
            except Exception as e:
                logger.warning(f"Failed to initialize Razorpay client: {e}")
                self._client = None
        else:
            self._client = None

    @property
    def is_configured(self) -> bool:
        return self._client is not None

    def rupees_to_paise(self, amount_in_rupees: Decimal) -> int:
        """
        Converts Decimal rupee amount to integer paise (1 INR = 100 paise).
        """
        return int((amount_in_rupees * Decimal("100")).quantize(Decimal("1")))

    def create_order(
        self,
        amount: Decimal,
        currency: str = "INR",
        receipt: Optional[str] = None,
        notes: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Creates a real test-mode Order via Razorpay Orders API.
        Amount must be provided in Rupees; converted to Paise before dispatching to Razorpay.
        """
        amount_paise = self.rupees_to_paise(amount)
        payload = {
            "amount": amount_paise,
            "currency": currency.upper(),
            "receipt": receipt or "",
            "notes": notes or {},
        }

        if not self.is_configured:
            # When keys are placeholders in development/test, return explicit error or test-stub
            logger.warning("Razorpay credentials not configured or using placeholder keys.")
            raise RuntimeError(
                "Razorpay API keys not configured. Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in .env with valid test-mode keys."
            )

        try:
            response = self._client.order.create(data=payload)
            return {
                "order_id": response["id"],
                "amount_paise": response["amount"],
                "amount_rupees": float(amount),
                "currency": response["currency"],
                "status": response["status"],
                "created_at": response.get("created_at"),
                "receipt": response.get("receipt"),
            }
        except Exception as e:
            logger.error(f"Razorpay Orders API call failed: {e}")
            raise RuntimeError(f"Razorpay Orders API error: {e}") from e


# Shared Razorpay client wrapper
razorpay_client = RazorpayClientWrapper()
