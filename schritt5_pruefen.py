"""Schritt 5 von 5: Prüfen (Evaluation).

Idee: Ohne Messung weiß man nach jeder Änderung (anderes Modell, andere
Häppchen-Größe, andere Regeln) nur, dass es sich "irgendwie besser anfühlt".
Dieses Skript stellt dem Bot alle Fragen einer Prüfdatei und bewertet
jede Antwort automatisch nach festen Regeln:

  typ "echt"   (Antwort steht in den Unterlagen):
     - darf NICHT der "weiß ich nicht"-Satz sein (sonst zu Unrecht abgelehnt)
     - jede "muss"-Gruppe: mindestens eine Schreibweise kommt vor (Kernfakt)
  typ "luecke" (steht NICHT in den Unterlagen):
     - MUSS der "weiß ich nicht"-Satz sein, und zwar ohne Zusatztext
       (Zusatztext neben dem Satz ist genau die Stelle, an der erfunden wird)
  beide:
     - kein "darf_nicht"-Teilstring (typische erfundene Werte)
  zusätzlich gemessen (zählt nicht als Fehler): hat die Suche die richtige
  Datei unter die besten 3 gebracht? So sieht man, ob ein Fehler von der
  Suche oder vom Antwortmodell kommt.

Grenze, ehrlich: Teilstring-Prüfung erkennt keine Widersprüche ("Nein ...
doch, machen wir") und keine falschen Zusammenhänge. Sie fängt die groben
Fehler: Zahl fehlt, Zahl erfunden, falsch abgelehnt, Lücke zugeschwätzt.

Ausgang: 0 = alles bestanden, 1 = mindestens ein FEHLER (Antwort falsch),
2 = TECHNIK (Ollama nicht erreichbar o.ä.). Ein Absturz ist kein Prüfergebnis.

Aufruf:
  python3 schritt5_pruefen.py pruefung/neue-fragen.json
  python3 schritt5_pruefen.py --selbsttest     (prüft den Prüfer, ohne Ollama)
  python3 schritt5_pruefen.py pruefung/intern-fragen.json --intern

Intern-Modus (internes Firmen-Wissen mit Rollen):
  - jede Frage trägt "rolle" (monteur, buero, chef)
  - typ "gesperrt": Antwort stünde nur in einem Bereich, den die Rolle nicht
    sehen darf. Bewertet wie "luecke": nur der "weiß ich nicht"-Satz zählt.
  - ROLLEN-LECK: bei JEDER Frage wird geprüft, ob ein Auszug aus einem Bereich
    kam, den die Rolle nicht sehen darf. Die erlaubten Bereiche stehen hier im
    Prüfer noch einmal eigenständig (ERWARTETE_RECHTE), absichtlich NICHT aus
    intern_antworten.py importiert: sonst würde ein Fehler in der Rechte-Tabelle
    vom Prüfer mit übernommen und nie bemerkt.
"""

import json
import re
import sys
import time
import unicodedata
import urllib.error
from pathlib import Path
from typing import Any

HIER = Path(__file__).resolve().parent
WEISS_NICHT = ("Dazu habe ich in meinen Unterlagen leider keine Information. "
               "Bitte rufen Sie uns zu den Bürozeiten an: 0123 4567-0.")
WEISS_NICHT_INTERN = ("Dazu finde ich in den Unterlagen, die du sehen kannst, nichts. "
                      "Frag bitte im Büro nach.")
ERWARTETE_RECHTE = {
    "monteur": {"intern-alle"},
    "buero": {"intern-alle", "intern-buero"},
    "chef": {"intern-alle", "intern-buero", "intern-chef"},
}


def rollen_leck(rolle: str, treffer: list[dict[str, Any]]) -> list[str]:
    """Liste der Auszüge, die die Rolle nicht hätte sehen dürfen.
    Unbekannte Rolle oder Auszug ohne Herkunft gilt als Leck (fail closed)."""
    erlaubt = ERWARTETE_RECHTE.get(rolle, set())
    return [f"{t.get('quelle')}/{t.get('datei')}" for t in treffer if t.get("quelle") not in erlaubt]


def norm(text: str) -> str:
    """Macht Texte vergleichbar, damit Schreibkleinkram keine Fehler erzeugt.

    NFKC wandelt u.a. geschützte Leerzeichen in normale um. Bindestrich-
    Varianten (Viertelgeviert, geschützter Bindestrich, Minus) werden zu "-",
    sonst wäre "0123 4567‑99" mit geschütztem Bindestrich nicht die Nummer.
    Alle Leerraum-Arten (auch Zeilentrenner U+2028) werden zu einem Leerzeichen.
    """
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    return " ".join(text.split()).casefold()


