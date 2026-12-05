# Spanner

Google Cloud Spanner über seine REST-API mit einem Ihrer Google-Cloud-Konten
oder der Spanner-Emulator auf Ihrem eigenen Rechner. Datenbanken in GoogleSQL
und in PostgreSQL werden beide gelesen, jede in ihrem eigenen Dialekt. Wie
Verbindungen allgemein funktionieren, steht auf der Seite
[Verbindungen](connections.md).

## Was Sie sehen können

- Die Instanzen des Projekts, ihre Datenbanken, Schemas, Tabellen und Sichten
- Die Zeilen einer Tabelle seitenweise, in der Reihenfolge ihres Primärschlüssels
- Gefilterte und sortierte Zeilen, jeder Wert im Typ seiner Spalte gesendet
- Spalten, Primärschlüssel, Indizes, Fremdschlüssel und Prüfungen einer Tabelle
- In welcher Tabelle eine verschachtelte Tabelle liegt
- Die DDL einer Tabelle, wie Spanner sie führt, mit ihren Indizes
- Alle Zeilen einer Abfrage als Datei heruntergeladen
- Berichte: Instanzen, Datenbanken, Operationen, Abfragen, Größen
- Sicherungen: Datenbank, Zeitpunkt, Ablauf, Größe, Zustand, Verschlüsselung
- Sicherungspläne: Datenbank, Zeitpunkt in UTC, Aufbewahrung
- Instanzen, Datenbanken, Schemas und Tabellen nach Name oder Spalte gesucht
- Eine Datenbank, ein Schema oder Tabellen als Modell in Code
- CPU, Speicher, Sitzungen und Abfragen im Dashboard, aus Cloud Monitoring
- GoogleSQL oder PostgreSQL in einer Konsole, mit `@name`-Parametern
- Spanners Abfrageplan einer Anweisung als Baum

## Was Sie ändern können

- Zeilen im Raster: Zellen bearbeiten, Blöcke einfügen, Zeilen anlegen, löschen
- Zeilen und Struktur über DML und DDL in der Konsole
- Mehrere DML-Anweisungen als eine Transaktion, alles oder nichts
- Eine Transaktion über Läufe hinweg offen bis Commit oder Roll back
- Spalten: hinzufügen, löschen, Standardwert, Pflicht, Text- oder Bytestyp
- Indizes und eindeutige Schlüssel, Fremdschlüssel anlegen und löschen
- Eine neue Tabelle im Tabellendesigner, ihre Anweisungen vorab gezeigt
- Datenbanken beider Dialekte und Schemas anlegen und löschen
- Tabellen umbenennen und löschen, eine CSV-Datei als neue Tabelle laden
- Tabellen in eine andere Spanner-Datenbank kopieren, in beiden Dialekten
- Sicherungen anlegen, kopieren, wiederherstellen, Ablauf ändern, löschen
- Sicherungspläne anlegen, ändern, löschen

## Verbinden

Das Fenster fragt nach:

- **Google-Cloud-Konto**: eines Ihrer Konten, angelegt unter
  [Cloud-Konten](cloud-accounts.md). Seine IAM-Rollen bestimmen, was es darf:
  Cloud Spanner Database Reader zum Lesen, Database User zum Ändern von
  Zeilen, Database Admin zum Ändern der Struktur;
- **Projekt**: dessen Instanzen gezeigt werden. Leer: das Projekt des
  Kontoschlüssels;
- **Instanz**: nur diese zeigen. Leer: jede Instanz des Projekts;
- **Konsolendatenbank**: die Datenbank, in der die Konsole läuft. Leer: die
  einzige Datenbank des Projekts; bei mehreren bittet die Konsole, eine zu nennen.

