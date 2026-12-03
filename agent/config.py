"""Thread-safe, DPAPI-backed configuration store for Ankit Roy Print Agent."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from agent import DEFAULT_SERVER_URL
from agent.security import protect_secret, unprotect_secret

_ALLOWED_RATE_MIN = Decimal("0")
_ALLOWED_RATE_MAX = Decimal("1000")


def validate_rate(value: Any, default: float) -> float:
    """Validate rate within [0, 1000] rounded to at most 2 decimal places."""
    if value is None or value == "":
        return default
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid rate value: {value}") from exc
    if not dec.is_finite() or dec < _ALLOWED_RATE_MIN or dec > _ALLOWED_RATE_MAX:
        raise ValueError(f"Rate must be between {_ALLOWED_RATE_MIN} and {_ALLOWED_RATE_MAX}")
    return float(dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


class ConfigStore:
    """Atomic JSON configuration store keeping secrets DPAPI-encrypted on disk."""

    def __init__(self, config_file: Path) -> None:
        self._path = config_file
        self._lock = threading.RLock()
        self._data: dict[str, Any] = self._defaults()
        self.reload()

    @staticmethod
    def _defaults() -> dict[str, Any]:
        return {
            "SERVER_URL": os.environ.get("ARP_SERVER_URL", DEFAULT_SERVER_URL).rstrip("/"),
            "SHOP_ID": "",
            "AGENT_TOKEN_ENC": "",
            "SHOP_NAME": "",
            "PHONE": "",
            "CITY": "",
            "UPI_ID": "",
            "UPI_NAME": "",
            "RATE_BW": 5.0,
            "RATE_COLOR": 10.0,
            "DUPLEX_DISCOUNT": 0.0,
            "A3_MULTIPLIER": 2.0,
            "SELECTED_PRINTER": "Windows Default Printer",
            "PRINTER_BW": "",
            "PRINTER_COLOR": "",
            "PRINTER_A3": "",
            "SOUND_ENABLED": True,
            "MINIMIZE_TO_TRAY": True,
            "THEME": "dark",
            "LANG": "en",
        }

    def reload(self) -> None:
        """Load configuration from disk, removing any legacy plaintext Razorpay secrets."""
        with self._lock:
            merged = self._defaults()
            needs_resave = False
            if self._path.is_file():
                try:
                    raw = json.loads(self._path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        if "RAZORPAY_KEY_SECRET" in raw or "RAZORPAY_KEY_ID" in raw:
                            needs_resave = True
                        raw.pop("RAZORPAY_KEY_SECRET", None)
                        raw.pop("RAZORPAY_KEY_ID", None)
                        legacy_plain_token = raw.pop("AGENT_TOKEN", None)
                        for key, val in raw.items():
                            if key in merged:
                                merged[key] = val
                        if legacy_plain_token:
                            needs_resave = True
                            if not merged.get("AGENT_TOKEN_ENC"):
                                merged["AGENT_TOKEN_ENC"] = protect_secret(str(legacy_plain_token).strip())
                except Exception:
                    pass
            env_server_url = os.environ.get("ARP_SERVER_URL", "").strip()
            if env_server_url:
                merged["SERVER_URL"] = env_server_url.rstrip("/")
            self._data = merged
            if needs_resave:
                self._save_locked()

    def _save_locked(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self._data, indent=2, ensure_ascii=False)
        fd, tmp_name = tempfile.mkstemp(prefix=".cfg_", suffix=".tmp", dir=str(self._path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp_name, self._path)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.remove(tmp_name)
                except OSError:
                    pass

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(key, default)

    def get_agent_token(self) -> str:
        """Decrypt and return the stored agent token (never exposed to WebView JS)."""
        with self._lock:
            return unprotect_secret(str(self._data.get("AGENT_TOKEN_ENC", ""))).strip()

    def set_agent_token(self, token: str, save: bool = True) -> None:
        with self._lock:
            clean = token.strip()
            self._data["AGENT_TOKEN_ENC"] = protect_secret(clean) if clean else ""
            if save:
                self._save_locked()

    def update(self, updates: dict[str, Any], save: bool = True) -> None:
        with self._lock:
            for key, val in updates.items():
                if key == "AGENT_TOKEN":
                    clean = str(val or "").strip()
                    self._data["AGENT_TOKEN_ENC"] = protect_secret(clean) if clean else ""
                elif key in {"RAZORPAY_KEY_SECRET", "RAZORPAY_KEY_ID"}:
                    continue
                elif key in self._data:
                    self._data[key] = val
            if save:
                self._save_locked()

    def to_public_dict(self) -> dict[str, Any]:
        """Return safe UI config without raw secrets or encrypted blobs."""
        with self._lock:
            token_present = bool(self.get_agent_token())
            return {
                "serverUrl": self._data["SERVER_URL"],
                "shopId": self._data["SHOP_ID"],
                "hasToken": token_present,
                "shopName": self._data["SHOP_NAME"],
                "phone": self._data["PHONE"],
                "city": self._data["CITY"],
                "upiId": self._data["UPI_ID"],
                "upiName": self._data["UPI_NAME"],
                "rateBw": self._data["RATE_BW"],
                "rateColor": self._data["RATE_COLOR"],
                "duplexDiscount": self._data["DUPLEX_DISCOUNT"],
                "a3Multiplier": self._data["A3_MULTIPLIER"],
                "selectedPrinter": self._data["SELECTED_PRINTER"],
                "printerBw": self._data["PRINTER_BW"],
                "printerColor": self._data["PRINTER_COLOR"],
                "printerA3": self._data["PRINTER_A3"],
                "soundEnabled": bool(self._data["SOUND_ENABLED"]),
                "minimizeToTray": bool(self._data["MINIMIZE_TO_TRAY"]),
                "theme": self._data["THEME"],
                "lang": self._data["LANG"],
            }
