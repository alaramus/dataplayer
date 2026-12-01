# Amazon DynamoDB

Die Tabellen einer AWS-Region oder von DynamoDB Local auf Ihrem eigenen
Rechner. Elemente werden als Zeilen gelesen, ihre Spalten aus den Elementen
selbst ermittelt, und über ihren Schlüssel geändert. Wie Verbindungen
allgemein funktionieren, steht auf der Seite [Verbindungen](connections.md).

## Was Sie sehen können

- Die Tabellen der Region, jede mit Anzahl der Elemente und Größe
- Elemente als Zeilen, per Query mit Schlüsselfilter, sonst per Scan
- Was jede Seite gekostet hat, in Lesekapazitätseinheiten
- Schlüssel, globale und lokale Indizes, TTL und Kapazitätsmodus einer Tabelle
- Die Definition einer Tabelle, wie DescribeTable sie liefert
- Jedes Element ganz, in DynamoDB-JSON, mit dem Typ jedes Werts
- Berichte zu Tabellen, Kapazität, Indizes und den Limits des Kontos
- PartiQL-Anweisungen und ihre Ergebnisse in der Konsole
- Die AWS CLI in einem Terminal, für die Verbindung angemeldet
- Alle Elemente eines Lesevorgangs, als Datei heruntergeladen
- Elemente, Größe und verbrauchte Kapazität jeder Tabelle im Dashboard

## Was Sie ändern können

- Elemente: Attribute bearbeiten, Blöcke einfügen, hinzufügen und löschen
- Tabellen: mit Schlüssel und Kapazitätsmodus anlegen, löschen
- Kapazitätsmodus, Einheiten und Löschschutz einer Tabelle
- Tabellen samt Elementen in eine andere DynamoDB-Verbindung kopieren
- Eine Tabelle aus einer CSV-Datei, nach ihrer ersten Spalte geschlüsselt
- Globale Indizes: anlegen und löschen
- TTL: für ein Attribut einschalten oder ausschalten
- Alles, was PartiQL ändern kann, in der Konsole

## Verbinden

Die Seite **Verbindung** des Fensters bietet zwei Wege an:

- **AWS-Konto**: eines Ihrer [Cloud-Konten](cloud-accounts.md) und eine
  **Region**, leer für die des Kontos. Zum Lesen braucht es
  AmazonDynamoDBReadOnlyAccess, zum Ändern AmazonDynamoDBFullAccess und für
  die Kapazität im Dashboard CloudWatchReadOnlyAccess;
- **DynamoDB Local**: sein **Endpoint**, etwa `http://localhost:8000`, eine
  **Region** und ein **Zugriffsschlüssel**. Ein Konto ist nicht nötig. Ohne
  `-sharedDb` hält DynamoDB Local die Tabellen jedes Schlüssels und jeder
  Region getrennt; nehmen Sie also den Schlüssel, mit dem die Tabellen
  angelegt wurden.

Die Seite [Dienste](services.md) startet ein eigenes DynamoDB Local mit einem
Labor aus zwei Tabellen, `lab_orders` und `lab_events`. Seine Tabellen liegen
im Speicher und sind weg, wenn es stoppt.

## Elemente als Zeilen

- Zuerst kommen die Spalten des Schlüssels, dann die Schlüssel der Indizes,
  dann jedes Attribut der ersten hundert Elemente. Ein Attribut, das nur auf
  einer Seite vorkommt, wird dort gezeigt und kann nicht gefiltert werden.
- Jede Spalte nennt den Typ ihrer Werte: String, Number, Binary, Boolean, eine
  Menge, List oder Map. Sind sich die Elemente uneinig, ist er Mixed.
- Eine Zahl erscheint mit allen Ziffern, Bytes in base64, eine Menge, Liste
  oder Map als JSON. Ein fehlendes Attribut und NULL zeigen beide eine leere
  Zelle.
- Filtern Sie den Partitionsschlüssel mit **=**, und die Seite wird per Query
  gelesen, nur die passenden Elemente; der Sortierschlüssel nimmt dann **=**,
  **<**, **>**, **beginnt mit** oder einen Bereich zwischen zwei Grenzen, und
  nach ihm lässt sich sortieren. Dasselbe gilt für einen globalen Index, der
  alle Attribute hält.
