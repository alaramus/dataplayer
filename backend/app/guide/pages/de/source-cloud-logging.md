# Cloud Logging

Die Logeinträge eines Google-Cloud-Projekts als Zeilen: alle Logs auf einmal,
jedes Log für sich und das Audit-Log, wer was getan hat. Logs eines
GKE-Clusters, von Cloud SQL, AlloyDB und jedem anderen Dienst des Projekts
sind hier ohne jede Einrichtung. Nichts wird geschrieben. Wie Verbindungen
allgemein funktionieren, steht auf der Seite [Verbindungen](connections.md).

## Was Sie sehen können

- Einträge aller Logs des Projekts, die neuesten zuerst
- Jedes Log des Projekts für sich
- Das Audit-Log: wer was getan hat, mit welchem Dienst und von wo
- Einträge gefiltert nach Zeit, Schweregrad, Log, Ressource und Text
- Den vollständigen Inhalt eines Eintrags, als Text oder JSON

## Verbinden

Die Seite **Verbindung** des Fensters fragt nach:

- **Google-Cloud-Konto**: eines Ihrer [Cloud-Konten](cloud-accounts.md). Es
  braucht Logs Viewer und für das Audit-Log des Datenzugriffs Private Logs
  Viewer;
- **Projekt**: wessen Logs gelesen werden; leer ist das Projekt der
  Schlüsseldatei des Kontos.

## Der Katalog

- **Einträge** sind alle Einträge aller Logs.
- **Audit-Log** sind die drei Audit-Logs des Projekts: Administratoraktivität,
  Datenzugriff und Systemereignisse. Seine Spalten sind der Akteur, der Dienst,
  die Methode, die Ressource, die Adresse des Aufrufers und der Statuscode.
- **Logs des Projekts** listet jedes Log mit seinem Namen, etwa `stderr` oder
  `cloudaudit.googleapis.com/activity`.

## Einträge lesen

- Die neuesten Einträge kommen zuerst; sortieren Sie nach Zeit, um mit den
  ältesten zu beginnen. Keine andere Spalte sortiert.
- Filter: ein Zeitraum auf **timestamp**; **severity** gleich einer Stufe oder
  ab einer Stufe (`WARNING` und schlimmer); **log**, **resource type**,
  **insert id** und **trace** auf Gleichheit; **message** und **resource**
  nach enthaltenem Text. Das Audit-Log filtert nach Akteur, Dienst, Methode,
  Ressource, Adresse des Aufrufers und Statuscode.
- Seiten reichen bis 10.000 Einträge tief. Grenzen Sie die Zeit ein, um
  ältere zu erreichen.
- Google erlaubt standardmäßig 60 Lesevorgänge pro Minute; eine tiefe Seite
  kostet mehrere.
