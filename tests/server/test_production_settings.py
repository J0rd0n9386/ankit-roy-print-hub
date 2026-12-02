"""Production payment configuration must support UPI-only shops safely."""

import pytest

from server.config import load_settings


@pytest.fixture
def production_env(monkeypatch):
    for key in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("BASE_URL", "https://print.example.com")
    monkeypatch.setenv("SECRET_KEY", "a" * 48)
    monkeypatch.setenv("ADMIN_MOBILE", "8578819439")
    monkeypatch.setenv("ADMIN_PASSWORD", "example-unique-admin-password")


def test_upi_only_production_starts_without_razorpay(production_env):
    settings = load_settings()
    assert settings.razorpay_key_id == ""
    assert settings.razorpay_key_secret == ""
    assert settings.razorpay_webhook_secret == ""


@pytest.mark.parametrize(
    "key_id,key_secret,webhook_secret",
    [
        ("rzp_test_123", "secret", "webhook"),
        ("rzp_live_123", "secret", ""),
        ("", "secret", "webhook"),
    ],
)
def test_partial_or_test_razorpay_rejected(
    production_env, monkeypatch, key_id, key_secret, webhook_secret
):
    monkeypatch.setenv("RAZORPAY_KEY_ID", key_id)
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", key_secret)
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", webhook_secret)
    with pytest.raises(RuntimeError, match="Production Razorpay"):
        load_settings()


def test_complete_live_razorpay_accepted(production_env, monkeypatch):
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_live_123")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "secret")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "webhook")
    assert load_settings().razorpay_key_id == "rzp_live_123"
