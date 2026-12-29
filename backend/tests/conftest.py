import os
import tempfile

import pytest

# Ensure importing app.db.session during test collection never tries to mkdir /data on non-root hosts (e.g. GitHub Actions)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="tracktv-pytest-"))
# Allow existing test suites to exercise seeded admin login unless overridden per-test
if not os.environ.get("ADMIN_INITIAL_PASSWORD"):
    os.environ["ADMIN_INITIAL_PASSWORD"] = "tracktv"


@pytest.fixture(autouse=True)
def _reset_user_cache_between_tests():
    from app.services.user_cache import clear_all_user_cache

    clear_all_user_cache()
    yield
    clear_all_user_cache()
