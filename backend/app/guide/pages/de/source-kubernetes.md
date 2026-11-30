# Kubernetes

Ein Kubernetes-Cluster, erreicht über seinen API-Server: jeder Cluster — Ihr
eigener, k3s, kind, Google Kubernetes Engine oder einer, den eine andere Cloud
betreibt. Sie sehen seine
Namespaces und jede Objektart, die er bereitstellt, eigene eingeschlossen, als
die Tabellen des Clusters selbst, was der Cluster über jedes Objekt sagt, die
Logs eines Pods und die Berichte des Clusters. Wie Verbindungen allgemein
funktionieren, steht auf der Seite [Verbindungen](connections.md).

## Was Sie sehen können

- Namespaces und jede Objektart darin, gruppiert wie in kubectl
- Arten außerhalb von Namespaces: Knoten, Volumes, Klassen und mehr
- Eigene Ressourcen, gefunden wie die eingebauten Arten
- Die Objekte einer Art als Tabelle wie bei `kubectl get`, sortierbar
- Die Übersicht eines Objekts: Zustand, Metadaten, Bedingungen, Inhalt
- Ein Objekt als YAML oder als JSON-Baum
- Die Ereignisse eines Objekts und die Pods, die ein Workload auswählt
- Ein Terminal in einem Container und seine Logs, neueste zuerst, die mitlaufen
- CPU und Speicher von Knoten und Pods, meistbelastete zuerst (metrics-server)
- Eine Suche über Namen und eine Art als Tabelle exportiert, wie sie gefiltert
  ist
- Ein Cluster-Port als Tunnel, die Datenbank dahinter als Verbindung geöffnet
- Cluster: Version, Knoten, Pods je Phase, Ereignisse, Metriken, API-Ressourcen

## Was Sie ändern können

- Deployments, StatefulSets und ReplicaSets skalieren
- Deployments, StatefulSets und DaemonSets neu starten wie rollout restart
- Knoten absperren, freigeben und leeren, das Leeren als Job
- CronJobs aussetzen, fortsetzen und jetzt ausführen
- Jedes Objekt löschen, zuerst im Probelauf des Clusters
- Das YAML eines Objekts dort bearbeiten, wo es sich öffnet; neue aus YAML

## Verbinden

**Anmelden mit** legt fest, wie sich DataPlayer am Cluster anmeldet:

- **Eine kubeconfig**: Fügen Sie die Datei ein oder lesen Sie sie mit der
  Schaltfläche neben dem Feld von der Festplatte. Zertifikate und Schlüssel
  müssen darin stehen, nicht als Dateien genannt sein;
  `kubectl config view --minify --flatten` schreibt eine solche. **Kontext**
  nennt den zu verwendenden Kontext; leer heißt der aktuelle der Datei.
- **Ein Token**: die `https://`-Adresse des **API-Servers**, sein
  **CA-Zertifikat** und ein Bearer-**Token**, etwa das eines Service-Accounts.
- **Ein Client-Zertifikat**: der API-Server, seine CA sowie ein
  **Client-Zertifikat** und ein **Client-Schlüssel**, die der Cluster annimmt.
  Der Schlüssel darf nicht verschlüsselt sein.
- **Ein Google-Cloud-Konto (GKE)**: eines Ihrer Google-Cloud-Konten und ein
  Cluster, den es sehen darf, aus der Liste gewählt oder als
  `projects/PROJECT/locations/LOCATION/clusters/NAME` eingegeben. Die
  **Adresse der Steuerungsebene** ist seine öffentliche, seine private über
  einen **SSH-Tunnel** oder sein **DNS-Name**, wenn der Cluster Verkehr von
  außerhalb Google Cloud annimmt. Adresse, CA und ein frisches Token werden in
  jeder Sitzung von Google gelesen; die IAM-Rolle des Kontos, etwa Kubernetes
  Engine Developer, entscheidet, was der Cluster ihm erlaubt.
- **Ein AWS-Konto (EKS)**: eines Ihrer AWS-Konten und ein Cluster, den es in
  einer seiner Regionen sehen darf, aus der Liste gewählt oder als ARN
  eingegeben, `arn:aws:eks:REGION:ACCOUNT:cluster/NAME`. Adresse, CA und ein
  frisches Token werden bei jeder Sitzung von AWS gelesen. Die IAM-Identität
  des Kontos braucht einen Zugriffseintrag im Cluster, dessen
  Zugriffsrichtlinie bestimmt, was sie darf. Einen Cluster mit privatem
  API-Server erreichen Sie über einen **SSH-Tunnel** in seine VPC. Eine
  kubeconfig, die `aws eks update-kubeconfig` geschrieben hat, wird mit dem
  hier zu wählenden Cluster abgelehnt.