**Der Spanner-Emulator** ist ein zweiter Zugang, für Tests auf dem eigenen
Rechner: eine Adresse (`http://localhost:9020` ist der REST-Port des
Emulators) und ein Projekt, kein Konto. Er nimmt jede Anfrage an und hält
alles im Speicher. **Spanner-Emulator** unter den Diensten startet einen hier
mit einem Labor: eine Instanz `lab` mit einer GoogleSQL- und einer
PostgreSQL-Datenbank, an denen sich alles ausprobieren lässt.

## Der Katalog

- Die erste Ebene sind die Instanzen des Projekts.
- In einer Instanz liegen ihre Datenbanken, jede als Ordner, und darüber
  **Sicherungen**, wenn die Instanz welche hält.
- In einer Datenbank liegen ihre Schemas, gewählt als Filter über der Liste:
  zuerst ihr eigenes — das Standardschema in GoogleSQL, `public` in
  PostgreSQL —, dann jedes benannte. Die Tabellen der gewählten Schemas stehen
  zusammen, und eine neue Tabelle kommt in eines davon.
- Eine verschachtelte Tabelle nennt in ihren Details die Tabelle, in der sie liegt.

## Zeilen

- Eine Seite wird mit einem starken Lesevorgang gelesen, in der Reihenfolge des
  Primärschlüssels nach Ihrer eigenen Sortierung.
- Zahlen kommen genau so an, wie sie gespeichert sind: eine 64-Bit-Ganzzahl und
  ein `NUMERIC` werden nicht gerundet. Eine Gleitkommazahl, die keine Zahl
  ist, erscheint als `NaN`.
- Zeitstempel erscheinen in UTC mit `Z` und bis zu neun Nachkommastellen.
- Bytes erscheinen als Hex (`0x0102`), Arrays und JSON als JSON.
- Arrays und JSON lassen sich weder sortieren noch filtern, nur auf Leere prüfen.
- Eine Zeile wird über ihren Primärschlüssel benannt. Eine Schlüsselspalte wird
  nicht an Ort und Stelle bearbeitet, und eine berechnete Spalte füllt Spanner.
- Eine Änderung wird nur ausgeführt, wenn die Zeile noch enthält, was Sie
  gesehen haben; hat sie jemand inzwischen geändert, ändert sich nichts und
  das Raster sagt es. Mehrere Zellen oder Zeilen sind eine Änderung, alles
  oder nichts.
- Ein Array wird als JSON bearbeitet (`["a","b"]`), Bytes als Hex (`0x0102`).
  `spanner.commit_timestamp()` schreibt die Commit-Zeit in eine Spalte, die es
  erlaubt.
- Leer gelassene Werte einer neuen Zeile nehmen ihre Standardwerte an, und die
  Zeile kommt mit ihnen zurück, ihr Schlüssel eingeschlossen.
- Das Löschen einer Zeile einer Elterntabelle löscht ihre verschachtelten
  Zeilen, wenn die Kindtabelle `ON DELETE CASCADE` sagt; sonst lehnt Spanner ab.
- Ein Fremdschlüssel führt zur Zeile, die er nennt, eine verschachtelte Tabelle
  zur Zeile ihres Elternteils; eine Tabelle zeigt, was auf sie verweist: ihre
  verschachtelten Tabellen und die Fremdschlüssel anderer.

## Die Konsole

- Die Konsole läuft in der Konsolendatenbank der Verbindung, im Dialekt dieser
  Datenbank.
- **Lesen** führt nur Lesezugriffe aus. **Auto-commit** führt auch Änderungen
  aus: mehrere DML-Anweisungen sind eine Transaktion, die nur bleibt, wenn
  jede gelingt. **Manual** hält eine Transaktion über Läufe hinweg offen, bis
  Sie sie bestätigen oder zurückrollen.
- Ein Parameter wird in beiden Dialekten `@name` geschrieben. Spanner leitet
  seinen Typ aus der Stelle ab, an der er steht, also nimmt `WHERE id = @id`
  die `1` als Zahl.
