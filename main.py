"""
Bot de atención: menú para usuarios.

- Muestra los grupos, sus beneficios, planes y precios.
- Muestra los métodos de pago con el valor exacto en la moneda de cada método.
- Recibe la foto del comprobante y la guarda en `pagos` como pendiente.
- "Mi membresía": lee las membresías que lleva el bot de administración.
- Soporte: abre el chat del administrador.
- Envía al usuario las notificaciones que deje el bot de administración
  en la tabla `notificaciones`.

Variables de entorno (en Railway):
    BOT_TOKEN                token del bot de atención (@BotFather)        (obligatoria)
    DATABASE_URL             la MISMA base del bot de administración        (obligatoria)
    GRUPOS                   alias_del_admin:clave, separados por coma      (obligatoria)
                             ej: bandidasvip:vip,lacomunasecr:comuna,bandidasvene:venecas
    SOPORTE_USUARIO          @usuario de soporte                            (def. bandidaspremium)
    TZ_OFFSET                diferencia horaria para mostrar fechas         (def. -5)
    REVISION_NOTIFICACIONES  segundos entre revisiones de notificaciones    (def. 5)
"""

import html
import logging
import os
from datetime import timedelta, timezone
from decimal import Decimal

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden, RetryAfter, TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import db

logging.basicConfig(format="%(asctime)s %(levelname)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)  # evita el token en los logs
log = logging.getLogger("atencion")

TOKEN = os.environ["BOT_TOKEN"]
DATABASE_URL = os.environ["DATABASE_URL"]
GRUPOS_ENV = os.environ.get("GRUPOS", "")
SOPORTE = os.environ.get("SOPORTE_USUARIO", "bandidaspremium").strip().lstrip("@")
LOCAL_TZ = timezone(timedelta(hours=float(os.environ.get("TZ_OFFSET", "-5"))))
REVISION_NOTIFICACIONES = int(os.environ.get("REVISION_NOTIFICACIONES", "5"))

esc = html.escape


# ---------- Formatos ----------
def fecha_local(iso_s):
    return db.parse(iso_s).astimezone(LOCAL_TZ).strftime("%d/%m/%Y %H:%M")


def nombre_plan(meses):
    return "1 mes" if meses == 1 else f"{meses} meses"


def fmt_monto(valor, moneda):
    v = Decimal(valor)
    if v == v.to_integral_value():
        txt = f"{int(v):,}".replace(",", ".")
    else:
        txt = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{txt} {moneda}"


def teclado(filas):
    """filas: [[(texto, dato)], ...]; un dato que empieza con 'url:' abre un enlace."""
    botones = []
    for fila in filas:
        linea = []
        for texto, dato in fila:
            if dato.startswith("url:"):
                linea.append(InlineKeyboardButton(texto, url=dato[4:]))
            else:
                linea.append(InlineKeyboardButton(texto, callback_data=dato))
        botones.append(linea)
    return InlineKeyboardMarkup(botones)


def de_a_dos(items):
    return [items[i : i + 2] for i in range(0, len(items), 2)]


BTN_MENU = [("Menú principal", "m")]


# ---------- Pantallas del menú (texto, teclado) ----------
def pantalla_menu(nombre):
    texto = (
        f"Hola, {esc(nombre)}.\n"
        "Aquí puedes ver nuestros grupos, pagar tu membresía y enviar tu comprobante.\n\n"
        "¿Qué quieres hacer?"
    )
    filas = [
        [("Ver grupos", "g")],
        [("Métodos de pago", "mp"), ("Enviar comprobante", "ec")],
        [("Mi membresía", "mi"), ("Soporte", "s")],
    ]
    return texto, teclado(filas)


def pantalla_grupos(para_comprobante=False):
    grupos = db.grupos_activos()
    if not grupos:
        return "Por ahora no hay grupos disponibles. Escribe a soporte.", teclado([BTN_MENU])
    texto = (
        "¿Para qué grupo es tu comprobante?"
        if para_comprobante
        else "Estos son nuestros grupos. Toca uno para ver sus beneficios y planes:"
    )
    filas = [[(g["nombre"], f"g:{g['chat_id']}")] for g in grupos]
    filas.append([("Volver", "m")])
    return texto, teclado(filas)


def pantalla_ficha(g):
    planes = db.planes(g["nivel"], "COP")
    base = Decimal(planes[0]["precio"]) if planes and planes[0]["meses"] == 1 else None
    lineas = [f"<b>{esc(g['nombre'])}</b>", ""]
    lineas += [esc(b) for b in g["beneficios"].split("\n") if b.strip()]
    lineas += ["", "<b>Planes</b>"]
    filas = []
    for p in planes:
        txt = f"{nombre_plan(p['meses'])}: {fmt_monto(p['precio'], 'COP')}"
        if base:
            desc = round((1 - Decimal(p["precio"]) / (base * p["meses"])) * 100)
            if desc > 0:
                txt += f" ({desc} % de descuento)"
        lineas.append(txt)
        filas.append(
            [(f"{nombre_plan(p['meses'])} · {fmt_monto(p['precio'], 'COP')}", f"p:{g['chat_id']}:{p['meses']}")]
        )
    lineas += ["", "Elige tu plan. Los precios en otras monedas aparecen al elegir el método de pago."]
    filas.append([("Volver", "g")])
    return "\n".join(lineas), teclado(filas)


def pantalla_metodos_de_plan(g, meses):
    metodos = db.metodos()
    texto = f"<b>{esc(g['nombre'])} · {nombre_plan(meses)}</b>\n\n¿Cómo vas a pagar?"
    botones = [(m["nombre"], f"x:{g['chat_id']}:{meses}:{m['clave']}") for m in metodos]
    filas = de_a_dos(botones) + [[("Volver", f"g:{g['chat_id']}")]]
    return texto, teclado(filas)


def pantalla_datos_pago(g, meses, m):
    p = db.precio(g["nivel"], meses, m["moneda"])
    if not p:
        texto = (
            f"<b>{esc(g['nombre'])} · {nombre_plan(meses)}</b>\n\n"
            f"Este plan todavía no tiene precio en {esc(m['moneda'])}. Elige otro método o escribe a soporte."
        )
        return texto, teclado([[("Volver", f"p:{g['chat_id']}:{meses}")], BTN_MENU])
    texto = (
        f"<b>{esc(g['nombre'])} · {nombre_plan(meses)}</b>\n"
        f"Valor a pagar: <b>{fmt_monto(p['precio'], m['moneda'])}</b>\n\n"
        f"{m['datos']}\n\n"
        "Cuando hayas pagado, toca el botón de abajo y envíame la foto del comprobante. "
        "Deben verse el valor y la fecha del pago."
    )
    filas = [
        [("Ya pagué, enviar comprobante", f"c:{g['chat_id']}:{meses}:{m['clave']}")],
        [("Volver", f"p:{g['chat_id']}:{meses}")],
        BTN_MENU,
    ]
    return texto, teclado(filas)


def pantalla_metodos_general():
    metodos = db.metodos()
    lineas = ["<b>Métodos de pago</b>", ""]
    lineas += [f"· {esc(m['nombre'])} ({esc(m['moneda'])})" for m in metodos]
    lineas += ["", "El valor exacto en cada moneda aparece cuando eliges el grupo y el plan."]
    return "\n".join(lineas), teclado([[("Ver grupos", "g")], [("Volver", "m")]])


def pantalla_mi_membresia(uid):
    lineas = ["<b>Mi membresía</b>", ""]
    hay_algo = False
    for g in db.grupos_activos():
        partes = []
        fila = db.membresia(uid, g["chat_id"])
        if db.membresia_vigente(fila):
            partes.append(f"activa hasta el {fecha_local(fila['vence'])}")
        elif fila:
            partes.append("vencida")
        ult = db.ultimo_pago(uid, g["chat_id"])
        if db.acceso_aprobado_pendiente(uid, g["chat_id"]):
            partes.append("pago aprobado: entra con el enlace personal que te envié")
        elif ult and ult["estado"] == "pendiente":
            partes.append("comprobante en revisión")
        elif ult and ult["estado"] == "rechazado" and not db.membresia_vigente(fila):
            motivo = f": {esc(ult['motivo_rechazo'])}" if ult.get("motivo_rechazo") else ""
            partes.append(f"último comprobante rechazado{motivo}")
        if partes:
            hay_algo = True
            lineas.append(f"<b>{esc(g['nombre'])}</b>: " + ", ".join(partes) + ".")
    if not hay_algo:
        lineas.append("Aún no tienes membresías. Toca Ver grupos para unirte.")
    return "\n".join(lineas), teclado([[("Ver grupos", "g")], [("Volver", "m")]])


def pantalla_soporte():
    texto = "<b>Soporte</b>\n\nEscríbele directamente al administrador y te ayudará."
    filas = [[(f"Escribir a @{SOPORTE}", f"url:https://t.me/{SOPORTE}")], [("Volver", "m")]]
    return texto, teclado(filas)


# ---------- Utilidades de envío ----------
async def mostrar(q, pantalla):
    """Edita el mensaje del botón pulsado; así el chat no se llena de menús viejos."""
    texto, kb = pantalla
    try:
        await q.edit_message_text(
            texto, parse_mode=ParseMode.HTML, reply_markup=kb, disable_web_page_preview=True
        )
    except BadRequest as e:
        if "not modified" in str(e).lower():
            return
        # El mensaje ya no se puede editar (muy antiguo o borrado): se envía uno nuevo
        await q.message.reply_text(
            texto, parse_mode=ParseMode.HTML, reply_markup=kb, disable_web_page_preview=True
        )


async def responder(message, pantalla):
    texto, kb = pantalla
    await message.reply_text(
        texto, parse_mode=ParseMode.HTML, reply_markup=kb, disable_web_page_preview=True
    )


def _ints(partes):
    try:
        return [int(x) for x in partes]
    except ValueError:
        return None


# ---------- Comandos ----------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db.borrar_estado(update.effective_user.id)
    await responder(update.message, pantalla_menu(update.effective_user.first_name))


# ---------- Botones ----------
async def boton(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    user = q.from_user
    dato = q.data or ""
    partes = dato.split(":")
    accion = partes[0]
    await q.answer()

    if accion == "m":
        db.borrar_estado(user.id)
        return await mostrar(q, pantalla_menu(user.first_name))
    if accion == "mp":
        return await mostrar(q, pantalla_metodos_general())
    if accion == "ec":
        return await mostrar(q, pantalla_grupos(para_comprobante=True))
    if accion == "mi":
        return await mostrar(q, pantalla_mi_membresia(user.id))
    if accion == "s":
        return await mostrar(q, pantalla_soporte())
    if accion == "g" and len(partes) == 1:
        return await mostrar(q, pantalla_grupos())

    # Los siguientes llevan el grupo: g:CHAT · p:CHAT:MESES · x/c:CHAT:MESES:METODO
    nums = _ints(partes[1:3])
    if not nums:
        return await mostrar(q, pantalla_menu(user.first_name))
    g = db.grupo(nums[0])
    if not g:
        return await mostrar(q, ("Ese grupo ya no está disponible.", teclado([[("Ver grupos", "g")]])))

    if accion == "g":
        return await mostrar(q, pantalla_ficha(g))

    meses = nums[1] if len(nums) > 1 else None
    if not meses or not db.precio(g["nivel"], meses, "COP"):
        return await mostrar(q, pantalla_ficha(g))
    if accion == "p":
        return await mostrar(q, pantalla_metodos_de_plan(g, meses))

    m = db.metodo(partes[3]) if len(partes) > 3 else None
    if not m:
        return await mostrar(q, pantalla_metodos_de_plan(g, meses))
    if accion == "x":
        return await mostrar(q, pantalla_datos_pago(g, meses, m))
    if accion == "c":
        p = db.precio(g["nivel"], meses, m["moneda"])
        if not p:
            return await mostrar(q, pantalla_datos_pago(g, meses, m))
        db.guardar_estado(user.id, "esperando_foto", g["chat_id"], meses, m["clave"])
        texto = (
            f"Envía ahora la <b>foto</b> del comprobante de {esc(g['nombre'])} "
            f"({nombre_plan(meses)}, {fmt_monto(p['precio'], m['moneda'])}).\n\n"
            "Solo se aceptan fotos, no archivos PDF."
        )
        return await mostrar(q, (texto, teclado([[("Cancelar", "m")]])))

    return await mostrar(q, pantalla_menu(user.first_name))


async def boton_reemplazo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    user = q.from_user
    await q.answer()
    est = db.leer_estado(user.id)
    if q.data == "rzn" or not est or est["paso"] != "confirmar_reemplazo":
        db.borrar_estado(user.id)
        return await mostrar(
            q,
            ("No envié el comprobante nuevo. El anterior sigue en revisión.", teclado([BTN_MENU])),
        )
    texto = await guardar_comprobante(context.bot, user, est, est["file_id"])
    await mostrar(q, (texto, teclado([BTN_MENU])))


# ---------- Comprobantes ----------
async def guardar_comprobante(bot, user, est, file_id):
    """Descarga la foto, crea el pago pendiente y devuelve el texto para el usuario."""
    g = db.grupo(est["chat_id"])
    m = db.metodo(est["metodo"])
    p = db.precio(g["nivel"], est["meses"], m["moneda"]) if g and m else None
    if not p:
        db.borrar_estado(user.id)
        return "Ese grupo o método ya no está disponible. Empieza de nuevo desde el menú."
    try:
        archivo = await bot.get_file(file_id)
        foto = bytes(await archivo.download_as_bytearray())
    except TelegramError as e:
        log.error("No pude descargar la foto de %s: %s", user.id, e)
        return "No pude recibir la foto. Envíala de nuevo, por favor."
    tipo = "renovacion" if db.membresia_vigente(db.membresia(user.id, g["chat_id"])) else "ingreso"
    pago_id = db.crear_pago(
        user, file_id, foto, g["chat_id"], tipo, p["meses"], p["dias"], m["clave"], p["precio"], m["moneda"]
    )
    db.borrar_estado(user.id)
    log.info(
        "Comprobante %s de %s (%s): %s, %s meses, %s %s",
        pago_id, user.full_name, user.id, g["clave"], p["meses"], p["precio"], m["moneda"],
    )
    return (
        "Comprobante recibido, en revisión.\n"
        f"{esc(g['nombre'])} · {nombre_plan(p['meses'])} · {fmt_monto(p['precio'], m['moneda'])}\n\n"
        "Un administrador lo revisará y te avisaré aquí mismo."
    )


async def foto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    est = db.leer_estado(user.id)
    if not est or est["paso"] != "esperando_foto":
        return await responder(
            update.message,
            (
                "Para enviar un comprobante, primero elige el grupo, el plan y el método de pago.",
                teclado([[("Enviar comprobante", "ec")], BTN_MENU]),
            ),
        )
    file_id = update.message.photo[-1].file_id
    pendiente = db.pago_pendiente(user.id, est["chat_id"])
    if pendiente:
        db.guardar_estado(
            user.id, "confirmar_reemplazo", est["chat_id"], est["meses"], est["metodo"], file_id
        )
        g = db.grupo(est["chat_id"])
        nombre = esc(g["nombre"]) if g else "ese grupo"
        return await responder(
            update.message,
            (
                f"Ya tienes un comprobante en revisión para {nombre}. "
                "¿Quieres reemplazarlo por este?",
                teclado([[("Sí, reemplazar", "rz"), ("No, cancelar", "rzn")]]),
            ),
        )
    texto = await guardar_comprobante(context.bot, user, est, file_id)
    await responder(update.message, (texto, teclado([BTN_MENU])))


async def otro_mensaje(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Texto, stickers, archivos, etc."""
    user = update.effective_user
    est = db.leer_estado(user.id)
    if est and est["paso"] == "esperando_foto":
        if update.message.document:
            texto = "Envíame el comprobante como <b>foto</b>, no como archivo. Los PDF no se aceptan."
        else:
            texto = "Estoy esperando la <b>foto</b> del comprobante. Envíala aquí mismo."
        return await responder(update.message, (texto, teclado([[("Cancelar", "m")]])))
    await responder(update.message, pantalla_menu(user.first_name))


# ---------- Notificaciones del bot de administración ----------
async def enviar_notificaciones(context: ContextTypes.DEFAULT_TYPE):
    for n in db.notificaciones_pendientes():
        filas = db.leer_botones(n["botones"])
        try:
            await context.bot.send_message(
                n["user_id"],
                n["texto"],
                parse_mode=ParseMode.HTML,
                reply_markup=teclado(filas) if filas else None,
                disable_web_page_preview=True,
            )
            db.marcar_notificacion(n["id"], "enviada")
        except RetryAfter:
            return  # Telegram pide esperar: se reintenta en la próxima revisión
        except Forbidden:
            db.marcar_notificacion(n["id"], "fallida", "el usuario bloqueó el bot o nunca lo inició")
        except BadRequest as e:
            db.marcar_notificacion(n["id"], "fallida", str(e)[:300])
        except TelegramError as e:
            log.warning("No pude enviar la notificación %s, reintento luego: %s", n["id"], e)
            return


# ---------- Arranque ----------
async def post_init(app: Application):
    try:
        await app.bot.set_my_commands([BotCommand("start", "Abrir el menú")])
    except TelegramError as e:
        log.warning("No pude publicar el menú de comandos: %s", e)


async def error_handler(update, context: ContextTypes.DEFAULT_TYPE):
    log.error("Error: %s", context.error, exc_info=context.error)


def main():
    db.conectar(DATABASE_URL)
    db.init_db(GRUPOS_ENV)
    if not db.grupos_activos():
        log.warning("No hay grupos en el catálogo. Revisa la variable GRUPOS.")

    app = Application.builder().token(TOKEN).post_init(post_init).build()
    privado = filters.ChatType.PRIVATE
    app.add_handler(CommandHandler("start", start, filters=privado))
    app.add_handler(CallbackQueryHandler(boton_reemplazo, pattern=r"^rzn?$"))
    app.add_handler(CallbackQueryHandler(boton))
    app.add_handler(MessageHandler(privado & filters.PHOTO, foto))
    app.add_handler(MessageHandler(privado & ~filters.COMMAND, otro_mensaje))
    app.add_error_handler(error_handler)
    app.job_queue.run_repeating(enviar_notificaciones, interval=REVISION_NOTIFICACIONES, first=5)

    log.info("Bot de atención en marcha...")
    app.run_polling(allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    main()
