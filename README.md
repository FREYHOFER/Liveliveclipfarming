# Live Live Clip Farming

Aus einer Aufnahme werden kurze Hochkant-Clips mit animierten Captions, jeweils als sauberer A/B-Test für Reels, Trial Reels und TikTok. Alles läuft lokal auf dem PC. Gepostet wird immer von Hand.

```
Aufnahme → Analyse → Vorschläge → ein Clip → A/B-Varianten → Freigabe → posten → Zahlen → bessere Vorschläge
```

## Einmalig einrichten (Windows, Python 3.12)

```powershell
git clone https://github.com/FREYHOFER/Liveliveclipfarming.git
cd Liveliveclipfarming
.\farm setup
```

Das installiert Whisper und FFmpeg in den Ordner `.venv` (rund 450 MB) und prüft den PC. Fehlt danach nur das Sprachmodell, die erste Auswertung einmal mit `--download-model` starten (Modell `small`: 484 MB).

Vorher ansehen, wie es funktioniert, ganz ohne eigene Aufnahme: `.\farm demo`

## Die erste echte Aufnahme

Zum Start 2 bis 5 Minuten, normal gesprochen, als MP4 oder MOV in den Ordner `inbox` kopieren. Die Kopie ganz abwarten und vorher andere Programme schließen (mindestens 1,5 GB Arbeitsspeicher frei, `.\farm doctor` zeigt ihn). Dann drei Befehle:

```powershell
.\farm analyze                               # Vorschläge mit Punkten und Begründung
.\farm export --pick 1 --test style          # A/B-Clips und posting.md
.\farm review                                # ansehen, sechs Fragen beantworten, freigeben
```

**Nach `analyze` prüfen:** Passen die Vorschläge? Sind Wörter falsch (Namen)? Dann in `schnitt\<Projekt>\transcript.srt` nur den Text ändern, die Zeiten lassen. „Achtung“-Zeilen lesen.

**Vor `review` prüfen**, jede Variante am Handy mit Ton: Captions passen zum Ton und sitzen zeitgleich, kein Wort an einer Pause abgeschnitten, Kopf im Bild (sonst `--focus 0.3` und `--redo`), Personen, Stimmen, Musik, Ort, private Fenster.

**Posten** von Hand nach `schnitt\<Projekt>\c01-style\posting.md`. Dort steht auch der Befehl für die Zahlen (`.\farm metrics add ...`), danach `.\farm learn --apply`.

Ob ein Paket vollständig ist, zeigt jederzeit `.\farm check` (oder `check --all`): Varianten, Titelbilder, Dauer, 9:16, Dateigrößen.

### Typische Fehler

| Meldung | Lösung |
| --- | --- |
| Datei ist beschädigt / wird noch geschrieben | Übertragung abwarten oder neu kopieren |
| Tonspur ist stumm, keine Sprache erkannt | Mikrofon prüfen, `--language de`, größeres Modell |
| FFmpeg oder Whisper fehlt | `.\farm setup` |
| Modell fehlt | `.\farm analyze --download-model` |
| Modell lässt sich nicht laden, Transkription abgebrochen | Programme schließen oder `--model tiny`, Befehl wiederholen |
| Abgebrochen (Strg+C, PC aus) | denselben Befehl wiederholen |
| Ordner lässt sich nicht ersetzen | Player und Explorer-Vorschau schließen |
| Posting-Paket unvollständig | `.\farm export ... --redo` mit denselben Angaben |

## Was sich testen lässt

Zwischen den Varianten unterscheidet sich immer genau eine Sache. Das erzwingt der Code.

| `--test` | A | B |
| --- | --- | --- |
| `style` | ein Caption-Stil | ein anderer: `pop`, `balken` oder `wucht` |
| `entry` | Clip von Anfang an | Einstieg beim stärksten späteren Satz |
| `headline` | ohne Überschrift | Hook als Überschrift, eigener Text mit `--values - "Mein Text"` |
| `length` | volle Länge | endet an einem früheren Satzende |
| `motion` | langsames Heranfahren | Zoomsprung bei jedem zweiten Satz |
| `layout` | Zuschnitt | ganzes Bild vor unscharfem Hintergrund |

## Was du selbst prüfen musst

- **Captions:** Whisper verhört sich, vor allem bei Namen. Korrigieren in `schnitt\<Projekt>\transcript.srt`, dann exportieren.
- **Bildausschnitt:** Der Zuschnitt sitzt mittig und verfolgt keine Gesichter. Verschieben mit `--focus 0.3`, Bildschirmaufnahmen mit `--layout fit`.
- **Personen, Ort, Stimmen, Musik, private Fenster:** Das erkennt kein Programm zuverlässig. Deshalb bleibt jeder Clip gesperrt, bis du ihn mit `review` freigibst.

## Stand der Prüfung (25.12.2026)

Geprüft mit künstlichem Material: der ganze Ablauf, die Einrichtung auf einem frischen Windows, Whisper offline mit deutscher Computerstimme und mit reinem Rauschen, alle drei Stile im fertigen Bild, beschädigte und stumme Dateien, Hoch- und Querformat, abgebrochene Exporte, Wiederaufnahme einer 15-Minuten-Aufnahme (Spracherkennung dort nachgestellt).

**Ungeprüft: echte Stimmen, Nebengeräusche, mehrere Sprecher, lange Aufnahmen am Stück, echte iPhone-Dateien und die Wirkung der Hook-Punkte.** Die Punkte sind eine nachvollziehbare Heuristik, keine Vorhersage.

## Mehr

- [Runbook](docs/RUNBOOK.md): alle Schritte, Einstellungen, Fehlercodes, Regeln für Muse
- [Architektur](docs/ARCHITEKTUR.md): was wo läuft, Remotion oder FFmpeg, nächste Versionen
- [Konzept zum AI Day](docs/konzept-ai-day.md): die ursprüngliche Idee

Tests: `python -m unittest` (die Tests mit Video brauchen FFmpeg, `test_auto_clip` und `test_render_cut` zusätzlich ffprobe im PATH)

`auto_clip.py` ist die erste Version und funktioniert weiter. `clip_candidates.py` und `render_cut.py` bleiben unverändert, weil das Projekt Sichtfenster dieses Repo einbindet.
