# Cloud Monitoring

Las propias mediciones de Google sobre un proyecto de Google Cloud, dibujadas en
sus [paneles](dashboards.md) junto a lo que informan los agentes y las
conexiones de DataPlayer: CPU y memoria de nodos y espacios de nombres de GKE,
instancias de Cloud SQL, BigQuery y buckets de Cloud Storage. Leer las métricas
integradas de Google no cuesta nada. Cómo funcionan las conexiones en general
está en la página [Conexiones](connections.md).

## Qué puedes ver

- CPU y memoria de cada nodo de GKE, como parte de lo que ofrece a sus pods
- Núcleos de CPU y memoria usados por cada espacio de nombres de GKE
- CPU, memoria, disco y conexiones de cada instancia de Cloud SQL
- Consultas de BigQuery en curso, slots asignados, bytes de cada conjunto
- Bytes, objetos, solicitudes y bytes enviados de cada bucket
- Las lecturas del momento, como una tabla

## Conectar

La página **Conexión** de la ventana pide:

- **Cuenta de Google Cloud**: una de sus [cuentas en la nube](cloud-accounts.md).
  Necesita Monitoring Viewer en el proyecto;
- **Proyecto**: de quién se leen las métricas; vacío es el proyecto del
  archivo de clave de la cuenta.

## En un panel

Active los informes de la conexión en la vista **Conexiones** de la ventana
**Fuentes** del espacio Paneles y elija con qué frecuencia. Cada sondeo lee el
valor más reciente que Google tiene de cada medición. Al elegir la conexión en
**Añadir widgets** se ofrecen cuatro diseños listos: **Nodos y espacios de
nombres de GKE**, **Instancias de Cloud SQL**, **Consultas y conjuntos de datos de BigQuery** y **Buckets de Cloud Storage**.

- Los porcentajes son de lo que un nodo ofrece a sus pods, o de la CPU, la
  memoria y el disco de una instancia.
- Google mide los bytes y objetos de un bucket una vez al día; un bucket nuevo
  los muestra un día después.
- Un producto que el proyecto no usa no lee nada, y su diseño queda vacío.

## El catálogo

**Lecturas ahora** es una tabla de lo que un sondeo lee en este momento: la
medición, de qué es, su valor y su unidad.
