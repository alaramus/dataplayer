# Amazon DynamoDB

Las tablas de una región de AWS, o de DynamoDB Local en tu propia máquina. Los
elementos se leen como filas y sus columnas se deducen de los propios
elementos. Cómo funcionan las conexiones en general se explica en la página
[Conexiones](connections.md).

## Qué puedes ver

- Las tablas de la región, cada una con cuántos elementos guarda y su tamaño
- Elementos como filas, con Query si un filtro nombra la clave, si no con Scan
- Lo que costó cada página, en unidades de capacidad de lectura
- La clave de una tabla, sus índices globales y locales, TTL y modo de capacidad
- La definición de una tabla, tal como la devuelve DescribeTable
- Informes de tablas, capacidad, índices y límites de la cuenta

## Conectar

La página **Conexión** de la ventana ofrece una de dos formas de entrar:

- **Cuenta de AWS**: una de tus [cuentas en la nube](cloud-accounts.md) y una
  **Región**, vacía para la de la cuenta. Leer necesita
  AmazonDynamoDBReadOnlyAccess;
- **DynamoDB Local**: su **Endpoint**, como `http://localhost:8000`, una
  **Región** y una **Clave de acceso**. No hace falta cuenta. Sin `-sharedDb`,
  DynamoDB Local guarda aparte las tablas de cada clave y región, así que usa
  la clave con la que se crearon las tablas.

## Elementos como filas

- Primero van las columnas de la clave, luego las claves de los índices y
  luego cada atributo encontrado en los primeros cien elementos. Un atributo
  que solo aparece en una página se muestra allí y no se puede filtrar.
- Cada columna indica el tipo de sus valores: String, Number, Binary, Boolean,
  un conjunto, List o Map. Si los elementos no coinciden, es Mixed.
- Un número se muestra con todas sus cifras, los bytes en base64, y un
  conjunto, una lista o un mapa como JSON. Un atributo ausente y NULL muestran
  ambos una celda vacía.
- Filtra la clave de partición con **=** y la página se lee con Query, que
  solo lee los elementos que coinciden; la clave de ordenación admite entonces
  **=**, **<**, **>**, **empieza por** o un rango entre dos límites, y la
  página puede ordenarse por ella. Lo mismo vale para un índice global que
  guarda todos los atributos.
- Sin ese filtro, la página es un Scan, que lee la tabla desde el principio y
  cobra por cada elemento que lee, coincida o no. La nota bajo la tabla dice
  cuántos elementos leyó y cuánta capacidad usó.
- Las páginas llegan hasta 10.000 elementos de profundidad.

## Lo que DynamoDB todavía no tiene aquí

- Cambiar elementos, crear tablas e índices, PartiQL, la búsqueda, la
  exportación y las métricas llegarán en versiones posteriores.
