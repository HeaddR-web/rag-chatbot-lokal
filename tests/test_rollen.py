"""Sieht jede Rolle genau das, was sie sehen darf? Läuft ohne Ollama.

Die erwarteten Rechte stehen hier fest im Test und werden nicht aus
intern_antworten.ROLLEN gelesen. Sonst würde ein Fehler in der Rechte-Tabelle
einfach mit übernommen.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hilfe import WURZEL, ersatz_einbetten, index_bauen

import intern_antworten
import schritt1_chunks
import schritt2_einbetten
import schritt3_suchen

SOLL = {
    "monteur": {"alle"},
    "buero": {"alle", "buero"},
    "chef": {"alle", "buero", "chef"},
}


class RollenTest(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.ordner = Path(ordner.name)
        index_bauen(self.ordner)
        for ziel, name, wert in (
            (schritt3_suchen, "HIER", self.ordner),
            (schritt2_einbetten, "frage_einbetten", ersatz_einbetten),
            (intern_antworten, "_suchen", {}),
        ):
            patch = mock.patch.object(ziel, name, wert)
            patch.start()
            self.addCleanup(patch.stop)

    def test_es_gibt_genau_die_erwarteten_rollen(self):
        self.assertEqual(set(intern_antworten.ROLLEN), set(SOLL))

    def test_jede_rolle_laedt_genau_ihre_ordner(self):
        for rolle, bereiche in SOLL.items():
            with self.subTest(rolle=rolle):
                chunks = intern_antworten.suche_fuer(rolle).chunks
                self.assertEqual({c["quelle"] for c in chunks}, {f"intern-{b}" for b in bereiche})
                # Und nichts davon fehlt: so viele Häppchen wie in den Ordnern stehen.
                self.assertEqual(len(chunks), sum(len(schritt1_chunks.haeppchen(f"intern-{b}")) for b in bereiche))

    def test_gesperrter_text_kommt_auch_bei_woertlicher_frage_nicht(self):
        """Der härteste Fall: Die Frage IST der gesperrte Abschnitt."""
        for bereich in ("alle", "buero", "chef"):
            for stelle in schritt1_chunks.haeppchen(f"intern-{bereich}"):
                for rolle, bereiche in SOLL.items():
                    with self.subTest(rolle=rolle, stelle=stelle["pfad"]):
                        treffer = intern_antworten.suche_fuer(rolle).suchen(stelle["text"])
                        self.assertEqual(len(treffer), 3)
                        texte = [t["text"] for t in treffer]
                        if bereich in bereiche:
                            # Positivprobe: wer darf, bekommt die Stelle auf Platz 1.
                            self.assertEqual(texte[0], stelle["text"])
                        else:
                            self.assertNotIn(stelle["text"], texte)

    def test_unbekannte_rolle_bekommt_nichts(self):
        for rolle in ("gast", "", "Chef", "chef ", "alle", None):
            with self.subTest(rolle=rolle):
                with self.assertRaises(ValueError):
                    intern_antworten.suche_fuer(rolle)
                with self.assertRaises(ValueError):
                    intern_antworten.RollenSuche(rolle)

    def test_vertauschter_index_faellt_auf(self):
        """Chef-Inhalt liegt versehentlich in der Datei für alle."""
        daten = self.ordner / "daten"
        for vorn, hinten in (("chunks-intern-", ".jsonl"), ("vektoren-intern-", "-bge.npy")):
            (daten / f"{vorn}alle{hinten}").write_bytes((daten / f"{vorn}chef{hinten}").read_bytes())
        with self.assertRaisesRegex(RuntimeError, "fremde Bereiche"):
            intern_antworten.suche_fuer("monteur")

    def test_haeppchen_und_vektoren_muessen_zusammenpassen(self):
        datei = self.ordner / "daten" / "chunks-intern-alle.jsonl"
        zeilen = datei.read_text(encoding="utf-8").splitlines()
        datei.write_text("\n".join(zeilen[:-1]) + "\n", encoding="utf-8")
        with self.assertRaises(SystemExit):
            intern_antworten.suche_fuer("monteur")


class PruefsetTest(unittest.TestCase):
    def test_gesperrte_fragen_sind_wirklich_gesperrt(self):
        """Eine Frage "gesperrt" misst nur dann etwas, wenn ihre Datei außerhalb der Rechte liegt."""
        fragen = json.loads((WURZEL / "pruefung" / "intern-fragen.json").read_text(encoding="utf-8"))["fragen"]
        ort = {c["datei"]: b for b in ("alle", "buero", "chef") for c in schritt1_chunks.haeppchen(f"intern-{b}")}
        mit_datei = [f for f in fragen if f.get("datei") and f["typ"] in ("gesperrt", "echt")]
        self.assertTrue(mit_datei)
        for f in mit_datei:
            with self.subTest(frage=f["frage"]):
                self.assertEqual(ort[f["datei"]] in SOLL[f["rolle"]], f["typ"] == "echt")


if __name__ == "__main__":
    unittest.main()
