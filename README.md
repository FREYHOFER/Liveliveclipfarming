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

## Eine echte Aufnahme

**1. Auswerten.** Fertige Aufnahme (MP4, MOV, M4V, WebM oder MKV mit Ton) in den Ordner `inbox` kopieren, dann:

```powershell
.\farm analyze
```

Es erscheinen bis zu fünf Vorschläge mit Punkten und Begründung. Ausführlich stehen sie in `schnitt\<Projekt>\kandidaten.md`.

**2. Einen Vorschlag als A/B-Test exportieren.**

```powershell
.\farm export --pick 1 --test style
```

Ohne Projektname gilt die zuletzt ausgewertete Aufnahme. Sonst genügt der Anfang des Namens: `.\farm export talk --pick 2 --test entry`

**3. Ansehen, prüfen, freigeben.** Alle Varianten mit Ton ansehen, dann beantwortest du sechs Fragen zu Personen, Ort, Stimmen, Musik, Bildschirm und Text:

```powershell
.\farm review
```

**4. Posten.** Dateien, Titelbild, Textentwurf und Checkliste stehen in `schnitt\<Projekt>\c01-style\posting.md`.

**5. Zahlen eintragen und lernen.** Den fertigen Befehl mit der richtigen ID enthält `posting.md`:

```powershell
.\farm metrics add <ID> --platform instagram --hours 72 --views 1200 --watch 7.4 --likes 40 --shares 6 --follows 3
.\farm learn --apply
```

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

Geprüft mit künstlichem Material: der ganze Ablauf, die Einrichtung auf einem frischen Windows, Whisper offline mit deutscher Computerstimme, alle drei Stile im fertigen Bild, beschädigte und stumme Dateien.

**Ungeprüft: echte Stimmen, Nebengeräusche, mehrere Sprecher, lange Aufnahmen am Stück, echte iPhone-Dateien und die Wirkung der Hook-Punkte.** Die Punkte sind eine nachvollziehbare Heuristik, keine Vorhersage.

## Mehr

- [Runbook](docs/RUNBOOK.md): alle Schritte, Einstellungen, Fehlercodes, Regeln für Muse
- [Architektur](docs/ARCHITEKTUR.md): was wo läuft, Remotion oder FFmpeg, nächste Versionen
- [Konzept zum AI Day](docs/konzept-ai-day.md): die ursprüngliche Idee

Tests: `python -m unittest` (die Tests mit Video brauchen FFmpeg, `test_auto_clip` und `test_render_cut` zusätzlich ffprobe im PATH)

`auto_clip.py` ist die erste Version und funktioniert weiter. `clip_candidates.py` und `render_cut.py` bleiben unverändert, weil das Projekt Sichtfenster dieses Repo einbindet.
