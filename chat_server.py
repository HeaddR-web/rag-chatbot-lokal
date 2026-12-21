"""Chat-Demo: kleiner Webserver um das RAG aus Schritt 1 bis 4.

Starten:  python3 chat_server.py        (dann http://localhost:8840 öffnen)
          python3 chat_server.py --port 8842   (zweite Instanz, z. B. zum Testen)

Was er tut:
  GET  /            die Chat-Seite Kundenbot (chat/index.html)
  GET  /intern      die Chat-Seite Firmen-Wissen intern (chat/intern.html)
  GET  /tokens.css  Farben und Schriften der Seite
  GET  /fonts/...    die Schriftdateien (lokal, kein Google)
  POST /api/frage   {"frage": "..."}  ->  Antwort als Zeilenstrom (NDJSON):
        {"typ":"auszuege", "daten":[...]}      sofort nach der Suche
        {"typ":"text", "t":"..."}              Stück für Stück
        {"typ":"fertig", "weiss_nicht":bool}   am Ende
        {"typ":"fehler", "meldung":"..."}      wenn etwas schiefgeht
  POST /api/intern-frage {"frage": "...", "rolle": "monteur|buero|chef"}
        gleicher Zeilenstrom, Suche nur in den Ordnern der Rolle
        (intern_antworten.py). Unbekannte oder fehlende Rolle = 400.
        DEMO-GRENZE: die Rolle wählt hier der Browser. Im Betrieb muss sie
        vom Login auf dem Server kommen, sonst kann jeder "chef" schicken.

Sicherheit (Demo auf dem eigenen Mac, trotzdem sauber):
  - lauscht nur auf 127.0.0.1, ist also im WLAN nicht erreichbar
  - liefert nur fest benannte Dateien aus, keine Pfade aus der Anfrage
  - Host- und Origin-Prüfung gegen DNS-Rebinding (eine fremde Webseite im
    Browser könnte sonst Fragen an den lokalen Server schicken)
  - Frage höchstens 500 Zeichen, Anfrage höchstens 4 KB, nur gültiges JSON

Ollama: läuft es nicht, startet der Server es selbst und beendet es wieder.
"""

import atexit
import errno
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER))
import intern_antworten  # noqa: E402
from schritt3_suchen import Suche  # noqa: E402
from schritt4_antworten import WEISS_NICHT, antwort_stueckweise  # noqa: E402

PORT = 8840
if "--port" in sys.argv:
    try:
        PORT = int(sys.argv[sys.argv.index("--port") + 1])
    except (IndexError, ValueError):
        sys.exit("Aufruf: python3 chat_server.py [--port 1024-65535]")
    if not 1024 <= PORT <= 65535:
        sys.exit("Port muss zwischen 1024 und 65535 liegen")
ERLAUBTE_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
ERLAUBTE_ORIGINS = {f"http://{h}" for h in ERLAUBTE_HOSTS}
MAX_FRAGE = 500
MAX_KOERPER = 4096
DATEIEN = {  # URL -> (Datei, Typ). Nur diese, sonst 404.
    "/": (HIER / "chat" / "index.html", "text/html; charset=utf-8"),
    "/intern": (HIER / "chat" / "intern.html", "text/html; charset=utf-8"),
    "/tokens.css": (HIER / "chat" / "tokens.css", "text/css; charset=utf-8"),
    "/fonts/barlow-condensed-latin-700.woff2": (HIER / "chat" / "fonts" / "barlow-condensed-latin-700.woff2", "font/woff2"),
    "/fonts/barlow-condensed-latin-ext-700.woff2": (HIER / "chat" / "fonts" / "barlow-condensed-latin-ext-700.woff2", "font/woff2"),
}
OLLAMA_BIN = shutil.which("ollama")
_ollama_kind: subprocess.Popen[bytes] | None = None
SUCHE: Suche  # lädt main(), damit ein Import noch keinen Index braucht


def ollama_laeuft() -> bool:
    try:
        urllib.request.urlopen("http://127.0.0.1:11434/api/version", timeout=2).read()
        return True
    except (urllib.error.URLError, OSError):
        return False


