import os
import pytest

# Ensure automated test suite runs hermetically in any environment
os.environ["REQUIRE_MONGODB"] = "false"
os.environ["MANDATE_HMAC_SECRET"] = "test_pytest_hmac_secret_key_12345"
os.environ["MERCHANT_AUTO_APPROVE_THRESHOLD"] = "2000.00"
os.environ["GEMINI_API_KEY"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""
