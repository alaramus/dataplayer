# CloudWatch Logs

Die Protokollgruppen einer AWS-Region als Zeilen und der Ereignisverlauf von
CloudTrail: wer was getan hat. Protokolle von Lambda, EKS, RDS und jedem
anderen Dienst, der in CloudWatch schreibt, sind ohne Einrichtung da. Nichts
wird geschrieben. Wie Verbindungen allgemein funktionieren, steht auf der
Seite [Verbindungen](connections.md).

## Was Sie sehen können

- Jede Protokollgruppe der Region, ihre Ereignisse vom ältesten an
- Ereignisse gefiltert nach Zeit, Protokollstream und Wörtern in der Nachricht
- Verwaltungsereignisse von CloudTrail der letzten 90 Tage, neueste zuerst
- Wer was getan hat: Benutzer, Dienst, Ereignis, Ressource, Adresse, Fehler

## Verbinden

Die Seite **Verbindung** des Fensters fragt nach:

- **AWS-Konto**: eines Ihrer [Cloud-Konten](cloud-accounts.md). Es braucht
  CloudWatchLogsReadOnlyAccess und für CloudTrail AWSCloudTrail_ReadOnlyAccess;
- **Region**: deren Protokolle gelesen werden; leer ist die Region des Kontos.

## Ereignisse lesen

- Die Ereignisse einer Gruppe kommen vom ältesten an, wie CloudWatch sie
  liefert. Ohne Zeitfilter wird die letzte Stunde gelesen; filtern Sie
  **timestamp** für eine andere Zeit.
- **log_stream** filtert nach einem oder mehreren Streams, **message** nach
  enthaltenen Wörtern, jedes Wort oder jede Phrase ohne Anführungszeichen.
- **CloudTrail-Ereignisse** filtern nach Zeit und nach jeweils einer weiteren
  Spalte: Ereignis, Dienst, Benutzer, Ressource, nur lesend oder nicht,
  Zugriffsschlüssel.
- Seiten reichen bis 10.000 Ereignisse tief. Logs Insights, das nach Gigabyte
  abrechnet, wird nicht verwendet.
