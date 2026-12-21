"""Vergleich: welches Embedding-Modell findet die richtigen Häppchen?

Für jede Frage aus pruefung/fragen.json:
  - beantwortbare Fragen: auf welchem Platz landet das richtige Häppchen?
    Treffer@1 = Platz 1, Treffer@3 = unter den ersten drei.
    Treffer@3 ist für RAG der wichtigere Wert, weil wir dem Antwortmodell
    später die besten drei Häppchen mitgeben, nicht nur eins.
  - Lücken-Fragen (soll = null): wie hoch ist der beste Wert trotzdem?
    Liegen Lücken klar UNTER den echten Treffern, kann man "weiß ich nicht"
    schon an der Suche erkennen. Liegen sie gleich hoch, nicht.

Aufruf: python3 vergleich_embeddings.py [modell ...]   (Standard: nomic bge)
"""

import json
import sys
from pathlib import Path

import numpy as np

from schritt2_einbetten import MODELLE, frage_einbetten

HIER = Path(__file__).resolve().parent
with (HIER / "daten" / "chunks-firma.jsonl").open(encoding="utf-8") as datei:
    CHUNKS = [json.loads(z) for z in datei]
FRAGEN = json.loads((HIER / "pruefung" / "fragen.json").read_text(encoding="utf-8"))["fragen"]

# Selbstschutz: jede Soll-Angabe muss genau EIN Häppchen treffen.
# Sonst misst der Test etwas anderes als gedacht (Tippfehler im Soll = Frage
# zählt immer als falsch, Soll zu ungenau = Frage zählt zu leicht als richtig).
for f in FRAGEN:
    if f["soll"] is None:
        continue
    passend = [c for c in CHUNKS if f["soll"] in c["pfad"]]
    if len(passend) != 1:
        sys.exit(f"Soll {f['soll']!r} trifft {len(passend)} Häppchen statt genau 1")


def messen(modell: str) -> tuple[list[int], list[float], list[float], list[str]]:
    matrix = np.load(HIER / "daten" / f"vektoren-firma-{modell}.npy")
    plaetze: list[int] = []
    beste_echt: list[float] = []
    beste_luecke: list[float] = []
    zeilen: list[str] = []
    for f in FRAGEN:
        werte = matrix @ frage_einbetten(f["frage"], modell)
        reihenfolge = list(np.argsort(-werte))
        bester = float(werte[reihenfolge[0]])
        if f["soll"] is None:
            beste_luecke.append(bester)
            zeilen.append(f"  LÜCKE   bester Wert {bester:.3f}  ({CHUNKS[reihenfolge[0]]['pfad']})  <- {f['frage']}")
        else:
            richtig = next(i for i, c in enumerate(CHUNKS) if f["soll"] in c["pfad"])
            platz = reihenfolge.index(richtig) + 1
            plaetze.append(platz)
            beste_echt.append(bester)
            zeichen = "OK " if platz == 1 else ("ok3" if platz <= 3 else "-- ")
            zeilen.append(f"  {zeichen}  Platz {platz:>2}  {f['frage']}")
    return plaetze, beste_echt, beste_luecke, zeilen


def main() -> None:
    modelle = sys.argv[1:] or ["nomic", "bge"]
    for modell in modelle:
        if modell not in MODELLE:
            sys.exit(f"Unbekanntes Modell {modell!r}")
    print(f"{len(CHUNKS)} Häppchen, {sum(f['soll'] is not None for f in FRAGEN)} beantwortbare Fragen, "
          f"{sum(f['soll'] is None for f in FRAGEN)} Lücken\n")
    for modell in modelle:
        plaetze, echt, luecke, zeilen = messen(modell)
        n = len(plaetze)
        print(f"=== {MODELLE[modell]['name']}")
        print("\n".join(zeilen))
        print(f"  Treffer@1: {sum(p == 1 for p in plaetze)}/{n}   "
              f"Treffer@3: {sum(p <= 3 for p in plaetze)}/{n}   "
              f"schlechtester Platz: {max(plaetze)}")
        print(f"  Bester Wert echte Fragen: {min(echt):.3f} bis {max(echt):.3f}")
        print(f"  Bester Wert Lücken:       {min(luecke):.3f} bis {max(luecke):.3f}")
        trennbar = max(luecke) < min(echt)
        print(f"  Lücken an der Suche erkennbar (alle Lücken unter allen echten): {'JA' if trennbar else 'NEIN'}\n")


if __name__ == "__main__":
    main()
