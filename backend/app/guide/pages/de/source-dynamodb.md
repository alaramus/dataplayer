# Amazon DynamoDB

Die Tabellen einer AWS-Region oder von DynamoDB Local auf Ihrem eigenen
Rechner. Elemente werden als Zeilen gelesen, ihre Spalten aus den Elementen
selbst ermittelt. Wie Verbindungen allgemein funktionieren, steht auf der
Seite [Verbindungen](connections.md).

## Was Sie sehen können

- Die Tabellen der Region, jede mit Anzahl der Elemente und Größe
- Elemente als Zeilen, per Query mit Schlüsselfilter, sonst per Scan
- Was jede Seite gekostet hat, in Lesekapazitätseinheiten
- Schlüssel, globale und lokale Indizes, TTL und Kapazitätsmodus einer Tabelle
- Die Definition einer Tabelle, wie DescribeTable sie liefert
- Berichte zu Tabellen, Kapazität, Indizes und den Limits des Kontos

## Verbinden

Die Seite **Verbindung** des Fensters bietet zwei Wege an:

- **AWS-Konto**: eines Ihrer [Cloud-Konten](cloud-accounts.md) und eine
  **Region**, leer für die des Kontos. Zum Lesen braucht es
  AmazonDynamoDBReadOnlyAccess;
- **DynamoDB Local**: sein **Endpoint**, etwa `http://localhost:8000`, eine
  **Region** und ein **Zugriffsschlüssel**. Ein Konto ist nicht nötig. Ohne
  `-sharedDb` hält DynamoDB Local die Tabellen jedes Schlüssels und jeder
  Region getrennt; nehmen Sie also den Schlüssel, mit dem die Tabellen
  angelegt wurden.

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
- Seiten reichen bis zu 10.000 Elemente tief.

## Was DynamoDB hier noch nicht hat

- Elemente ändern, Tabellen und Indizes anlegen, PartiQL, Suche, Export und
  Metriken kommen in späteren Versionen.
