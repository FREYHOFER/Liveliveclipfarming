# Architektur und nächste Versionen

Stand 25. Dezember 2026, Version 2.0.

## Ausgangslage

`main` enthielt nur das Konzept. Der gesamte Code lag auf `daily/clipdesk-export`, zehn Commits weiter, mit allen anderen Branches als Vorfahren. `main` wurde deshalb per Fast-Forward dorthin vorgezogen. Die alten Branches bleiben bestehen, weil Sichtfenster dieses Repo als Submodul auf `daily/local-clip-candidates` einbindet.

| Bereich | Vorher | Jetzt | Offen |
| --- | --- | --- | --- |
| Ingest | brach mit FFmpeg-Fehlern ab | prüft Vollständigkeit, Bild, Ton, Länge, GPS, HDR; feste Fehlercodes | echte iPhone-Dateien |
| Transkription | ganze Datei am Stück | Adapter für Whisper, SRT, VTT, JSON; Stücke mit Wiederaufnahme; Korrektur per SRT | Fehlerquote bei echten Stimmen |
| Hook-Auswahl | feste Punkte im Code | zwölf Kriterien mit Begründung, einstellbar, lernfähig | ob die Punkte Pauls Geschmack treffen |
| Schnitt | ein Stück, konnte ins nächste Wort laufen | Pausen raus, Grenzen halten Abstand zum Nachbarwort | mehrere Sprecher |
| Bild | mittiger Zuschnitt | dazu Fokuspunkt, ganzes Bild, drei Bewegungen | Person verfolgen |
| Captions | ein Stil, geschätzte Breiten | drei Stile, gemessene Breiten, deutsche Trennung, Safe Zone | Ansicht in den Apps |
| A/B | zwei feste Tests | sechs Tests, eine Variable erzwungen, Hypothese | |
| Export | MP4 und kurze Liste | Endkontrolle, Titelbild, Manifest, Posting-Paket | |
| Metriken | keine | lokale Tabelle, Auswertung, vorsichtiges Lernen | echte Zahlen |
| Datenschutz | Hinweis in der README | Sperre bis zur Freigabe von Hand | |

## Aufbau

    media.py        einziger Zugang zu FFmpeg, läuft mit niedriger Priorität
    transcripts.py  Adapter: transcribe(audio, language) -> Wörter mit Zeiten
    text.py         Sätze, Zeitmarken, SRT
    scoring.py      Kriterien, Punkte, Begründung
    variants.py     A/B-Tests und die Ein-Variablen-Regel
    captions.py     Umbruch, Safe Zone, drei Stile als ASS
    render.py       Schnittplan, Filterkette, Endkontrolle
    manifest.py     Format, Freigabe, Prüfung
    check.py        Posting-Paket gegen seine Dateien prüfen
    metrics.py      Zahlen, Gewinner, Gewichte
    pipeline.py     verbindet die Schritte
    cli.py          Befehle

Der Schnittplan entsteht ohne FFmpeg. Dadurch sind Zeiten, Umbruch und Regeln in Sekunden testbar und `--dry-run` kostet nichts. Ein neuer Transkriptions-Anbieter braucht nur eine Klasse mit einer Methode.

## Was läuft wo

