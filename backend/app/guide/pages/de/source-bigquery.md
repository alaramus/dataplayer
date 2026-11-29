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
- Routinen und Modelle eines Datasets, jeweils als DDL
- Jobs, Datasets und Standorte als Berichte, ohne Abfrage gelesen
- Suche nach Namen und Herunterladen aller Zeilen

## Was Sie ändern können

- Daten und Struktur, per GoogleSQL in der Konsole, Kosten vorher genannt
- Datasets: an einem gewählten Standort anlegen und löschen
- Tabellen und Ansichten: umbenennen, kopieren, löschen; Eigenschaften
- Spalten: hinzufügen, löschen, umbenennen, Standardwerte; Typ erweitern
- Neue Tabellen im Designer, partitioniert und geclustert
- Zeilen aus einer anderen Verbindung und CSV-Dateien, kostenlos geladen
- Zeilen einer Tabelle mit Primärschlüssel im Raster, wenn Kosten erlaubt sind

## Warum BigQuery hier anders arbeitet

BigQuery berechnet jede Abfrage nach den gelesenen Bytes, mindestens 10 MB je
Tabelle. Was in anderen Verbindungen nichts kostet — eine Zelle ändern, die
eigenen Tabellen eines Servers lesen —, würde hier jedes Mal Geld kosten.
Darum ist manches absichtlich anders als in anderen Verbindungen:

- **Zeilen werden nicht im Raster bearbeitet.** In PostgreSQL oder MySQL wird
  eine Zelle an Ort und Stelle geändert; hier wäre jede Änderung eine
  bezahlte Abfrage, und BigQuery-Zeilen haben keinen Schlüssel, über den man
  sie findet. Daten werden mit `INSERT`, `UPDATE`, `DELETE` oder `MERGE` in
  der Konsole geändert, wo der Preis vorher genannt wird.
- **Eine Seite ohne Filter und Sortierung ist kostenlos** und wird ohne
  Abfrage gelesen. Ein Filter oder eine Sortierung macht sie zu einer
  Abfrage, deren Preis vor dem Start genannt wird.
- **Jede Abfrage hat eine Obergrenze und eine Frage.** Über der
  Kostengrenze der Verbindung wird sie abgelehnt, und Google lehnt sie
  ebenfalls ab; über der Fragegrenze wird zuerst gefragt, mit Bytes und Preis.
- **Alle Zeilen herunterzuladen wird über der Fragegrenze abgelehnt**, da ein
  Download nicht anhalten und fragen kann.
- **Explain zeigt die Schätzung von BigQuery, nicht die Stufen des Plans**:
  Google liefert diese nur für eine ausgeführte, also bezahlte Abfrage.
- **Die Berichte kommen aus den kostenlosen Listen von BigQuery**, nicht aus
  `INFORMATION_SCHEMA`, deren jede Abfrage mindestens 10 MB kostet. Darum
  gibt es keinen Bericht über Speicher je Tabelle, Partitionen oder
  Slotnutzung.
- **Die Suche nach Spalten sieht nur die Tabellen, die Sie geöffnet haben**,
  seit die Verbindung besteht; jede Tabelle zu fragen wäre bei jeder Suche
  eine bezahlte Abfrage.
- **Zeilen kommen über Ladejobs, die kostenlos sind**, nie über bezahlte
  `INSERT`-Anweisungen; eine Tabelle wird durch einen kostenlosen Kopierjob
  kopiert.
- **Eine Strukturänderung wird zuerst durch einen kostenlosen Probelauf
  geprüft**, sodass gesagt wird, was BigQuery ablehnen würde, bevor etwas
  geschieht.
- **Es sei denn, die Verbindung erlaubt kostenpflichtige Abfragen zur
  Bequemlichkeit.** Im Fenster der Verbindung angehakt, kommt hinzu, was
  mindestens 10 MB je Abfrage kostet: die DDL genau so, wie BigQuery sie
  speichert, die Berichte **Jobs, 30 Tage** und **Tabellenspeicher** (den ein
  Projekt zuerst aktiviert; der Bericht sagt wie), eine Spaltensuche über jede
  Tabelle am Standort des Abrechnungsprojekts und eine Frage statt einer
  Ablehnung vor einem teuren Download. Obergrenze und Frage gelten immer.
