"""Gemeinsames Gerüst: baut die echten Firmenunterlagen zu Indizes, ohne Ollama.

Ersetzt wird nur das Embedding-Modell, durch eine einfache Rechnung über
Buchstaben-Dreiergruppen. Texte mit gleichen Wörtern liegen damit nah
beieinander, das reicht, um gezielt nach gesperrten Stellen zu suchen.
Zerschneiden, Speichern, Laden, Rollen und Suche sind der echte Code.
"""

import json
import sys
import zlib
from pathlib import Path

import numpy as np

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

import schritt1_chunks  # noqa: E402

BREITE = 2048


def ersatz_einbetten(text, modell="bge"):
    vektor = np.zeros(BREITE, dtype=np.float32)
    sauber = " ".join(text.lower().split())
    for i in range(len(sauber) - 2):
        vektor[zlib.crc32(sauber[i:i + 3].encode()) % BREITE] += 1
    laenge = np.linalg.norm(vektor)
    return vektor / laenge if laenge else vektor


def index_bauen(ziel):
    """Schreibt alle vier Indizes nach <ziel>/daten, im Format von Schritt 1 und 2."""
    daten = Path(ziel) / "daten"
    daten.mkdir()
    for name in schritt1_chunks.QUELLEN:
        chunks = schritt1_chunks.haeppchen(name)
        with (daten / f"chunks-{name}.jsonl").open("w", encoding="utf-8") as f:
            for c in chunks:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
        np.save(daten / f"vektoren-{name}-bge.npy", np.array([ersatz_einbetten(c["text"]) for c in chunks]))
