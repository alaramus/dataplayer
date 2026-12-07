# Benutzer und Zugriff

Ein DataPlayer dient so vielen Menschen, wie Sie Konten anlegen. Jede Person
hat ihre eigenen Verbindungen, Dateien, Abfragen, Pipelines, Dashboards und
Chats und sieht die einer anderen Person nur, wenn sie mit ihr geteilt werden.

## Drei Rollen

- **Benutzer**: arbeitet mit den eigenen Verbindungen und mit dem, was mit ihm
  geteilt wird.
- **Superuser**: verwaltet außerdem Konten, unter **Verwaltung** im
  Benutzermenü. Ein Superuser verwaltet Menschen, nicht ihre Daten: Er sieht
  die Verbindungen anderer nur, wenn sie mit ihm geteilt werden, wie jeder
  andere auch.
- **Administrator**: einer pro Installation, und zugleich Superuser. Nur der
  Administrator ändert die Einstellungen des Servers und sein eigenes Konto.

Administrator ist, wer beim ersten Besuch den Einrichtungscode aus dem Log des
Servers eingegeben hat.

## Konten

**Verwaltung** öffnet **Administration**. Die Seite **Benutzer** listet jedes
Konto mit seiner Rolle, seinem Zustand und seinem Speicherlimit.

- **Neuer Benutzer** legt ein Konto ohne Passwort an. **Link zum Festlegen des
  Passworts** liefert einen Link für die Person; er funktioniert einmal und
  für begrenzte Zeit, und niemand sonst erfährt das gewählte Passwort.
  Derselbe Link setzt ein vergessenes Passwort zurück: Das alte gilt sofort
  nicht mehr.
- **Dieses Konto bearbeiten** ändert den Namen, ob die Person **Kann sich
  anmelden**, ob sie **Superuser** ist, und ihr **Speicherlimit**: wie viel
  die eigenen Dateien der Person belegen dürfen, leer das Limit des Servers,
  0 keines.
- **Dieses Konto und alles, was es besitzt, löschen** entfernt die Person mit
  ihren Verbindungen und Dateien.

## Der Administrator

**Zum Administrator machen** in einer Zeile von **Benutzer** übergibt die
Rolle an ein anderes aktives Konto mit Passwort. Wer sie hatte, bleibt
Superuser. Niemand sonst kann den Administrator löschen, sein Konto ändern
oder sein Passwort zurücksetzen, und der Administrator kann sich nicht selbst
abschalten.

**Servereinstellungen**, die zweite Seite der **Administration**, sieht nur
der Administrator: Grenzen, Zeitlimits und Mail der ganzen Installation.
Einige wirken erst nach einem Neustart des Backends, und die Seite sagt,
welche. In `.env` oder der Compose-Datei gesetzte Einstellungen werden
angezeigt, aber dort geändert; Schlüssel und Passwörter werden nie angezeigt.

Ein verlorener Administrator wird vom Server aus ersetzt, von jemandem, der
dort Befehle ausführen kann:

```bash
docker compose exec backend python -m app.users.administrator person@example.com
```

## Teilen

Was eine Person anlegt, gehört ihr, bis sie es teilt:

- **Eine Verbindung** wird auf einer von drei Stufen geteilt: **Lesen**,
  **Zeilen bearbeiten** oder **Struktur ändern**. Die Seite
  [Verbindungen](connections.md) beschreibt sie.
- **Eine Ansicht einer Tabelle** wird als Link mit ihren Filtern und Spalten
  geteilt. Ein Link gibt selbst keinen Zugriff: Wer keinen hat, bittet darum,
  und der Eigentümer antwortet auf der Seite **Berechtigungen** der
  Verbindung.
- **Ein Dashboard** wird mit **Kann ansehen** oder **Kann bearbeiten** geteilt;
  siehe [Dashboards](dashboards.md).

Nur der Eigentümer einer Verbindung teilt sie weiter, ändert ihre
Einstellungen oder löscht sie, und ihre Passwörter und Schlüssel werden
niemandem gezeigt, mit dem sie geteilt ist.
