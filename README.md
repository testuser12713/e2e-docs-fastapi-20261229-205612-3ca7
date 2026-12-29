# Notizen-API

Die Notizen-API ist eine kleine REST-Schnittstelle, über die andere Programme Notizen anlegen, auflisten, durchsuchen, nach Tag filtern, einzeln abrufen, ersetzen und löschen. Wer Notizen anlegen, ersetzen oder löschen will, braucht den API-Key, lesen geht ohne. Die Notizen werden in einer SQLite-Datenbank gespeichert und sind deshalb auch nach einem Neustart noch da.

## Technik

- Python 3.13
- FastAPI mit Pydantic v2 und pydantic-settings
- SQLAlchemy 2.0 mit SQLite
- uvicorn als Server
- pytest mit dem FastAPI-TestClient

## Funktionen

- Notizen mit Titel, Inhalt und Tags anlegen
- Notizen in der Reihenfolge ihres Anlegens seitenweise auflisten
- die Liste auf einen Tag einschränken
- Titel und Inhalt ohne Rücksicht auf Groß- und Kleinschreibung durchsuchen
- eine Notiz über ihre `id` abrufen, ersetzen oder löschen
- Notizen über Neustarts hinweg behalten
- Anlegen, Ersetzen und Löschen mit einem API-Key schützen
- Längen und Anzahl der Eingaben begrenzen
- Zustand über `/health` abfragen

## Installation

```bash
python -m venv .venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Starten

Ohne die Variable `API_KEY` startet die Anwendung nicht, einen Standardschlüssel gibt es nicht. Erzeuge einen Schlüssel und behalte ihn in der Shell, aus der du den Server startest:

```bash
export API_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python -m uvicorn app.main:app --no-access-log --host 127.0.0.1 --port 8000
```

In der PowerShell setzt du den Schlüssel mit `$env:API_KEY = python -c "import secrets; print(secrets.token_hex(32))"`. Wer schreiben soll, bekommt denselben Wert, in einer zweiten Shell musst du ihn also erneut setzen (`echo "$API_KEY"` zeigt ihn an).

Antwortet `http://127.0.0.1:8000/health` mit `{"status":"ok"}`, läuft der Server. `--no-access-log` schaltet das Zugriffsprotokoll ab. Lässt du es weg, protokolliert der Server die Pfade ohne Query-Parameter, weil die Anwendung diese vorher entfernt und damit weder Suchtext noch Tag im Log landen.

Einen eigenen Build-Schritt gibt es nicht. Für den Produktivbetrieb startest du denselben Befehl und setzt `--host` und `--port` passend zu deiner Umgebung. Lesen verlangt keinen Schlüssel, wer die API erreicht, kann also alle Notizen lesen. Der Schlüssel wird unverschlüsselt übertragen, solange vor der Anwendung kein HTTPS liegt.

## Tests

```bash
python -m pytest
```

## Konfiguration

| Variable | Standardwert | Bedeutung |
| --- | --- | --- |
| `API_KEY` | keiner, Pflicht | Schlüssel für alle schreibenden Anfragen. Fehlt er oder ist er leer, bricht der Start mit einer Meldung ab, die `API_KEY` nennt. |
| `NOTES_APP_NAME` | `Notes API` | Name der Anwendung, erscheint als Titel in `/openapi.json`. Ein leerer Wert zählt wie nicht gesetzt. |
| `NOTES_DATABASE_PATH` | `notes.db` | Pfad der SQLite-Datenbankdatei. Ein relativer Pfad gilt ab dem Verzeichnis, in dem du den Server startest. Ein leerer Wert zählt wie nicht gesetzt. |

```bash
NOTES_APP_NAME="Team-Notizen" NOTES_DATABASE_PATH="team-notizen.db" python -m uvicorn app.main:app --no-access-log
```

Fehlen die Datei oder ihre Tabellen, legt die Anwendung sie beim Start an; das Verzeichnis selbst muss schon vorhanden sein. Vorhandene Notizen bleiben erhalten. Gelöschte und ersetzte Inhalte überschreibt SQLite in der Datei (`secure_delete`). Schlägt ein Datenbankzugriff fehl, antwortet die API mit 500 und `{"detail": "Internal server error"}`.

## Verwendung

`POST /notes`, `PUT /notes/{note_id}` und `DELETE /notes/{note_id}` verlangen den Schlüssel im Header `X-API-Key`. Fehlt er oder ist er falsch, antwortet die API mit 401 und ändert nichts:

```json
{"detail": "Invalid or missing API key"}
```

