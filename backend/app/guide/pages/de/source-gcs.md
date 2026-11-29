# Google Cloud Storage

Buckets und Objekte von Google Cloud Storage, angemeldet mit einem Ihrer
Google-Cloud-Konten. Mit Objekten arbeiten Sie wie mit Ihren eigenen Dateien:
Tabellen, SQL über Dateien, die Betrachter und die Suche. Speicherklassen,
alte Versionen und signierte Links gehören zu Google und sind ebenfalls hier.
Wie Verbindungen allgemein funktionieren, steht auf der Seite
[Verbindungen](connections.md).

## Was Sie sehen können

- Buckets und die Ordner und Objekte darin
- Tabellen in CSV-, TSV-, Excel- und Parquet-Dateien sowie in Protokollen
- Dokumente, Code, Bilder, PDFs, Aufnahmen und den Inhalt von ZIP-Archiven
- Objekte, gefunden nach Name oder nach dem Text darin
- SQL über Tabellen, die in Objekten liegen
- Die Speicherklasse eines Buckets und eines Objekts
- Alte Versionen eines Objekts neben ihm, in einem Bucket, der sie aufbewahrt

## Was Sie ändern können

- Objekte in einem Texteditor
- Zeilen und Spalten von CSV- und TSV-Dateien
- Objekte und Ordner: anlegen, hochladen, umbenennen, löschen, herunterladen
- Objekte, kopiert oder verschoben zwischen Ordnern und Verbindungen
- Buckets: einen anlegen oder einen samt Inhalt löschen
- Die Speicherklasse eines Objekts
- Eine alte Version: wiederherstellen, anderswohin kopieren oder löschen
- Einen signierten Link, der ein Objekt ohne Anmeldung liest

## Verbinden

Die Seite **Verbindung** des Fensters fragt nach:

- **Google-Cloud-Konto**: eines Ihrer [Cloud-Konten](cloud-accounts.md).
  Seine Rollen bestimmen, was es darf: Storage Object Viewer zum Lesen,
  Storage Object User zum Schreiben, Storage Admin zum Anlegen und Löschen von
  Buckets;
- **Projekt**: wo Buckets aufgelistet und angelegt werden; leer ist das Projekt
  der Schlüsseldatei des Kontos;
- **Standort neuer Buckets**: eine Region wie `EUROPE-WEST1`, oder `US`, `EU`
  oder `ASIA`;
- **Bucket**: leer zeigt alle Buckets des Projekts;
- **Ordner**: wo das Durchsuchen im Bucket beginnt;
- **Alte Versionen anzeigen**: die nicht mehr aktuellen Versionen eines
  Objekts neben ihm.

**URL** ist `gs://bucket/ordner`; eine eingefügte Adresse füllt Bucket und
Ordner. Das Konto ist nie Teil davon.

Auch der Typ S3 hat eine Karte für Google Cloud Storage, angemeldet mit
HMAC-Schlüsseln. Verwenden Sie diesen Typ, um sich mit einem Konto anzumelden
und Klassen, Versionen und signierte Links zu sehen.

## Der Katalog und die Objekte

Eine Google-Cloud-Storage-Verbindung wird wie eine [Dateien](source-file.md)-
Verbindung durchsucht, mit denselben Betrachtern, derselben Suche, SQL über
Dateien und denselben Aktionen. Wie bei [S3](source-s3.md) ist ein Ordner der
gemeinsame Anfang von Namen, Umbenennen kopiert und löscht, und bis zu 10.000
Objekte werden auf einmal verschoben, kopiert oder gelöscht.

- Ein neues Objekt nimmt nie den Platz eines inzwischen erschienenen ein, und
  das Speichern über eine geänderte Datei wird abgelehnt: Google prüft beides
  selbst.
- Ein großes Objekt geht in Stücken hoch, wie es ankommt; eine Übertragung
  zwischen Verbindungen läuft also Stück für Stück durch diesen Server.

### Speicherklassen

Die Zusammenfassung eines Objekts oder Buckets nennt seine Klasse: Standard,
Nearline, Coldline oder Archive. **Speicherklasse ändern** schreibt die
gewählten Objekte an Ort und Stelle mit einer anderen neu. Eine kältere Klasse
kostet weniger beim Aufbewahren und mehr beim Lesen und wird für mindestens
30, 90 oder 365 Tage berechnet. In einem Bucket mit Versionen bleibt die vorige Kopie als alte Version.

### Alte Versionen

Ist **Alte Versionen anzeigen** an, steht in einem Bucket mit Versionen jede
alte Version eines Objekts neben ihm, benannt nach dem Moment, in dem sie
geschrieben wurde: `notes ~2026-11-29 11.55.10,316.txt`. Sie öffnet sich wie
jede Datei, lässt sich herunterladen und anderswohin kopieren und ist
schreibgeschützt.

- **Diese Version wiederherstellen** macht sie wieder zum aktuellen Objekt.
  Ein inzwischen eingetroffener Schreibvorgang wird nicht überschrieben: Die
  Wiederherstellung wird stattdessen abgelehnt.
- **Löschen** auf einer alten Version löscht nur diese Version.

### Signierte Links

**Signierten Link kopieren** auf einem Objekt erzeugt einen Link, der es ohne
Anmeldung liest, gültig für 15 Minuten, eine Stunde, einen Tag oder sieben
Tage. Der Dialog zeigt den Link mit einer Schaltfläche **Kopieren**. Wer ihn
hat, liest das Objekt bis zum Ablauf; deshalb wird er nicht im Kopierverlauf
behalten, und nur der Besitzer der Verbindung darf einen erzeugen. Das Konto
signiert ihn mit seinem Schlüssel oder als das Dienstkonto, als das es handelt.

### Buckets

Ist **Bucket** leer, listet der Anfang des Katalogs die Buckets des Projekts.
**Neuer Bucket** legt einen am Standort aus dem Formular an, in der Klasse
Standard. **Löschen** entfernt einen Bucket samt Inhalt, bis zu 10.000
Objekte; ein Bucket, der alte Versionen aufbewahrt, wird abgelehnt.
