import os
import tempfile

os.environ.setdefault("OPENAI_API_KEY", "sk-test-not-used")
os.environ["SIGNE_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "signe-test.db")
os.environ["SIGNE_ADMIN_TOKEN"] = "test-admin"
os.environ["WHATSAPP_VERIFY_TOKEN"] = "test-verify"

import pytest

from signe import db


@pytest.fixture(autouse=True)
def fresh_db():
    db.reset()
    yield
