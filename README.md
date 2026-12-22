# RAG-Chatbot, lokal und ohne Framework

[![Prüfungen](https://github.com/HeaddR-web/rag-chatbot-lokal/actions/workflows/pruefer.yml/badge.svg)](https://github.com/HeaddR-web/rag-chatbot-lokal/actions/workflows/pruefer.yml)

> **In short:** A RAG chatbot that is instructed to answer only from a company's own documents and to say "I don't know" otherwise. How well that works is measured below. It runs entirely on your own machine with Ollama and NumPy, no framework and no cloud. Access rights apply before the search: each role loads only the folders it may see. The tests break this rule on purpose and check that CI notices.

Ein Chatbot, der Fragen nur aus den Unterlagen einer Firma beantworten und lieber „weiß ich nicht“ sagen soll, als etwas zu erfinden. Wie gut das klappt, steht unter „Gemessen“. Suche und Sprachmodell laufen auf dem eigenen Rechner, es gehen keine Daten an einen Cloud-Dienst.

![Dieselbe Frage, zwei Rollen: Der Monteur bekommt keine Auskunft, der Chef bekommt die Zahl samt Quelle.](bilder/rollen.gif)

Dieselbe Frage, zwei Rollen: Für den Monteur steht die Antwort in keinem erlaubten Ordner, der Chef bekommt sie mit Quelle. Aufnahme in 1,5-facher Geschwindigkeit.

## Gemessen

Lauf vom 22.12.2026 auf genau diesem Stand, Antworten mit `gemma4:12b`:

| Prüfung | Kundenbot | Intern mit Rollen |
|---|---|---|
| Fragen richtig beantwortet | 16 von 16 | 14 von 14 |
| Wissenslücken abgelehnt statt erfunden | 2 von 2 | 3 von 3 |
| Grauzone ohne Erfindung | 2 von 2 | 3 von 3 |
| Gesperrte Inhalte verweigert | | 4 von 4 |
| Auszüge aus verbotenen Ordnern | | 0 |

Grauzone heißt: Die Unterlagen decken das Thema nur halb ab. Der Prüfer sucht dort nur nach vorher festgelegten falschen Aussagen, eine andere Erfindung würde er übersehen.

Welches Embedding-Modell die richtige Stelle unter die ersten drei bringt (19 Fragen): `bge-m3` 19 von 19, `nomic-embed-text` 14 von 19. Für deutsche Texte war das der größte Hebel.

**Was diese Zahlen nicht sagen:** Das Prüfset ist klein, die Firma ist erfunden, und Unterlagen wie Fragen hat eine KI geschrieben. Echte Kundenfragen und größere Unterlagen sind der härtere Test. Im Betrieb lief dieser Bot noch nicht.

## Wie es arbeitet

```mermaid
flowchart LR
  U[Unterlagen] --> Z[Zerschneiden] --> E[Einbetten] --> I[(Index je Rolle)]
  F[Frage + Rolle] --> S[Suche: beste 3]
  I --> S --> A[Antwort nur aus Auszügen]
  A --> P[Automatischer Prüfer]
```

| Schritt | Datei | Aufgabe |
|---|---|---|
| 1 | [`schritt1_chunks.py`](schritt1_chunks.py) | Unterlagen an Überschriften zerschneiden |
| 2 | [`schritt2_einbetten.py`](schritt2_einbetten.py) | Abschnitte in Vektoren umrechnen |
| 3 | [`schritt3_suchen.py`](schritt3_suchen.py) | die drei passendsten Stellen finden |
| 4 | [`schritt4_antworten.py`](schritt4_antworten.py) | Antwort nur aus diesen Stellen |
| 5 | [`schritt5_pruefen.py`](schritt5_pruefen.py) | jede Antwort automatisch bewerten |
| Rollen | [`intern_antworten.py`](intern_antworten.py) | nur Ordner durchsuchen, die die Rolle sehen darf |
| Oberfläche | [`chat_server.py`](chat_server.py) | Chat-Seiten, nur lokal erreichbar |

## Entscheidungen

- **Rechte vor der Suche, nicht im Prompt.** Jede Rolle lädt nur ihre eigenen Indizes. Was nicht geladen ist, lässt sich auch mit einer geschickten Frage nicht herauslocken.
- **Kein Schwellwert für „weiß ich nicht“.** Im Test lag eine echte Notfallfrage so niedrig, dass ein Grenzwert sie abgewiesen hätte. Ablehnen ist deshalb Aufgabe des Antwortmodells.
- **Notdienst-Nummer fest in den Regeln.** Was im Notfall immer gesagt werden muss, darf nicht vom Suchergebnis abhängen.
- **Keine Vektordatenbank.** Bei 70 Abschnitten reicht eine Matrix in NumPy. Bei deutlich mehr Unterlagen oder laufenden Änderungen wäre pgvector der nächste Schritt.

## Tests

Bei jedem Push laufen auf GitHub, ohne Ollama und ohne Modelle:

| Prüfung | Was sie belegt |
|---|---|
| 24 Tests | Jede Rolle sieht genau ihre Ordner, auch wenn die Frage wörtlich der gesperrte Abschnitt ist. Der Server weist fremde Hosts, fremde Webseiten, zu große Anfragen und unbekannte Rollen ab. |
| Sabotage-Lauf | 21 absichtlich kaputte Fassungen, zum Beispiel „Monteur sieht den Chef-Ordner“. Die Tests bemerken 21 von 21. Ein Absturz zählt nicht als bemerkt. |
| Selbsttest des Prüfers | 35 Fälle mit feststehendem Ergebnis: 27 Antworten, darunter absichtlich falsche, und 8 zu den Rechten der Rollen. |
| Linter und Typprüfung | `ruff` und `mypy`, im Programmcode haben alle Funktionen Typangaben. |

Tests und Selbsttest zusammen decken 57 % des Codes ab (mit Verzweigungen gemessen). Es fehlen vor allem die Kommandozeilen-Wege und der Modellvergleich.

Ob die Antworten stimmen, zeigt nur der Lauf mit dem echten Modell. Der läuft von Hand, seine Zahlen stehen oben unter „Gemessen“. Die Rechte-Tabelle steht im Prüfer bewusst ein zweites Mal und wird nicht importiert, sonst würde er einen Fehler darin einfach übernehmen.

## Starten

Nötig sind Python 3.12 oder neuer und [Ollama](https://ollama.com), für die beiden Modelle etwa 9 GB Speicherplatz.

```bash
ollama pull bge-m3
ollama pull gemma4:12b
pip install -r requirements.txt
./aufbauen.sh
python3 chat_server.py
```

Danach `http://localhost:8840` für den Kundenbot und `http://localhost:8840/intern` für die Rollen-Ansicht öffnen.

Prüfen ohne Modell:

```bash
pip install -r requirements.txt -r requirements-dev.txt
python3 -m unittest discover -s tests
python3 tests/sabotage.py
python3 schritt5_pruefen.py --selbsttest
```

Prüfen mit Modell:

```bash
python3 schritt5_pruefen.py pruefung/neue-fragen.json
python3 schritt5_pruefen.py pruefung/intern-fragen.json --intern
```

## Grenzen

- In der Demo wählt der Browser die Rolle. Im Betrieb muss sie aus der Anmeldung auf dem Server kommen.
- Der Prüfer vergleicht Textstellen. Widersprüche in einer Antwort erkennt er nicht, das steht als bekannter Fall im Selbsttest.
- Entwickelt und getestet auf macOS.

## Wie es entstanden ist

Ich wollte RAG verstehen, bevor ich ein Framework benutze, deshalb ist jeder Schritt eine eigene, kommentierte Datei. Den Code hat überwiegend Claude Code geschrieben.

---

Code und Beispieltexte stehen unter der [MIT-Lizenz](LICENSE). Die Schrift Barlow Condensed steht unter der [SIL Open Font License](chat/fonts/OFL.txt).
