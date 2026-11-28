# BigQuery

Google BigQuery über seine REST-API, mit einem Ihrer Google-Cloud-Konten. Sie
durchsuchen Projekte, Datasets und Tabellen, lesen die Zeilen einer Tabelle
seitenweise und sehen, wie eine Tabelle aufgebaut ist. Eine Seite, die eine
Abfrage braucht, nennt ihre Kosten vor dem Start. Wie Verbindungen allgemein
funktionieren, steht auf der Seite [Verbindungen](connections.md).

## Was Sie sehen können

- Projekte, ihre Datasets und die Tabellen und Views darin
- Zeilen einer Tabelle seitenweise, kostenlos ohne Filter und Sortierung
- Gefilterte und sortierte Seiten, per Abfrage mit vorher genannten Kosten
- Spalten, Partitionierung, Clustering, Größe und Zeilenzahl einer Tabelle
- Die DDL einer Tabelle, erzeugt aus den Angaben von BigQuery
- GoogleSQL in einer Konsole, jeder Lauf vorher bepreist; Explain als Schätzung

## Was Sie ändern können

- Daten und Struktur, per GoogleSQL in der Konsole, Kosten vorher genannt

## Verbinden

Das Fenster fragt nach:

- **Google-Cloud-Konto**: eines Ihrer Konten, angelegt unter
  [Cloud-Konten](cloud-accounts.md). Seine IAM-Rollen bestimmen, was es darf:
  BigQuery Data Viewer zum Lesen von Tabellen, Job User für Abfragen;
- **Abrechnungsprojekt**: wo jede Abfrage läuft und abgerechnet wird. Leer
  gelassen ist es das Projekt des Kontoschlüssels;
- **Weitere Projekte**: Projekte, deren Daten das Konto lesen darf, eines pro
  Zeile, neben dem Abrechnungsprojekt angezeigt. `bigquery-public-data` enthält
  die öffentlichen Datasets von Google;
- **Kostenobergrenze**: Google lehnt jede Abfrage ab, die mehr abrechnen würde.
  10 GB, sofern nicht geändert;
- **Nachfragen ab**: bei einer Abfrage, die schätzungsweise mehr liest, wird
  zuerst nachgefragt. 1 GB, sofern nicht geändert;
- **Preis pro TiB**: nur um die Kosten einer Abfrage zu nennen. Setzen Sie 0,
  wenn Ihr Projekt Kapazität statt Bytes bezahlt; dann werden nur Bytes
  genannt;
- **Standardstandort**: wo eine Abfrage ohne Tabelle läuft. Leer: US.

**Der BigQuery-Emulator** ist ein zweiter Weg, für Tests auf Ihrem eigenen
Rechner: eine Adresse und ein Projekt, kein Konto. Er nimmt jede Anfrage an.

## Der Katalog

- Die erste Ebene ist das Abrechnungsprojekt, dann jedes weitere Projekt.
- In einem Projekt liegen seine Datasets, über der Liste gewählt wie anderswo
  ein Schema.
- In einem Dataset liegen Tabellen, Views, materialisierte Views, Snapshots und
  externe Tabellen. Die Liste zählt keine Zeilen; die Details einer Tabelle tun
  es.
- Ein Projekt, das das Konto nicht auflisten darf, sagt es beim Öffnen.

## Zeilen

- Eine Tabelle oder ein Snapshot ohne Filter und Sortierung wird seitenweise
  ohne Abfrage gelesen, kostenlos.
- Ein Filter, eine Sortierung, eine View, eine materialisierte View oder eine
  externe Tabelle machen die Seite zu einer Abfrage. BigQuery schätzt sie
  zuerst kostenlos:
  - über der Obergrenze der Verbindung wird die Seite mit den Bytes abgelehnt;
  - über der Nachfrageschwelle fragt die Seite zuerst, mit Bytes und Preis,
    und **Lesen** liest sie;
  - sonst wird sie gelesen, und die Zeile über dem Raster nennt, was
    abgerechnet wurde oder dass BigQuery aus dem Cache antwortete.
- Jede Seite, jeder Filter und jede Sortierung ist eine eigene Abfrage und wird
  erneut erfragt.
- Google rechnet mindestens 10 MB pro Tabelle ab, die eine Abfrage liest.
- Eine Tabelle, die einen Partitionsfilter verlangt, wird per Abfrage nur mit
  einem Filter auf ihre Partitionierungsspalte gelesen; die Ablehnung nennt sie.
- Zahlen kommen genau wie gespeichert an. Zeitstempel erscheinen in UTC mit
  `Z`. Structs und Arrays erscheinen als JSON, Bytes als Base64.
- Structs, Arrays, JSON und Geografie lassen sich nicht sortieren oder filtern.

## Die Konsole

- **Lesen** führt nur Lesevorgänge aus; **Auto-Commit** auch Änderungen. Eine
  manuelle Transaktion gibt es nicht.
- Jeder Lauf wird zuerst kostenlos von BigQuery geschätzt. Über der Obergrenze
  wird er abgelehnt; über der Nachfrageschwelle fragt Ausführen einmal, mit
  Bytes und Preis, zusammen mit allem anderen, was es fragt.
- Mehrere Anweisungen, die Zeilen ändern, laufen als ein Skript in einer
  Transaktion: Scheitert eine, wird alles rückgängig gemacht, und die
  Anweisungen davor sagen es. Eine Strukturänderung läuft allein.
- Ein Parameter wird `@name` geschrieben und kommt als Text an: wandeln Sie
  ihn um, wo ein anderer Typ nötig ist, `CAST(@id AS INT64)`.
- Die Zeile jeder Anweisung nennt ihren Job, die Abrechnung und die Slot-Zeit
  oder dass BigQuery aus dem Cache antwortete. **Stopp** bricht den Job ab.
- Hier nicht ausgeführt: Legacy SQL, `EXPORT DATA`, `LOAD DATA`, externe
  Tabellen, Verbindungen, `GRANT` und `REVOKE`, Kapazität und Reservierungen,
  Skriptvariablen, Prozeduren und von Hand geschriebenes `BEGIN`, `COMMIT`
  oder `ROLLBACK`.
- **Explain** zeigt die Schätzung von BigQuery vor einem Lauf: Art der
  Anweisung, Bytes, Preis, Spalten und gelesene Tabellen.

## Was BigQuery hier noch nicht hat

- Datasets, Tabellen und Spalten aus dem Katalog anlegen, umbenennen, löschen
- Routinen und Modelle in einem Dataset
- Jobs, Datasets und Standorte als Berichte; Suche; alle Zeilen herunterladen
- Tabellen hinein- und hinauskopieren und Dateien laden
