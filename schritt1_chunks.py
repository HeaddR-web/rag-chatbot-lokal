"""Schritt 1 von 5: Zerschneiden (Chunking).

Idee: Ein Sprachmodell kann nicht die ganze Wissensbasis auf einmal lesen,
und die Suche soll später genau die EINE Stelle finden, die zur Frage passt.
Also zerlegen wir jede Markdown-Datei in Häppchen ("Chunks").

Regeln, nach denen hier geschnitten wird:
  1. Geschnitten wird an Überschriften (#, ##, ###). Ein Abschnitt ist ein
     natürliches Thema, das schneidet nichts mitten im Gedanken durch.
  2. Jedes Häppchen bekommt seinen "Überschriften-Pfad" vorangestellt,
     z.B. "SEO > Technisches SEO > Sitemap". Ohne den wüsste ein Häppchen
     wie "Nur kanonische URLs aufnehmen" nicht, worum es überhaupt geht.
  3. Zu lange Abschnitte werden an Absatzgrenzen weiter geteilt
     (Obergrenze MAX_ZEICHEN), damit ein Häppchen ein Thema bleibt.
  4. Winzige Reste (unter MIN_ZEICHEN) fliegen raus, die tragen keinen Inhalt.

Ausgabe: daten/chunks.jsonl, eine Zeile pro Häppchen als JSON.
"""

import json
import sys
from pathlib import Path

# --- Einstellungen (an denen drehst du später zum Lernen) -------------------
HIER = Path(__file__).resolve().parent
# Welche Unterlagen? Standard: die erfundene Heizungsfirma.
QUELLEN = {
    "firma": HIER / "firma",
    # Internes Firmen-Wissen, je Rollen-Ordner ein eigener Index. Getrennt
    # schon beim Zerschneiden: was nicht im Index einer Rolle liegt, kann
    # die Suche für diese Rolle gar nicht finden (siehe intern_antworten.py).
    "intern-alle": HIER / "intern" / "alle",
    "intern-buero": HIER / "intern" / "buero",
    "intern-chef": HIER / "intern" / "chef",
}
NAME = sys.argv[1] if len(sys.argv) > 1 else "firma"
if NAME not in QUELLEN:
    sys.exit(f"Unbekannte Quelle {NAME!r}, erlaubt: {', '.join(QUELLEN)}")
QUELLE = QUELLEN[NAME]
ZIEL = HIER / "daten" / f"chunks-{NAME}.jsonl"
MAX_ZEICHEN = 1200   # längere Abschnitte werden geteilt
MIN_ZEICHEN = 30     # kürzere Häppchen werden verworfen
# Lektion: bei 80 flog "Der Vertrag selbst kostet nichts extra" (78 Zeichen)
# raus, eine echte Kundenantwort. Knappe Firmentexte brauchen eine kleine
# Grenze, Rauschen entfernen wir lieber gezielt (siehe RAUSCHEN).

# Zeilen, die Verwaltungs-Vermerk sind und kein Inhalt. Sie würden sonst
# als eigenes Häppchen bei jeder Suche mitschwimmen.
RAUSCHEN = ("> BEISPIEL:",)

# Nur nummerierte Dateien ("01-...md"). So landet nichts im Index, was nur
# zufällig im selben Ordner liegt.
DATEIEN = sorted(p for p in QUELLE.glob("[0-9][0-9]-*.md") if p.is_file() and not p.is_symlink())


