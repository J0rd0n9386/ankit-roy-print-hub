"""Tests for SumatraPDF CLI options, multi-printer routing, and Win32 printer health checks."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from agent import printer


def test_sumatra_cli_flags_and_routing(tmp_path: Path) -> None:
    sumatra = tmp_path / "SumatraPDF.exe"
    pdf = tmp_path / "sample.pdf"
    sumatra.write_bytes(b"exe")
    pdf.write_bytes(b"%PDF-1.4")

    cmd = printer.build_sumatra_command(
        sumatra,
        pdf,
        copies=3,
        color_mode="color",
        custom_pages="1-2, 4",
        target_printer="Canon Color G3010",
        duplex_mode="duplexlong",
        paper_size="A3",
        orientation="landscape",
    )
    assert cmd == [
        str(sumatra),
        "-print-to",
        "Canon Color G3010",
        "-silent",
        "-print-settings",
        "1-2,4,color,duplexlong,paper=A3,landscape,3x",
        str(pdf),
    ]

    with pytest.raises(ValueError):
        printer.build_sumatra_print_settings(custom_pages="1;calc.exe")

    assert "paper=A7" in printer.build_sumatra_print_settings(paper_size="A7")

    assert (
        printer.select_printer_for_job(
            default_printer="Default",
            printer_bw="HP Laser",
            printer_color="Epson Color",
            printer_a3="Brother A3",
            color_mode="color",
            paper_size="A3",
        )
        == "Brother A3"
    )
    assert (
        printer.select_printer_for_job(
            default_printer="Default",
            printer_bw="HP Laser",
            printer_color="Epson Color",
            color_mode="bw",
            paper_size="A4",
        )
        == "HP Laser"
    )


def test_printer_health_check_detects_offline_and_paper_out() -> None:
    fake_rows = [
        {
            "Name": "HP LaserJet",
            "Default": True,
            "PrinterStatus": 3,
            "WorkOffline": True,
            "DetectedErrorState": 0,
        },
        {
            "Name": "Epson InkTank",
            "Default": False,
            "PrinterStatus": 3,
            "WorkOffline": False,
            "DetectedErrorState": 4,
        },
        {
            "Name": "Microsoft Print to PDF",
            "Default": False,
            "PrinterStatus": 3,
            "WorkOffline": False,
            "DetectedErrorState": 0,
        },
    ]
    with patch("agent.printer._query_win32_printers", return_value=fake_rows), patch("sys.platform", "win32"):
        h1 = printer.check_printer_health("HP LaserJet")
        assert h1.is_ready is False and "Offline" in h1.reason

        h2 = printer.check_printer_health("Epson InkTank")
        assert h2.is_ready is False and "paper" in h2.reason.lower()

        h3 = printer.check_printer_health("Microsoft Print to PDF")
        assert h3.is_ready is False and "Virtual" in h3.reason


def test_real_windows_microsoft_print_to_pdf_present() -> None:
    printers = printer.get_installed_printers()
    assert printer.DEFAULT_PRINTER_LABEL in printers
    assert "Microsoft Print to PDF" in printers
    health = printer.check_printer_health("Microsoft Print to PDF")
    assert health.is_ready is False


def test_auto_selection_only_for_single_ready_physical_printer() -> None:
    virtual = {"name": "Microsoft Print to PDF", "isReady": True, "isVirtual": True}
    laser = {"name": "HP LaserJet", "isReady": True, "isVirtual": False}
    color = {"name": "Epson Color", "isReady": True, "isVirtual": False}
    assert printer.auto_select_printer([virtual]) is None
    assert printer.auto_select_printer([virtual, laser]) == "HP LaserJet"
    assert printer.auto_select_printer([laser, color]) is None
    assert printer.auto_select_printer([laser, {**color, "isReady": False}]) == "HP LaserJet"


def test_discovery_reports_missing_default_without_guessing() -> None:
    rows = [{"Name": "Microsoft Print to PDF", "DriverName": "Microsoft Print To PDF", "Default": False,
             "PrinterStatus": 3, "WorkOffline": False, "DetectedErrorState": 0}]
    with patch("agent.printer._query_win32_printers", return_value=rows), patch("sys.platform", "win32"):
        details = printer.discover_printers()
        assert details[0]["isVirtual"] is True
        assert printer.check_printer_health(printer.DEFAULT_PRINTER_LABEL).is_ready is False
