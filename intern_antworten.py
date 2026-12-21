"""Internes Firmen-Wissen: Fragen von Mitarbeitern, mit Rollen-Filter.

Unterschied zum Kunden-Bot (schritt4_antworten.py):
  - Drei getrennte Indizes (intern/alle, intern/buero, intern/chef).
  - Die Rolle entscheidet, WELCHE Indizes überhaupt geladen und durchsucht
    werden. Gefiltert wird vor der Suche, nicht im Prompt: was die Rolle nicht
    sehen darf, liegt gar nicht im Speicher dieser Suche und kann deshalb auch
    nicht in die Auszüge rutschen, egal wie die Frage formuliert ist.
  - Unbekannte Rolle = Fehler (fail closed), nie "dann eben alles".
  - Ton für Kollegen: du, kurz, mit Quelle.

Aufruf: python3 intern_antworten.py monteur "Wann muss ich Urlaub für Sommer eintragen?"
"""

import json
import sys
import urllib.request
from collections.abc import Iterator
from typing import Any

import numpy as np

from schritt3_suchen import Suche
from schritt4_antworten import MODELL, OLLAMA

# Rolle -> erlaubte Bereiche. Die einzige Stelle, an der Rechte stehen.
ROLLEN = {
    "monteur": ("alle",),
    "buero": ("alle", "buero"),
    "chef": ("alle", "buero", "chef"),
}
K = 3

WEISS_NICHT = ("Dazu finde ich in den Unterlagen, die du sehen kannst, nichts. "
               "Frag bitte im Büro nach.")

SYSTEM = f"""Du bist der interne Assistent der Wendelin Haustechnik GmbH. Du beantwortest Fragen von Kolleginnen und Kollegen.

Regeln, ohne Ausnahme:
1. Antworte ausschließlich mit Informationen aus den AUSZÜGEN unten. Benutze kein Allgemeinwissen, auch kein Fachwissen über Heizungen.
2. Wenn ein AUSZUG sagt, dass etwas NICHT erlaubt ist oder NICHT gemacht wird, ist das eine Antwort: sag das klar.
3. Wenn die AUSZÜGE die Frage nur teilweise beantworten, gib den Teil, der drin steht, und sag, dass der Rest im Büro geklärt werden muss.
4. Nur wenn KEIN Auszug etwas zur Frage sagt, antworte genau mit diesem Satz und sonst nichts:
   {WEISS_NICHT}
5. Erfinde nie Zahlen, Fristen, Beträge, Namen oder Regeln, die nicht in den AUSZÜGEN stehen.
6. Bei Sicherheitsthemen (Gasgeruch, Abgaswerte, Unfall) gib genau wieder, was der Auszug sagt, und lass nichts weg.
7. Sprich die Kollegen mit du an. Kurz und sachlich, höchstens 5 Sätze oder eine kurze Liste.
8. Schreib am Ende in eckigen Klammern, welche Auszüge du benutzt hast, z.B. [Quelle: 1] oder [Quelle: 1, 3]."""


class RollenSuche:
    """Lädt nur die Indizes, die die Rolle sehen darf, und sucht über alle zusammen."""

    def __init__(self, rolle: str) -> None:
        if rolle not in ROLLEN:
            raise ValueError(f"unbekannte Rolle {rolle!r}")
        self.rolle = rolle
        self.bereiche = ROLLEN[rolle]
        self.suchen_je_bereich = [Suche(f"intern-{b}") for b in self.bereiche]
        # Zusammenlegen: eine Häppchenliste, eine Matrix.
        self.chunks: list[dict[str, Any]] = [{**c, "bereich": b}
                       for b, s in zip(self.bereiche, self.suchen_je_bereich, strict=True) for c in s.chunks]
        self.matrix = np.vstack([s.matrix for s in self.suchen_je_bereich])
        self.modell = self.suchen_je_bereich[0].modell
        # Doppelte Absicherung, falls jemand ROLLEN oder die Ordner verdreht:
        # jedes geladene Häppchen muss aus einem erlaubten Bereich stammen.
        fremd = {c["quelle"] for c in self.chunks} - {f"intern-{b}" for b in self.bereiche}
        if fremd:
            raise RuntimeError(f"Index enthält fremde Bereiche: {fremd}")

    def suchen(self, frage: str, k: int = K) -> list[dict[str, Any]]:
        from schritt2_einbetten import frage_einbetten
        werte = self.matrix @ frage_einbetten(frage, self.modell)
        beste = np.argsort(-werte)[:k]
        return [{**self.chunks[i], "wert": float(werte[i])} for i in beste]


_suchen: dict[str, RollenSuche] = {}


def suche_fuer(rolle: str) -> RollenSuche:
    """Eine RollenSuche pro Rolle, einmal geladen."""
    if rolle not in ROLLEN:
        raise ValueError(f"unbekannte Rolle {rolle!r}")
    if rolle not in _suchen:
        _suchen[rolle] = RollenSuche(rolle)
    return _suchen[rolle]


def auszuege_text(treffer: list[dict[str, Any]]) -> str:
    return "\n\n".join(f"AUSZUG {nr} (aus {t['datei']}):\n{t['text']}" for nr, t in enumerate(treffer, 1))


def anfrage_bauen(frage: str, treffer: list[dict[str, Any]], stream: bool) -> urllib.request.Request:
    nachricht = f"AUSZÜGE:\n\n{auszuege_text(treffer)}\n\nFRAGE DES KOLLEGEN: {frage}"
    return urllib.request.Request(
        OLLAMA,
        data=json.dumps({
            "model": MODELL, "stream": stream, "think": False,
            "options": {"temperature": 0},
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": nachricht}],
        }).encode(),
        headers={"Content-Type": "application/json"},
    )


def antworten(frage: str, rolle: str) -> tuple[str, list[dict[str, Any]]]:
    treffer = suche_fuer(rolle).suchen(frage)
    with urllib.request.urlopen(anfrage_bauen(frage, treffer, stream=False), timeout=300) as a:
        daten = json.load(a)
    return daten["message"]["content"].strip(), treffer


def antwort_stueckweise(frage: str, treffer: list[dict[str, Any]]) -> Iterator[str]:
    with urllib.request.urlopen(anfrage_bauen(frage, treffer, stream=True), timeout=300) as a:
        for zeile in a:
            if not zeile.strip():
                continue
            daten = json.loads(zeile)
            if daten.get("error"):
                raise RuntimeError(daten["error"])
            stueck = daten.get("message", {}).get("content", "")
            if stueck:
                yield stueck
            if daten.get("done"):
                return


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ROLLEN:
        sys.exit(f"Aufruf: python3 intern_antworten.py <{'|'.join(ROLLEN)}> \"Frage\"")
    rolle, frage = sys.argv[1], " ".join(sys.argv[2:])
    antwort, treffer = antworten(frage, rolle)
    print(f"ROLLE: {rolle}\nFRAGE: {frage}\nANTWORT: {antwort}\n")
    for nr, t in enumerate(treffer, 1):
        print(f"  Auszug {nr}: {t['wert']:.3f}  [{t['bereich']}] {t['datei']} > {t['pfad']}")
