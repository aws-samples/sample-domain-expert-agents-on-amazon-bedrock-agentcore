"""The host's test fixtures: a pool stand-in (host_keys.Pool)."""

import pytest
from host_keys import Pool


@pytest.fixture
def pool():
    return Pool()
