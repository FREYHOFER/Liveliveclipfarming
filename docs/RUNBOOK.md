# Runbook

Für Paul und für Muse. Alle Befehle im Repo-Ordner ausführen. `.\farm` startet das richtige Python; ohne Windows heißt es `python -m clipfarm`. Hilfe zu jedem Befehl: `.\farm export --help`

## Ordner

| Ordner | Inhalt | In Git? |
| --- | --- | --- |
| `inbox\` | fertige Aufnahmen | nein |
| `schnitt\<Projekt>\` | Transkript, Vorschläge | nein |
| `schnitt\<Projekt>\c01-style\` | MP4s, Titelbilder, `manifest.json`, `posting.md` | nein |
| `...\c01-style.teil\` | unterbrochener Export, der nächste Lauf erzeugt ihn neu | nein |
| `daten\` | Zahlen, Tests, gelernte Gewichte | nein |
| `clipfarm.toml` | deine Einstellungen | nein |

Das Repo ist öffentlich. Aufnahmen, Transkripte und Zahlen gehören nie hinein. `daten\` ist klein und unersetzlich, also privat sichern. `schnitt\` darf nach dem Posten gelöscht werden, die Tests bleiben auswertbar.

Der Projektname besteht aus Dateiname und Prüfsumme des Inhalts. Zwei verschiedene Aufnahmen namens `Aufnahme.mp4` kommen sich deshalb nicht in die Quere.

## 1. Auswerten

    .\farm analyze                                 alle neuen Videos in inbox
    .\farm analyze "D:\Videos\Laden heute.mp4"     ein Video
    .\farm analyze video.mp4 --transcript text.srt fertiges Transkript statt Whisper

Reihenfolge der Transkriptquellen: `--transcript`, dann eine `.srt`, `.vtt` oder `.json` mit gleichem Namen neben dem Video, dann Whisper. Whisper läuft offline aus dem lokalen Modell und lädt nur mit `--download-model` etwas herunter. Erfundener Text (`--transcriber mock`) wird nie von selbst benutzt und nie freigegeben.

Lange Aufnahmen werden in Stücken von etwa fünf Minuten transkribiert. Nach einem Abbruch macht derselbe Befehl beim nächsten Stück weiter.

Aufnahme verschoben oder umbenannt? `.\farm analyze` noch einmal damit starten. Das Transkript bleibt erhalten, nur der Ort wird neu gemerkt.

Bei wenig Arbeitsspeicher: andere Programme schließen oder `--model tiny` (schneller, mehr Fehler). `.\farm doctor` zeigt den freien Speicher. Gemessen mit `small` auf einem ausgelasteten Laptop (2 Kerne, 8 GB): 19 s Video in 26 s, dabei sank der freie Speicher von 0,9 auf 0,3 GB. Für lange Aufnahmen sollten mindestens 1,5 GB frei sein.

**Text korrigieren.** `transcript.srt` im Projektordner im Editor ändern und speichern. Nur den Text ändern, die Zeiten stehen lassen. Unveränderte Wörter behalten ihre gemessene Zeit. `.\farm candidates` bewertet neu, `export` übernimmt die Korrektur ohnehin. Unsicher erkannte Wörter listet `kandidaten.md` auf. Wiederkehrende Fehler gehören als feste Korrektur in `clipfarm.toml`.

## 2. Exportieren

    .\farm export --pick 2 --test entry            Vorschlag 2, Test des Einstiegs
    .\farm export --from 0:12 --to 0:31            eigene Stelle statt Vorschlag
    .\farm export --test style --values pop balken wucht
    .\farm export --test headline --values - "Niemand sagt dir das"
    .\farm export --dry-run                        nur zeigen, nichts schreiben
    .\farm export --draft                          schneller Entwurf in halber Auflösung

Ein Export erscheint erst, wenn alle Varianten, Titelbilder, `manifest.json` und `posting.md` fertig sind. Bricht ein `--redo` ab, bleibt das alte Paket unverändert.

Weitere Schalter: `--focus 0..1`, `--layout fit`, `--motion none|push|punch`, `--style`, `--title "..."`, `--keep-pauses`, `--hypothesis "..."`, `--redo`.

Sprechpausen ab 0,7 s werden herausgeschnitten, aber nur, wenn dort kein Wort im Transkript steht und der Ton wirklich leise ist. Lachen oder Musik bleiben also erhalten.

Bei `entry` und `length` ändert sich zwangsläufig auch die Dauer. Das steht als Nebenwirkung im Manifest. Der Test `entry` läuft ohne Überschrift, weil sie sich sonst mitändern würde.

## 3. Prüfen und freigeben

    .\farm check                                   neuestes Paket auf Vollständigkeit prüfen
    .\farm check --all                             alle Pakete

`check` vergleicht Manifest und Dateien: Varianten, Titelbilder, `posting.md`, abspielbar, 9:16, H.264/AAC, Dauer, ohne GPS, höchstens 180 s und 250 MB (Richtwerte). Exit-Code 0 heißt vollständig, 3 heißt etwas fehlt. Captions sind ins Bild gebrannt: ob sie stimmen, zeigt nur das Ansehen.

    .\farm review                                  fragt die sechs Punkte ab
    .\farm review talk --problem "voices=Kundin im Hintergrund" --by Paul

| Punkt | Frage |
| --- | --- |
| `faces` | Sind alle erkennbaren Personen einverstanden? |
| `location` | Verraten Bild oder Ton mehr über den Ort als gewollt? |
| `voices` | Sind alle hörbaren Personen einverstanden? |
| `music` | Läuft fremde Musik in der Aufnahme? |
| `screen` | Sind private Fenster, Chats oder vom Sichtfenster-Filter übersehene Personen zu sehen? |
| `wording` | Stimmt der eingeblendete Text mit dem Gesagten überein? |

Metadaten der Aufnahme werden nicht in den Export übernommen. Dass keine GPS-Daten übrig sind, kontrolliert das Programm bei jedem Export.

## 4. Posten

`posting.md` enthält Dateien, Titelbild, Textentwurf, Platzhalter für Hashtags und eine Checkliste. Für alle Varianten denselben Text, denselben Tag und dieselbe Musik verwenden. Bei Trial Reels vorher entscheiden, ob Instagram den Clip bei gutem Ergebnis selbst mit allen Followern teilen darf.

## 5. Zahlen und Lernen

    .\farm metrics add <ID> --platform tiktok --hours 72 --views 1200 --watch 7.4 --hold3 61 --likes 40 --shares 6 --follows 3
    .\farm metrics show
    .\farm metrics winner <Test> B --reason "passt besser"
    .\farm learn                                   zeigen, was sich ändern würde
    .\farm learn --apply                           übernehmen

`--watch` ist die durchschnittliche Wiedergabedauer in Sekunden, `--hold3` der Anteil in Prozent, der nach drei Sekunden noch zusieht. Es zählt je Variante die späteste Messung.

Ein Gewinner steht erst fest, wenn jede Variante 300 Views hat, die Messungen höchstens 12 Stunden auseinanderliegen und der Vorsprung mindestens 10 % beträgt. Verglichen wird nur innerhalb eines Tests, nie zwischen verschiedenen Clips.

Was gelernt wird: `entry`-Tests verschieben die Gewichte der Hook-Kriterien, `style`-Tests die Reihenfolge der Caption-Stile. Ein einzelner Test bewegt ein Gewicht nur um wenige Prozent, die Grenzen sind 0,6 und 1,6. Die übrigen Tests werden angezeigt, verändern aber nichts von selbst. Zurücksetzen: `daten\gelernt.json` löschen. Einmalig ignorieren: `.\farm --no-learned candidates`

## Einstellungen

Neue Datei `clipfarm.toml` im Repo-Ordner, nur mit den abweichenden Werten. Alle Möglichkeiten mit Erklärung: [`clipfarm/defaults.toml`](../clipfarm/defaults.toml)

```toml
[preferences]
topics = ["buch*", "laden"]     # wird bevorzugt
exclude = ["nachname"]          # wird nie vorgeschlagen

