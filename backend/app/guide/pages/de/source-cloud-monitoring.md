# Cloud Monitoring

Googles eigene Messwerte eines Google-Cloud-Projekts, auf Ihren
[Dashboards](dashboards.md) neben dem gezeichnet, was DataPlayers Agenten und
Verbindungen melden: CPU und Speicher von GKE-Knoten und Namespaces,
Cloud-SQL-Instanzen, BigQuery und Cloud-Storage-Buckets. Googles integrierte
Messwerte zu lesen kostet nichts. Wie Verbindungen allgemein funktionieren,
steht auf der Seite [Verbindungen](connections.md).

## Was Sie sehen können

- CPU und Speicher jedes GKE-Knotens als Anteil dessen, was er Pods bietet
- CPU-Kerne und Speicher jedes GKE-Namespace
- CPU, Speicher, Datenträger und Verbindungen jeder Cloud-SQL-Instanz
- Laufende BigQuery-Abfragen, zugeteilte Slots, Bytes jedes Datasets
- Bytes, Objekte, Anfragen und gesendete Bytes jedes Buckets
- Die Messwerte des Augenblicks als Tabelle

## Verbinden

Die Seite **Verbindung** des Fensters fragt nach:

- **Google-Cloud-Konto**: eines Ihrer [Cloud-Konten](cloud-accounts.md). Es
  braucht Monitoring Viewer für das Projekt;
- **Projekt**: wessen Messwerte gelesen werden; leer ist das Projekt der
  Schlüsseldatei des Kontos.

## Auf einem Dashboard

Schalten Sie die Meldung für die Verbindung in der Ansicht **Verbindungen** des
Fensters **Quellen** im Bereich Dashboards ein und wählen Sie, wie oft. Jede
Abfrage liest den neuesten Wert, den Google von jedem Messwert hat. Wird die
Verbindung in **Widgets hinzufügen** gewählt, bietet sie vier fertige Layouts:
**GKE-Knoten und Namespaces**, **Cloud-SQL-Instanzen**, **BigQuery-Abfragen und Datasets** und **Cloud-Storage-Buckets**.

- Prozente beziehen sich auf das, was ein Knoten seinen Pods bietet, oder auf
  CPU, Speicher und Datenträger einer Instanz.
- Google misst Bytes und Objekte eines Buckets einmal am Tag; ein neuer Bucket
  zeigt sie einen Tag später.
- Ein Produkt, das das Projekt nicht nutzt, liest nichts, und sein Layout
  bleibt leer.

## Der Katalog

**Messwerte jetzt** ist eine Tabelle dessen, was eine Abfrage in diesem
Augenblick liest: der Messwert, wovon er ist, sein Wert und seine Einheit.
