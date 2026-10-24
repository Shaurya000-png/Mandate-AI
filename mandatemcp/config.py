import os
from decimal import Decimal
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


class Settings:
    def __init__(self):
        self.HMAC_SECRET: str = os.getenv(
            "MANDATE_HMAC_SECRET", "dev_default_mandate_hmac_secret_key_2026"
        )
        self.MERCHANT_ID: str = os.getenv(
            "MERCHANT_ID", "merchant_razorpay_store_01"
        )
        self.AUTO_APPROVE_THRESHOLD: Decimal = Decimal(
            os.getenv("MERCHANT_AUTO_APPROVE_THRESHOLD", "2000.00")
        )
        self.DEFAULT_MANDATE_TTL: int = int(
            os.getenv("DEFAULT_MANDATE_TTL_SECONDS", "3600")
        )
        self.MONGODB_URI: str = os.getenv(
            "MONGODB_URI", "mongodb://localhost:27017/"
        )
        self.MONGODB_DB_NAME: str = os.getenv("MONGODB_DB_NAME", "mandatemcp")
        
        # When True (default for production/demo), the server will fail-fast with a loud error
        # if MongoDB is not reachable, preventing accidental silent in-memory fallback.
        self.REQUIRE_MONGODB: bool = os.getenv("REQUIRE_MONGODB", "true").lower() in ("true", "1", "yes")
        
        self.RAZORPAY_KEY_ID: str = os.getenv("RAZORPAY_KEY_ID", "")
        self.RAZORPAY_KEY_SECRET: str = os.getenv("RAZORPAY_KEY_SECRET", "")
        
        self.ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
        self.ANTHROPIC_MODEL: str = os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-20241022")
        
        self.GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
        self.GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-flash-latest")


settings = Settings()