| Ort | Aufgabe | Grund |
| --- | --- | --- |
| Pauls PC | Aufnahmen, Transkription, Schnitt, Zahlen | Rohmaterial zeigt Personen, Stimmen und Räume. Es verlässt den PC nicht. Kosten: 0 Euro |
| Muse | Befehle starten, Vorschläge vorlegen, an Zahlen erinnern | braucht nur Text, Fehlercodes und Manifeste |
| Privates Drive, später | freigegebene MP4s mit `posting.md` fürs Handy, Sicherung von `daten\` | erst nach der Freigabe, klein, kein Rohmaterial |
| Cloud-Rendering | vorerst nicht | ein Clip ist lokal in unter einer Minute fertig, Hochladen wäre langsamer und heikler |
| GitHub Actions | Tests mit künstlichem Material | kostenlos für öffentliche Repos, entlastet den PC |

Bewusst nicht automatisiert:

- **Freigabe.** Einwilligung, Ort und Musikrechte kann kein Programm beurteilen.
- **Posten.** Ein falscher Post lässt sich nicht zurückholen, und Zugangsdaten gehören nicht in dieses Projekt.
- **Cloud-Transkription und bezahlte Modelle.** Fremde Stimmen würden hochgeladen, und das Budget ist 0 Euro.
- **Gewichte übernehmen.** `learn` zeigt nur an, bis `--apply` dazukommt.

## Remotion oder FFmpeg mit ASS?

**Entscheidung: bei FFmpeg mit ASS bleiben.**

| | FFmpeg + ASS (vorhanden) | Remotion |
| --- | --- | --- |
| Rendern | gemessen auf Pauls PC unter Volllast: 3,7 s Clip in 7,5 s, 550 MB RAM | rendert jedes Bild in einem Browser; auf diesem PC (2 Kerne, oft unter 1 GB frei) nicht gemessen, aber ein klares Risiko |
| Animationen | Wort-Pop, Aufdecken, Einschlag, Schieben, Zoom, Überblenden | alles, was CSS und React können: Diagramme, Icons, freie Layouts |
| Zusätzlich nötig | nichts | Node, Chromium, ein zweites Projekt in TypeScript |
| Tests | Umbruch und Zeiten ohne Rendern prüfbar | Bildvergleich im Browser |
| Lizenz | frei | für Einzelpersonen und kleine Teams kostenlos, darüber kostenpflichtig; vor Einsatz prüfen |

Alles, was die A/B-Tests derzeit brauchen, kann ASS. Remotion lohnt sich erst, wenn Paul eine Animation will, die mit ASS nicht geht (etwa animierte Diagramme oder Produktkarten), und ein Test zeigt, dass sie die Wiedergabedauer verbessert. Der Weg dorthin bleibt offen: Der Schnittplan aus `render.plan` enthält Wörter, Zeiten und Stil und ließe sich als JSON an Remotion übergeben.

## Nächste drei Versionen

**2.1 Echte Aufnahmen bestehen (zuerst).** Ohne diesen Schritt ist jede weitere Funktion geraten.
- Drei echte Aufnahmen laufen ohne Eingriff durch: Selfie-Monolog, Laden mit Nebengeräuschen, Sichtfenster-Clip.
- Bei jeder ist mindestens einer der ersten drei Vorschläge für Paul postbar.
- Höchstens 5 von 100 Caption-Wörtern sind nach den festen Korrekturen falsch.
- Captions liegen höchstens 0,2 s neben dem Ton, kein Wort ist an einer Pause abgeschnitten.
- Rechenzeit und Speicher mit `small` sind für eine Aufnahme ab 20 Minuten gemessen und dokumentiert.

**2.2 Der Ausschnitt folgt der Person.** Der mittige Zuschnitt ist bei Querformat die größte sichtbare Schwäche.
- Ein kleines lokales Gesichtsmodell bestimmt je Satz einen Fokuspunkt, ohne Bilder oder Merkmale zu speichern.
- In drei echten Querformat-Aufnahmen ist das Gesicht in mindestens 95 % der geprüften Bilder vollständig zu sehen.
- Der Export dauert höchstens 20 % länger. Ohne Gesicht gilt weiter `--focus`.
- Erkannte Personen erscheinen als Hinweis im Prüfpunkt `faces`. Die Freigabe bleibt bei Paul.

**2.3 Die Lernschleife mit echten Zahlen.**
- Exportdateien aus Instagram und TikTok lassen sich einlesen, ohne Zahlen abzutippen und ohne Zugangsdaten.
- Mindestens zehn ausgewertete Tests, `learn` nennt zu jedem Faktor die Tests dahinter.
- Muse schlägt für die Woche drei Tests vor, die am wenigsten erforschte Variable zuerst.
- Eine Gegenprobe zeigt, ob gelernte Gewichte Pauls Auswahl besser treffen als die Standardwerte. Falls nicht, wird das Lernen vereinfacht.