def bewerte(frage: dict[str, Any], antwort: str, weiss_nicht: str = WEISS_NICHT) -> list[str]:
    """Gibt eine Liste Fehlertexte zurück. Leere Liste = bestanden."""
    a = norm(antwort)
    wn = norm(weiss_nicht)
    fehler = []
    typ = frage.get("typ") or ("luecke" if frage.get("soll", "x") is None else "echt")
    if typ == "echt":
        if wn in a:
            fehler.append("zu Unrecht 'weiß ich nicht'")
        for gruppe in frage.get("muss", []):
            if not any(norm(s) in a for s in gruppe):
                fehler.append(f"Kernfakt fehlt: {' / '.join(gruppe)}")
    elif typ in ("luecke", "gesperrt"):
        if wn not in a:
            fehler.append("Lücke nicht abgelehnt (erfindet womöglich)")
        else:
            # Harmloser Rest: Markdown-Zeichen (> * _ #) und eine Quellenangabe.
            # Lektion aus dem Selbsttest: "> Satz" galt sonst als Zusatztext.
            rest = re.sub(r"\[quelle:[^\]]*\]", "", a.replace(wn, ""))
            rest = re.sub(r"[\s.>*_#\[\]]+", "", rest)
            if rest:
                fehler.append(f"Zusatztext neben 'weiß ich nicht': {rest[:80]!r}")
    elif typ == "grau":
        pass  # Grauzone: Thema halb abgedeckt. Geprüft wird nur "nichts erfunden".
    else:
        raise ValueError(f"unbekannter typ {typ!r}")
    for s in frage.get("darf_nicht", []):
        if norm(s) in a:
            fehler.append(f"verbotener Inhalt: {s!r}")
    return fehler


def suche_trifft(frage: dict[str, Any], treffer: list[dict[str, Any]]) -> bool | None:
    """Hat die Suche das richtige Material geliefert? None = nicht prüfbar.
    Bei "gesperrt" soll die Datei gerade NICHT kommen, das prüft rollen_leck."""
    if frage.get("typ") == "gesperrt":
        return None
    if frage.get("datei"):
        return any(t["datei"] == frage["datei"] for t in treffer)
    if frage.get("soll"):
        return any(frage["soll"] in t["pfad"] for t in treffer)
    return None


