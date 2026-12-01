"""Tests for DPAPI secret protection, config validation, path confinement, and Azad->Ankit migration."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from agent.config import ConfigStore, validate_rate
from agent.migrate import migrate_legacy_data
from agent.paths import resolve_paths
from agent.security import (
    ensure_path_within,
    get_machine_fingerprint,
    protect_secret,
    unprotect_secret,
)


def test_dpapi_and_config_never_store_plaintext_secrets(tmp_path: Path) -> None:
    secret_val = "agt_SuperSecretToken_MixedCase_99"
    enc = protect_secret(secret_val)
    assert enc != secret_val
    assert unprotect_secret(enc) == secret_val

    cfg_path = tmp_path / "config.json"
    store = ConfigStore(cfg_path)
    store.update(
        {
            "SHOP_ID": "ARP-1001",
            "AGENT_TOKEN": secret_val,
            "RAZORPAY_KEY_SECRET": "should_never_be_stored",
            "RATE_BW": 1.5,
            "RATE_COLOR": 7.25,
            "UPI_ID": "shop@okaxis",
        }
    )

    raw_disk = cfg_path.read_text(encoding="utf-8")
    assert secret_val not in raw_disk
    assert "RAZORPAY_KEY_SECRET" not in raw_disk
    assert "should_never_be_stored" not in raw_disk
    assert store.get_agent_token() == secret_val

    pub = store.to_public_dict()
    assert pub["hasToken"] is True
    assert "agentToken" not in pub
    assert "rzpSecret" not in pub
    assert pub["rateBw"] == 1.5
    assert pub["upiId"] == "shop@okaxis"


def test_rate_validation_bounds() -> None:
    assert validate_rate("1.555", 5.0) == 1.56
    assert validate_rate(0, 5.0) == 0.0
    assert validate_rate(1000, 5.0) == 1000.0
    with pytest.raises(ValueError):
        validate_rate(-0.01, 5.0)
    with pytest.raises(ValueError):
        validate_rate(1000.01, 5.0)


def test_legacy_azad_migration_preserves_history_and_drops_rzp_secret(tmp_path: Path) -> None:
    paths = resolve_paths(local_app_data=tmp_path, bundle_dir=tmp_path)
    legacy = paths.legacy_data_dir
    (legacy / "daily_prints").mkdir(parents=True)
    (legacy / "daily_prints" / "ORD1.pdf").write_bytes(b"%PDF-1.4 sample")

    # Legacy SQLite DB
    conn = sqlite3.connect(str(legacy / "local_history.db"))
    conn.execute("CREATE TABLE print_history (id INTEGER PRIMARY KEY, order_id TEXT, filename TEXT)")
    conn.execute("INSERT INTO print_history (order_id, filename) VALUES ('101', 'notes.pdf')")
    conn.commit()
    conn.close()

    # Legacy plaintext config.json
    (legacy / "config.json").write_text(
        json.dumps(
            {
                "SHOP_ID": "AZAD-77",
                "AGENT_TOKEN": "legacyTokenCase",
                "SHOP_NAME": "Sharma Xerox",
                "RATE_BW": 2,
                "RATE_COLOR": 10,
                "RAZORPAY_KEY_SECRET": "leak_me_not",
            }
        ),
        encoding="utf-8",
    )

    res = migrate_legacy_data(paths)
    assert res["migrated"] is True
    assert res["dbCopied"] is True
    assert res["configMigrated"] is True
    assert res["filesCopied"] == 1
    assert (paths.daily_prints_dir / "ORD1.pdf").is_file()

    migrated_store = ConfigStore(paths.config_file)
    assert migrated_store.get("SHOP_ID") == "AZAD-77"
    assert migrated_store.get_agent_token() == "legacyTokenCase"
    assert "leak_me_not" not in paths.config_file.read_text(encoding="utf-8")

    conn2 = sqlite3.connect(str(paths.db_path))
    row = conn2.execute("SELECT order_id, filename FROM print_history").fetchone()
    conn2.close()
    assert row == ("101", "notes.pdf")

    # Second run is a no-op
    res2 = migrate_legacy_data(paths)
    assert res2["migrated"] is False


def test_machine_fingerprint_and_path_confinement(tmp_path: Path) -> None:
    fp1 = get_machine_fingerprint(tmp_path / ".device_id")
    fp2 = get_machine_fingerprint(tmp_path / ".device_id")
    assert fp1.startswith("PC-")
    assert fp1 != "PC-MAIN-NODE"
    assert fp1 == fp2

    allowed = tmp_path / "daily_prints"
    allowed.mkdir()
    good = allowed / "doc.pdf"
    good.write_bytes(b"ok")
    assert ensure_path_within(allowed, good) == good.resolve()

    outside = tmp_path / "secret.txt"
    outside.write_text("nope", encoding="utf-8")
    with pytest.raises(ValueError):
        ensure_path_within(allowed, outside)
