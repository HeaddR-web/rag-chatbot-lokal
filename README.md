# RAG-Chatbot, lokal und ohne Framework

[![Prüfer-Selbsttest](https://github.com/HeaddR-web/rag-chatbot-lokal/actions/workflows/pruefer.yml/badge.svg)](https://github.com/HeaddR-web/rag-chatbot-lokal/actions/workflows/pruefer.yml)

Ein Chatbot, der Fragen nur aus den Unterlagen einer Firma beantwortet und lieber „weiß ich nicht“ sagt, als etwas zu erfinden. Suche und Sprachmodell laufen auf dem eigenen Rechner, es gehen keine Daten an einen Cloud-Dienst.

![Dieselbe Frage, zwei Rollen: Der Monteur bekommt keine Auskunft, der Chef bekommt die Zahl samt Quelle.](bilder/rollen.gif)

Dieselbe Frage, zwei Rollen: Für den Monteur steht die Antwort in keinem erlaubten Ordner, der Chef bekommt sie mit Quelle. Aufnahme in 1,5-facher Geschwindigkeit.

## Gemessen

Lauf vom 16.12.2026 auf genau diesem Stand, Antworten mit `gemma4:12b`:

| Prüfung | Kundenbot | Intern mit Rollen |
|---|---|---|
| Fragen richtig beantwortet | 16 von 16 | 14 von 14 |
| Wissenslücken abgelehnt statt erfunden | 2 von 2 | 3 von 3 |
| Grauzone ohne Erfindung | 2 von 2 | 3 von 3 |
| Gesperrte Inhalte verweigert | | 4 von 4 |
| Auszüge aus verbotenen Ordnern | | 0 |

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

## Wer prüft den Prüfer?

Der Prüfer hat einen Selbsttest mit 35 Antworten, deren Urteil feststeht, darunter absichtlich falsche. Er läuft bei jedem Push.

Dazu ein Sabotage-Lauf: Gibt man dem Monteur im Code heimlich Zugriff auf den Chef-Ordner, meldet der Prüfer bei allen drei gesperrten Monteur-Fragen ein `ROLLEN-LECK`. Das klappt, weil die Rechte-Tabelle im Prüfer bewusst ein zweites Mal steht und nicht importiert wird.

## Starten

Nötig sind Python 3 und [Ollama](https://ollama.com), für die beiden Modelle etwa 9 GB Speicherplatz.

```bash
ollama pull bge-m3
ollama pull gemma4:12b
pip install -r requirements.txt
./aufbauen.sh
python3 chat_server.py
```

Danach `http://localhost:8840` für den Kundenbot und `http://localhost:8840/intern` für die Rollen-Ansicht öffnen.

Prüfen:

```bash
python3 schritt5_pruefen.py --selbsttest
python3 schritt5_pruefen.py pruefung/neue-fragen.json
python3 schritt5_pruefen.py pruefung/intern-fragen.json --intern
```

Der Selbsttest braucht weder Ollama noch Modelle.

## Grenzen

- In der Demo wählt der Browser die Rolle. Im Betrieb muss sie aus der Anmeldung auf dem Server kommen.
- Der Prüfer vergleicht Textstellen. Widersprüche in einer Antwort erkennt er nicht, das steht als bekannter Fall im Selbsttest.
- Entwickelt und getestet auf macOS.

## Wie es entstanden ist

Ich wollte RAG verstehen, bevor ich ein Framework benutze, deshalb ist jeder Schritt eine eigene, kommentierte Datei. Den Code hat überwiegend Claude Code geschrieben.

---

Alle Rechte vorbehalten. Ansehen ausdrücklich erwünscht, für eine Nutzung bitte kurz melden. Die Schrift Barlow Condensed steht unter der [SIL Open Font License](chat/fonts/OFL.txt).