- **Mit erlaubten kostenpflichtigen Abfragen wird eine Tabelle, die einen
  Primärschlüssel deklariert, im Raster bearbeitet.** BigQuery-Zeilen haben
  keine eigene Identität, also benennt der Schlüssel die Zeile; eine Tabelle
  ohne bleibt schreibgeschützt. Jede Änderung ist eine kostenpflichtige,
  vorher bepreiste Abfrage: mehrere Zellen oder Zeilen gehen als eine
  Änderung, ganz oder gar nicht, und eine Änderung über der Fragegrenze wird
  an die Konsole verwiesen. Hat jemand eine Zeile seit dem Lesen geändert
  oder entfernt, ändert sich nichts, und das Raster sagt es.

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
- **Kostenpflichtige Abfragen zur Bequemlichkeit erlauben**: aus, solange
  nicht angehakt. Angehakt darf diese Verbindung eigene kostenpflichtige
  Abfragen ausführen — was das bringt, steht unten.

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
- Ein Dataset mit Routinen oder Modellen zeigt zuerst die Ordner Routinen
  und Modelle; jede öffnet sich als ihre DDL. Hier gelesen, nicht geändert.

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

## Struktur ändern

- Jede Änderung aus dem Katalog geht zuerst als kostenloser Probelauf an
  BigQuery; was BigQuery ablehnt, wird gesagt, bevor etwas geschieht.
- **Neues Dataset** in einem Projekt fragt nach Namen, Standort — später nicht
  änderbar —, wie viele Tage neue Tabellen bleiben, und einer Beschreibung.
- **Dataset löschen** zählt, was das Dataset enthält, und löscht es nur, wenn
  **Auch alles darin löschen** angehakt ist.
- **Umbenennen** geht bei einer Tabelle; eine Ansicht wird in der Konsole neu
  angelegt. **Löschen** nimmt mehrere auf einmal, jede einzeln gelöscht.
- **Tabelle kopieren** kopiert eine Tabelle kostenlos in ein Dataset desselben
  Projekts und Standorts.
- **Beschreibung, Ablauf und Labels** öffnet sich mit dem, was die Tabelle
  hat; ein leeres Feld löscht den Wert. Labels: ein `Schlüssel=Wert` pro Zeile.
- Spalten: eine neue Spalte darf leer sein, eine vorhandene kann aufhören,
  einen Wert zu verlangen, aber nicht damit anfangen, und ein Typ wird nur
  erweitert: `INT64` zu `NUMERIC`, `BIGNUMERIC` oder `FLOAT64`, `NUMERIC` zu
  `BIGNUMERIC` oder `FLOAT64`. Eine Spalte, nach der die Tabelle partitioniert
  oder geclustert ist, bleibt.
- **Tabelle erstellen** öffnet den Designer. **Engine** wählt keine
  Partitionierung, Partitionen nach Tag, Stunde, Monat oder Jahr einer Datums-
  oder Zeitspalte oder nach dem Ladetag, und bis zu vier Spalten zum Clustern.
  Schlüssel, Indizes und Checks hat BigQuery nicht.
- BigQuery erlaubt etwa fünf Änderungen einer Tabelle in zehn Sekunden;
  darüber wartet eine Änderung einige Sekunden und versucht es erneut.

## Berichte, Suche und Herunterladen

- **System** über den Projekten enthält drei Berichte, die nichts kosten:
  **Jobs** (der letzte Tag des Abrechnungsprojekts: wer was ausführte, wie
  lange, was es kostete), **Datasets** (Standort, Tabellen, Standardablauf)
  und **Standorte**.
- Die Suche nach Namen geht jedes Dataset der gezeigten Projekte durch, was
  bei einem großen Projekt wie `bigquery-public-data` dauert. Die Suche nach
  Spalten sieht nur die Tabellen, die seit dem Verbinden geöffnet wurden.
- Alle Zeilen einer Tabelle ohne Filter oder Sortierung herunterzuladen ist
  kostenlos. Mit einem ist es eine vorher bepreiste Abfrage; über der
  Fragegrenze wird das Herunterladen mit seinem Preis abgelehnt, da es nicht
  anhalten und fragen kann.
- Das Dashboard **BigQuery-Jobs** zeigt die Jobs, abgerechneten Bytes,
  Slotzeit und wer sie ausführte, jeweils über die letzte Stunde.

## Zeilen laden

- Aus einer anderen Verbindung kopierte Zeilen werden als neue Tabelle in ein
  Dataset oder in eine angehakte Tabelle eingefügt, durch einen Ladejob, den
  BigQuery nicht berechnet.
- **Aus CSV laden** auf einem Dataset macht aus einer Datei eine Tabelle mit
  Textspalten.
- Jeder Wert wird zuerst gegen seine Spalte geprüft; ein unpassender wird mit
  seiner Zeile genannt, und nichts wird geladen.
- Ein fehlgeschlagenes Laden hinterlässt nichts: die neue Tabelle kommt mit
  ihren Zeilen oder gar nicht.
