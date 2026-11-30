# CloudWatch Metrics

Las mediciones propias de Amazon de una región de AWS en tus
[paneles](dashboards.md), junto a lo que informan los agentes y conexiones de
DataPlayer: instancias EC2, bases de datos RDS y Aurora, funciones Lambda,
clústeres EKS, buckets S3 y tablas DynamoDB. Cómo funcionan las conexiones en
general está en la página [Conexiones](connections.md).

## Qué puedes ver

- CPU y red de cada instancia EC2
- CPU, conexiones, memoria y almacenamiento libres de RDS y Aurora
- Invocaciones, errores y duración de cada función Lambda
- CPU, memoria y pods de cada clúster EKS, con Container Insights
- Bytes y objetos de cada bucket S3
- Capacidad de lectura y escritura que consume cada tabla DynamoDB
- Las lecturas del momento, como tabla

## Conectar

La página **Conexión** de la ventana pide:

- **Cuenta de AWS**: una de tus [cuentas en la nube](cloud-accounts.md).
  Necesita CloudWatchReadOnlyAccess;
- **Región**: cuyas métricas se leen; vacía es la región de la cuenta.

## En un panel

Activa el envío para la conexión en la vista **Conexiones** de la ventana
**Fuentes** del espacio Paneles, y elige con qué frecuencia. Al elegir la
conexión en **Añadir widgets** se ofrecen seis diseños listos: **Instancias EC2**,
**Bases de datos RDS**, **Funciones Lambda**, **Clústeres EKS**, **Buckets S3**
y **Tablas DynamoDB**.

- Encontrar las métricas no cuesta nada; leerlas AWS lo cobra por métrica, así
  que sondear a menudo una región grande cuesta un poco.
- S3 mide los bytes y objetos de un bucket una vez al día.
