"""Umgang mit Ollama: richtige Anfrage, und kein stilles Weitermachen bei Fehlern.

Statt Ollama antwortet ein kleiner Ersatz-Server auf einem freien Port. Er
merkt sich, was ankam, und schickt zurück, was der Test vorgibt.
"""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import hilfe  # noqa: F401 (setzt den Suchpfad)

import intern_antworten
import schritt2_einbetten
import schritt4_antworten

TREFFER = [{"text": "Notdienst am Sonntag: 149 Euro", "datei": "01-preise.md"}]


class OllamaTest(unittest.TestCase):
    def setUp(self):
        self.angekommen = []
        self.antwort = b""
        test = self

        class Ersatz(BaseHTTPRequestHandler):
            def do_POST(self):
                test.angekommen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.send_header("Content-Length", str(len(test.antwort)))
                self.end_headers()
                self.wfile.write(test.antwort)

            def log_message(self, fmt, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Ersatz)
        for modul in (schritt2_einbetten, schritt4_antworten, intern_antworten):
            patch = mock.patch.object(modul, "OLLAMA", f"http://127.0.0.1:{server.server_address[1]}/")
            patch.start()
            self.addCleanup(patch.stop)
        faden = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        faden.start()
        self.addCleanup(faden.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def zeilen(self, *objekte):
        self.antwort = b"".join(json.dumps(o).encode() + b"\n" for o in objekte)

    def test_frage_wird_auf_laenge_eins_gebracht(self):
        self.zeilen({"embeddings": [[3.0, 4.0]]})
        vektor = schritt2_einbetten.frage_einbetten("Was kostet das?")
        self.assertEqual([round(float(x), 4) for x in vektor], [0.6, 0.8])
        self.assertEqual(self.angekommen, [{"model": "bge-m3", "input": ["Was kostet das?"]}])

    def test_fehlender_vektor_bricht_ab(self):
        """Sonst zeigte ab der Lücke jeder Treffer auf den falschen Text."""
        self.zeilen({"embeddings": [[1.0, 0.0]]})
        try:
            ergebnis = schritt2_einbetten.einbetten(["eins", "zwei"])
        except RuntimeError as e:
            self.assertIn("2 Texte geschickt, 1 Vektoren bekommen", str(e))
        else:
            self.fail(f"zwei Texte, ein Vektor, trotzdem angenommen: {ergebnis}")

    def test_antwort_kommt_stueck_fuer_stueck_und_endet_bei_done(self):
        self.zeilen({"message": {"content": "149 "}}, {"message": {"content": "Euro"}},
                    {"message": {"content": ""}, "done": True}, {"message": {"content": "Nachlauf"}})
        for modul in (schritt4_antworten, intern_antworten):
            with self.subTest(modul=modul.__name__):
                self.assertEqual(list(modul.antwort_stueckweise("Sonntag?", TREFFER)), ["149 ", "Euro"])

    def test_fehler_mitten_im_strom_wird_gemeldet(self):
        self.zeilen({"message": {"content": "149 "}}, {"error": "Modell abgestürzt"})
        for modul in (schritt4_antworten, intern_antworten):
            with self.subTest(modul=modul.__name__):
                try:
                    text = "".join(modul.antwort_stueckweise("Sonntag?", TREFFER))
                except RuntimeError as e:
                    self.assertIn("Modell abgestürzt", str(e))
                else:
                    self.fail(f"halbe Antwort ging als ganze durch: {text!r}")

    def test_modell_bekommt_regeln_auszuege_und_frage(self):
        self.zeilen({"message": {"content": " 149 Euro \n"}})
        suche = mock.Mock()
        suche.suchen.return_value = TREFFER
        antwort, treffer = schritt4_antworten.antworten("Was kostet Sonntag?", suche)
        self.assertEqual((antwort, treffer), ("149 Euro", TREFFER))
        regeln, frage = self.angekommen[0]["messages"]
        self.assertEqual((regeln["role"], frage["role"]), ("system", "user"))
        self.assertIn("Notdienst am Sonntag: 149 Euro", frage["content"])
        self.assertIn("Was kostet Sonntag?", frage["content"])
        self.assertEqual(self.angekommen[0]["options"], {"temperature": 0})


if __name__ == "__main__":
    unittest.main()
