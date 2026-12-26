from __future__ import annotations

from dep_doctor.keys import ApiKeyProvider, SettingsKeyProvider, StaticKeyProvider
from tests.fakes import FAKE_KEY, make_settings


def test_settings_provider_returns_settings_key() -> None:
    provider: ApiKeyProvider = SettingsKeyProvider(
        make_settings(ANTHROPIC_API_KEY="sk-FAKEFAKEFAKE")
    )
    key = provider.api_key()
    assert key is not None and key.get_secret_value() == "sk-FAKEFAKEFAKE"


def test_settings_provider_without_key() -> None:
    assert SettingsKeyProvider(make_settings()).api_key() is None


def test_static_provider() -> None:
    provider: ApiKeyProvider = StaticKeyProvider(FAKE_KEY)
    assert provider.api_key() == FAKE_KEY


class VaultProvider:
    """A custom provider only needs an api_key() method: no base class."""

    def api_key(self):
        return FAKE_KEY


def test_any_object_with_api_key_is_a_provider() -> None:
    provider: ApiKeyProvider = VaultProvider()
    assert provider.api_key() == FAKE_KEY
