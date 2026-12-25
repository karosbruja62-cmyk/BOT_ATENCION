"""Acceso a la base PostgreSQL compartida con el bot de administración.

Reglas de convivencia:
- Este bot NO modifica `canales` ni `membresias`: solo las lee.
- En `pagos` solo crea comprobantes nuevos (origen = 'atencion') y marca como
  'reemplazado' el pendiente anterior del mismo usuario y grupo.
- Las tablas propias son: catalogo_grupos, catalogo_precios, metodos_pago,
  estado_usuario y notificaciones.
- Las fechas se guardan como texto ISO en UTC, igual que el bot de administración.
"""

import json
import logging
from contextlib import contextmanager
from datetime import datetime, timezone

import psycopg2
import psycopg2.extras
import psycopg2.pool

import catalogo

log = logging.getLogger("atencion.db")

FMT = "%Y-%m-%dT%H:%M:%S"
_pool = None


# ---------- Tiempo ----------
def ahora():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.astimezone(timezone.utc).strftime(FMT)


def parse(s):
    return datetime.strptime(s, FMT).replace(tzinfo=timezone.utc)


# ---------- Conexión ----------
def conectar(url):
    global _pool
    _pool = psycopg2.pool.ThreadedConnectionPool(1, 5, url)


@contextmanager
def tx():
    """Cursor dentro de una transacción: confirma al salir o deshace si hay error."""
    conn = _pool.getconn()
    roto = False
    try:
        with conn:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                yield cur
    except (psycopg2.OperationalError, psycopg2.InterfaceError):
        roto = True  # conexión caída: no se devuelve al pool
        raise
    finally:
        _pool.putconn(conn, close=roto)


def run(sql, params=(), fetch=None):
    with tx() as cur:
        cur.execute(sql, params)
        if fetch == "all":
            return [dict(r) for r in cur.fetchall()]
        if fetch == "one":
            r = cur.fetchone()
            return dict(r) if r else None
    return None


# ---------- Esquema ----------
TABLAS_DEL_ADMIN = ("canales", "membresias")