- Ohne einen solchen Filter ist die Seite ein Scan, der die Tabelle von vorn
  liest und für jedes gelesene Element zahlt, passend oder nicht. Der Hinweis
  unter dem Raster sagt, wie viele Elemente er las und wie viel Kapazität er
  verbrauchte.
- Seiten reichen bis zu 10.000 Elemente tief. Ein Download liest bis zum Ende
  und kostet wie die Seite.

## Elemente ändern

- Eine Zelle ist ein Attribut eines Elements. Was Sie eingeben, wird im Typ
  der Spalte gespeichert: eine Zahl als Zahl, eine Menge, Liste oder Map als
  JSON in der Form, die die Zelle zeigt. Eine Mixed-Spalte nimmt die Eingabe
  als String.
- Eine geleerte Zelle entfernt das Attribut. Der Schlüssel lässt sich nicht
  ändern: Ein Element wird durch ihn benannt.
- Ein Element, das jemand seit dem Lesen der Seite geändert hat, wird nicht
  überschrieben: Sie erfahren es, und die Seite wird neu gelesen.
- Ein neues Element braucht seinen ganzen Schlüssel und ersetzt nie ein
  Element mit demselben Schlüssel. Ein eingefügter Block neuer Elemente kommt
  ganz hinein oder gar nicht.
- Eine Liste oder Map, die eine Menge oder Bytes enthält, lässt sich nicht in
  der Zelle bearbeiten: Ändern Sie das Element als Dokument oder mit PartiQL.

## Elemente als Dokumente

- **Als Dokumente anzeigen** zeigt die Elemente der Tabelle mit ihren Filtern,
  ihrer Reihenfolge und ihren Seiten, jedes in DynamoDB-JSON: jeder Wert ein
  Objekt seines Typs, etwa `{"S": "text"}`, `{"N": "1.50"}`, `{"SS": ["a"]}`
  oder `{"M": {…}}`. Der Baum nennt den Typ jedes Werts; Liste und Map öffnen
  sich Ebene für Ebene.
- Die Schaltfläche im Kopf macht aus der Seite **Karten** und zurück. Eine
  Karte stellt Titel, Beschreibung, Status und Bild voran, klappt Objekte,
  lange Texte und Vektoren in Abschnitte, verbirgt ein Feld mit einem Namen
  wie Passwort, bis Sie es zeigen, und lädt ein Bild erst auf Wunsch, weil
  das Laden der Website des Bildes davon erzählt. Die Wahl bleibt je
  Tabelle erhalten; eine Karte behält Kopieren, Bearbeiten, Klonen und Löschen.
- **Als JSON bearbeiten** öffnet ein Element als Text. Gespeichert werden nur
  die geänderten Attribute, und nur, wenn niemand das Element inzwischen
  geändert hat. Eine Zahl steht als Ziffernfolge, eine Menge hält jedes
  Element einmal.
- **Klonen** öffnet ein neues Element mit dem Inhalt dieses, Schlüssel
  inklusive: Ändern Sie den Schlüssel, denn ein neues Element ersetzt nie
  eines. **Löschen** fragt zuerst.

## Tabellen und Indizes

- **Neue Tabelle** ganz oben fragt nach Namen, Partitionsschlüssel, einem
  optionalen Sortierschlüssel, deren Typen und dem Kapazitätsmodus. Die
  Vorschau zeigt die Anfrage, die gesendet wird.
- **Neuer globaler Index** und **Globalen Index löschen** stehen im Menü einer
  Tabelle. AWS baut einen Index nach der Antwort auf; der Bericht **Indizes**
  zeigt, wann er aktiv ist.
- **Lebensdauer (TTL)** schaltet TTL für ein Number-Attribut mit Sekunden seit
  1970 ein oder aus.
- **Löschen** verlangt den Namen der Tabelle und wird verweigert, solange der
  Löschschutz an ist.

## Kapazität und Schutz

- **Neue Tabelle** nimmt auch einen lokalen Index, sortiert nach einem eigenen
  Attribut unter dem Partitionsschlüssel der Tabelle, mit seiner Projektion;
  eine Tabellenklasse; und Löschschutz. Ein lokaler Index entsteht nur mit der
  Tabelle, und die Tabelle braucht einen Sortierschlüssel.
