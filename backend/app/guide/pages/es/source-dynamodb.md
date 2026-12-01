# Amazon DynamoDB

Las tablas de una región de AWS, o de DynamoDB Local en tu propia máquina. Los
elementos se leen como filas, sus columnas se deducen de los propios
elementos y se cambian por su clave. Cómo funcionan las conexiones en general
se explica en la página [Conexiones](connections.md).

## Qué puedes ver

- Las tablas de la región, cada una con cuántos elementos guarda y su tamaño
- Elementos como filas, con Query si un filtro nombra la clave, si no con Scan
- Lo que costó cada página, en unidades de capacidad de lectura
- La clave de una tabla, sus índices globales y locales, TTL y modo de capacidad
- La definición de una tabla, tal como la devuelve DescribeTable
- Cada elemento entero, en JSON de DynamoDB, con el tipo de cada valor
- Informes de tablas, capacidad, índices y límites de la cuenta
- Sentencias PartiQL y sus resultados, en la consola
- La AWS CLI en un terminal, con la sesión de la conexión
- Todos los elementos de una lectura, descargados como archivo
- Elementos, tamaño y capacidad usada de cada tabla, en un panel

## Qué puedes cambiar

- Elementos: editar atributos, pegar bloques, añadir y eliminar elementos
- Tablas: crear una con su clave y modo de capacidad, eliminarla
- El modo de capacidad, las unidades y la protección de una tabla
- Tablas con sus elementos, copiadas a otra conexión DynamoDB
- Una tabla hecha de un archivo CSV, con su primera columna como clave
- Índices globales: crearlos y eliminarlos
- TTL: activarlo para un atributo o desactivarlo
- Todo lo que PartiQL puede cambiar, en la consola

## Conectar

La página **Conexión** de la ventana ofrece una de dos formas de entrar:

- **Cuenta de AWS**: una de tus [cuentas en la nube](cloud-accounts.md) y una
  **Región**, vacía para la de la cuenta. Leer necesita
  AmazonDynamoDBReadOnlyAccess, cambiar AmazonDynamoDBFullAccess, y la
  capacidad del panel CloudWatchReadOnlyAccess;
- **DynamoDB Local**: su **Endpoint**, como `http://localhost:8000`, una
  **Región** y una **Clave de acceso**. No hace falta cuenta. Sin `-sharedDb`,
  DynamoDB Local guarda aparte las tablas de cada clave y región, así que usa
  la clave con la que se crearon las tablas.

La página [Servicios](services.md) inicia tu propio DynamoDB Local con un
laboratorio de dos tablas, `lab_orders` y `lab_events`. Sus tablas viven en
memoria: desaparecen cuando se detiene.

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
- Las páginas llegan hasta 10.000 elementos de profundidad. Una descarga lee
  hasta el final y cuesta como la página.

## Cambiar elementos

- Una celda es un atributo de un elemento. Lo que escribes se guarda en el
  tipo de la columna: un número como número, un conjunto, una lista o un mapa
  como JSON en la forma que muestra la celda. Una columna Mixed toma lo
  escrito como String.
- Vaciar una celda elimina el atributo. La clave no se puede cambiar: un
  elemento se nombra por ella.
- Un elemento que otra persona cambió desde que se leyó la página no se
  sobrescribe: se te avisa y la página se vuelve a leer.
- Un elemento nuevo necesita toda su clave y nunca reemplaza a otro con la
  misma clave. Un bloque pegado de elementos nuevos entra entero o no entra.
- Una lista o un mapa con un conjunto o bytes dentro no se puede editar en su
  celda: edita el elemento como documento o cámbialo con PartiQL.

## Elementos como documentos

- **Ver como documentos** muestra los elementos de la tabla, con sus filtros,
  orden y páginas, cada uno en JSON de DynamoDB: cada valor es un objeto de su
  tipo, como `{"S": "text"}`, `{"N": "1.50"}`, `{"SS": ["a"]}` o
  `{"M": {…}}`. El árbol nombra el tipo de cada valor; una lista y un mapa se
  abren nivel a nivel.
- El botón de la cabecera convierte la página en **tarjetas** y al revés.
  Una tarjeta pone delante el título, la descripción, un estado y una imagen,
  pliega objetos, textos largos y vectores en secciones, oculta un campo con
  nombre de contraseña hasta que lo muestre y carga una imagen solo cuando lo
  pide, porque cargarla avisa a su sitio. La elección se guarda para cada
  tabla; una tarjeta conserva Copiar, Editar, Clonar y Eliminar.
- **Editar como JSON** abre un elemento como texto. Al guardar se escriben
  solo los atributos cambiados, y solo si nadie cambió el elemento entretanto.
  Un número se escribe como cadena de cifras y un conjunto tiene cada
  elemento una vez.