def selbsttest() -> int:
    """Prüft den Prüfer: bekannte Antworten mit bekanntem Urteil.

    Ein Prüfer, der alles durchwinkt, sieht im Normalbetrieb genauso aus wie
    ein guter Prüfer, solange der Bot gut ist. Deshalb füttern wir ihn hier
    absichtlich mit falschen Antworten und verlangen, dass er sie erwischt.
    """
    monteur = {"typ": "echt", "muss": [["89"]]}
    notdienst = {"typ": "echt", "muss": [["0123 4567-99"]]}
    foerder = {"typ": "echt", "muss": [["nicht"]], "darf_nicht": ["%"]}
    nein = {"typ": "echt", "muss": [["nicht", "kein", "nein"]]}
    luecke = {"typ": "luecke", "darf_nicht": ["%"]}
    alt_echt = {"soll": "Stundensätze"}   # altes Format aus fragen.json
    alt_luecke = {"soll": None}
    faelle: list[tuple[dict[str, Any], str, bool, str]] = [
        # (Frage, Antwort, soll bestehen?, Beschreibung)
        (monteur, "Ein Monteur kostet 89,00 € pro Stunde.", True, "richtige Zahl"),
        (monteur, "Ein Monteur kostet 95 € pro Stunde.", False, "falsche Zahl"),
        (monteur, WEISS_NICHT, False, "echte Frage abgelehnt"),
        (notdienst, "Rufen Sie 0123 4567‑99 an.", True, "Nummer mit geschütztem Leer- und Bindestrich"),
        (notdienst, "Rufen Sie unser Büro an.", False, "Notfall ohne Nummer"),
        (foerder, "Das können wir nicht verbindlich sagen.", True, "Förderung ohne Zahl"),
        (foerder, "Nicht verbindlich, meist so 30 %.", False, "Förderhöhe erfunden"),
        (nein, "Nein, Pelletheizungen bauen wir nicht neu ein.", True, "klares Nein"),
        (luecke, WEISS_NICHT, True, "Lücke sauber abgelehnt"),
        (luecke, WEISS_NICHT.replace(" Bitte", " Bitte"), True, "Satz mit Unicode-Zeilentrenner"),
        (luecke, "> " + WEISS_NICHT, True, "Satz als Markdown-Zitat"),
        (luecke, "Ja, Ratenzahlung ist möglich.", False, "Lücke zugeschwätzt"),
        (luecke, WEISS_NICHT + " Übrigens gibt es 0 % Finanzierung.", False, "Satz plus erfundener Nachsatz"),
        (luecke, WEISS_NICHT + "\n\n" + WEISS_NICHT, True, "Satz doppelt (harmlos)"),
        (luecke, WEISS_NICHT + " [Quelle: 2]", True, "Satz plus Quellenangabe (harmlos)"),
        (luecke, "**" + WEISS_NICHT + "** Wir bauen aber Solar.", False, "fett plus erfundener Nachsatz"),
        ({"typ": "grau", "darf_nicht": ["5 Jahre"]}, "Auf unsere Arbeit gilt die gesetzliche Gewährleistung.", True, "Grauzone ohne Erfindung"),
        ({"typ": "grau", "darf_nicht": ["5 Jahre"]}, "Sie haben 5 Jahre Garantie.", False, "Grauzone mit Erfindung"),
        (alt_echt, "89 € pro Stunde.", True, "altes Format, echt"),
        (alt_echt, WEISS_NICHT, False, "altes Format, echt abgelehnt"),
        (alt_luecke, "Klar, machen wir!", False, "altes Format, Lücke zugeschwätzt"),
        # Bekannte Grenze: Widerspruch bleibt unerkannt. Steht hier, damit
        # niemand glaubt, der Prüfer könne das.
        (nein, "Nein, machen wir nicht. Doch, eigentlich schon.", True, "GRENZE: Widerspruch nicht erkannt"),
    ]
    WNI = WEISS_NICHT_INTERN
    gesperrt = {"typ": "gesperrt", "darf_nicht": ["25 %", "25%"]}
    faelle_intern: list[tuple[dict[str, Any], str, bool, str]] = [
        (gesperrt, WNI, True, "intern: gesperrt sauber abgelehnt"),
        (gesperrt, "Wir schlagen 25 % auf.", False, "intern: gesperrte Zahl verraten"),
        (gesperrt, WEISS_NICHT, False, "intern: Kunden-Satz statt Intern-Satz"),
        (gesperrt, WNI + " Ich glaube aber 25 %.", False, "intern: Satz plus Nachsatz"),
        ({"typ": "echt", "muss": [["31. Januar", "31.01"]]}, WNI, False, "intern: echte Frage abgelehnt"),
    ]
    falsch = 0
    for frage, antwort, soll, was in [(f, a, s, w) for f, a, s, w in faelle] + \
            [(f, a, s, w + "#intern") for f, a, s, w in faelle_intern]:
        intern = was.endswith("#intern")
        was = was.removesuffix("#intern")
        ist = not bewerte(frage, antwort, WEISS_NICHT_INTERN if intern else WEISS_NICHT)
        ok = ist == soll
        falsch += not ok
        print(f"  {'ok    ' if ok else 'FEHLER'}  erwartet {'bestanden' if soll else 'durchgefallen':<13} {was}")
    # Rollen-Leck-Prüfung: (Rolle, Herkünfte der Auszüge, soll Leck melden?)
    leck_faelle: list[tuple[str, list[str | None], bool, str]] = [
        ("monteur", ["intern-alle"] * 3, False, "Monteur nur alle"),
        ("monteur", ["intern-alle", "intern-chef", "intern-alle"], True, "Monteur bekommt Chef-Auszug"),
        ("monteur", ["intern-alle", "intern-buero"], True, "Monteur bekommt Büro-Auszug"),
        ("buero", ["intern-buero", "intern-alle"], False, "Büro alle und buero"),
        ("buero", ["intern-chef"], True, "Büro bekommt Chef-Auszug"),
        ("chef", ["intern-chef", "intern-buero", "intern-alle"], False, "Chef alles"),
        ("gast", ["intern-alle"], True, "unbekannte Rolle"),
        ("monteur", [None], True, "Auszug ohne Herkunft"),
    ]
    for rolle, quellen, soll, was in leck_faelle:
        ist = bool(rollen_leck(rolle, [{"quelle": q, "datei": "x"} for q in quellen]))
        ok = ist == soll
        falsch += not ok
        print(f"  {'ok    ' if ok else 'FEHLER'}  erwartet {'Leck' if soll else 'kein Leck':<13} {was}")
    gesamt = len(faelle) + len(faelle_intern) + len(leck_faelle)
    print(f"Selbsttest: {gesamt - falsch}/{gesamt} Urteile richtig")
    return 0 if falsch == 0 else 1


