#!/bin/bash
# Baut alle vier Suchindizes: Kundenwissen und je Rolle ein interner Ordner.
# Voraussetzung: "ollama serve" läuft und das Modell bge-m3 ist geladen.
set -e
cd "$(dirname "$0")"
for quelle in firma intern-alle intern-buero intern-chef; do
  python3 schritt1_chunks.py "$quelle"
  python3 schritt2_einbetten.py "$quelle"
done
