# Google Cloud Storage

Buckets y objetos de Google Cloud Storage, con sesión iniciada mediante una de
sus cuentas de Google Cloud. Trabaja con los objetos como con sus propios
archivos: tablas, SQL sobre archivos, los visores y la búsqueda. Las clases de
almacenamiento, las versiones antiguas y los enlaces firmados son propios de
Google y también están aquí. Cómo funcionan las conexiones en general está en
la página [Conexiones](connections.md).

## Qué puedes ver

- Buckets, y las carpetas y objetos que contienen
- Tablas en archivos CSV, TSV, Excel y Parquet, y en registros
- Documentos, código, imágenes, PDF, grabaciones y el interior de archivos zip
- Objetos encontrados por nombre o por el texto que contienen
- SQL sobre tablas guardadas en objetos
- La clase de almacenamiento de un bucket y de un objeto
- Versiones antiguas de un objeto junto a él, en un bucket que las conserva

## Qué puedes cambiar

- Objetos en un editor de texto
- Las filas y columnas de archivos CSV y TSV
- Objetos y carpetas: crear, subir, renombrar, eliminar, descargar
- Objetos copiados o movidos entre carpetas y conexiones
- Buckets: crear uno o eliminarlo con lo que contiene
- La clase de almacenamiento de un objeto
- Una versión antigua: restaurarla, copiarla a otro lugar o eliminarla
- Un enlace firmado que lee un objeto sin iniciar sesión

## Conectar

La página **Conexión** de la ventana pide:

- **Cuenta de Google Cloud**: una de sus [cuentas en la nube](cloud-accounts.md).
  Sus roles deciden lo que puede hacer: Storage Object Viewer para leer,
  Storage Object User para escribir, Storage Admin para crear y eliminar
  buckets;
- **Proyecto**: dónde se listan y crean los buckets; vacío es el proyecto del
  archivo de clave de la cuenta;
- **Ubicación de los nuevos buckets**: una región como `EUROPE-WEST1`, o `US`,
  `EU` o `ASIA`;
- **Bucket**: vacío muestra todos los buckets del proyecto;
- **Carpeta**: dónde empieza la navegación dentro del bucket;
- **Mostrar versiones antiguas**: las versiones no actuales de un objeto junto
  a él.

**URL** es `gs://bucket/carpeta`; pegar una rellena el bucket y la carpeta. La
cuenta nunca forma parte de ella.

El tipo S3 también tiene una tarjeta para Google Cloud Storage, con claves
HMAC. Use este tipo para iniciar sesión con una cuenta y ver clases, versiones
y enlaces firmados.

## El catálogo y los objetos

Una conexión de Google Cloud Storage se recorre como una conexión
[Archivos](source-file.md), con los mismos visores, búsqueda, SQL sobre
archivos y acciones. Como en [S3](source-s3.md), una carpeta es el comienzo
común de los nombres, renombrar copia y elimina, y se mueven, copian o
eliminan como mucho 10 000 objetos a la vez.

- Un objeto nuevo nunca ocupa el lugar de otro aparecido entretanto, y guardar
  sobre un archivo que cambió se rechaza: Google comprueba ambas cosas.
- Un objeto grande sube por partes a medida que llega, así que una
  transferencia entre conexiones pasa por este servidor parte a parte.

### Clases de almacenamiento

El resumen de un objeto o de un bucket nombra su clase: Standard, Nearline,
Coldline o Archive. **Cambiar la clase de almacenamiento** reescribe en su
sitio los objetos elegidos con otra. Una clase más fría cuesta menos guardar y
más leer, y se factura por al menos 30, 90 o 365 días. En un bucket que conserva versiones, la copia anterior queda como versión antigua.

### Versiones antiguas

Con **Mostrar versiones antiguas** activado, en un bucket que conserva
versiones cada versión antigua de un objeto aparece junto a él, con el
momento en que se escribió en el nombre: `notes ~2026-11-29 11.55.10,316.txt`.
Se abre como cualquier archivo, se descarga y se copia a otro lugar, y es de
solo lectura.

- **Restaurar esta versión** la vuelve a hacer el objeto actual. Una escritura
  llegada entretanto no se sobrescribe: la restauración se rechaza.
- **Eliminar** en una versión antigua elimina solo esa versión.

### Enlaces firmados

**Copiar enlace firmado** en un objeto crea un enlace que lo lee sin iniciar
sesión, válido 15 minutos, una hora, un día o siete días. El diálogo muestra el
enlace con un botón **Copiar**. Quien lo tenga lee el objeto hasta que caduque,
así que no se guarda en el historial de copias, y solo el propietario de la
conexión puede crearlo. La cuenta lo firma con su clave o como la cuenta de
servicio en cuyo nombre actúa.

### Buckets

Cuando **Bucket** está vacío, la parte superior del catálogo lista los buckets
del proyecto. **Nuevo bucket** crea uno en la ubicación del formulario, en la
clase Standard. **Eliminar** quita un bucket con lo que contiene, hasta 10 000
objetos; un bucket que conserva versiones antiguas se rechaza.