Lassen Sie **CA-Zertifikat** nur leer, wenn das Zertifikat des Servers, an dem
Sie sich mit einem Token oder Client-Zertifikat anmelden, von einer
öffentlichen Stelle signiert wurde. Lassen Sie **Namespace** leer, um jeden zu
sehen, den Sie auflisten dürfen; nennen Sie einen, wenn Ihr Konto nur dort
arbeiten darf.

Manche kubeconfigs werden abgelehnt, jede mit ihrem Grund:

- eine, die sich anmeldet, indem sie ein Programm ausführt —
  `gke-gcloud-auth-plugin`, `aws`, `kubelogin` und ähnliche: DataPlayer führt
  auf seinem Server nichts aus;
- eine, die sich über `gcloud` anmeldet, das dieser Server nicht ausführt:
  melden Sie sich stattdessen mit einem Google-Cloud-Konto an und wählen Sie
  den Cluster, den sie nennt;
- eine, die Dateien nennt, statt deren Daten zu enthalten;
- eine, die die Prüfung des Serverzertifikats abschaltet;
- eine, die sich mit Benutzername und Passwort anmeldet, was Kubernetes
  entfernt hat;
- ein Schlüssel eines Google-Cloud-Dienstkontos, keine kubeconfig: fügen Sie
  ihn als Google-Cloud-Konto hinzu.

Wählen Sie einen **SSH-Tunnel** nur, wenn der API-Server nur aus einem anderen
Netz erreichbar ist. Der Cluster muss Kubernetes 1.27 oder neuer ausführen.

## Der Katalog

- **Cluster** enthält die Berichte des Clusters, siehe unten.
- **Namespaces** listet jeden Namespace auf, zuerst **Alle Namespaces**, das
  jede Art über alle hinweg mit einer Spalte **Namespace** zeigt.
- In einem Namespace sind seine Arten gruppiert: **Workloads**,
  **Netzwerk**, **Konfiguration**, **Speicher** und **Sonstige**. Sonstige
  enthält jede Art, die der Cluster bereitstellt und die nicht zu den
  bekannten gehört, eigene Ressourcen eingeschlossen, jede mit ihrer API-Gruppe.
- **Cluster-Ressourcen** enthält die Arten außerhalb von Namespaces, ebenso
  gruppiert, mit **Cluster** für Knoten, Namespaces und Definitionen.
- Eine Art öffnet sich als Tabelle mit den Spalten, die `kubectl get` für sie
  zeigt, und **Created** statt des Alters, damit sie sortiert. Jedes Objekt im
  Katalog zeigt neben seinem Namen seine ersten Spalten, etwa
  `1/1 · Running`. Mehr als zehntausend einer Art werden nicht aufgelistet.

## Wie sich ein Objekt öffnet

- Klicken Sie auf ein Objekt, um seine Übersicht zu öffnen: Art, Namespace,
  Erstellung, Besitzer und Zustand, dann das, wofür man diese Art liest —
  Knoten, Adressen und Container eines Pods mit Images, Zuständen und
  Neustarts; gewünschte, bereite und aktuelle Replikate eines Deployments;
  Typ, Adressen und Ports eines Service; Versionen und Kapazität eines
  Knotens; Klasse und Größe eines Volume-Claims — dann Bedingungen, Labels und
  Annotationen.
- Der Kopf der Übersicht öffnet das Objekt **Als YAML** oder **Als JSON** in
  einem eigenen Tab. Die Felder, in denen Kubernetes festhält, wer was
  geändert hat, bleiben weg.
- Seine Seiten öffnen sich als Tabellen in eigenen Tabs: **Ereignisse** dazu;
  die **Pods**, die ein Deployment, ein StatefulSet, ein DaemonSet, ein
  ReplicaSet, ein Job oder ein Service auswählt; und die **Logs** eines Pods,
  eine Seite je Container: Zeit und Text, neueste zuerst, bis zu zehntausend
  Zeilen, jede bei 16 KB abgeschnitten.
- **Die Werte eines Secrets werden nie gezeigt.** Seine Übersicht nennt seine
  Schlüssel und ihre Größe, und sein YAML und JSON zeigen statt jedes Werts
  eine Größe.