Geprüft wird der Schlüssel vor allem anderen, ohne ihn ergibt also auch ein ungültiger oder zu großer Body oder eine unbekannte `id` 401. Die `GET`-Anfragen brauchen keinen Schlüssel. Die curl-Beispiele unten lesen ihn aus der Shell-Variable `API_KEY`.

Die maschinenlesbare Beschreibung der Schnittstelle liegt unter `/openapi.json`. Interaktive Dokumentationsseiten (`/docs`, `/redoc`) sind abgeschaltet, weil sie Skripte von fremden Servern laden. Pfade gelten genau wie angegeben, ein Schrägstrich am Ende führt zu 404.

| Methode und Pfad | Antwort |
| --- | --- |
| `GET /health` | 200 |
| `POST /notes` | 201 mit der Notiz, 401 ohne gültigen Schlüssel, 422 bei ungültiger Eingabe, 413 bei zu großem Body |
| `GET /notes` | 200 mit einer Liste von Notizen, 422 bei ungültigem `limit` oder `offset` oder zu langem `q` |
| `GET /notes/{note_id}` | 200 mit der Notiz, 404 bei unbekannter `id` |
| `PUT /notes/{note_id}` | 200 mit der geänderten Notiz, 401 ohne gültigen Schlüssel, 404 bei unbekannter `id`, 422 oder 413 wie bei `POST /notes` |
| `DELETE /notes/{note_id}` | 204 ohne Inhalt, 401 ohne gültigen Schlüssel, 404 bei unbekannter `id` |

### Eine Notiz anlegen

```bash
curl -X POST http://127.0.0.1:8000/notes \
  -H "X-API-Key: $API_KEY" \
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

`id` beginnt bei 1 und wird auch nach dem Löschen und einem Neustart nicht neu vergeben. `erstellt_am` ist in UTC angegeben.

### Notizen auflisten

```bash
curl http://127.0.0.1:8000/notes
curl "http://127.0.0.1:8000/notes?tag=privat"
curl "http://127.0.0.1:8000/notes?limit=10&offset=20"
curl -G http://127.0.0.1:8000/notes --data-urlencode "q=Äpfel" -d "tag=privat"
```

| Parameter | Standardwert | Bedeutung |
| --- | --- | --- |
| `q` | keiner | nur Notizen, deren Titel oder Inhalt diesen Text enthält, höchstens 200 Zeichen |
| `tag` | keiner | nur Notizen mit diesem Tag |
| `limit` | 20 | höchstens so viele Notizen, von 1 bis 100 |
| `offset` | 0 | so viele Notizen werden übersprungen, mindestens 0 |

Die Notizen sind nach `id` aufsteigend sortiert, `limit` und `offset` gelten nach dem Filtern. Liegt `offset` hinter der letzten Notiz, ist die Liste leer. Werte außerhalb der Grenzen beantwortet die API mit 422.

Die Suche mit `q` beachtet Groß- und Kleinschreibung nicht, auch bei Umlauten, `q=ÄPFEL` findet also „äpfel“. Jedes Zeichen steht für sich selbst, auch `%` und `_`. Ein leeres `q` filtert nichts, und zusammen mit `tag` muss eine Notiz beide Bedingungen erfüllen.

Der Tag muss genau übereinstimmen, auch in Groß- und Kleinschreibung. Die Antwort (200) ist eine Liste von Notizen in der oben gezeigten Form, ohne Treffer `[]`.

Suchtext und Tag stehen als Query-Parameter in der Adresse. Ein Proxy vor der Anwendung kann sie deshalb mitprotokollieren, stelle sein Protokoll entsprechend ein und verwende keine Namen, E-Mail-Adressen oder Telefonnummern als Tags.

### Eine Notiz ersetzen

```bash
curl -X PUT http://127.0.0.1:8000/notes/1 \
  -H "X-API-Key: $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"titel": "Einkauf", "inhalt": "Nur Brot", "tags": ["privat"]}'
```

Der Body hat dieselben Felder und Grenzen wie beim Anlegen. `titel`, `inhalt` und `tags` werden vollständig ersetzt, ein weggelassenes Feld erhält also seinen Standardwert. `id` und `erstellt_am` bleiben.

Antwort (200):

```json
{
  "id": 1,
  "titel": "Einkauf",
  "inhalt": "Nur Brot",
  "tags": ["privat"],
  "erstellt_am": "2026-01-15T09:30:00.000000Z"
}
```

Eine unbekannte oder gelöschte `id` ergibt 404, ein ungültiger oder zu großer Body dieselbe Antwort wie beim Anlegen.

### Eine Notiz abrufen oder löschen

```bash
curl http://127.0.0.1:8000/notes/1
curl -X DELETE http://127.0.0.1:8000/notes/1 -H "X-API-Key: $API_KEY"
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
