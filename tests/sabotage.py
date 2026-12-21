"""Merken die Tests, wenn jemand den Schutz ausbaut?

Kopiert das Projekt in einen Wegwerf-Ordner, baut dort je Lauf genau einen
Fehler ein und startet die Tests. Als gefangen zählt nur ein Lauf, in dem ein
Test ein falsches Ergebnis meldet ("FAIL:"). Ein Absturz ("ERROR:") allein
beweist nichts, der Fehler könnte dann auch im Einbau selbst liegen.

Aufruf: python3 tests/sabotage.py
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
FEHLER = [
    # (Was kaputt gemacht wird, Datei, Original, Ersatz)
    ("Monteur sieht den Chef-Ordner", "intern_antworten.py",
     '"monteur": ("alle",)', '"monteur": ("alle", "chef")'),
    ("Büro sieht den Chef-Ordner", "intern_antworten.py",
     '"buero": ("alle", "buero")', '"buero": ("alle", "buero", "chef")'),
    ("Chef sieht zu wenig", "intern_antworten.py",
     '"chef": ("alle", "buero", "chef")', '"chef": ("alle", "chef")'),
    ("Rolle wird ignoriert, alle suchen überall", "intern_antworten.py",
     "self.bereiche = ROLLEN[rolle]", 'self.bereiche = ROLLEN["chef"]'),
    ("alle Rollen teilen sich eine Suche", "intern_antworten.py",
     "    return _suchen[rolle]", "    return next(iter(_suchen.values()))"),
    ("vertauschter Index fällt nicht auf", "intern_antworten.py",
     "        if fremd:", "        if False:"),
    ("Suche liefert die schlechtesten Treffer", "intern_antworten.py",
     "np.argsort(-werte)", "np.argsort(werte)"),
    ("Host wird nicht geprüft", "chat_server.py",
     'if self.headers.get("Host") not in ERLAUBTE_HOSTS:', "if False:"),
    ("Origin wird nicht geprüft", "chat_server.py",
     "return origin is None or origin in ERLAUBTE_ORIGINS", "return True"),
    ("Origin nur am Anfang verglichen", "chat_server.py",
     "origin in ERLAUBTE_ORIGINS", "origin.startswith(tuple(ERLAUBTE_ORIGINS))"),
    ("Dateien nach Pfad aus der Anfrage", "chat_server.py",
     'eintrag = DATEIEN.get(self.path.split("?", 1)[0])',
     'n = HIER / self.path.split("?", 1)[0].strip("/"); '
     'eintrag = DATEIEN.get(self.path.split("?", 1)[0]) or ((n, "text/plain") if n.is_file() else None)'),
    ("Anfrage darf ein Byte zu groß sein", "chat_server.py",
     "MAX_KOERPER = 4096", "MAX_KOERPER = 4097"),
    ("Frage darf ein Zeichen zu lang sein", "chat_server.py",
     "MAX_FRAGE = 500", "MAX_FRAGE = 501"),
    ("unbekannte Rolle wird zum Chef", "chat_server.py",
     "return self._fehler(400, \"Feld 'rolle' fehlt oder unbekannt\")", 'rolle = "chef"'),
    ("Inhaltstyp egal", "chat_server.py",
     'if not self.headers.get("Content-Type", "").startswith("application/json"):', "if False:"),
    ("Fehlermeldung verrät Einzelheiten", "chat_server.py",
     "{type(e).__name__}", "{e}"),
    ("fehlender Vektor fällt nicht auf", "schritt2_einbetten.py",
     "if len(vektoren) != len(texte):", "if False:"),
    ("Vektoren werden nicht normiert", "schritt2_einbetten.py",
     "return matrix / laengen", "return matrix"),
    ("Kundenbot verschluckt einen Modellfehler", "schritt4_antworten.py",
     'if daten.get("error"):', "if False:"),
    ("interner Bot verschluckt einen Modellfehler", "intern_antworten.py",
     'if daten.get("error"):', "if False:"),
    ("Auszüge fehlen in der Anfrage ans Modell", "schritt4_antworten.py",
     "{auszuege_text(treffer)}", ""),
]


def main():
    ueberlebt = 0
    with tempfile.TemporaryDirectory() as ablage:
        kopie = Path(ablage) / "projekt"
        shutil.copytree(WURZEL, kopie, ignore=shutil.ignore_patterns(".git", ".venv", "daten", "__pycache__", "bilder"))

        def testen():
            # -B: ohne Bytecode, sonst könnte ein Lauf den alten Stand einer Datei benutzen.
            return subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"],
                                  cwd=kopie, capture_output=True, text=True, timeout=120, check=False)

        if testen().returncode != 0:
            print("ABBRUCH: Die Tests sind schon ohne Sabotage rot.")
            return 2
        for was, name, original, ersatz in FEHLER:
            datei = kopie / name
            heil = datei.read_text(encoding="utf-8")
            if heil.count(original) != 1:
                print(f"ABBRUCH: Stelle für {was!r} nicht genau einmal in {name} gefunden.")
                return 2
            datei.write_text(heil.replace(original, ersatz), encoding="utf-8")
            gefangen = "\nFAIL: " in "\n" + testen().stderr
            datei.write_text(heil, encoding="utf-8")
            ueberlebt += not gefangen
            print(f"  {'gefangen ' if gefangen else 'ÜBERLEBT '} {was}")
    print(f"Sabotage: {len(FEHLER) - ueberlebt}/{len(FEHLER)} gefangen")
    return 1 if ueberlebt else 0


if __name__ == "__main__":
    sys.exit(main())