- Eine Strukturänderung (`CREATE`, `ALTER`, `DROP`) läuft nur mit anderen
  Strukturänderungen und nie in einer gehaltenen Transaktion: Spanner hält sie
  in keiner. Mehrere gehen als ein Stapel, der Reihe nach angewendet; der Lauf
  sagt, welche angewendet wurden, bevor eine abgelehnt wurde.
- `INSERT`, `UPDATE` und `DELETE` mit `THEN RETURN` (GoogleSQL) oder
  `RETURNING` (PostgreSQL) zeigen die geänderten Zeilen.
- **Stoppen** bricht die laufende Anweisung ab.
- Hier nicht ausgeführt: von Hand geschriebene `BEGIN`, `COMMIT` und
  `ROLLBACK`, `SET` und ausgeschriebenes `EXPLAIN`; **Explain** ist die eigene
  Schaltfläche der Konsole und zeigt Spanners Plan als Baum. Der Emulator plant
  keine Abfragen.

## Struktur

- Jede Änderung geht als DDL an Spanner und wird abgewartet; Spanner übernimmt
  sie sofort, und sie lässt sich nicht zurückrollen.
- Bevor eine Spalte zur Pflicht, ein Index eindeutig oder ein Fremdschlüssel
  hinzugefügt wird, werden die Zeilen gezählt, die es verhindern würden, und
  die Änderung wird nicht gesendet.
- Eine neue Spalte nimmt leere Werte an; machen Sie sie zur Pflicht, sobald
  jede Zeile einen Wert hat.
- Der Typ einer Spalte ändert sich nur zwischen Text und Bytes oder auf eine
  andere Länge, und nur solange kein Index sie abdeckt. Eine Schlüsselspalte
  ändert sich nicht.
- Eine Spalte lässt sich nicht umbenennen: Spanner kann das nicht.
- In GoogleSQL kann ein Index Zeilen mit leerer Spalte auslassen
  (`NULL_FILTERED`).
- Der Tabellendesigner schreibt `CREATE TABLE` mit Primärschlüssel und Indizes
  im Dialekt der Datenbank. Eine Prüfung, eine berechnete Spalte, ein
  Standardwert als Ausdruck und eine verschachtelte Tabelle werden in der
  Konsole geschrieben.

## Berichte

- **Instanzen** und **Datenbanken** zeigen, was das Projekt enthält: Edition
  und Kapazität einer Instanz, Dialekt, Aufbewahrung und Löschschutz einer
  Datenbank.
- **Operationen** listet jede DDL-Anweisung, die eine Datenbank erhielt,
  wann Spanner sie übernahm, und den Fehler der ersten abgelehnten; dazu jede
  angelegte oder kopierte Sicherung und jede wiederhergestellte Datenbank, wie
  weit sie ist und wann sie endete.
- **Abfragen nach Stunden**, **Laufende Abfragen** und **Tabellengrößen** sind
  Spanners eigene Statistiken, aus jeder Datenbank gelesen. Der Emulator führt
  keine, dort sind sie leer.

## Aktionen des Katalogs

- **Neue Datenbank** in einer Instanz, in GoogleSQL oder PostgreSQL; der
  Dialekt lässt sich später nicht ändern. **Datenbank löschen** sagt zuerst,
  was sie enthält, und wird abgelehnt, solange ihr Löschschutz an ist.
- **Neues Schema** in einer Datenbank. **Schema löschen** geht nur bei einem leeren.
- **Umbenennen** einer Tabelle. In PostgreSQL wird eine Tabelle eines benannten
  Schemas hier nicht umbenannt: Spanner würde sie aus ihrem Schema verschieben.
- **Löschen** von Tabellen und Sichten mit ihren Indizes. Mehrere werden
  zusammen gelöscht, ein Kind vor seinem Elternteil; eine Tabelle, die eine
  andere noch braucht, wird abgelehnt.
- **Aus CSV laden** legt eine Tabelle an, deren Schlüssel die erste Spalte der
  Datei ist: jede Zeile braucht dort einen Wert, jeden nur einmal. Jede Spalte
  ist Text.

## Sicherungen

