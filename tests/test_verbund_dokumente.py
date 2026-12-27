"""Dienst verbund_dokumente (ab 1.14.0): Bereich je Dokument, keine Beträge – erfundene Daten."""

from custom_components.pebs_gehaltsabrechnungen import logik

ERG = {
    "zeilen": [{"ag": "musterfirma", "monat": "2026-03", "dokumente": [{"id": 5, "werte": {"netto": 1234.5}}]}],
    "ohne_monat": [{"id": 6}],
    "lstb": [{"id": 7, "jahr": 2025, "ag": "musterfirma", "werte": {"brutto": 4321.0}}],
    "sv": [{"id": "8:0", "von": "2025-01-01", "bis": "2025-12-31", "grund_name": "Jahresmeldung", "name": "Musterfirma",
            "entgelt": 4321, "dokumente": [{"id": 8}, {"id": 9}]}],
}


def test_bereiche_ohne_betraege():
    t = {x["bezug"]: x for x in logik.dokument_orte(ERG, [f"paperless:{n}" for n in range(5, 11)] + ["dokument:d1"])}
    assert t["paperless:5"]["titel"].startswith("Gehaltsabrechnungen · ") and "2026" in t["paperless:5"]["titel"]
    assert t["paperless:5"]["link"]["parameter"] == {"pebs_gehalt": "2026-03"}
    assert "nicht erkannt" in t["paperless:6"]["titel"]
    assert t["paperless:7"]["titel"] == "Lohnsteuerbescheinigungen · 2025"
    assert t["paperless:7"]["link"]["parameter"] == {"pebs_gehalt": "lstb-7"}
    assert t["paperless:8"]["titel"] == t["paperless:9"]["titel"] == "Meldungen zur Sozialversicherung · 2025 · Jahresmeldung"
    assert "paperless:10" not in t and len(t) == 5
    assert not any(w in str(t) for w in ("4321", "1234", "usterfirma"))
    assert logik.dokument_orte(ERG, None) == [] and logik.dokument_orte({}, ["paperless:5"]) == []