ESQUEMA = [
    # Igual a la definición del bot de administración: si ya existe, no cambia nada.
    """
    CREATE TABLE IF NOT EXISTS pagos (
        id BIGSERIAL PRIMARY KEY,
        user_id BIGINT NOT NULL,
        username TEXT,
        nombre TEXT,
        file_id TEXT NOT NULL,
        chat_id BIGINT,
        fecha TEXT NOT NULL,
        estado TEXT NOT NULL DEFAULT 'pendiente',
        admin_que_decidio TEXT,
        fecha_decision TEXT
    )
    """,
    "ALTER TABLE pagos ADD COLUMN IF NOT EXISTS origen TEXT",
    "ALTER TABLE pagos ADD COLUMN IF NOT EXISTS tipo TEXT",
    "ALTER TABLE pagos ADD COLUMN IF NOT EXISTS plan_meses INTEGER",
    "ALTER TABLE pagos ADD COLUMN IF NOT EXISTS plan_dias INTEGER",
    "ALTER TABLE pagos ADD COLUMN IF NOT EXISTS metodo TEXT",
    "ALTER TABLE pagos ADD COLUMN IF NOT EXISTS monto NUMERIC",
    "ALTER TABLE pagos ADD COLUMN IF NOT EXISTS moneda TEXT",
    "ALTER TABLE pagos ADD COLUMN IF NOT EXISTS motivo_rechazo TEXT",
    # La foto se guarda en bytes: el file_id de este bot no le sirve al bot de administración
    "ALTER TABLE pagos ADD COLUMN IF NOT EXISTS foto BYTEA",
    """
    CREATE TABLE IF NOT EXISTS catalogo_grupos (
        chat_id BIGINT PRIMARY KEY,
        clave TEXT NOT NULL,
        nombre TEXT NOT NULL,
        orden INTEGER NOT NULL,
        nivel TEXT NOT NULL,
        beneficios TEXT NOT NULL,
        activo INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS catalogo_precios (
        nivel TEXT NOT NULL,
        meses INTEGER NOT NULL,
        dias INTEGER NOT NULL,
        moneda TEXT NOT NULL,
        precio NUMERIC NOT NULL,
        PRIMARY KEY (nivel, meses, moneda)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS metodos_pago (
        clave TEXT PRIMARY KEY,
        nombre TEXT NOT NULL,
        moneda TEXT NOT NULL,
        datos TEXT NOT NULL,
        orden INTEGER NOT NULL,
        activo INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS estado_usuario (
        user_id BIGINT PRIMARY KEY,
        paso TEXT NOT NULL,
        chat_id BIGINT,
        meses INTEGER,
        metodo TEXT,
        file_id TEXT,
        actualizado TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS notificaciones (
        id BIGSERIAL PRIMARY KEY,
        user_id BIGINT NOT NULL,
        texto TEXT NOT NULL,
        botones TEXT,
        creada TEXT NOT NULL,
        estado TEXT NOT NULL DEFAULT 'pendiente',
        enviada_en TEXT,
        error TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS notificaciones_pendientes ON notificaciones (id) WHERE estado = 'pendiente'",
    "CREATE INDEX IF NOT EXISTS pagos_usuario_canal ON pagos (user_id, chat_id, estado)",
]


def init_db(grupos_env):
    """Crea las tablas propias y carga el catálogo inicial."""
    faltan = [
        t
        for t in TABLAS_DEL_ADMIN
        if not run("SELECT to_regclass(%s) AS t", (t,), "one")["t"]
    ]
    if faltan:
        raise RuntimeError(
            "Faltan tablas del bot de administración ("
            + ", ".join(faltan)
            + "). Revisa que DATABASE_URL apunte a la misma base que usa ese bot."
        )
    for sql in ESQUEMA:
        run(sql)
    _sembrar_catalogo(grupos_env)


def _sembrar_catalogo(grupos_env):
    for nivel, monedas in catalogo.PRECIOS.items():
        for moneda, por_mes in monedas.items():
            for meses, precio in por_mes.items():
                run(
                    "INSERT INTO catalogo_precios (nivel, meses, dias, moneda, precio) "
                    "VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    (nivel, meses, catalogo.PLANES[meses], moneda, precio),
                )
    for i, m in enumerate(catalogo.METODOS, start=1):
        run(
            "INSERT INTO metodos_pago (clave, nombre, moneda, datos, orden) "
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (m["clave"], m["nombre"], m["moneda"], m["datos"], i),
        )
    # GRUPOS="alias_en_admin:clave,alias:clave,..."
    for par in [p.strip() for p in (grupos_env or "").split(",") if p.strip()]:
        alias, _, clave = par.partition(":")
        alias = alias.strip().lstrip("#").lower()
        clave = clave.strip().lower()
        datos = catalogo.GRUPOS.get(clave)
        if not datos:
            log.warning("GRUPOS: la clave %r no existe en catalogo.py", clave)
            continue
        canal = run("SELECT chat_id FROM canales WHERE alias = %s", (alias,), "one")
        if not canal:
            log.warning("GRUPOS: no hay un canal con alias #%s en el bot de administración", alias)
            continue
        run(
            "INSERT INTO catalogo_grupos (chat_id, clave, nombre, orden, nivel, beneficios) "
            "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (chat_id) DO NOTHING",
            (
                canal["chat_id"],
                clave,
                datos["nombre"],
                datos["orden"],
                datos["nivel"],
                "\n".join(datos["beneficios"]),
            ),
        )


# ---------- Catálogo ----------
def grupos_activos():
    """Solo grupos activos en el catálogo Y registrados como activos por el bot de administración."""
    return run(
        "SELECT g.* FROM catalogo_grupos g JOIN canales c ON c.chat_id = g.chat_id "
        "WHERE g.activo = 1 AND c.activo = 1 ORDER BY g.orden",
        (),
        "all",
    )


def grupo(chat_id):
    return run(
        "SELECT g.* FROM catalogo_grupos g JOIN canales c ON c.chat_id = g.chat_id "
        "WHERE g.chat_id = %s AND g.activo = 1 AND c.activo = 1",
        (chat_id,),
        "one",
    )


def planes(nivel, moneda="COP"):
    return run(
        "SELECT meses, dias, precio FROM catalogo_precios "
        "WHERE nivel = %s AND moneda = %s ORDER BY meses",
        (nivel, moneda),
        "all",
    )


def precio(nivel, meses, moneda):
    return run(
        "SELECT meses, dias, precio, moneda FROM catalogo_precios "
        "WHERE nivel = %s AND meses = %s AND moneda = %s",
        (nivel, meses, moneda),
        "one",
    )


def metodos():
    return run("SELECT * FROM metodos_pago WHERE activo = 1 ORDER BY orden", (), "all")


def metodo(clave):
    return run("SELECT * FROM metodos_pago WHERE clave = %s AND activo = 1", (clave,), "one")


# ---------- Paso en que va cada usuario (sobrevive a reinicios) ----------
def guardar_estado(uid, paso, chat_id=None, meses=None, metodo_=None, file_id=None):
    run(
        """
        INSERT INTO estado_usuario (user_id, paso, chat_id, meses, metodo, file_id, actualizado)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (user_id) DO UPDATE SET
            paso = EXCLUDED.paso, chat_id = EXCLUDED.chat_id, meses = EXCLUDED.meses,
            metodo = EXCLUDED.metodo, file_id = EXCLUDED.file_id,
            actualizado = EXCLUDED.actualizado
        """,
        (uid, paso, chat_id, meses, metodo_, file_id, iso(ahora())),
    )


def leer_estado(uid):
    return run("SELECT * FROM estado_usuario WHERE user_id = %s", (uid,), "one")


def borrar_estado(uid):
    run("DELETE FROM estado_usuario WHERE user_id = %s", (uid,))


# ---------- Membresías (solo lectura) ----------
def membresia(uid, chat_id):
    return run(
        "SELECT * FROM membresias WHERE user_id = %s AND chat_id = %s", (uid, chat_id), "one"
    )


def membresia_vigente(fila):
    return bool(fila) and fila["estado"] == "activo" and parse(fila["vence"]) > ahora()


# ---------- Pagos ----------
def pago_pendiente(uid, chat_id):
    return run(
        "SELECT id FROM pagos WHERE user_id = %s AND chat_id = %s AND estado = 'pendiente' "
        "ORDER BY id DESC LIMIT 1",
        (uid, chat_id),
        "one",
    )


def ultimo_pago(uid, chat_id):
    return run(
        "SELECT estado, motivo_rechazo, fecha FROM pagos WHERE user_id = %s AND chat_id = %s "
        "AND estado <> 'reemplazado' ORDER BY id DESC LIMIT 1",
        (uid, chat_id),
        "one",
    )


def crear_pago(user, file_id, foto, chat_id, tipo, meses, dias, metodo_, monto, moneda):
    """Guarda el comprobante como pendiente y reemplaza el pendiente anterior del mismo grupo."""
    with tx() as cur:
        cur.execute(
            "UPDATE pagos SET estado = 'reemplazado' "
            "WHERE user_id = %s AND chat_id = %s AND estado = 'pendiente'",
            (user.id, chat_id),
        )
        cur.execute(
            """
            INSERT INTO pagos (user_id, username, nombre, file_id, foto, chat_id, fecha, estado,
                               origen, tipo, plan_meses, plan_dias, metodo, monto, moneda)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'pendiente', 'atencion', %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                user.id,
                user.username,
                user.full_name,
                file_id,
                psycopg2.Binary(foto) if foto else None,
                chat_id,
                iso(ahora()),
                tipo,
                meses,
                dias,
                metodo_,
                monto,
                moneda,
            ),
        )
        return cur.fetchone()["id"]


