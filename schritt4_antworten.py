"""Schritt 4 von 5: Antworten (Generation).

Idee: Das Sprachmodell weiß nichts über die Firma. Wir geben ihm deshalb
bei JEDER Frage die 3 passendsten Häppchen aus Schritt 3 mit ("Auszüge")
und verbieten ihm, irgendetwas anderes zu benutzen. Das ist das ganze
Geheimnis von RAG: Suche liefert den Stoff, das Modell formuliert nur.

Die Regeln im SYSTEM-Text sind der wichtigste Teil dieser Datei. Ein
Kunden-Bot ist nicht dann gut, wenn er viel weiß, sondern wenn er nie
etwas erfindet (Preise, Zusagen, Förderhöhen) und lieber ans Büro verweist.

Modell: gemma4:12b lokal über Ollama. temperature 0 = keine Zufallsvariation,
gleiche Frage gibt (fast) immer gleiche Antwort. Für Tests wichtig.

Aufruf: python3 schritt4_antworten.py "Deine Frage"
"""

import json
import sys
import urllib.request
from collections.abc import Iterator
from typing import Any

from schritt3_suchen import Suche

OLLAMA = "http://127.0.0.1:11434/api/chat"
MODELL = "gemma4:12b"

# Feste Ausweich-Antwort. Fest im Code, damit der Bot nie eine eigene,
# womöglich falsche Telefonnummer "formuliert".
WEISS_NICHT = ("Dazu habe ich in meinen Unterlagen leider keine Information. "
               "Bitte rufen Sie uns zu den Bürozeiten an: 0123 4567-0.")

# Die Notdienst-Nummer steht fest im Text, statt sie der Suche zu überlassen.
# Lektion aus Lauf 1: Bei "Rohr geplatzt" fand die Suche die Selbsthilfe-
# Tipps, aber nicht das Häppchen mit der Nummer. Was in einem Notfall IMMER
# gesagt werden muss, darf nicht vom Suchglück abhängen.
NOTDIENST = "0123 4567-99"

# Fassung 2 der Regeln. Lauf 1 (Fassung 1) hatte Regel 3 als "Was nicht
# wörtlich in den AUSZÜGEN steht, gibt es für dich nicht". Folge: 3 von 19
# beantwortbaren Fragen abgelehnt, u.a. "Pelletheizung einbauen?", obwohl
# der Auszug "bauen wir nicht neu ein" sagt. Ein Nein ist auch eine Antwort.
SYSTEM = f"""Du bist der Kundenassistent der Wendelin Haustechnik GmbH (Heizung, Sanitär, Klima).

Regeln, ohne Ausnahme:
1. Antworte ausschließlich mit Informationen aus den AUSZÜGEN unten. Benutze kein Allgemeinwissen.
2. Wenn ein AUSZUG sagt, dass die Firma etwas NICHT macht oder NICHT zusagt, ist das eine Antwort: sag freundlich Nein und nenne, was der Auszug stattdessen empfiehlt.
3. Wenn die AUSZÜGE die Frage nur teilweise beantworten, gib den Teil, der drin steht, und biete für den Rest einen Vor-Ort-Termin oder einen Anruf an.
4. Nur wenn KEIN Auszug etwas zur Frage sagt, antworte genau mit diesem Satz und sonst nichts:
   {WEISS_NICHT}
5. Erfinde nie Preise, Zeiten, Zusagen, Marken, Förderhöhen oder Leistungen, die nicht in den AUSZÜGEN stehen.
6. Bei einem Notfall (Wasser läuft aus, Heizung im Winter komplett aus) nenne immer die Notdienst-Nummer {NOTDIENST}. Bei Gasgeruch zuerst 112 oder Gas-Notruf, wie im Auszug.
7. Schreib kurz und freundlich, in der Sie-Form, höchstens 4 Sätze.
8. Schreib am Ende in eckigen Klammern, welche Auszüge du benutzt hast, z.B. [Quelle: 1] oder [Quelle: 1, 3]."""


def auszuege_text(treffer: list[dict[str, Any]]) -> str:
    """Formatiert die Häppchen nummeriert, damit das Modell sie zitieren kann."""
    return "\n\n".join(f"AUSZUG {nr}:\n{t['text']}" for nr, t in enumerate(treffer, 1))


def anfrage_bauen(frage: str, treffer: list[dict[str, Any]], stream: bool) -> urllib.request.Request:
    """Baut die Anfrage an Ollama. Ein Ort für beide Wege (am Stück / gestreamt),
    damit Prüfset und Chat-Demo garantiert dieselben Regeln und Auszüge benutzen."""
    nachricht = f"AUSZÜGE:\n\n{auszuege_text(treffer)}\n\nFRAGE DES KUNDEN: {frage}"
    return urllib.request.Request(
        OLLAMA,
        data=json.dumps({
            "model": MODELL,
            "stream": stream,
            "think": False,
            "options": {"temperature": 0},
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": nachricht},
            ],
        }).encode(),
        headers={"Content-Type": "application/json"},
    )


def antworten(frage: str, suche: Suche) -> tuple[str, list[dict[str, Any]]]:
    """Antwort am Stück (für Prüfset und Kommandozeile)."""
    treffer = suche.suchen(frage)
    with urllib.request.urlopen(anfrage_bauen(frage, treffer, stream=False), timeout=300) as a:
        daten = json.load(a)
    return daten["message"]["content"].strip(), treffer


def antwort_stueckweise(frage: str, treffer: list[dict[str, Any]]) -> Iterator[str]:
    """Antwort Wort für Wort (für die Chat-Demo).

    Mit stream=True schickt Ollama eine JSON-Zeile pro Textstück. Wir reichen
    jedes Stück sofort weiter, statt 15 Sekunden auf den ganzen Text zu warten.
    Die Suche läuft vorher getrennt, damit die Demo die Auszüge schon zeigen
    kann, bevor das erste Wort kommt.
    """
    with urllib.request.urlopen(anfrage_bauen(frage, treffer, stream=True), timeout=300) as a:
        for zeile in a:
            if not zeile.strip():
                continue
            daten = json.loads(zeile)
            if daten.get("error"):
                raise RuntimeError(daten["error"])
            stueck = daten.get("message", {}).get("content", "")
            if stueck:
                yield stueck
            if daten.get("done"):
                return


if __name__ == "__main__":
    frage = " ".join(sys.argv[1:]) or "Was kostet es, wenn ihr am Sonntag kommt?"
    antwort, treffer = antworten(frage, Suche())
    print(f"FRAGE:   {frage}\nANTWORT: {antwort}\n")
    for nr, t in enumerate(treffer, 1):
        print(f"  Auszug {nr}: {t['wert']:.3f}  {t['pfad']}")