- **Kapazität** im Menü einer Tabelle wechselt zwischen Abrechnung pro Anfrage
  und bereitgestellter Kapazität, setzt Lese- und Schreibeinheiten und schaltet
  den Löschschutz ein oder aus. Was auf *Wie bisher* oder 0 bleibt, bleibt, wie es
  ist. Die Vorschau zeigt die Tabelle, wie sie ist, und die
  `UpdateTable`-Anfrage; eine auf bereitgestellte Kapazität umgestellte Tabelle
  gibt ihren globalen Indizes dieselben Einheiten.
- AWS lässt den Kapazitätsmodus einer Tabelle nur ab und zu wechseln; seine
  Ablehnung wird gezeigt, wie sie kommt.

## PartiQL

- Die Konsole führt SELECT, INSERT, UPDATE und DELETE nacheinander aus. Eine
  Anweisung, die etwas ändert, läuft allein: DynamoDB behält sie sofort und
  hat keine Transaktion, um sie rückgängig zu machen.
- Werte stehen in der Anweisung; `?`-Parameter werden nicht angenommen.
- Eine Anweisung, die DynamoDB ablehnt, wird mit DynamoDBs eigenen Worten
  erklärt.
- **Als Abfrage öffnen** über einer Tabelle schreibt `SELECT * FROM` für sie,
  mit einem Kommentar: ohne WHERE auf dem Partitionsschlüssel ist das ein
  Scan der ganzen Tabelle.

## Terminal

Das Terminal einer DynamoDB-Verbindung ist bash mit der AWS CLI in einem
Container aus Amazons eigenem Image, sodass `aws dynamodb …` wie auf Ihrem
Rechner funktioniert. Der Server muss Container starten können.

- Mit DynamoDB Local erreicht es den Endpunkt der Verbindung, wie
  `--endpoint-url` es täte, mit dem Zugriffsschlüssel der Verbindung.
- Mit einem AWS-Konto ist es für eine Stunde beim Konto und in der Region
  angemeldet, mit Schlüsseln für diese Stunde. Danach schließen Sie es und
  öffnen ein neues.
- `env` zeigt die Schlüssel nicht, und weder der Verlauf der Shell noch der der
  CLI wird behalten.
- Der Endpunkt wird aus dem Container erreicht: `localhost` ist der Container
  selbst.

## Tabellen kopieren

Markieren Sie Tabellen, **Kopieren**, und **Einfügen** in eine andere
DynamoDB-Verbindung: die Region eines AWS-Kontos oder ein DynamoDB Local. Das
Fenster zeigt die `CreateTable`-Anfrage, mit der jede Kopie angelegt wird.

- Eine Kopie hat den Schlüssel der Tabelle, ihre globalen und lokalen Indizes
  mit ihren Projektionen, ihren Kapazitätsmodus mit Lese- und
  Schreibeinheiten und ihre Tabellenklasse. Time to Live, Stream und
  Löschschutz werden nicht kopiert: Das Fenster nennt, was zurückbleibt.
- Eine Kopie bekommt einen freien Namen, `orders_copy`, wenn `orders` vergeben
  ist; im Fenster lässt sich ein anderer eingeben.
- Die Elemente werden per Scan gelesen und zu 25 geschrieben. Beides wird
  berechnet, und eine Tabelle mit bereitgestellter Kapazität kann das
  Schreiben bremsen.
- Schlägt etwas fehl oder wird die Kopie abgebrochen, werden die angelegten
  Tabellen wieder gelöscht.

## Eine Datei laden, Modell als Code

- **Aus CSV laden** oben im Katalog legt aus einer CSV- oder TSV-Datei mit bis
  zu 5.000 Zeilen eine neue Tabelle mit Abrechnung pro Anfrage an. Die erste
  behaltene Spalte ist der Partitionsschlüssel, ein String; jeder Wert ist ein
  String, eine leere Zelle ist kein Attribut. Jede Zeile braucht ihren eigenen
  Schlüssel: Eine Datei mit fehlendem oder doppeltem Schlüssel wird abgelehnt,
  bevor eine Tabelle entsteht.
- **Modell als Code** lädt markierte Tabellen als SQLAlchemy, Django oder DBML
  herunter: den Schlüssel, die Schlüssel der Indizes und die Attribute aus den
  ersten hundert Elementen.

## Was DynamoDB hier noch nicht hat

- Sicherungen und Exporte nach S3, PartiQL-Transaktionen.
- Streams oder die Tabellenklasse ändern: Das geschieht in AWS.
- Nichts hier wurde bisher mit einem echten AWS-Konto ausprobiert.
