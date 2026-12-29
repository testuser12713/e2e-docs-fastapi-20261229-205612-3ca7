# Notizen-API

Die Notizen-API ist eine kleine REST-Schnittstelle, über die andere Programme Notizen anlegen, auflisten, nach Tag filtern, einzeln abrufen und löschen. Die Notizen liegen nur im Arbeitsspeicher des laufenden Prozesses, deshalb sind sie nach einem Neustart weg.

## Technik

- Python 3.13
- FastAPI mit Pydantic v2 und pydantic-settings
- uvicorn als Server
- pytest mit dem FastAPI-TestClient

## Funktionen

- Notizen mit Titel, Inhalt und Tags anlegen
- alle Notizen in der Reihenfolge ihres Anlegens auflisten
- die Liste auf einen Tag einschränken
- eine Notiz über ihre `id` abrufen oder löschen
- Längen und Anzahl der Eingaben begrenzen
- Zustand über `/health` abfragen

## Installation

```bash
python -m venv .venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Starten

```bash
python -m uvicorn app.main:app --no-access-log --host 127.0.0.1 --port 8000
```

Antwortet `http://127.0.0.1:8000/health` mit `{"status":"ok"}`, läuft der Server. `--no-access-log` gehört zum Startbefehl, weil das Zugriffsprotokoll sonst jeden Pfad samt Query-Parameter mitschreibt, also auch den Tag, nach dem gefiltert wird.

Einen eigenen Build-Schritt gibt es nicht. Für den Produktivbetrieb startest du denselben Befehl und setzt `--host` und `--port` passend zu deiner Umgebung. Die API hat keine Anmeldung, wer sie erreicht, kann also alle Notizen lesen und löschen. Starte nur einen Prozess, denn mehrere Worker hätten jeweils eigene Notizen.

## Tests

```bash
python -m pytest
```

## Konfiguration

| Variable | Standardwert | Bedeutung |
| --- | --- | --- |
| `NOTES_APP_NAME` | `Notes API` | Name der Anwendung, erscheint als Titel in `/openapi.json`. Ein leerer Wert zählt wie nicht gesetzt. |

```bash
NOTES_APP_NAME="Team-Notizen" python -m uvicorn app.main:app --no-access-log
```

## Verwendung

Die maschinenlesbare Beschreibung der Schnittstelle liegt unter `/openapi.json`. Interaktive Dokumentationsseiten (`/docs`, `/redoc`) sind abgeschaltet, weil sie Skripte von fremden Servern laden. Pfade gelten genau wie angegeben, ein Schrägstrich am Ende führt zu 404.

| Methode und Pfad | Antwort |
| --- | --- |
| `GET /health` | 200 |
| `POST /notes` | 201 mit der Notiz, 422 bei ungültiger Eingabe, 413 bei zu großem Body |
| `GET /notes` | 200 mit einer Liste von Notizen |
| `GET /notes/{note_id}` | 200 mit der Notiz, 404 bei unbekannter `id` |
| `DELETE /notes/{note_id}` | 204 ohne Inhalt, 404 bei unbekannter `id` |

### Eine Notiz anlegen

```bash
curl -X POST http://127.0.0.1:8000/notes \
  -H "Content-Type: application/json" \
  -d '{"titel": "Einkauf", "inhalt": "Milch und Brot", "tags": ["privat"]}'
```

Der Body hat diese Felder:

| Feld | Typ | Pflicht | Grenze |
| --- | --- | --- | --- |
| `titel` | Text | ja | 1 bis 100 Zeichen, Leerraum am Anfang und Ende wird vorher entfernt |
| `inhalt` | Text | nein, sonst `""` | höchstens 10 000 Zeichen |
| `tags` | Liste von Texten | nein, sonst `[]` | höchstens 5 Tags mit je höchstens 50 Zeichen |

Der gesamte Body darf höchstens 262 144 Bytes (256 KiB) groß sein, sonst antwortet die API mit 413.

Antwort (201):

```json
{
  "id": 1,
  "titel": "Einkauf",
  "inhalt": "Milch und Brot",
  "tags": ["privat"],
  "erstellt_am": "2026-01-15T09:30:00.000000Z"
}
```

`id` beginnt bei 1 und wird auch nach dem Löschen nicht neu vergeben. `erstellt_am` ist in UTC angegeben.

### Notizen auflisten

```bash
curl http://127.0.0.1:8000/notes
curl "http://127.0.0.1:8000/notes?tag=privat"
```

Der Tag muss genau übereinstimmen, auch in Groß- und Kleinschreibung. Die Antwort (200) ist eine Liste von Notizen in der oben gezeigten Form, ohne Treffer `[]`.

Ein Tag steht als Query-Parameter in der Adresse. Verwende deshalb keine Namen, E-Mail-Adressen oder Telefonnummern als Tags.

### Eine Notiz abrufen oder löschen

```bash
curl http://127.0.0.1:8000/notes/1
curl -X DELETE http://127.0.0.1:8000/notes/1
```

Bei einer unbekannten `id` lautet die Antwort (404):

```json
{"detail": "Note not found"}
```

### Gesundheitsprüfung

```bash
curl http://127.0.0.1:8000/health
```

```json
{"status": "ok"}
```

### Fehler bei ungültiger Eingabe

Eine ungültige Eingabe beantwortet die API mit 422. Jeder Eintrag nennt die Art des Fehlers, die Stelle und die verletzte Regel. Den gesendeten Wert wiederholt die Antwort nicht, weil er personenbezogene Daten enthalten kann.

```json
{
  "detail": [
    {
      "type": "string_too_short",
      "loc": ["body", "titel"],
      "msg": "String should have at least 1 character"
    }
  ]
}
```
