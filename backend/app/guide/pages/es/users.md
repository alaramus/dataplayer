# Usuarios y acceso

Un DataPlayer sirve a tantas personas como cuentas les cree. Cada persona tiene
sus propias conexiones, archivos, consultas, pipelines, paneles y chats, y ve
los de otra solo cuando se comparten con ella.

## Tres roles

- **Usuario**: trabaja con sus propias conexiones y con lo que se comparte con
  él.
- **Superusuario**: además gestiona las cuentas, en **Administración** del menú
  de usuario. Un superusuario gestiona personas, no sus datos: no ve las
  conexiones de otros salvo que se compartan con él, como cualquier otro.
- **Administrador**: uno por instalación, y también superusuario. Solo el
  administrador cambia los ajustes del servidor y su propia cuenta.

El administrador es quien introdujo el código de configuración del registro
del servidor en la primera visita.

## Cuentas

**Administración** abre la ventana del mismo nombre. Su página **Usuarios**
lista cada cuenta con su rol, su estado y su límite de almacenamiento.

- **Nuevo usuario** crea una cuenta sin contraseña. **Enlace para establecer la
  contraseña** da un enlace para enviar a la persona; funciona una vez y por
  tiempo limitado, y nadie más conoce la contraseña que elija. El mismo enlace
  restablece una contraseña olvidada: la anterior deja de funcionar al
  instante.
- **Editar esta cuenta** cambia el nombre, si la persona **Puede iniciar
  sesión**, si es **Superusuario**, y su **Límite de almacenamiento**: cuánto
  pueden ocupar sus propios archivos, el límite del servidor si está vacío,
  ninguno con 0.
- **Eliminar esta cuenta y todo lo que posee** quita a la persona con sus
  conexiones y sus archivos.

## El administrador

**Hacer administrador**, en una fila de **Usuarios**, pasa el rol a otra cuenta
activa que tenga contraseña. Quien lo tenía sigue siendo superusuario. Nadie
más puede eliminar al administrador, cambiar su cuenta ni restablecer su
contraseña, y el administrador no puede desactivarse a sí mismo.

**Ajustes del servidor**, la segunda página de **Administración**, solo la ve
el administrador: límites, tiempos de espera y correo de toda la instalación.
Algunos surten efecto tras reiniciar el backend, y la página dice cuáles. Los
ajustes escritos en `.env` o en el archivo compose se muestran, pero se cambian
allí; las claves y contraseñas nunca se muestran.

Un administrador perdido se sustituye desde el propio servidor, por quien
pueda ejecutar comandos en él:

```bash
docker compose exec backend python -m app.users.administrator person@example.com
```

## Compartir

Lo que una persona crea es suyo hasta que lo comparte:

- **Una conexión** se comparte con uno de tres niveles: **Leer**, **Editar
  filas** o **Cambiar la estructura**. La página de
  [conexiones](connections.md) los describe.
- **Una vista de una tabla** se comparte como un enlace con sus filtros y
  columnas. Un enlace no da acceso por sí mismo: quien no lo tiene lo pide, y
  el propietario responde desde la página **Permisos** de la conexión.
- **Un panel** se comparte con **Puede ver** o **Puede editar**; consulte
  [paneles](dashboards.md).

Solo el propietario de una conexión la comparte con otros, cambia sus ajustes
o la elimina, y sus contraseñas y claves nunca se muestran a nadie con quien
se comparte.
