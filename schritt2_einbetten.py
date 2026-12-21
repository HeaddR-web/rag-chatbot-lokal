"""Schritt 2 von 5: Einbetten (Embeddings).

Idee: Ein Computer kann Texte nicht nach "Bedeutung" vergleichen, aber
Zahlen kann er vergleichen. Ein Embedding-Modell macht aus einem Text eine
Liste von 768 Zahlen (einen "Vektor"). Das Modell wurde so trainiert, dass
Texte mit ähnlicher Bedeutung ähnliche Vektoren bekommen:
  "Rohr geplatzt, Wasser im Keller"  und  "Rohrbruch"
liegen nah beieinander, obwohl kaum ein Wort gleich ist. Genau das kann
eine Stichwortsuche nicht.

Wir betten hier jedes Häppchen EINMAL ein und speichern die Vektoren.
Bei jeder Frage muss dann nur noch die Frage selbst eingebettet werden.

Modelle (lokal über Ollama), Auswahl per zweitem Argument:
  nomic  = nomic-embed-text (137 Mio. Parameter, 274 MB, vor allem Englisch)
  bge    = bge-m3 (568 Mio. Parameter, 1,2 GB, mehrsprachig trainiert), STANDARD
           (Vergleich 13.12.: Treffer@3 15/15 statt 11/15, siehe vergleich_embeddings.py)
Aufruf: python3 schritt2_einbetten.py [firma|intern-alle|intern-buero|intern-chef] [nomic|bge]
Ausgabe: daten/vektoren-<quelle>-<modell>.npy (eine Zeile pro Häppchen,
gleiche Reihenfolge wie chunks-<quelle>.jsonl).
"""

import json
import sys
import urllib.request
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

HIER = Path(__file__).resolve().parent
OLLAMA = "http://127.0.0.1:11434/api/embed"
STAPEL = 16  # so viele Häppchen pro Anfrage an Ollama

# Je Modell: Ollama-Name und die Vorsilben für Dokument und Frage.
# nomic-embed-text ist mit Vorsilben trainiert: Dokumente bekommen
# "search_document: ", Fragen "search_query: ". Das Modell weiß dadurch,
# welche Seite des Vergleichs es vor sich hat. bge-m3 braucht keine.
MODELLE = {
    "nomic": {"name": "nomic-embed-text", "dokument": "search_document: ", "frage": "search_query: "},
    "bge": {"name": "bge-m3", "dokument": "", "frage": ""},
}


def einbetten(texte: list[str], modell: str = "bge") -> list[list[float]]:
    """Schickt eine Liste Texte an Ollama, bekommt eine Liste Vektoren zurück."""
    anfrage = urllib.request.Request(
        OLLAMA,
        data=json.dumps({"model": MODELLE[modell]["name"], "input": texte}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(anfrage, timeout=120) as antwort:
        daten = json.load(antwort)
    vektoren: list[list[float]] = daten["embeddings"]
    # Plausibilitätsprüfung: genauso viele Vektoren wie Texte, sonst stimmt
    # die Zuordnung Vektor <-> Häppchen nicht mehr, und das merkt man sonst nie.
    if len(vektoren) != len(texte):
        raise RuntimeError(f"{len(texte)} Texte geschickt, {len(vektoren)} Vektoren bekommen")
    return vektoren


def normieren(matrix: NDArray[np.float32]) -> NDArray[np.float32]:
    """Bringt jeden Vektor auf Länge 1.

    Danach ist der Vergleich zweier Vektoren ein simples Skalarprodukt
    (Zahlen paarweise malnehmen, aufsummieren). Das Ergebnis heißt
    Kosinus-Ähnlichkeit: 1 = gleiche Richtung, 0 = nichts miteinander zu tun.
    """
    laengen = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / laengen


def frage_einbetten(frage: str, modell: str = "bge") -> NDArray[np.float32]:
    """Für Schritt 3: eine Frage einbetten, mit der Fragen-Vorsilbe des Modells."""
    text = MODELLE[modell]["frage"] + frage
    return normieren(np.array(einbetten([text], modell), dtype=np.float32))[0]


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else "firma"
    modell = sys.argv[2] if len(sys.argv) > 2 else "bge"
    if modell not in MODELLE:
        sys.exit(f"Unbekanntes Modell {modell!r}, erlaubt: {', '.join(MODELLE)}")
    vorsilbe = MODELLE[modell]["dokument"]
    quelle = HIER / "daten" / f"chunks-{name}.jsonl"
    if not quelle.is_file():
        sys.exit(f"{quelle.name} fehlt, erst schritt1_chunks.py {name} laufen lassen")
    with quelle.open(encoding="utf-8") as f:
        chunks = [json.loads(z) for z in f]

    vektoren: list[list[float]] = []
    for start in range(0, len(chunks), STAPEL):
        stapel = chunks[start:start + STAPEL]
        vektoren += einbetten([vorsilbe + c["text"] for c in stapel], modell)
        print(f"  {min(start + STAPEL, len(chunks))}/{len(chunks)} eingebettet", end="\r")

    matrix = normieren(np.array(vektoren, dtype=np.float32))
    ziel = HIER / "daten" / f"vektoren-{name}-{modell}.npy"
    np.save(ziel, matrix)
    print(f"\n{len(chunks)} Häppchen -> Matrix {matrix.shape[0]} x {matrix.shape[1]} "
          f"({ziel.stat().st_size / 1024:.0f} KB) gespeichert in {ziel.name}")


if __name__ == "__main__":
    main()
