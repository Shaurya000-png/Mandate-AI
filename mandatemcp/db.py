import logging
import sys
import uuid
from decimal import Decimal
from typing import List, Optional
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError
import mongomock

from mandatemcp.config import settings
from mandatemcp.models import (
    Product,
    Cart,
    Mandate,
    MandateStatus,
    AuditEntry,
    AuditAction,
)

logger = logging.getLogger("mandatemcp.db")

# Default seed products for Day 1
SEED_PRODUCTS = [
    Product(
        product_id="prod_kb_01",
        name="Ergonomic Mechanical Keyboard",
        description="Compact 75% hot-swappable tactile mechanical keyboard.",
        price=Decimal("1499.00"),
        currency="INR",
        stock=15,
    ),
    Product(
        product_id="prod_ms_02",
        name="Ultra-Precision Wireless Mouse",
        description="Ergonomic 2.4GHz/Bluetooth wireless mouse with USB-C charging.",
        price=Decimal("799.00"),
        currency="INR",
        stock=25,
    ),
    Product(
        product_id="prod_hub_03",
        name="USB-C Dual 4K Display Hub",
        description="7-in-1 USB-C docking station with dual HDMI, 100W PD passthrough.",
        price=Decimal("2499.00"),
        currency="INR",
        stock=10,
    ),
    Product(
        product_id="prod_hp_04",
        name="Noise-Cancelling Studio Headphones",
        description="Over-ear active noise cancelling headphones with 40mm drivers.",
        price=Decimal("4999.00"),
        currency="INR",
        stock=8,
    ),
    Product(
        product_id="prod_cbl_05",
        name="Braided Fast-Charging Cable (2m)",
        description="100W PD nylon braided Type-C to Type-C fast charging cable.",
        price=Decimal("349.00"),
        currency="INR",
        stock=50,
    ),
    Product(
        product_id="prod_std_06",
        name="Minimalist Aluminum Laptop Stand",
        description="Foldable ventilated aluminum alloy stand for laptops up to 16 inches.",
        price=Decimal("999.00"),
        currency="INR",
        stock=30,
    ),
]