def ollama_sicherstellen() -> None:
    """Startet Ollama nur, wenn es nicht schon läuft, und merkt sich das Kind."""
    global _ollama_kind
    if ollama_laeuft():
        return
    if OLLAMA_BIN is None:
        sys.exit("Ollama ist nicht installiert: https://ollama.com")
    print("Ollama läuft nicht, starte es für die Dauer der Demo ...")
    env = dict(os.environ, OLLAMA_FLASH_ATTENTION="1", OLLAMA_KV_CACHE_TYPE="q8_0")
    _ollama_kind = subprocess.Popen([OLLAMA_BIN, "serve"], env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        if ollama_laeuft():
            return
        time.sleep(0.5)
    sys.exit("Ollama ließ sich nicht starten")


def ollama_beenden() -> None:
    if _ollama_kind and _ollama_kind.poll() is None:
        _ollama_kind.terminate()


class Handler(BaseHTTPRequestHandler):
    server_version = "WendelinDemo"

    def log_message(self, fmt: str, *args: Any) -> None:  # kurz und ohne Fragetexte im Log
        sys.stderr.write(f"{self.command} {self.path} {args[1] if len(args) > 1 else ''}\n")

    def _host_ok(self) -> bool:
        if self.headers.get("Host") not in ERLAUBTE_HOSTS:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin in ERLAUBTE_ORIGINS

    def _antwort(self, status: int, typ: str, koerper: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(koerper)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(koerper)

    def _fehler(self, status: int, meldung: str) -> None:
        self._antwort(status, "application/json; charset=utf-8",
                      json.dumps({"typ": "fehler", "meldung": meldung}, ensure_ascii=False).encode())

    def do_GET(self) -> None:
        if not self._host_ok():
            return self._fehler(403, "Host nicht erlaubt")
        eintrag = DATEIEN.get(self.path.split("?", 1)[0])
        if not eintrag:
            return self._fehler(404, "Nicht gefunden")
        datei, typ = eintrag
        inhalt = datei.read_bytes()
        if datei.suffix == ".html":
            # tokens.css direkt einsetzen: eine Anfrage weniger, die das erste Bild blockiert.
            css = (HIER / "chat" / "tokens.css").read_bytes()
            inhalt = inhalt.replace(b'<link rel="stylesheet" href="/tokens.css">', b"<style>" + css + b"</style>", 1)
        self._antwort(200, typ, inhalt)

    def do_POST(self) -> None:
        if not self._host_ok():
            return self._fehler(403, "Host nicht erlaubt")
        if self.path not in ("/api/frage", "/api/intern-frage"):
            return self._fehler(404, "Nicht gefunden")
        intern = self.path == "/api/intern-frage"
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self._fehler(415, "Nur JSON")
        try:
            laenge = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._fehler(400, "Content-Length ungültig")
        if not 0 < laenge <= MAX_KOERPER:
            return self._fehler(413, "Anfrage zu groß oder leer")
        try:
            daten = json.loads(self.rfile.read(laenge))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return self._fehler(400, "Kein gültiges JSON")
        frage = daten.get("frage") if isinstance(daten, dict) else None
        if not isinstance(frage, str) or not frage.strip():
            return self._fehler(400, "Feld 'frage' fehlt")
        frage = " ".join(frage.split())  # Zeilenumbrüche und Mehrfach-Leerzeichen raus
        if len(frage) > MAX_FRAGE:
            return self._fehler(400, f"Frage zu lang (höchstens {MAX_FRAGE} Zeichen)")
        rolle = daten.get("rolle", "")
        if intern and (not isinstance(rolle, str) or rolle not in intern_antworten.ROLLEN):
            return self._fehler(400, "Feld 'rolle' fehlt oder unbekannt")

        # Ab hier Zeilenstrom: Kopf senden, dann Zeile für Zeile.
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

        def zeile(obj: dict[str, Any]) -> None:
            self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode())
            self.wfile.flush()

        try:
            if intern:
                treffer = intern_antworten.suche_fuer(rolle).suchen(frage)
                stueckweise, weiss_nicht = intern_antworten.antwort_stueckweise, intern_antworten.WEISS_NICHT
            else:
                treffer = SUCHE.suchen(frage)
                stueckweise, weiss_nicht = antwort_stueckweise, WEISS_NICHT
            zeile({"typ": "auszuege", "daten": [
                {"pfad": t["pfad"], "wert": round(t["wert"], 3), "text": t["text"],
                 **({"bereich": t["bereich"]} if intern else {})} for t in treffer]})
            gesamt = ""
            for stueck in stueckweise(frage, treffer):
                gesamt += stueck
                zeile({"typ": "text", "t": stueck})
            zeile({"typ": "fertig", "weiss_nicht": weiss_nicht in gesamt})
        except (BrokenPipeError, ConnectionResetError):
            pass  # Browser hat abgebrochen, nichts mehr zu tun
        except Exception as e:  # noqa: BLE001 (Ollama weg, Modell fehlt o.ä.: der Kopf ist schon raus, die Seite braucht ein Ende)
            try:
                zeile({"typ": "fehler", "meldung": f"Technischer Fehler: {type(e).__name__}"})
            except OSError:
                pass


def main() -> None:
    global SUCHE
    ollama_sicherstellen()
    atexit.register(ollama_beenden)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    SUCHE = Suche()
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError as e:
        if e.errno == errno.EADDRINUSE:  # Port belegt
            sys.exit(f"Port {PORT} ist schon belegt. Die Demo läuft vermutlich schon: http://localhost:{PORT}")
        raise
    print(f"Chat-Demo läuft: http://localhost:{PORT}  (intern: http://localhost:{PORT}/intern)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