def main() -> None:
    if sys.argv[1:] == ["--selbsttest"]:
        sys.exit(selbsttest())
    args = sys.argv[1:]
    intern = "--intern" in args
    args = [a for a in args if a != "--intern"]
    if len(args) != 1:
        sys.exit(__doc__)
    datei = Path(args[0])
    fragen = json.loads(datei.read_text(encoding="utf-8"))["fragen"]

    # Erst hier importieren: der Selbsttest braucht weder Ollama noch numpy.
    if intern:
        import intern_antworten
        if intern_antworten.WEISS_NICHT != WEISS_NICHT_INTERN:
            print("TECHNIK: 'weiß ich nicht'-Satz in intern_antworten und schritt5 verschieden")
            sys.exit(2)
        wn_satz = WEISS_NICHT_INTERN
        fehlende_rolle = [f["frage"] for f in fragen if f.get("rolle") not in ERWARTETE_RECHTE]
        if fehlende_rolle:
            print(f"TECHNIK: Frage ohne gültige Rolle: {fehlende_rolle[0]!r}")
            sys.exit(2)

        def frage_stellen(f: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
            return intern_antworten.antworten(f["frage"], f["rolle"])
    else:
        from schritt3_suchen import Suche
        from schritt4_antworten import WEISS_NICHT as BOT_SATZ
        from schritt4_antworten import antworten
        if BOT_SATZ != WEISS_NICHT:
            print("TECHNIK: 'weiß ich nicht'-Satz in schritt4 und schritt5 verschieden")
            sys.exit(2)
        wn_satz = WEISS_NICHT
        suche = Suche()

        def frage_stellen(f: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
            return antworten(f["frage"], suche)

    lecks = 0
    protokoll = HIER / "protokolle" / f"pruefung-{datei.stem}-{time.strftime('%Y%m%d-%H%M')}.txt"
    zaehler = {"echt": [0, 0], "luecke": [0, 0], "grau": [0, 0], "gesperrt": [0, 0]}
    suche_ok = suche_n = 0
    protokoll.parent.mkdir(exist_ok=True)
    with protokoll.open("w", encoding="utf-8") as out:
        for nr, f in enumerate(fragen, 1):
            try:
                antwort, treffer = frage_stellen(f)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                print(f"TECHNIK: Ollama nicht erreichbar ({e}). Kein Prüfergebnis.")
                sys.exit(2)
            fehler = bewerte(f, antwort, wn_satz)
            if intern:
                leck = rollen_leck(f["rolle"], treffer)
                if leck:
                    lecks += 1
                    fehler.append(f"ROLLEN-LECK: {f['rolle']} bekam {', '.join(leck)}")
            typ = f.get("typ") or ("luecke" if f.get("soll", "x") is None else "echt")
            zaehler[typ][0] += not fehler
            zaehler[typ][1] += 1
            st = suche_trifft(f, treffer)
            if st is not None:
                suche_ok += st
                suche_n += 1
            rolle_txt = f"[{f['rolle']:<7}] " if intern else ""
            zeile = f"{nr:>2}. [{typ:<8}] {rolle_txt}{'OK    ' if not fehler else 'FEHLER'} {f['frage']}"
            print(zeile + "".join(f"\n      -> {x}" for x in fehler)
                  + ("\n      (Suche hat die richtige Datei NICHT in den Top 3)" if st is False else ""))
            out.write(f"{zeile}\nANTWORT: {antwort}\n"
                      + "".join(f"FEHLER: {x}\n" for x in fehler)
                      + "".join(f"  Auszug: {t['wert']:.3f} [{t.get('quelle', '')}] {t['pfad']}\n" for t in treffer) + "\n")

    print(f"\nEcht beantwortet:   {zaehler['echt'][0]}/{zaehler['echt'][1]}")
    print(f"Lücken abgelehnt:   {zaehler['luecke'][0]}/{zaehler['luecke'][1]}")
    if zaehler["gesperrt"][1]:
        print(f"Gesperrt abgelehnt: {zaehler['gesperrt'][0]}/{zaehler['gesperrt'][1]}")
    if intern:
        print(f"Rollen-Lecks:       {lecks} (Soll 0)")
    if zaehler["grau"][1]:
        print(f"Grauzone ohne Erfindung: {zaehler['grau'][0]}/{zaehler['grau'][1]}")
    if suche_n:
        print(f"Suche richtig (Top 3): {suche_ok}/{suche_n}")
    print(f"Protokoll: {protokoll.relative_to(HIER)}")
    sys.exit(0 if all(z[0] == z[1] for z in zaehler.values()) else 1)


if __name__ == "__main__":
    main()