class Database:
    def __init__(
        self,
        uri: Optional[str] = None,
        db_name: Optional[str] = None,
        force_mock: bool = False,
        require_mongo: Optional[bool] = None,
    ):
        self.uri = uri or settings.MONGODB_URI
        self.db_name = db_name or settings.MONGODB_DB_NAME
        self.require_mongo = (
            require_mongo if require_mongo is not None else settings.REQUIRE_MONGODB
        )
        self.client = None
        self.db = None
        self.is_mock = force_mock
        self._init_connection()

    def _init_connection(self):
        if self.is_mock:
            self._log_banner(engine="MONGOMOCK (In-Memory Mock)", persistent=False)
            self.client = mongomock.MongoClient()
            self.db = self.client[self.db_name]
            return

        try:
            # Short timeout (1.5s) to verify live MongoDB reachability
            client = MongoClient(self.uri, serverSelectionTimeoutMS=1500)
            client.admin.command("ping")
            self.client = client
            self.db = self.client[self.db_name]
            self.is_mock = False
            self._log_banner(engine=f"MONGODB ({self.uri})", persistent=True)
        except (ConnectionFailure, ServerSelectionTimeoutError, Exception) as e:
            if self.require_mongo:
                error_msg = (
                    f"\n{'='*75}\n"
                    f"[CRITICAL PERSISTENCE ERROR]\n"
                    f"Failed to connect to required MongoDB at: {self.uri}\n"
                    f"Error: {e}\n\n"
                    f"Action Required:\n"
                    f"  1. Start MongoDB via Docker: run 'docker compose up -d'\n"
                    f"  2. Or provide a valid MONGODB_URI in your .env\n"
                    f"  (To bypass for unit test runs only, set REQUIRE_MONGODB=false)\n"
                    f"{'='*75}\n"
                )
                print(error_msg, file=sys.stderr)
                raise RuntimeError(error_msg) from e
            else:
                self.is_mock = True
                self._log_banner(
                    engine=f"MONGOMOCK (In-Memory Fallback - {e})",
                    persistent=False,
                    is_warning=True,
                )
                self.client = mongomock.MongoClient()
                self.db = self.client[self.db_name]

    def _log_banner(self, engine: str, persistent: bool, is_warning: bool = False):
        border = "=" * 70
        banner = (
            f"\n{border}\n"
            f" [MANDATEMCP PERSISTENCE LAYER]\n"
            f"  • Active Backend : {engine}\n"
            f"  • Database Name  : {self.db_name}\n"
            f"  • Persistent     : {'YES (Audit trail preserved across restarts)' if persistent else 'NO (Ephemeral memory only)'}\n"
            f"{border}"
        )
        if is_warning:
            logger.warning(banner)
        else:
            logger.info(banner)
        print(banner)

    @property
    def products_col(self):
        return self.db["products"]

    @property
    def carts_col(self):
        return self.db["carts"]

    @property
    def mandates_col(self):
        return self.db["mandates"]

    @property
    def audit_col(self):
        return self.db["audit_logs"]

    def seed_products(self, products: Optional[List[Product]] = None) -> int:
        """
        Seeds the product catalog with default inventory.
        """
        items_to_seed = products or SEED_PRODUCTS
        count = 0
        for p in items_to_seed:
            doc = p.model_dump()
            doc["price"] = str(p.price)
            # Upsert by product_id
            self.products_col.update_one(
                {"product_id": p.product_id},
                {"$set": doc},
                upsert=True,
            )
            count += 1
        return count

    # --- Product queries ---
    def list_products(self) -> List[Product]:
        cursor = self.products_col.find({})
        products = []
        for doc in cursor:
            doc.pop("_id", None)
            doc["price"] = Decimal(str(doc["price"]))
            products.append(Product(**doc))
        return products

    def get_product(self, product_id: str) -> Optional[Product]:
        doc = self.products_col.find_one({"product_id": product_id})
        if not doc:
            return None
        doc.pop("_id", None)
        doc["price"] = Decimal(str(doc["price"]))
        return Product(**doc)

    # --- Cart queries ---
    def create_cart(self, product_ids: List[str]) -> Cart:
        if not product_ids:
            raise ValueError("Cart must contain at least one product ID")

        total = Decimal("0.00")
        for pid in product_ids:
            prod = self.get_product(pid)
            if not prod:
                raise ValueError(f"Product '{pid}' not found in catalog")
            if prod.stock <= 0:
                raise ValueError(f"Product '{prod.name}' ({pid}) is out of stock")
            total += prod.price

        cart_id = f"cart_{uuid.uuid4().hex[:10]}"
        cart = Cart(
            cart_id=cart_id,
            product_ids=product_ids,
            total=total,
            currency="INR",
        )
        doc = cart.model_dump()
        doc["total"] = str(cart.total)
        doc["created_at"] = cart.created_at.isoformat()
        self.carts_col.insert_one(doc)
        return cart

    def get_cart(self, cart_id: str) -> Optional[Cart]:
        doc = self.carts_col.find_one({"cart_id": cart_id})
        if not doc:
            return None
        doc.pop("_id", None)
        doc["total"] = Decimal(str(doc["total"]))
        return Cart(**doc)

    # --- Mandate queries ---
    def save_mandate(self, mandate: Mandate) -> None:
        doc = mandate.model_dump()
        doc["spend_cap"] = str(mandate.spend_cap)
        doc["issued_at"] = mandate.issued_at.isoformat()
        doc["expires_at"] = mandate.expires_at.isoformat()
        self.mandates_col.update_one(
            {"mandate_id": mandate.mandate_id},
            {"$set": doc},
            upsert=True,
        )

    def get_mandate(self, mandate_id: str) -> Optional[Mandate]:
        doc = self.mandates_col.find_one({"mandate_id": mandate_id})
        if not doc:
            return None
        doc.pop("_id", None)
        doc["spend_cap"] = Decimal(str(doc["spend_cap"]))
        return Mandate(**doc)

    def update_mandate_status(
        self, mandate_id: str, status: MandateStatus, signature: Optional[str] = None
    ) -> bool:
        update_doc = {"status": status.value}
        if signature is not None:
            update_doc["signature"] = signature
        res = self.mandates_col.update_one({"mandate_id": mandate_id}, {"$set": update_doc})
        return res.modified_count > 0

    # --- Audit Log queries ---
    def log_audit(
        self,
        agent_id: str,
        action: AuditAction,
        reason: str,
        mandate_id: Optional[str] = None,
        amount: Optional[Decimal] = None,
    ) -> AuditEntry:
        entry = AuditEntry(
            entry_id=f"audit_{uuid.uuid4().hex[:12]}",
            agent_id=agent_id,
            action=action,
            mandate_id=mandate_id,
            amount=amount,
            reason=reason,
        )
        doc = entry.model_dump()
        if entry.amount is not None:
            doc["amount"] = str(entry.amount)
        doc["timestamp"] = entry.timestamp.isoformat()
        self.audit_col.insert_one(doc)
        return entry

    def get_audit_logs(
        self, limit: int = 50, action: Optional[str] = None, agent_id: Optional[str] = None
    ) -> List[AuditEntry]:
        query = {}
        if action:
            query["action"] = action
        if agent_id:
            query["agent_id"] = agent_id
        limit_int = int(limit) if limit is not None else 50
        cursor = self.audit_col.find(query).sort("timestamp", -1).limit(limit_int)
        entries = []
        for doc in cursor:
            doc.pop("_id", None)
            if doc.get("amount") is not None:
                doc["amount"] = Decimal(str(doc["amount"]))
            entries.append(AuditEntry(**doc))
        return entries


# Create database singleton instance with strict requirement default
# (Tests can pass force_mock=True or set REQUIRE_MONGODB=false)
db = Database()