- Eine Instanz einer kostenpflichtigen Edition zeigt **Sicherungen** über
  ihren Datenbanken. Eine kostenlose Instanz und der Emulator halten keine,
  haben also keinen solchen Ordner, und **Sichern** an ihren Datenbanken sagt,
  warum.
- Eine Sicherung öffnet sich als Überblick: ihre Datenbank, der Zeitpunkt
  ihrer Daten, ihr Ablauf, Größe, Zustand und Verschlüsselung. **Als JSON**
  zeigt, was Spanner über sie sagt.
- **Sichern** an einer Datenbank legt eine an: ein Name, wie viele Tage sie
  bleibt, und auf Wunsch ein Zeitpunkt innerhalb der Versionsaufbewahrung.
- **In neue Datenbank wiederherstellen** stellt sie in eine Datenbank wieder
  her, die es noch nicht gibt, in ihrer Instanz oder einer anderen gleicher
  Konfiguration. Danach optimiert Spanner die neue Datenbank eine Weile; sie
  ist währenddessen nutzbar.
- **In eine Instanz kopieren** legt eine Kopie in dieser oder einer anderen
  Instanz ab, für so viele Tage wie angegeben. **Ablauf ändern** verschiebt,
  wann Spanner sie löscht.
- Anlegen, Wiederherstellen und Kopieren dauern bei Spanner selbst für eine
  kleine Datenbank Minuten; jedes läuft daher als Auftrag in **Aktivität**, und
  **Stoppen** bricht es auch in Spanner ab. Der Bericht **Operationen** zeigt,
  wie weit jedes ist.
- **Pläne**, zuerst in **Sicherungen**, zeigt die Sicherungspläne aller
  Datenbanken; eine bezahlte Instanz gibt jeder neuen Datenbank selbst einen
  täglichen. **Neuer Sicherungsplan** an einer Datenbank oder am Ordner fragt
  nach Name, Häufigkeit (täglich, zweimal täglich, wöchentlich, monatlich),
  einer Uhrzeit von der Uhr und Tagen je Sicherung. Die Uhrzeit gilt in UTC,
  das Feld nennt sie auch nach Ihrer Uhr. Mindestens zwölf Stunden Abstand;
  ein Crontab lässt sich unter **Nach einem Crontab** schreiben. **Plan
  ändern** und **Plan löschen** wirken sofort; bereits erstellte Sicherungen
  bleiben bis zu ihrem Ablauf.
- **Sicherung löschen** sagt zuerst, was es entfernt, und wird abgelehnt, solange eine
  Wiederherstellung oder Kopie die Sicherung noch liest. Einem Konto, das Sicherungen
  anlegt, kann `spanner.backups.restoreDatabase` zum Wiederherstellen fehlen; die Ablehnung nennt es.

## Tabellen kopieren

- Tabellen werden in eine Datenbank oder ein Schema einer anderen
  Spanner-Verbindung oder dieser kopiert, in beiden Dialekten: aus einer
  GoogleSQL-Tabelle wird eine PostgreSQL-Tabelle und umgekehrt.
- Eine Tabelle kommt mit Spalten, Primärschlüssel, Zeilen, Indizes und den
  Fremdschlüsseln an, die Sie behalten. Standardwerte, berechnete Spalten,
  Prüfungen, die Commit-Zeitstempel-Option und die Verschachtelung bleiben
  zurück; der Plan sagt, welche.
- Schlägt etwas fehl, wird jede Tabelle, die die Kopie angelegt hat, wieder
  gelöscht.

## Metriken

- Schalten Sie das Melden für die Verbindung ein und wählen Sie das Layout
  **Spanner-Instanzen**: CPU nach Instanz und Datenbank, Abfragen pro Minute,
  offene Sitzungen, belegter Speicher und Verarbeitungseinheiten, wie Cloud
  Monitoring sie führt.
- Das Konto braucht die Rolle Monitoring Viewer. Der Emulator meldet nichts.