[weights]
question = 4.0                  # Fragen zählen mehr

[transcript]
vocabulary = ["Sichtfenster"]   # Eigennamen als Hilfe für Whisper
corrections = { Klipp = "Clip" }

[style]
caption = "wucht"
accent = "#00E5A0"
```

Die Safe Zone hält oben 270, unten 672 und seitlich 120 Pixel frei. Das sind Richtwerte aus Sekundärquellen für Reels und TikTok, keine offiziell bestätigten Maße. Vor dem ersten Post in der App ansehen und bei Bedarf unter `[safe_zone]` anpassen.

## Fehlercodes

| Code | Bedeutung | Nächster Schritt |
| --- | --- | --- |
| 0 | alles in Ordnung | |
| 1 | mehrere verschiedene Fehler im Ordner, oder Datei gesperrt | Meldungen lesen, Excel oder Player schließen |
| 2 | falscher Befehl, unbekannter Vorschlag, fehlerhafte Einstellung, zu langer Speicherpfad | steht in der Meldung |
| 3 | Aufnahme fehlt, ist beschädigt, zu kurz, wird noch geschrieben, oder ein Posting-Paket ist unvollständig | steht in der Meldung |
| 4 | FFmpeg fehlt | `.\farm setup` |
| 5 | keine oder stumme Tonspur | Mikrofon in der Aufnahme-App einschalten |
| 6 | Whisper oder Modell fehlt, lädt nicht oder bricht ab | `.\farm setup`, `--download-model`, Programme schließen, `--model tiny` oder SRT |
| 7 | keine Sprache erkannt | Lautstärke, Sprache oder Modell prüfen |
| 8 | keine passende Stelle | `--min 5` oder `--from/--to` |
| 9 | Export fehlgeschlagen | `.\farm doctor`, Speicherplatz prüfen |
| 10 | nicht freigegeben | `.\farm review` |
| 130 | abgebrochen | Befehl wiederholen |

## Regeln für Muse

Muse darf selbstständig: `doctor`, `analyze`, `candidates`, `check`, `export --dry-run`, `metrics show`, `learn` ohne `--apply`. Fertige Aufnahmen werden übersprungen, `analyze` lässt sich also regelmäßig starten, am besten wenn der PC nicht gebraucht wird.

Muse fragt Paul vorher: welcher Vorschlag mit welchem Test exportiert wird, `learn --apply`, `--download-model`, Löschen von Dateien.

Muse macht nie: `review --ok` ohne Pauls ausdrückliche Antwort zu diesem Clip, posten, Aufnahmen oder Transkripte hochladen, Dateien aus `inbox`, `schnitt` oder `daten` committen.

Nach jedem Schritt zählt der Fehlercode. Ergebnisse stehen maschinenlesbar in `kandidaten.json` und `manifest.json`.

## Der nächste Test mit Paul

Eine echte Aufnahme von zwei bis fünf Minuten, normal gesprochen, gern im Laden mit Nebengeräuschen:

1. In `inbox` kopieren, `.\farm analyze`, Dauer notieren.
2. Paul sagt zu jedem Vorschlag: „würde ich posten“ oder „nein, weil …“.
3. Den besten mit `.\farm export --pick <Nr> --test style` exportieren und am Handy ansehen.
4. Vier Dinge notieren: falsch erkannte Wörter, Versatz zwischen Ton und Captions, abgeschnittene Wörter an Pausen, Bildausschnitt.
