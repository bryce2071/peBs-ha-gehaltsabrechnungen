"""Gemeinsame Hilfen: Attrappen laden, erfundene Dokumente aus Paperless und Buchungen.

Alle Namen, Beträge und Buchungen sind frei erfunden (Musterfirma, Musterstadt) – das Repo ist öffentlich.
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ha_attrappe  # noqa: E402

ha_attrappe.installieren()

PAKET = Path(__file__).resolve().parents[1] / "custom_components" / "pebs_gehaltsabrechnungen"


def abrechnung(pid: int, monat: str, *, ag: str = "Musterfirma GmbH", brutto: float = 4000.0, netto: float = 2700.0,
               auszahlung: float | None = None, art: str = "regulaer", quelle: str = "text",
               jahr: dict[str, float] | None = None, hinzugefuegt: str = "", **mehr: float) -> dict[str, Any]:
    """Gelesene Abrechnung, wie sie der Kern aus Paperless und lesen.abrechnung_lesen zusammensetzt."""
    werte = {"brutto": brutto, "steuer_brutto": brutto, "lohnsteuer": round(brutto * 0.12, 2),
             "soli": 0.0, "kirchensteuer": round(brutto * 0.01, 2), "kv": round(brutto * 0.0855, 2),
             "rv": round(brutto * 0.093, 2), "av": round(brutto * 0.013, 2), "pv": round(brutto * 0.018, 2),
             "netto": netto, "auszahlung": netto if auszahlung is None else auszahlung, **mehr}
    return {"id": pid, "titel": f"Gehaltsabrechnung {monat}", "datum": f"{monat}-28", "korrespondent": ag,
            "typ": "Gehaltsabrechnung", "doc_art": "abrechnung", "hinzugefuegt": hinzugefuegt or f"{monat}-28",
            "url": f"http://paperless.invalid/documents/{pid}/details", "monat": monat, "monat_quelle": quelle,
            "werte": werte, "jahr": jahr or {}, "quelle": {k: "zeile" for k in werte}, "art": art, "leer": False}


def bescheinigung(pid: int, jahr: int, werte: dict[str, float], ag: str = "Musterfirma GmbH") -> dict[str, Any]:
    return {"id": pid, "titel": f"Lohnsteuerbescheinigung {jahr}", "datum": f"{jahr + 1}-02-10", "korrespondent": ag,
            "typ": "Lohnsteuerbescheinigung", "doc_art": "lstb", "hinzugefuegt": f"{jahr + 1}-02-12",
            "url": f"http://paperless.invalid/documents/{pid}/details", "jahr": jahr, "jahr_quelle": "text",
            "werte": werte, "leer": False}


def gutschrift(bid: str, datum: str, betrag: float, gegen: str = "MUSTERFIRMA GMBH") -> dict[str, Any]:
    return {"id": bid, "datum": datum, "betrag": betrag, "gegenpartei": gegen, "zweck": "LOHN/GEHALT",
            "kategorie": "Einnahmen", "konto": "Girokonto"}


@pytest.fixture
def hass() -> ha_attrappe.FakeHass:
    ha_attrappe._SIGNALE.clear()
    return ha_attrappe.FakeHass()