## Der Abschnitt Cluster

- **Überblick**: Version, Server, Kontext, wer Sie für den Cluster sind,
  bereite Knoten, Plattformen und die Zahl der Namespaces und der Pods in
  jeder Phase.
- **Knoten**: Status, Rollen, Versionen, Adresse, Betriebssystem, Laufzeit,
  Kapazität, Zuteilbares und Taints jedes Knotens.
- **Ereignisse**: was der Cluster zuletzt aufgezeichnet hat, neueste zuerst.
- **GKE**, für eine GKE-Verbindung: Standort, Release-Kanal, Autopilot oder
  Standard, Versionen der Steuerungsebene und der Knoten, Endpunkte, Workload
  Identity und eine Zeile je Knotenpool — Maschinentyp, Knoten pro Zone oder
  Autoscaling-Grenzen, Spot, Version und Status.
- **EKS**, für eine EKS-Verbindung: Status, Kubernetes- und
  Plattformversion, Support-Richtlinie, Auto Mode, Endpoint-Zugriff,
  Authentifizierungsmodus, VPC, Subnetze, Sicherheitsgruppen, Servicebereich,
  Control-Plane-Logs und eine Zeile je Knotengruppe — Instanztypen,
  Kapazitätstyp, Skalierung, Version und Status.
- **API-Ressourcen**: jede Art, die der Cluster bereitstellt, mit Gruppe,
  Version, Geltungsbereich und Verben.

## Wenn etwas abgelehnt wird

- Ein unerreichbarer API-Server, ein nicht vertrauenswürdiges Zertifikat oder
  ein nicht angenommenes Token oder Zertifikat stoppt die ganze Verbindung, und
  jede Ansicht sagt warum.
- Die Zugriffsregeln des Clusters können eine einzelne Anfrage ablehnen. Das
  heißt dann **Der Cluster erlaubt dieser Verbindung** mit dem, was gefragt
  wurde, etwa `list secrets`; der Rest des Clusters bleibt lesbar.

## Ändern

Das Menü über einem Objekt und die Symbole im Kopf seiner Übersicht bieten
nur an, was der Cluster Ihrem Konto erlaubt: eine Aktion, die seine
Zugriffsregeln ablehnen würden, fehlt. Skalieren, Neustarten, Absperren und
Aussetzen brauchen Schreibzugriff auf die Verbindung; Löschen, Leeren und neue
Objekte brauchen Strukturzugriff.

- **Skalieren** fragt nach der Zahl der Replikate, die aktuelle schon
  eingetragen, und nennt die Änderung, bevor sie geschieht.
- **Neu starten** ersetzt die Pods eines Workloads einzeln, wie
  `kubectl rollout restart`.
- **Absperren** und **Freigeben** verhindern oder erlauben, dass neue Pods auf
  einem Knoten landen. **Leeren** sperrt den Knoten ab und verdrängt seine
  Pods einzeln als Job in **Aktivität**; Pods von DaemonSets und statische
  Pods bleiben, ein Pod mit `emptyDir`-Daten wartet auf das Häkchen, dass diese
  Daten verloren gehen, und auf ein Disruption Budget wird so viele Sekunden
  gewartet, wie Sie angeben.
- **Aussetzen**, **Fortsetzen** und **Jetzt ausführen** wirken auf einen
  CronJob; Jetzt ausführen startet einen Job aus seiner Vorlage, wie
  `kubectl create job --from`.
- **Löschen** lässt den Cluster das Löschen zuerst durchspielen und nennt, was
  das Objekt besitzt und es neu erstellt; wählen Sie, was mit dem geschieht,
  was ihm gehört.
- **Als YAML** öffnet ein Objekt zum Bearbeiten. Beim Speichern wird es nur
  zurückgeschickt, wenn es seit dem Öffnen niemand geändert hat; sonst neu
  laden und erneut bearbeiten. Art, Name und Namespace bleiben, wie sie waren.
  Ein Secret wird hier nicht bearbeitet.
- **Neu aus YAML** auf einem Namespace oder einer Art nimmt ein oder mehrere
  Objekte. Der Cluster spielt jedes zuerst durch, und das Formular zeigt, was
  erstellt oder geändert würde oder warum eines abgelehnt wird; danach werden
  sie der Reihe nach angewendet.

## Was Kubernetes hier noch nicht hat

- Die Werte eines Secrets auf Anfrage