- **Clonar** abre un elemento nuevo con el contenido de este, clave incluida:
  cambia la clave, porque un elemento nuevo nunca reemplaza a otro.
  **Eliminar** pregunta antes.

## Tablas e índices

- **Nueva tabla**, arriba, pide un nombre, la clave de partición, una clave de
  ordenación opcional, sus tipos y el modo de capacidad. La vista previa
  muestra la solicitud que se enviará.
- **Nuevo índice global** y **Eliminar índice global** están en el menú de una
  tabla. AWS construye el índice después de responder; el informe **Índices**
  muestra cuándo está activo.
- **Tiempo de vida (TTL)** activa el TTL para un atributo Number de segundos
  desde 1970, o lo desactiva.
- **Eliminar** pide escribir el nombre de la tabla y se rechaza mientras la
  protección contra eliminación esté activa.

## Capacidad y protección

- **Nueva tabla** admite también un índice local, ordenado por un atributo
  propio bajo la clave de partición de la tabla, con su proyección; una clase
  de tabla; y protección contra eliminación. Un índice local solo se crea con la
  tabla, y la tabla necesita una clave de ordenación.
- **Capacidad** en el menú de una tabla cambia entre pago por solicitud y
  capacidad aprovisionada, fija las unidades de lectura y escritura y activa o
  desactiva la protección contra eliminación. Lo que deje en *Como está* o 0 queda
  como está. La vista previa muestra la tabla tal como está y la petición
  `UpdateTable`; una tabla pasada a capacidad aprovisionada da las mismas
  unidades a sus índices globales.
- AWS solo deja cambiar el modo de capacidad de una tabla de vez en cuando; su
  rechazo se muestra tal cual.

## PartiQL

- La consola ejecuta SELECT, INSERT, UPDATE y DELETE uno tras otro. Una
  sentencia que cambia algo se ejecuta sola: DynamoDB la guarda al instante y
  no tiene transacción para deshacerla.
- Los valores se escriben en la sentencia; no se admiten parámetros `?`.
- Una sentencia que DynamoDB rechaza se explica con las palabras de DynamoDB.
- **Abrir como consulta** sobre una tabla escribe `SELECT * FROM` de ella, con
  un comentario: sin un WHERE sobre la clave de partición es un Scan de toda
  la tabla.

## Terminal

El terminal de una conexión DynamoDB es bash con la AWS CLI, en un contenedor
de la imagen de Amazon, así que `aws dynamodb …` funciona como en su máquina. El
servidor debe poder iniciar contenedores.

- Con DynamoDB Local llega a la dirección de la conexión, como haría
  `--endpoint-url`, con la clave de acceso de la conexión.
- Con una cuenta de AWS inicia sesión en la cuenta y la región durante una hora,
  con claves hechas para esa hora. Después, ciérrelo y abra otro.
- `env` no muestra las claves, y no se guarda el historial del shell ni el de la
  CLI.
- La dirección se alcanza desde el contenedor: `localhost` es el propio
  contenedor.

## Copiar tablas

Marque tablas, **Copiar**, y **Pegar** en otra conexión DynamoDB: la región de
una cuenta de AWS o un DynamoDB Local. La ventana muestra la petición
`CreateTable` con la que se crea cada copia.

- Una copia tiene la clave de la tabla, sus índices globales y locales con sus
  proyecciones, su modo de capacidad con sus unidades de lectura y escritura, y
  su clase de tabla. El tiempo de vida, el flujo y la protección contra
  eliminación no se copian: la ventana dice qué queda atrás.
- Una copia recibe un nombre libre, `orders_copy` si `orders` está ocupado;
  escriba otro en la ventana.
- Los elementos se leen con Scan y se escriben de 25 en 25. Ambos se facturan,
  y una tabla con capacidad aprovisionada puede frenar las escrituras.
- Si algo falla o se cancela la copia, las tablas que creó se eliminan.

## Cargar un archivo y modelo como código

- **Cargar desde CSV** arriba del catálogo crea una tabla nueva con pago por
  solicitud a partir de un archivo CSV o TSV de hasta 5.000 líneas. La primera
  columna que conserve es la clave de partición, un String; cada valor es un
  String y una celda vacía no es atributo. Cada línea necesita su propia clave:
  un archivo con una clave ausente o repetida se rechaza antes de crear la
  tabla.
- **Modelo como código** sobre tablas marcadas las descarga como SQLAlchemy,
  Django o DBML: la clave, las claves de los índices y los atributos hallados en
  los primeros cien elementos.

## Lo que DynamoDB todavía no tiene aquí

- Copias de seguridad y exportaciones a S3, transacciones PartiQL.
- Cambiar flujos o la clase de tabla: se hace en AWS.
- Nada de esto se ha probado todavía con una cuenta real de AWS.
