# Bot de atención

Bot que atiende a los usuarios: muestra los grupos, los planes y los métodos de pago, y recibe los comprobantes. Trabaja junto al bot de administración (Memebresia27.) usando la misma base de datos PostgreSQL. Los dos deben estar actualizados a la versión de la etapa 2.

## Qué hace

- Menú con botones: Ver grupos, Métodos de pago, Enviar comprobante, Mi membresía y Soporte.
- Ficha de cada grupo con sus beneficios y los planes de 1, 2, 3 y 6 meses.
- Datos de pago con el valor exacto en la moneda del método elegido (COP, USD, USDT, MXN o PEN).
- Recibe la foto del comprobante y la guarda en `pagos` como `pendiente`, con grupo, plan, días, método, monto, moneda y la foto en bytes (el bot de administración no puede usar el identificador de foto de este bot).
- Si el usuario ya tiene un comprobante pendiente para ese grupo, le pregunta si quiere reemplazarlo.
- Guarda en la base el paso en que va cada usuario, así un reinicio no lo obliga a empezar de nuevo.
- Entrega a los usuarios los avisos que deja el bot de administración en `notificaciones`: aprobación, enlace de ingreso, rechazo con motivo, confirmación de ingreso, recordatorios y expulsión.

## Cómo se reparten el trabajo

1. El usuario envía la foto aquí → se guarda como pago pendiente.
2. El bot de administración la encuentra en segundos y se la envía a los administradores con Aprobar y Rechazar.
3. El administrador decide → el bot de administración suma días o crea el enlace, y deja el aviso en `notificaciones`.
4. Este bot entrega el aviso al usuario.

## Desplegar en Railway

1. Crea el bot en @BotFather y guarda el token. No lo compartas ni lo subas al repositorio.
2. Sube esta carpeta a un repositorio **privado** de GitHub, separado del bot de administración.
3. En el **mismo proyecto** de Railway del bot de administración: New > GitHub Repo > elige este repositorio.
4. En el servicio nuevo, abre Variables y agrega:

| Variable | Valor |
| --- | --- |
| `BOT_TOKEN` | token del bot de atención |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (la misma base del bot de administración) |
| `GRUPOS` | alias de cada grupo en el bot de administración y su clave. Ejemplo: `bandidasvip:vip,lacomunasecr:comuna,bandidasvene:venecas` |
| `SOPORTE_USUARIO` | `bandidaspremium` (opcional, es el valor por defecto) |
| `TZ_OFFSET` | `-5` (opcional) |

Para ver los alias, escribe `/canales` en el bot de administración. Las claves válidas son `vip`, `comuna` y `venecas` (están en `catalogo.py`). Un grupo solo aparece en el menú si el bot de administración lo tiene registrado como activo.

Este bot **no** necesita ser administrador de los grupos.

## Cambiar precios, beneficios o cuentas

La primera vez que arranca, el bot copia `catalogo.py` a estas tablas. Después, los cambios se hacen directamente en la base (Railway > Postgres > Data), sin tocar el código:

- `catalogo_grupos`: nombre, orden, beneficios (uno por línea) y `activo` (1 o 0).
- `catalogo_precios`: precio por nivel (`vip` o `estandar`), meses y moneda.
- `metodos_pago`: nombre, moneda, datos que se muestran (admite `<b>` y `<code>`), orden y `activo`.

## Tablas que usa

| Tabla | Qué hace este bot |
| --- | --- |
| `canales`, `membresias` | Solo las lee |
| `pagos` | Crea comprobantes nuevos y marca como `reemplazado` el pendiente anterior. Agrega columnas: `origen`, `tipo`, `plan_meses`, `plan_dias`, `metodo`, `monto`, `moneda`, `motivo_rechazo` |
| `catalogo_grupos`, `catalogo_precios`, `metodos_pago` | Propias: el catálogo |
| `estado_usuario` | Propia: el paso en que va cada usuario |
| `notificaciones` | Lee las pendientes y las envía. `botones` es un JSON con filas de `[texto, dato]`, por ejemplo `[[["Renovar","g"]],[["Soporte","url:https://t.me/bandidaspremium"]]]` |

Las columnas nuevas de `pagos` se agregan sin borrar nada y el bot de administración actual las ignora.
