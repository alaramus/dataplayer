# CloudWatch Logs

Los grupos de registros de una región de AWS leídos como filas, y el historial
de eventos de CloudTrail: quién hizo qué. Los registros de Lambda, EKS, RDS y
cualquier otro servicio que escriba en CloudWatch están aquí sin configurar
nada. No se escribe nada. Cómo funcionan las conexiones en general está en la
página [Conexiones](connections.md).

## Qué puedes ver

- Cada grupo de registros de la región, sus eventos del más antiguo al más nuevo
- Eventos filtrados por tiempo, flujo de registro y palabras del mensaje
- Eventos de administración de CloudTrail de los últimos 90 días
- Quién hizo qué: usuario, servicio, evento, recurso, dirección y error

## Conectar

La página **Conexión** de la ventana pide:

- **Cuenta de AWS**: una de tus [cuentas en la nube](cloud-accounts.md).
  Necesita CloudWatchLogsReadOnlyAccess, y AWSCloudTrail_ReadOnlyAccess para
  CloudTrail;
- **Región**: cuyos registros se leen; vacía es la región de la cuenta.

## Leer eventos

- Los eventos de un grupo llegan del más antiguo al más nuevo, como los da
  CloudWatch. Sin filtro de tiempo se lee la última hora; filtra
  **timestamp** para leer otro tiempo.
- **log_stream** filtra por uno o varios flujos; **message** por las palabras
  que contiene, cada palabra o frase sin comillas.
- **Eventos de CloudTrail** se filtran por tiempo y por una columna más cada
  vez: el evento, su servicio, el usuario, el recurso, solo lectura o no, la
  clave de acceso.
- Las páginas llegan a 10.000 eventos de profundidad. No se usa Logs Insights,
  que cobra por gigabyte.