def abschnitte(text):
    """Zerlegt eine Markdown-Datei in (Überschriften-Pfad, Abschnittstext).

    Wir gehen Zeile für Zeile durch und merken uns, unter welcher
    Überschrift wir gerade stehen. Sobald eine neue Überschrift kommt,
    ist der vorige Abschnitt fertig.
    """
    pfad = {}          # Ebene -> Überschrift, z.B. {1: "SEO", 2: "Technisches SEO"}
    zeilen = []        # Zeilen des aktuellen Abschnitts
    im_codeblock = False  # In ```-Blöcken ist "# Kommentar" KEINE Überschrift

    def aktueller_pfad():
        return " > ".join(pfad[e] for e in sorted(pfad))

    for zeile in text.splitlines():
        if zeile.strip().startswith("```"):
            im_codeblock = not im_codeblock

        ebene = len(zeile) - len(zeile.lstrip("#"))
        ist_ueberschrift = (
            not im_codeblock
            and 1 <= ebene <= 3
            and zeile[ebene:ebene + 1] == " "   # "## Titel", nicht "#hashtag"
        )

        if ist_ueberschrift:
            # Vorigen Abschnitt abschließen ...
            if zeilen:
                yield aktueller_pfad(), "\n".join(zeilen).strip()
            zeilen = []
            # ... und den Pfad aktualisieren: neue Überschrift auf Ebene N
            # löscht alle tieferen Ebenen (ein neues ## beendet das alte ###).
            for e in [e for e in pfad if e >= ebene]:
                del pfad[e]
            pfad[ebene] = zeile[ebene:].strip()
        else:
            zeilen.append(zeile)

    if zeilen:
        yield aktueller_pfad(), "\n".join(zeilen).strip()


def teilen(text, max_zeichen):
    """Teilt einen zu langen Abschnitt an Leerzeilen (Absatzgrenzen).

    Absätze werden gesammelt, bis das nächste die Grenze sprengen würde.
    Lektion aus dem ersten Lauf: Markdown-Listen haben keine Leerzeilen
    zwischen den Punkten, eine ganze Liste war also "ein Absatz" und bis
    zu 7.800 Zeichen lang. Deshalb wird ein Absatz, der allein schon zu
    lang ist, zusätzlich an einfachen Zeilenumbrüchen (= Listenpunkten)
    zerlegt. Ein einzelner Riesen-Listenpunkt bleibt ganz.
    """
    if len(text) <= max_zeichen:
        return [text]
    bausteine = []
    for absatz in text.split("\n\n"):
        if len(absatz) > max_zeichen:
            bausteine.extend(absatz.split("\n"))
        else:
            bausteine.append(absatz)
    teile, aktuell = [], ""
    for absatz in bausteine:
        if aktuell and len(aktuell) + len(absatz) + 2 > max_zeichen:
            teile.append(aktuell)
            aktuell = absatz
        else:
            aktuell = f"{aktuell}\n\n{absatz}" if aktuell else absatz
    if aktuell:
        teile.append(aktuell)
    return teile


def main():
    ZIEL.parent.mkdir(exist_ok=True)
    chunks = []
    for datei in DATEIEN:
        text = datei.read_text(encoding="utf-8")
        text = "\n".join(z for z in text.splitlines() if not z.startswith(RAUSCHEN))
        for pfad, abschnitt in abschnitte(text):
            for nr, stueck in enumerate(teilen(abschnitt, MAX_ZEICHEN)):
                if len(stueck) < MIN_ZEICHEN:
                    continue
                chunks.append({
                    "id": len(chunks),
                    "quelle": NAME,
                    "datei": datei.name,
                    "pfad": pfad,
                    "teil": nr,
                    # Das hier wird später eingebettet: Pfad + Inhalt.
                    "text": f"{pfad}\n\n{stueck}",
                })

    with ZIEL.open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    # Kleine Statistik, damit man sieht, ob das Schneiden vernünftig war.
    laengen = sorted(len(c["text"]) for c in chunks)
    print(f"{len(DATEIEN)} Dateien -> {len(chunks)} Häppchen")
    print(f"Länge: kürzestes {laengen[0]}, Median {laengen[len(laengen)//2]}, "
          f"längstes {laengen[-1]} Zeichen")
    print(f"Über {MAX_ZEICHEN + 200} Zeichen (Riesenabsätze): "
          f"{sum(l > MAX_ZEICHEN + 200 for l in laengen)}")
    print(f"Gespeichert: {ZIEL}")


if __name__ == "__main__":
    main()