def acceso_aprobado_pendiente(uid, chat_id):
    """Pago aprobado cuyo enlace aún no se ha usado (tabla del bot de administración)."""
    try:
        return run(
            "SELECT pago_id FROM accesos_pago WHERE user_id = %s AND chat_id = %s "
            "AND estado = 'pendiente' LIMIT 1",
            (uid, chat_id),
            "one",
        )
    except psycopg2.Error:
        return None  # versión del bot de administración sin esa tabla


# ---------- Notificaciones que deja el bot de administración ----------
def notificaciones_pendientes(limite=30):
    return run(
        "SELECT id, user_id, texto, botones FROM notificaciones "
        "WHERE estado = 'pendiente' ORDER BY id LIMIT %s",
        (limite,),
        "all",
    )


def marcar_notificacion(nid, estado, error=None):
    run(
        "UPDATE notificaciones SET estado = %s, enviada_en = %s, error = %s WHERE id = %s",
        (estado, iso(ahora()), error, nid),
    )


def leer_botones(texto_json):
    """botones = JSON con filas de [texto, callback_data] o [texto, "url:https://..."]."""
    if not texto_json:
        return None
    try:
        filas = json.loads(texto_json)
        return [[(str(b[0]), str(b[1])) for b in fila] for fila in filas]
    except (ValueError, TypeError, IndexError):
        log.warning("Botones inválidos en una notificación: %r", texto_json)
        return None
