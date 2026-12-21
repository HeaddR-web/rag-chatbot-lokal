"""Weist der Chat-Server ab, was er abweisen soll? Läuft ohne Ollama.

Gestartet wird der echte Server auf einem freien Port. Ersetzt sind nur die
Suche und das Sprachmodell. Die Grenzwerte (500 Zeichen, 4096 Byte) stehen
fest im Test, damit eine verschobene Grenze im Server auffällt.
"""

import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

from hilfe import WURZEL  # noqa: F401  (setzt den Suchpfad)

import chat_server
import intern_antworten

TREFFER = [{"pfad": "Preise > Monteur", "wert": 0.71234, "text": "89 Euro", "bereich": "alle", "datei": "x.md"}]


class ErsatzSuche:
    def __init__(self):
        self.fragen = []

    def suchen(self, frage):
        self.fragen.append(frage)
        return TREFFER


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.suche = ErsatzSuche()
        self.rollen = []

        def suche_fuer(rolle):
            self.rollen.append(rolle)
            return self.suche

        server = ThreadingHTTPServer(("127.0.0.1", 0), chat_server.Handler)
        self.port = server.server_address[1]
        self.host = f"127.0.0.1:{self.port}"
        for ziel, name, wert in (
            (chat_server, "ERLAUBTE_HOSTS", {self.host}),
            (chat_server, "ERLAUBTE_ORIGINS", {f"http://{self.host}"}),
            (chat_server, "SUCHE", self.suche),
            (chat_server, "antwort_stueckweise", lambda f, t: iter(["89 ", "Euro"])),
            (chat_server.Handler, "log_message", lambda *a: None),
            (intern_antworten, "suche_fuer", suche_fuer),
            (intern_antworten, "antwort_stueckweise", lambda f, t: iter([intern_antworten.WEISS_NICHT])),
        ):
            patch = mock.patch.object(ziel, name, wert, create=name == "SUCHE")
            patch.start()
            self.addCleanup(patch.stop)
        faden = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        faden.start()
        self.addCleanup(faden.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def senden(self, methode, pfad, koerper=None, **kopf):
        """kopf: Unterstrich statt Bindestrich, None lässt eine Zeile weg."""
        zeilen = {"Host": self.host}
        if koerper is not None:
            zeilen |= {"Content-Type": "application/json", "Content-Length": str(len(koerper))}
        zeilen |= {k.replace("_", "-"): v for k, v in kopf.items()}
        verbindung = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(verbindung.close)
        verbindung.putrequest(methode, pfad, skip_host=True, skip_accept_encoding=True)
        for name, wert in zeilen.items():
            if wert is not None:
                verbindung.putheader(name, wert)
        verbindung.endheaders(koerper)
        antwort = verbindung.getresponse()
        return antwort.status, antwort.read()

    def fragen(self, pfad="/api/frage", **daten):
        return self.senden("POST", pfad, json.dumps(daten).encode())

    def nichts_gesucht(self):
        self.assertEqual((self.suche.fragen, self.rollen), ([], []), "abgewiesene Anfrage hat trotzdem gesucht")

    # --- was durchgehen muss ------------------------------------------------

    def test_kundenfrage_kommt_als_zeilenstrom_zurueck(self):
        status, koerper = self.fragen(frage="  Was kostet\n ein Monteur? ")
        self.assertEqual(status, 200)
        zeilen = [json.loads(z) for z in koerper.splitlines()]
        self.assertEqual([z["typ"] for z in zeilen], ["auszuege", "text", "text", "fertig"])
        self.assertEqual(zeilen[0]["daten"], [{"pfad": "Preise > Monteur", "wert": 0.712, "text": "89 Euro"}])
        self.assertFalse(zeilen[-1]["weiss_nicht"])
        self.assertEqual(self.suche.fragen, ["Was kostet ein Monteur?"])

    def test_interne_frage_nutzt_die_geschickte_rolle(self):
        status, koerper = self.fragen("/api/intern-frage", frage="Urlaub?", rolle="monteur")
        self.assertEqual(status, 200)
        self.assertEqual(self.rollen, ["monteur"])
        self.assertTrue(json.loads(koerper.splitlines()[-1])["weiss_nicht"])

    def test_eigene_seite_darf_fragen(self):
        status, _ = self.senden("POST", "/api/frage", b'{"frage": "Hallo?"}', Origin=f"http://{self.host}")
        self.assertEqual(status, 200)

    def test_seiten_werden_ausgeliefert(self):
        for pfad in ("/", "/intern", "/tokens.css", "/?a=1"):
            with self.subTest(pfad=pfad):
                self.assertEqual(self.senden("GET", pfad)[0], 200)

    # --- was abgewiesen werden muss -----------------------------------------

    def test_fremder_host(self):
        for host in ("boese.example", f"boese.example:{self.port}", "127.0.0.1", None):
            with self.subTest(host=host):
                self.assertEqual(self.senden("GET", "/", Host=host)[0], 403)
                self.assertEqual(self.senden("POST", "/api/frage", b'{"frage": "x"}', Host=host)[0], 403)
        self.nichts_gesucht()

    def test_fremde_webseite(self):
        for origin in ("http://boese.example", "null", f"https://{self.host}", f"http://{self.host}.boese.example"):
            with self.subTest(origin=origin):
                self.assertEqual(self.senden("POST", "/api/frage", b'{"frage": "x"}', Origin=origin)[0], 403)
        self.nichts_gesucht()

    def test_nur_benannte_dateien(self):
        for pfad in ("/chat_server.py", "/../chat_server.py", "/%2e%2e/chat_server.py", "//etc/passwd",
                     "/intern/chef/07-kalkulation-und-einkauf.md", "/fonts/", "/api/frage"):
            with self.subTest(pfad=pfad):
                self.assertEqual(self.senden("GET", pfad)[0], 404)

    def test_unbekannte_oder_fehlende_rolle(self):
        for rolle in ("gast", "", "Chef", None, ["chef"], {"chef": 1}, 1):
            with self.subTest(rolle=rolle):
                self.assertEqual(self.fragen("/api/intern-frage", frage="Urlaub?", rolle=rolle)[0], 400)
        self.assertEqual(self.fragen("/api/intern-frage", frage="Urlaub?")[0], 400)
        self.nichts_gesucht()

    def test_laenge_der_frage(self):
        self.assertEqual(self.fragen(frage="a" * 500)[0], 200)
        self.suche.fragen.clear()
        self.assertEqual(self.fragen(frage="a" * 501)[0], 400)
        self.nichts_gesucht()

    def test_groesse_der_anfrage(self):
        def anfrage(byte):
            kern = b'{"frage": "x"}'
            return kern + b" " * (byte - len(kern))
        self.assertEqual(self.senden("POST", "/api/frage", anfrage(4096))[0], 200)
        self.suche.fragen.clear()
        self.assertEqual(self.senden("POST", "/api/frage", anfrage(4097))[0], 413)
        self.assertEqual(self.senden("POST", "/api/frage", b"")[0], 413)
        self.assertEqual(self.senden("POST", "/api/frage", b'{"frage": "x"}', Content_Length="-1")[0], 413)
        self.nichts_gesucht()

    def test_kaputte_anfragen(self):
        for name, koerper, kopf, soll in (
            ("kein JSON-Typ", b'{"frage": "x"}', {"Content_Type": "text/plain"}, 415),
            ("Länge keine Zahl", b'{"frage": "x"}', {"Content_Length": "abc"}, 400),
            ("kein JSON", b"frage=x", {}, 400),
            ("kein UTF-8", b'{"frage": "\xff"}', {}, 400),
            ("tief verschachtelt", b"[" * 4096, {}, 400),
            ("Liste statt Objekt", b'["frage"]', {}, 400),
            ("Frage fehlt", b"{}", {}, 400),
            ("Frage leer", b'{"frage": "  "}', {}, 400),
            ("Frage keine Zeichenkette", b'{"frage": 5}', {}, 400),
        ):
            with self.subTest(name):
                self.assertEqual(self.senden("POST", "/api/frage", koerper, **kopf)[0], soll)
        self.assertEqual(self.senden("POST", "/api/anders", b'{"frage": "x"}')[0], 404)
        self.nichts_gesucht()

    def test_modellfehler_verraet_keine_einzelheiten(self):
        def kaputt(frage, treffer):
            yield "89 "
            raise RuntimeError("geheimer Pfad /Users/x")
        with mock.patch.object(chat_server, "antwort_stueckweise", kaputt):
            status, koerper = self.fragen(frage="Preis?")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(koerper.splitlines()[-1]),
                         {"typ": "fehler", "meldung": "Technischer Fehler: RuntimeError"})
        self.assertNotIn(b"geheim", koerper)


if __name__ == "__main__":
    unittest.main()
