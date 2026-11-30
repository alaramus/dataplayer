# CloudWatch Metrics

Amazons eigene Messwerte einer AWS-Region auf Ihren [Dashboards](dashboards.md),
neben dem, was die Agenten und Verbindungen von DataPlayer melden:
EC2-Instanzen, RDS- und Aurora-Datenbanken, Lambda-Funktionen, EKS-Cluster,
S3-Buckets und DynamoDB-Tabellen. Wie Verbindungen allgemein funktionieren,
steht auf der Seite [Verbindungen](connections.md).

## Was Sie sehen können

- CPU und Netzwerk jeder EC2-Instanz
- CPU, Verbindungen, freier Speicher und Platz von RDS- und Aurora-Instanzen
- Aufrufe, Fehler und Dauer jeder Lambda-Funktion
- CPU, Speicher und Pods jedes EKS-Clusters, über Container Insights
- Bytes und Objekte jedes S3-Buckets
- Lese- und Schreibkapazität, die jede DynamoDB-Tabelle verbraucht
- Die aktuellen Messwerte als Tabelle

## Verbinden

Die Seite **Verbindung** des Fensters fragt nach:

- **AWS-Konto**: eines Ihrer [Cloud-Konten](cloud-accounts.md). Es braucht
  CloudWatchReadOnlyAccess;
- **Region**: deren Messwerte gelesen werden; leer ist die Region des Kontos.

## Auf einem Dashboard

Schalten Sie das Melden für die Verbindung in der Ansicht **Verbindungen** des
Fensters **Quellen** im Bereich Dashboards ein und wählen Sie, wie oft. Wenn Sie
die Verbindung unter **Widgets hinzufügen** wählen, werden sechs fertige
Layouts angeboten: **EC2-Instanzen**, **RDS-Datenbanken**, **Lambda-Funktionen**,
**EKS-Cluster**, **S3-Buckets** und **DynamoDB-Tabellen**.

- Das Finden der Metriken ist kostenlos; das Lesen berechnet AWS pro Metrik,
  daher kostet häufiges Abfragen einer großen Region etwas.
- S3 misst Bytes und Objekte eines Buckets einmal am Tag.
