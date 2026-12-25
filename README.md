# Live Live Clip Farming

Aus einem laufenden Livestream entstehen kurze, abspielbare Videos. Wer einen guten Satz auf der Bühne sagt, soll den Clip schon in der Hand haben, während das Event noch läuft.

## Ausführen: Inbox → Hochkant-Clips mit Karaoke-Captions

Einmalig (Windows, Python 3.12, im Repo-Ordner):

    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt

### Echte Aufnahme → A/B-Export → Manifest

1. Die fertige Aufnahme (MP4/MOV/M4V/WebM/MKV mit Ton) nach `inbox\` im Repo-Ordner kopieren (von Git ignoriert, wie `schnitt\`).
2. Ein Befehl:

        .venv\Scripts\python auto_clip.py inbox schnitt --language de --ab entry

3. Ergebnis: `schnitt\<Name>_<Endung>\clip01_A.mp4` und `clip01_B.mp4` (bis zu drei Paare) sowie `schnitt\manifest_<Zeit>.json`. Jeden Clip ansehen, Text und Namen prüfen, dann selbst entscheiden.

Beim ersten Lauf werden FFmpeg (über `static-ffmpeg`, falls nicht im PATH) und das Whisper-Modell `small` (ca. 484 MB, von Hugging Face) geladen. Bleibt der Modell-Download stehen: vorher `set HF_HUB_DISABLE_XET=1` (PowerShell: `$env:HF_HUB_DISABLE_XET=1`). Für einen neuen Export derselben Aufnahme deren Unterordner in `schnitt\` löschen.

**Stand der Prüfung (25.12.2026):** `small` auf CPU mit einem 24-s-Testvideo (Testbild plus deutsche Windows-Sprachausgabe), `--ab entry`: 42 s Laufzeit für ein A/B-Paar, Frames angesehen. **Ungetestet:** echte Aufnahmen und Stimmen, Nebengeräusche, mehrere Sprecher, lange Aufnahmen und deren Laufzeit, GPU, der mittige Zuschnitt bei Personen. Erkennungsfehler kommen vor (im Test „pücher" statt „bücher"); sehr lange Wörter werden verkleinert dargestellt.

**Input:** ein lokaler Ordner (auch ein per Google Drive für Desktop synchronisierter, offline verfügbarer) mit fertigen Aufnahmen: MP4, MOV, M4V, WebM oder MKV mit Ton, z. B. die aus Sichtfenster gespeicherten Clips. Keine noch wachsenden Dateien.

**Output** je Aufnahme: `clipNN_A.mp4` (Captions) und `clipNN_B.mp4` (Captions plus animierte Überschrift; mit `--ab entry` stattdessen ein späterer Einstieg beim stärksten Folgesatz, beide ohne Überschrift) in 1080×1920, `schnittliste.json` mit Zeiten, Text, Score und Gründen sowie `transcript.json`. Jeder Lauf mit neuen Clips schreibt zusätzlich `manifest_<Zeit>.json` in den Output-Ordner: Clip, Variante A/B, Testart, Start/Ende, Hook-Text, Quelldatei. Ein leerer oder fehlender Input-Ordner bricht mit Fehlermeldung und Exit-Code 2 ab. Bereits verarbeitete Aufnahmen werden übersprungen. `--min`, `--max`, `--top` steuern Länge und Anzahl, `--model` die Whisper-Größe. Das Modell wird beim ersten Lauf heruntergeladen; die Aufnahmen bleiben lokal. Nichts wird veröffentlicht.

Die Auswahl ist eine nachvollziehbare Heuristik (Frage, Hook-Wörter, Zahl, Satzende, Sprechdichte), keine Performance-Vorhersage. Füllwörter am Anfang werden abgeschnitten. Der Zuschnitt ist mittig und verfolgt keine Gesichter. Vor dem Posten jeden Clip ansehen.

Manuell nachschneiden (ohne Captions): `python render_cut.py aufnahme.mp4 schnitt/.../schnittliste.json neu.mp4 --cut 2`

Tests: `python -m unittest -q`

## Demo beim AI Day · 30. November 2026

Unser Test ist der eigene Zwei-Minuten-Pitch. Während wir sprechen, nimmt ein Laptop Bild und Ton auf. Einen prägnanten Satz sagen wir bewusst in der ersten Minute. So kann der erste Clip schon während der zweiten Minute entstehen. Erfolg heißt: Direkt nach dem letzten Satz drücken wir auf Play und das Publikum hört eine vollständige Aussage aus dem Pitch, den es gerade gesehen hat.

| Zeit | Was das Publikum sieht |
| --- | --- |
| 0:00–0:20 | Ein kurzer, vorab geschnittener Clip mit B-Roll vom AI Day eröffnet den Pitch. Die Liveaufnahme läuft bereits. |
| 0:20–1:00 | Wir erklären die Idee anhand einer konkreten Aussage, die sich als Clip eignet. |
| 1:00–1:45 | Auf dem Bildschirm erscheint der neue Clip, sobald der Export fertig ist. |
| 1:45–2:00 | Wir schließen den Pitch ab. Direkt danach spielen wir den Liveclip mit Ton. |

## Feedback direkt am Clip

Unter jedem Vorschlag stehen ein Player, ein Textfeld und zwei Aktionen: **Freigeben und herunterladen** oder **Überarbeiten**. Beispiel für die Generalprobe: Der Clip beginnt mit „Ja, genau, also …“. Jemand aus dem Team schreibt: „So würde ich das nicht posten. Steig direkt mit der Frage ein. Behalte die Antwort bis zum Ende.“ Ein Klick auf **Überarbeiten** erzeugt Version 2. Beide Fassungen bleiben abspielbar, damit das Team den neuen Einstieg hören und entscheiden kann, welche Version es posten möchte.

Das Textfeld hat eine Option **Auch für kommende Clips merken**. Eine einzelne Schnittkorrektur gilt für die aktuelle Fassung. Eine markierte Präferenz wie „Bei Interviews direkt mit der Frage einsteigen“ wird im gemeinsamen Projekt gespeichert. Jede Person im Team kann Feedback geben. Beim nächsten Vorschlag bekommt Claude die gespeicherten Präferenzen zusammen mit dem neuen Transkriptausschnitt. So lässt sich direkt testen, ob der nächste Clip den gewünschten Einstieg hat. Dafür genügt ein Claude-Modell mit zwei Aufgaben: einen Moment auswählen oder einen vorhandenen Schnitt anhand des Kommentars überarbeiten. FFmpeg setzt die gewählten Zeitmarken um.

**Für die Bühne bis 21 Uhr:** Den Feedback-Durchlauf an einer vorbereiteten Aufnahme mit gesprochenem Beispiel vorführen, während der Live-Pitch aufgenommen wird. Eine hörbare Änderung zwischen zwei Fassungen und ein funktionierender MP4-Download sind das Ziel. Die Freigabe zeigt die Absicht zu posten. Das Team veröffentlicht die Datei für diese Demo selbst.

**Nach der Demo:** Veröffentlichte Varianten mit ihrem jeweiligen Post verknüpfen und z. B. Wiedergabedauer und Anteil vollständiger Wiedergaben vergleichen. Bei vier Fassungen desselben Moments könnte allein der Einstieg variieren. Plattform, Reichweite und Messzeitraum gehören zum Vergleich. Aus einem auffälligen Ergebnis entsteht eine Hypothese für den nächsten Test. Redaktionelle Freigabe und tatsächliche Performance werden getrennt erfasst.

## Technischer Aufbau für heute

1. **Aufnahme.** Kamera und Mikrofon am Demo-Laptop aufnehmen und mit FFmpeg fortlaufend kurze Segmente speichern. Eine lokale Videodatei lässt sich für die Probe in Echtzeit durch denselben Ablauf schicken.
2. **Auswahl.** Sprache mit Zeitstempeln transkribieren. Claude bekommt die letzten abgeschlossenen Sätze samt Zeitmarken und wählt eine für sich verständliche Passage von etwa 10–20 Sekunden. Wenn noch keine passt, wartet die Auswahl auf den nächsten Satz. Stumme B-Roll dient als vorbereiteter Einstieg.
3. **Schnitt.** Start und Ende beziehen sich auf Sekunden seit Aufnahmebeginn. FFmpeg schneidet aus den gespeicherten Segmenten eine MP4 mit Ton. Bereits exportierte Passagen werden übersprungen, damit weitere Highlights entstehen können.
4. **Wiedergabe.** Eine lokale Seite zeigt fertige Clips mit Titel und Play-Button. Als Rückfallebene kann die Regie die letzten 20 Sekunden manuell markieren und durch denselben Export schicken.

## Aufgaben für parallele Sessions

| Session | Zuständig für | Übergabe |
| --- | --- | --- |
| Aufnahme | Kamera, Mikrofon, Testdatei und Zeitbasis | Abspielbare Segmente mit Startzeit seit Aufnahmebeginn |
| Highlight-Auswahl | Transkription und Claude-Aufruf | Pro Treffer ein Objekt mit `start_s`, `end_s` und `title` |
| Schnitt und Wiedergabe | MP4-Export und lokale Vorschau | Ein Klick spielt den fertigen Clip mit Ton ab |
| Regie und Integration | Event-B-Roll, Pitchtext, Probelauf und Zeitmessung | Ein kompletter Durchlauf auf dem Bühnen-Laptop |

Eine kurze Markdown-Datei im Repository hält Demo-Ziel, Startbefehl und Übergabeformate für alle Sessions fest. Für Claude-Code-Sessions bietet sich `CLAUDE.md` an, für Codex `AGENTS.md`. Bei gemischter Nutzung pflegt das Team die Vereinbarungen an einer Stelle und verweist aus der zweiten Datei darauf. Jede Session arbeitet auf einem eigenen Branch.

## Erster gemeinsamer Test

Zuerst eine kurze Aufnahme mit gesprochenem Satz einspielen, den Zeitbereich von Hand vorgeben und den exportierten Clip auf dem Bühnen-Laptop abspielen. Danach die automatische Auswahl anschließen und denselben Test mit der Kamera wiederholen. Bei der Generalprobe die Zeit vom Ende der ausgewählten Aussage bis zur abspielbaren MP4 messen. Für den Fall eines Ausfalls bleibt ein Clip aus der Probe lokal bereit und wird als Probeaufnahme angekündigt.

Die persönlichen API-Guthaben sind für Modelltests vorgesehen. Jede Person nutzt ihren eigenen Schlüssel lokal. Für den Bühnenlauf verwendet der Demo-Laptop einen vorher getesteten Schlüssel.