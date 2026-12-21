"""Live tests call the real Claude API and cost money.

They run only when DEP_DOCTOR_TESTS_USE_LIVE_API=true is set (in the environment or
.env). This file builds the one real Settings() that tests use.
"""

from __future__ import annotations

import pytest

from dep_doctor.config import Settings


@pytest.fixture(scope="session")
def live_settings() -> Settings:
    settings = Settings()
    if not settings.tests_use_live_api:
        pytest.skip("live tests are off (set DEP_DOCTOR_TESTS_USE_LIVE_API=true)")
    return settings
