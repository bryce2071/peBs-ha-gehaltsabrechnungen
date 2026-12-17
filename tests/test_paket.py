"""Paket: Versionsnummern gleich, Dienste übersetzt, Übersetzungen gleich aufgebaut, nichts Echtes im Repo."""

import json
from pathlib import Path
import re

import yaml
from conftest import PAKET

from custom_components.pebs_gehaltsabrechnungen.const import DIENSTE, KARTE_DATEI, NUR_ANTWORT


def test_versionen_gleich():
    manifest = json.loads((PAKET / "manifest.json").read_text())["version"]
    const = re.search(r'^VERSION = "([^"]+)"', (PAKET / "const.py").read_text(), re.M).group(1)
    js = re.search(r'const VERSION = "([^"]+)"', (PAKET / "frontend" / KARTE_DATEI).read_text()).group(1)
    assert manifest == const == js


def test_dienste_vollstaendig_und_uebersetzt():
    dienste = yaml.safe_load((PAKET / "services.yaml").read_text())
    assert set(dienste) == set(DIENSTE) and set(NUR_ANTWORT) <= set(DIENSTE)
    for sprache in ("de", "en"):
        t = json.loads((PAKET / "translations" / f"{sprache}.json").read_text())
        for name, inhalt in dienste.items():
            assert name in t["services"], (sprache, name)
            for feld in ((inhalt or {}).get("fields") or {}):
                assert feld in t["services"][name]["fields"], (sprache, name, feld)


def test_uebersetzungen_gleiche_schluessel_ohne_klammern():
    def schluessel(d, p=""):
        aus = set()
        for k, v in d.items():
            aus.add(p + k)
            if isinstance(v, dict):
                aus |= schluessel(v, p + k + ".")
        return aus

    def texte(x):
        if isinstance(x, dict):
            for v in x.values():
                yield from texte(v)
        elif isinstance(x, str):
            yield x

    de = json.loads((PAKET / "translations" / "de.json").read_text())
    en = json.loads((PAKET / "translations" / "en.json").read_text())
    assert schluessel(de) == schluessel(en)
    for t in (de, en):
        assert not [s for s in texte(t) if "{" in s or "}" in s]


def test_keine_echten_dateien_im_repo():
    wurzel = Path(__file__).resolve().parents[1]
    verboten = [p for p in wurzel.rglob("*") if p.suffix.lower() in (".pdf", ".xlsx", ".csv") and ".git" not in p.parts]
    assert not verboten
