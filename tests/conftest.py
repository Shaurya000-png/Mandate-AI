import os
import pytest

# Ensure tests can run in any environment with isolated test DB
os.environ["REQUIRE_MONGODB"] = "false"
os.environ["MANDATE_HMAC_SECRET"] = "test_pytest_hmac_secret_key_12345"
os.environ["MERCHANT_AUTO_APPROVE_THRESHOLD"] = "2000.00"
