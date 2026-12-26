"""These tests install packages from PyPI. They cost nothing and need no API key.

They run only when DEP_DOCTOR_TESTS_USE_NETWORK=true is set (in the environment or .env).
"""

from __future__ import annotations

import pytest

from dep_doctor.config import Settings
from tests.integration.conftest import harness

__all__ = ["harness"]


@pytest.fixture(scope="session")
def network_settings() -> Settings:
    settings = Settings()
    if not settings.tests_use_network:
        pytest.skip("network tests are off (set DEP_DOCTOR_TESTS_USE_NETWORK=true)")
    return settings
