"""Tests for Super Admin email auth, /superadmin/ UI, weekly auto codes, and Cyberzone 1-month bootstrap."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from server.app import create_app
from server.config import ServerSettings
from server.db import _PG_SCHEMA_SQL
from server.services.weekly_codes import ensure_weekly_free_code


def test_superadmin_email_login_and_page_routes(
    test_settings: ServerSettings, tmp_path: Path
) -> None:
    cfg = replace(
        test_settings,
        database_path=tmp_path / "sa_email.db",
        admin_email="owner@example.com",
        admin_mobile="admin:owner@example.com",
        admin_password="SuperAdminSample!1",
    )
    app = create_app(cfg)
    with TestClient(app) as c:
        for route in ("/superadmin/", "/superadmin.html", "/admin/", "/admin.html"):
            page = c.get(route)
            assert page.status_code == 200, route

        bad = c.post(
            "/api/admin/login",
            json={"identifier": "owner@example.com", "password": "wrong-password"},
        )
        assert bad.status_code == 401

        ok = c.post(
            "/api/admin/login",
            json={"identifier": "Owner@Example.COM", "password": "SuperAdminSample!1"},
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["user"]["email"] == "owner@example.com"
        assert body["user"]["role"] == "ADMIN"

        me = c.get("/api/auth/me", headers={"Authorization": f"Bearer {body['token']}"})
        assert me.status_code == 200
        assert me.json()["user"]["email"] == "owner@example.com"


def test_bootstrap_cyberzone_one_month_free_without_payment(
    test_settings: ServerSettings, tmp_path: Path
) -> None:
    cfg = replace(
        test_settings,
        database_path=tmp_path / "cyberzone_boot.db",
        bootstrap_shop_name="cyberzone",
        bootstrap_shop_owner="Cyberzone Owner",
        bootstrap_shop_mobile="8578819439",
        bootstrap_shop_password="SampleShopPass!1",
        bootstrap_shop_free_days=30,
    )
    app = create_app(cfg)
    with TestClient(app) as c:
        shop_login = c.post(
            "/api/shop/login",
            json={"phone": "8578819439", "password": "SampleShopPass!1"},
        )
        assert shop_login.status_code == 200
        shop = shop_login.json()["shop"]
        assert shop["shopName"] == "cyberzone"
        expires_dt = datetime.fromisoformat(shop["expires_at"])
        remaining_days = (expires_dt - datetime.now(UTC)).days
        assert 28 <= remaining_days <= 31

        pub = c.get("/api/public/shops/cyberzone")
        assert pub.status_code == 200
        assert pub.json()["shop"]["shopName"] == "cyberzone"


def test_admin_migration_frees_cyberzone_mobile_when_email_enabled(
    test_settings: ServerSettings, tmp_path: Path
) -> None:
    db_file = tmp_path / "migrate_admin.db"
    old_cfg = replace(
        test_settings,
        database_path=db_file,
        admin_mobile="8578819439",
        admin_password="OldAdminPassword!1",
    )
    with TestClient(create_app(old_cfg)):
        pass

    new_cfg = replace(
        test_settings,
        database_path=db_file,
        admin_email="owner@example.com",
        admin_mobile="admin:owner@example.com",
        admin_password="NewAdminPassword!1",
        bootstrap_shop_name="cyberzone",
        bootstrap_shop_owner="Ravi",
        bootstrap_shop_mobile="8578819439",
        bootstrap_shop_password="SampleShopPass!1",
        bootstrap_shop_free_days=30,
    )
    with TestClient(create_app(new_cfg)) as c:
        adm = c.post(
            "/api/admin/login",
            json={"identifier": "owner@example.com", "password": "NewAdminPassword!1"},
        )
        assert adm.status_code == 200
        shop = c.post(
            "/api/shop/login",
            json={"phone": "8578819439", "password": "SampleShopPass!1"},
        )
        assert shop.status_code == 200
        assert shop.json()["shop"]["shopName"] == "cyberzone"


def test_weekly_free_code_generation_redemption_and_rotation(
    client: TestClient, test_settings: ServerSettings
) -> None:
    assert "email TEXT" in _PG_SCHEMA_SQL
    assert "week_key TEXT" in _PG_SCHEMA_SQL
    assert "is_auto_weekly INTEGER" in _PG_SCHEMA_SQL

    # Unauthenticated callers cannot read or rotate weekly codes
    assert client.get("/api/admin/weekly-code").status_code == 401
    assert client.post("/api/admin/weekly-code/rotate").status_code == 401

    adm = client.post(
        "/api/admin/login",
        json={"phone": test_settings.admin_mobile, "password": test_settings.admin_password},
    )
    assert adm.status_code == 200
    adm_headers = {"Authorization": f"Bearer {adm.json()['token']}"}

    wk1 = client.get("/api/admin/weekly-code", headers=adm_headers)
    assert wk1.status_code == 200
    wk_data = wk1.json()["weeklyCode"]
    assert wk_data["code"].startswith("SA-W")
    assert wk_data["grantDays"] == 30
    assert wk_data["isRedeemed"] is False

    # Same week returns exact same code idempotently
    wk2 = client.get("/api/admin/weekly-code", headers=adm_headers).json()["weeklyCode"]
    assert wk2["code"] == wk_data["code"]
    assert wk2["weekKey"] == wk_data["weekKey"]

    # Register a new shop (locked until paid or code redeemed) and redeem this week's code
    shop_creds = {"mobile": "9811122233", "password": "OwnerTestPass!1"}
    reg = client.post(
        "/api/register-shop",
        json={**shop_creds, "shopName": "Patna Digital", "ownerName": "Anurag"},
    )
    assert reg.status_code == 200
    assert client.post("/api/shop/login", json={"phone": shop_creds["mobile"], "password": shop_creds["password"]}).status_code == 402

    redeem = client.post("/api/membership/redeem", json={**shop_creds, "code": wk_data["code"]})
    assert redeem.status_code == 200
    assert "30 days" in redeem.json()["message"]
    new_exp = datetime.fromisoformat(redeem.json()["expiresAt"])
    assert 28 <= (new_exp - datetime.now(UTC)).days <= 31

    # Single-use enforced; Super Admin dashboard reflects shop owner redemption
    assert client.post("/api/membership/redeem", json={**shop_creds, "code": wk_data["code"]}).status_code == 400
    wk_after = client.get("/api/admin/weekly-code", headers=adm_headers).json()["weeklyCode"]
    assert wk_after["isRedeemed"] is True
    assert wk_after["redeemedShopName"] == "Patna Digital"

    # Manual rotation mid-week issues a fresh active 30-day code
    rotated = client.post("/api/admin/weekly-code/rotate", headers=adm_headers).json()["weeklyCode"]
    assert rotated["code"] != wk_data["code"]
    assert rotated["isRedeemed"] is False
    assert rotated["grantDays"] == 30

    # Advancing into next week automatically generates a new weekKey code
    db = client.app.state.db
    next_week = ensure_weekly_free_code(
        db,
        secret_key=test_settings.secret_key,
        grant_days=30,
        now_utc=datetime.now(UTC) + timedelta(days=7),
    )
    assert next_week["weekKey"] != rotated["weekKey"]
    assert next_week["code"] != rotated["code"]
    assert next_week["grantDays"] == 30
