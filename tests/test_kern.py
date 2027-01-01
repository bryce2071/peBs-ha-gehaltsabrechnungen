"""Ablauf in (nachgebildetem) Home Assistant: Einrichten, Paperless lesen, Konto, Dienste, Rechte, Diagnose."""

from __future__ import annotations

import asyncio
import types
from typing import Any

import beispiele as b
import ha_attrappe
import pytest
from conftest import gutschrift

from custom_components import pebs_gehaltsabrechnungen as paket
from custom_components.pebs_gehaltsabrechnungen import config_flow, quellen, sensor
from custom_components.pebs_gehaltsabrechnungen.const import DOMAIN, KARTE_URL, NEU_LESEN_JE_LAUF

AG_NAME = "Musterfirma GmbH"


def _meta(pid: int, titel: str, art: str = "abrechnung", geaendert: str = "2026-01-30T10:00:00+01:00",
          datum: str = "2026-01-28", typ: str = "Gehaltsabrechnung") -> dict[str, Any]:
    return {"id": pid, "titel": titel, "datum": datum, "geaendert": geaendert, "hinzugefuegt": datum,
            "korrespondent": AG_NAME, "typ": typ, "doc_art": art, "url": f"http://p.invalid/documents/{pid}/details"}


class Paperless:
    """Nachgebildetes Paperless: Liste und Texte."""

    def __init__(self) -> None:
        self.docs = {1: _meta(1, "Abrechnung Januar"), 2: _meta(2, "Gehaltsabrechnung", datum="2026-02-27"),
                     3: _meta(3, "Lohnsteuerbescheinigung", art="lstb", typ="Lohnsteuerbescheinigung",
                              datum="2026-02-10")}
        self.texte = {1: b.SPALTEN_JANUAR, 2: b.LISTE_FEBRUAR, 3: b.LSTB_2025}
        self.gelesen: list[int] = []

    def einbauen(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(quellen, "paperless_zugang", lambda hass: {"url": "http://p.invalid", "token": "t",
                                                                       "ssl": True})

        async def dokumente(hass: Any, zugang: Any, typen: Any, typen_lstb: Any) -> dict[str, Any]:
            return {"dokumente": [dict(d) for d in self.docs.values()], "vollstaendig": True,
                    "typen": [{"name": "Gehaltsabrechnung", "art": "abrechnung", "anzahl": 2}]}

        async def text(hass: Any, zugang: Any, pid: int) -> str:
            self.gelesen.append(pid)
            return self.texte.get(pid, "")

        monkeypatch.setattr(quellen, "paperless_dokumente", dokumente)
        monkeypatch.setattr(quellen, "paperless_text", text)


def _konto_anmelden(hass: Any) -> None:
    def buchungen(call: Any) -> dict[str, Any]:
        d = call.data
        assert d["richtung"] == "ein"
        if d.get("kategorie"):
            assert d["kategorie"] == "Einnahmen/Lohn / Gehalt"
            return {"buchungen": [gutschrift("g9", "2026-03-27", 1200.0, "Beispiel Ausbildung GmbH")], "seiten": 1}
        assert d["suche"] == "Musterfirma"
        return {"buchungen": [gutschrift("g1", "2026-01-29", 2578.22), gutschrift("g2", "2026-02-27", 2600.00)],
                "seiten": 1}

    def daten(call: Any) -> dict[str, Any]:
        return {"kategorien_namen": ["Einnahmen/Kindergeld", "Einnahmen/Lohn / Gehalt", "Lebensmittel/Supermarkt"]}

    hass.services.async_register("pebs_kontoauszuege", "buchungen", buchungen)
    hass.services.async_register("pebs_kontoauszuege", "daten", daten)


async def _einrichten(hass: Any) -> Any:
    assert await paket.async_setup(hass, {})
    entry = ha_attrappe.ConfigEntry(hass)
    hass.config_entries.eintraege[DOMAIN] = [entry]
    assert await paket.async_setup_entry(hass, entry)
    return entry


async def _dienst(hass: Any, name: str, daten: dict[str, Any] | None = None, benutzer: str | None = None) -> Any:
    return await hass.services.async_call(DOMAIN, name, daten or {}, blocking=True, return_response=True,
                                          benutzer=benutzer)


def test_einrichten_lesen_dienste(hass: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    pl = Paperless()
    pl.einbauen(monkeypatch)
    _konto_anmelden(hass)

    async def ablauf() -> None:
        entry = await _einrichten(hass)
        kern = entry.runtime_data
        assert KARTE_URL in hass.extra_js
        erg = await _dienst(hass, "aktualisieren")
        assert erg["ok"], erg
        assert sorted(pl.gelesen) == [1, 2, 3]
        d = await _dienst(hass, "daten")
        assert d["paperless"]["abrechnungen"] == 2 and d["paperless"]["bescheinigungen"] == 1
        jan = next(z for z in d["zeilen"] if z["monat"] == "2026-01")
        assert jan["status"] == "da" and jan["werte"]["auszahlung"] == 2578.22
        assert jan["konto"]["status"] == "ok"
        assert d["fremde"] == [{"name": "Beispiel Ausbildung GmbH", "anzahl": 1, "erste": "2026-03",
                                "letzte": "2026-03"}]
        feb = next(z for z in d["zeilen"] if z["monat"] == "2026-02")
        assert feb["konto"]["status"] == "abweichung" and feb["konto"]["diff"] == round(2600 - 2654.66, 2)
        lv = d["summen"]["musterfirma"]["2025"]["lstb"]
        assert lv["status"] == "nur_bescheinigung" and lv["vergleich"][0]["bescheinigung"] == 55080.0
        # Nichts geändert → nichts neu gelesen; geändert → nur dieses
        pl.gelesen.clear()
        await _dienst(hass, "aktualisieren")
        assert pl.gelesen == []
        pl.docs[2]["geaendert"] = "2026-03-01T08:00:00+01:00"
        await _dienst(hass, "aktualisieren")
        assert pl.gelesen == [2]
        # In Paperless gelöscht → fällt heraus
        del pl.docs[3]
        await _dienst(hass, "aktualisieren")
        assert "3" not in kern.sp["gelesen"]
        # Korrektur von Hand und zurück
        r = await _dienst(hass, "korrektur", {"paperless_id": 1, "werte": {"brutto": "4.600,00"}})
        assert r["ok"]
        d = await _dienst(hass, "daten")
        assert next(z for z in d["zeilen"] if z["monat"] == "2026-01")["werte"]["brutto"] == 4600.0
        assert (await _dienst(hass, "korrektur", {"paperless_id": 1, "zuruecksetzen": True}))["ok"]
        # Entscheidungen im Assistenten
        offen = await _dienst(hass, "assistent_offen", {"mit_verworfen": True})
        assert offen["ok"] and [g["key"] for g in offen["gruppen"]] == ["fehlt", "pruefen", "person"]
        ids = [e["id"] for e in offen["gruppen"][1]["eintraege"]]
        assert "k:musterfirma:2026-02" in ids
        r = await _dienst(hass, "assistent_entscheiden", {"gruppe": "pruefen", "id": "k:musterfirma:2026-02",
                                                          "aktion": "passt"})
        assert r["ok"], r
        d = await _dienst(hass, "daten")
        assert next(z for z in d["zeilen"] if z["monat"] == "2026-02")["konto"]["status"] == "quittiert"
        # Sensor ohne Beträge
        s = sensor.FehltSensor(entry)
        assert isinstance(s.native_value, int)
        assert "2578" not in str(s.extra_state_attributes)
        await hass.warten()

    asyncio.run(ablauf())


def test_nur_administratoren(hass: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    Paperless().einbauen(monkeypatch)
    hass.auth.benutzer = {"admin": types.SimpleNamespace(is_admin=True), "kind": types.SimpleNamespace(is_admin=False)}

    async def ablauf() -> None:
        await _einrichten(hass)
        assert (await _dienst(hass, "daten", benutzer="admin"))["version"]
        with pytest.raises(ha_attrappe.Unauthorized):
            await _dienst(hass, "daten", benutzer="kind")
        with pytest.raises(ha_attrappe.Unauthorized):
            await _dienst(hass, "einstellungen", {"nur_admins": False}, benutzer="kind")
        assert (await _dienst(hass, "einstellungen", {"nur_admins": False}, benutzer="admin"))["ok"]
        assert (await _dienst(hass, "daten", benutzer="kind"))["version"]
        await hass.warten()

    asyncio.run(ablauf())


def test_ohne_paperless_und_viele_dokumente(hass: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(quellen, "paperless_zugang", lambda hass: None)

    async def ablauf() -> None:
        entry = await _einrichten(hass)
        erg = await _dienst(hass, "aktualisieren")
        assert not erg["ok"] and "Paperless-ngx" in erg["fehler"]
        assert entry.runtime_data.daten()["paperless"]["da"] is False

    asyncio.run(ablauf())

    pl = Paperless()
    pl.docs = {i: _meta(i, f"Gehaltsabrechnung {i}", geaendert=f"2026-01-{i % 28 + 1:02d}") for i in
               range(1, NEU_LESEN_JE_LAUF + 6)}
    pl.texte = {i: b.OHNE_MONAT for i in pl.docs}
    pl.einbauen(monkeypatch)
    hass2 = ha_attrappe.FakeHass()

    async def ablauf2() -> None:
        entry = await _einrichten(hass2)
        await _dienst(hass2, "aktualisieren")
        kern = entry.runtime_data
        assert len(kern.sp["gelesen"]) == NEU_LESEN_JE_LAUF and kern.paperless["offen"] == 5
        assert any(v[0] == 20 for v in hass2.geplant)  # der Rest gleich im nächsten Lauf

    asyncio.run(ablauf2())


def test_diagnose_ohne_inhalt(hass: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    Paperless().einbauen(monkeypatch)

    async def ablauf() -> None:
        await _einrichten(hass)
        await _dienst(hass, "aktualisieren")
        dg = await _dienst(hass, "diagnose", {"layout": "1"})
        assert dg["abrechnungen"] == 2 and dg["felder_erkannt"]["lohnsteuer"] == 2
        assert dg["layout"]["id"] == 1 and "lohnsteuer" in dg["layout"]["felder"]
        text = str(dg)
        assert "Mustermann" not in text and "2.578,22" not in text and "2578.22" not in text
        dg2 = await _dienst(hass, "diagnose", {"layout": "neueste", "lstb": True})
        assert dg2["layout"]["felder"]

    asyncio.run(ablauf())


def test_einrichtung_nur_einmal(hass: Any) -> None:
    async def ablauf() -> None:
        flow = config_flow.GehaltsabrechnungenFlow()
        flow.vorhanden = []
        assert (await flow.async_step_user())["type"] == "form"
        assert (await flow.async_step_user({}))["type"] == "create_entry"
        flow.vorhanden = [object()]
        assert (await flow.async_step_user())["reason"] == "single_instance_allowed"

    asyncio.run(ablauf())


def test_diagnose_alle_aufbauten(hass: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    Paperless().einbauen(monkeypatch)

    async def ablauf() -> None:
        await _einrichten(hass)
        await _dienst(hass, "aktualisieren")
        dg = await _dienst(hass, "diagnose", {"layout": "alle"})
        assert [x["nr"] for x in dg["layouts"]] == [1, 2] and dg["layouts"][0]["monat"] == "2026-01"
        assert "Mustermann" not in str(dg) and "2.578,22" not in str(dg)
        assert len((await _dienst(hass, "diagnose", {"layout": "alle", "lstb": True}))["layouts"]) == 1

    asyncio.run(ablauf())


def test_claude_liest_scans(hass: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ab 1.4.0: Was sich nicht lesen ließ, geht an peBs Assistent (werte_lesen); die Antwort kommt nach dem Ereignis
    als Vorschlag unter „Zu entscheiden“. Assistent und Dokumente sind nachgebildet und erfunden."""
    pl = Paperless()
    pl.texte[2] = "Scan ohne lesbaren Text"
    pl.einbauen(monkeypatch)
    auftraege: dict[str, dict[str, Any]] = {}

    def werte_lesen(call: Any) -> dict[str, Any]:
        d = call.data
        if d["aktion"] == "stand":
            assert d["herkunft"] == DOMAIN
            return {"ok": True, "eintraege": list(auftraege.values())}
        assert d["aktion"] == "neu" and d["wann"] == "sofort" and d["felder"][0]["key"] in ("monat", "jahr")
        auftraege[d["schluessel"]] = {"schluessel": d["schluessel"], "auftrag": f"q{d['paperless_id']}",
                                      "status": "faellig", "werte": {}}
        return {"ok": True, "auftrag": f"q{d['paperless_id']}"}

    async def ablauf() -> None:
        entry = await _einrichten(hass)
        kern = entry.runtime_data
        await _dienst(hass, "einstellungen", {"konto": False})
        await _dienst(hass, "aktualisieren")
        assert not hass.services.has_service("pebs_assistent", "werte_lesen")
        d = await _dienst(hass, "daten")
        assert d["lesen"]["da"] is False and d["lesen"]["an"] is True
        # mit dem Assistenten: der Scan (2) geht an Claude – je Dokument nur einmal
        hass.services.async_register("pebs_assistent", "werte_lesen", werte_lesen)
        await _dienst(hass, "aktualisieren")
        assert "d2" in auftraege and kern.sp["lesen"]["2"]["status"] == "angefragt"
        neu = [x for x in hass.services.aufrufe if x[1] == "werte_lesen" and x[2]["aktion"] == "neu"]
        await _dienst(hass, "aktualisieren")
        assert len([x for x in hass.services.aufrufe if x[1] == "werte_lesen" and x[2]["aktion"] == "neu"]) == len(neu)
        offen = await _dienst(hass, "assistent_offen")
        nicht = next(e for e in offen["gruppen"][1]["eintraege"] if e["id"] == "d:2:werte")
        assert "Claude soll die Werte" in nicht["hinweis"]
        # Claude antwortet → Ereignis → Werte holen → Vorschlag
        auftraege["d2"].update(status="beantwortet", werte={"monat": "2026-02", "brutto": 4100.0, "netto": 2750.0,
                                                            "auszahlung": 2750.0}, unsicher=[], antwort="Gut lesbar.")
        hass.bus.async_fire("pebs_assistent_werte_gelesen", {"herkunft": "anderes", "schluessel": "d2"})
        assert not [g for g in hass.geplant if g[0] == 5]
        hass.bus.async_fire("pebs_assistent_werte_gelesen", {"herkunft": DOMAIN, "schluessel": "d2"})
        verzoegerung, los = next(g for g in hass.geplant if g[0] == 5)
        await los()
        offen = await _dienst(hass, "assistent_offen")
        v = next(e for e in offen["gruppen"][1]["eintraege"] if e["id"] == "d:2:vorschlag")
        assert {f["key"] for f in v["felder"]} >= {"brutto", "netto", "auszahlung"}
        d = await _dienst(hass, "daten")
        assert d["lesen"]["vorschlaege"] == 1 and d["lesen"]["da"] is True
        werte = {f["key"]: f["wert"] for f in v["felder"]}
        r = await _dienst(hass, "assistent_entscheiden", {"gruppe": "pruefen", "id": "d:2:vorschlag",
                                                          "aktion": "vorschlag", "werte": werte})
        assert r["ok"], r
        d = await _dienst(hass, "daten")
        assert next(z for z in d["zeilen"] if z["monat"] == "2026-02")["werte"]["brutto"] == 4100.0
        dg = await _dienst(hass, "diagnose")
        assert dg["claude_liest"]["uebernommen"] == 1 and dg["claude_liest"]["vorschlaege"] == 0
        # „Claude lesen lassen“ am Eintrag schickt sofort neu
        r = await _dienst(hass, "assistent_entscheiden", {"gruppe": "pruefen", "id": "d:1:werte",
                                                          "aktion": "neu_lesen"})
        assert r["ok"]
        await hass.warten()
        assert "d1" in auftraege and kern.sp["lesen"]["1"]["status"] == "angefragt"

    asyncio.run(ablauf())


def test_dokument_ueberall_loeschen(hass: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ab 1.7.0: „Dokument überall löschen“ bei „Beträge nicht lesbar“ – gelöscht wird über peBs Assistent (ab 1.54.0,
    ueberall_loeschen) mit dem Benutzer, der gedrückt hat; danach ist das Dokument hier sofort vergessen."""
    pl = Paperless()
    pl.texte[2] = ""  # nicht lesbar (z. B. PDF mit Passwort)
    pl.einbauen(monkeypatch)
    hass.auth.benutzer = {"admin": types.SimpleNamespace(is_admin=True)}
    aufrufe: list[tuple[dict[str, Any], Any]] = []
    antwort: dict[str, Any] = {"ok": True, "text": "Gelöscht in Paperless (Papierkorb)."}

    def ueberall_loeschen(call: Any) -> dict[str, Any]:
        aufrufe.append((dict(call.data), call.context.user_id))
        if antwort.get("verboten"):
            raise ha_attrappe.Unauthorized(context=call.context)
        if antwort.get("ok"):
            pl.docs.pop(int(call.data["paperless_id"]), None)
        return dict(antwort)

    async def ablauf() -> None:
        entry = await _einrichten(hass)
        kern = entry.runtime_data
        await _dienst(hass, "einstellungen", {"konto": False}, benutzer="admin")
        await _dienst(hass, "aktualisieren", benutzer="admin")
        frage = {"gruppe": "pruefen", "id": "d:2:werte", "aktion": "loeschen"}
        offen = await _dienst(hass, "assistent_offen", benutzer="admin")
        e = next(x for x in offen["gruppen"][1]["eintraege"] if x["id"] == "d:2:werte")
        assert "loeschen" not in [a["key"] for a in e["aktionen"]]  # ohne den Assistenten ab 1.54.0 kein Knopf
        r = await _dienst(hass, "assistent_entscheiden", frage, benutzer="admin")
        assert not r["ok"] and "1.54.0" in r["fehler"]

        hass.services.async_register("pebs_assistent", "ueberall_loeschen", ueberall_loeschen)
        await _dienst(hass, "korrektur", {"paperless_id": 2, "monat": "2026-02"}, benutzer="admin")
        offen = await _dienst(hass, "assistent_offen", benutzer="admin")
        e = next(x for x in offen["gruppen"][1]["eintraege"] if x["id"] == "d:2:werte")
        knopf = next(a for a in e["aktionen"] if a["key"] == "loeschen")
        assert knopf["frage"] and "Papierkorb" in knopf["frage"]
        # Der Assistent sagt nein → hier bleibt alles
        antwort.update(ok=False, fehler="Paperless: antwortet nicht. – nichts gelöscht.")
        r = await _dienst(hass, "assistent_entscheiden", frage, benutzer="admin")
        assert not r["ok"] and "nichts gelöscht" in r["fehler"] and "2" in kern.sp["gelesen"]
        antwort.update(verboten=True)
        r = await _dienst(hass, "assistent_entscheiden", frage, benutzer="admin")
        assert not r["ok"] and "Administratoren" in r["fehler"] and "2" in kern.sp["korrekturen"]
        # gelöscht → Leseergebnis, Korrektur und „Claude liest“ hier weg, die Entscheidung verschwindet
        antwort.clear()
        antwort.update(ok=True, text="Gelöscht in Paperless (Papierkorb).")
        kern.sp["lesen"]["2"] = {"status": "beantwortet", "antwort": "Nichts lesbar."}
        r = await _dienst(hass, "assistent_entscheiden", frage, benutzer="admin")
        assert r["ok"], r
        assert r["text"].startswith("Gelöscht in Paperless (Papierkorb).") and "Fehlende Gehaltsabrechnungen" in r["text"]
        assert aufrufe[-1] == ({"paperless_id": 2, "herkunft": DOMAIN}, "admin")
        assert all("2" not in kern.sp[t] for t in ("gelesen", "korrekturen", "lesen"))
        offen = await _dienst(hass, "assistent_offen", benutzer="admin")
        assert "d:2:werte" not in [x["id"] for g in offen["gruppen"] for x in g["eintraege"]]
        await _dienst(hass, "aktualisieren", benutzer="admin")  # in Paperless weg → kommt nicht wieder
        assert "2" not in kern.sp["gelesen"]
        await hass.warten()

    asyncio.run(ablauf())
