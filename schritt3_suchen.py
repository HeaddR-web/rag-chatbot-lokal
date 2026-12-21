"""Schritt 3 von 5: Suchen (Retrieval).

Idee: Die Häppchen sind schon als Vektoren gespeichert (Schritt 2).
Für eine Frage brauchen wir nur noch:
  1. die Frage mit DEMSELBEN Modell einbetten (Vektoren verschiedener
     Modelle passen nicht zusammen, das wäre wie Meter mit Zoll vergleichen),
  2. die Ähnlichkeit zu jedem Häppchen ausrechnen (eine Matrix mal Vektor),
  3. die besten k Häppchen zurückgeben.

Mehr ist eine Vektorsuche nicht. Vektor-Datenbanken (Chroma, pgvector usw.)
machen genau das, nur schneller bei Millionen Häppchen. Bei 36 Häppchen
dauert die Rechnung Mikrosekunden, eine Datenbank wäre hier Ballast.

Aufruf zum Ausprobieren: python3 schritt3_suchen.py "Deine Frage"
"""

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

from schritt2_einbetten import frage_einbetten

HIER = Path(__file__).resolve().parent
MODELL = "bge"   # Sieger aus vergleich_embeddings.py
K = 3            # so viele Häppchen bekommt das Antwortmodell


class Suche:
    """Lädt Häppchen und Vektoren einmal und sucht dann beliebig oft."""

    def __init__(self, quelle: str = "firma", modell: str = MODELL) -> None:
        self.modell = modell
        with (HIER / "daten" / f"chunks-{quelle}.jsonl").open(encoding="utf-8") as f:
            self.chunks: list[dict[str, Any]] = [json.loads(z) for z in f]
        self.matrix = np.load(HIER / "daten" / f"vektoren-{quelle}-{modell}.npy")
        # Häppchen und Vektoren müssen zusammenpassen, sonst zeigt jeder
        # Treffer auf den falschen Text (passiert, wenn man Schritt 1 neu
        # laufen lässt, aber Schritt 2 vergisst).
        if len(self.chunks) != len(self.matrix):
            sys.exit(f"{len(self.chunks)} Häppchen, aber {len(self.matrix)} Vektoren: "
                     f"schritt2_einbetten.py {quelle} {modell} neu laufen lassen")

    def suchen(self, frage: str, k: int = K) -> list[dict[str, Any]]:
        werte = self.matrix @ frage_einbetten(frage, self.modell)
        beste = np.argsort(-werte)[:k]
        return [{**self.chunks[i], "wert": float(werte[i])} for i in beste]


if __name__ == "__main__":
    frage = " ".join(sys.argv[1:]) or "Was kostet es, wenn ihr am Sonntag kommt?"
    print(f"FRAGE: {frage}")
    for t in Suche().suchen(frage):
        print(f"  {t['wert']:.3f}  {t['pfad']}")
