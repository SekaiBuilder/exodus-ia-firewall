
import pytest as _pytest


@_pytest.fixture(autouse=True)
def _clear_local_cache():
    """Local-model decision cache is process-global: isolate tests."""
    from exodus.transform.local_pass import CACHE
    CACHE.clear()
    yield
    CACHE.clear()
