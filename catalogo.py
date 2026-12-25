"""Catálogo inicial: grupos, precios y métodos de pago.

Estos valores se copian a la base de datos SOLO la primera vez (si la fila no
existe). Después, para cambiar un precio, un beneficio o un número de cuenta,
se edita directamente la tabla en Railway; no hace falta tocar el código.
"""

# Clave interna -> datos del grupo. El chat_id se toma de la tabla `canales`
# del bot de administración usando el alias que indica la variable GRUPOS.
GRUPOS = {
    "vip": {
        "nombre": "Bandidas VIP",
        "orden": 1,
        "nivel": "vip",
        "beneficios": [
            "🫦 Contenido exclusivo.",
            "🤫 Vídeos completos en HD.",
            "🛍 Contenido nuevo TODOS LOS DÍAS.",
        ],
    },
    "comuna": {
        "nombre": "La Comuna Secreta",
        "orden": 2,
        "nivel": "estandar",
        "beneficios": [
            "🫦 Contenido exclusivo.",
            "🤫 Packs, filtrados, lives.",
            "🛍 Contenido nuevo TODAS las semanas.",
        ],
    },
    "venecas": {
        "nombre": "BANDIDAS VENECAS - VIP",
        "orden": 3,
        "nivel": "estandar",
        "beneficios": [
            "🫦 Contenido exclusivo.",
            "🤫 Vídeos completos en HD.",
            "🛍 Contenido nuevo TODAS las semanas.",
        ],
    },
}

# Planes: meses -> días de membresía
PLANES = {1: 30, 2: 60, 3: 90, 6: 182}

# Precios por nivel, moneda y meses (descuento de 10 %, 20 % y 30 %).
PRECIOS = {
    "vip": {
        "COP": {1: 30000, 2: 54000, 3: 72000, 6: 126000},
        "USD": {1: 10, 2: 18, 3: 24, 6: 42},
        "USDT": {1: 10, 2: 18, 3: 24, 6: 42},
        "MXN": {1: 190, 2: 342, 3: 456, 6: 798},
        "PEN": {1: 30, 2: 54, 3: 72, 6: 126},
    },
    "estandar": {
        "COP": {1: 15000, 2: 27000, 3: 36000, 6: 63000},
        "USD": {1: 5, 2: 9, 3: 12, 6: 21},
        "USDT": {1: 5, 2: 9, 3: 12, 6: 21},
        "MXN": {1: 120, 2: 216, 3: 288, 6: 504},
        "PEN": {1: 15, 2: 27, 3: 36, 6: 63},
    },
}

# Métodos de pago. `datos` admite HTML de Telegram (<b>, <code>).
METODOS = [
    {
        "clave": "nequi",
        "nombre": "Nequi",
        "moneda": "COP",
        "datos": "<b>Nequi</b>\nNúmero: <code>3102503947</code>",
    },
    {
        "clave": "breb",
        "nombre": "Llave Bre-B",
        "moneda": "COP",
        "datos": "<b>Llave Bre-B</b>\nLlave: <code>@3102503947</code>",
    },
    {
        "clave": "plin",
        "nombre": "Plin (Perú)",
        "moneda": "PEN",
        "datos": "<b>Plin (Perú)</b>\nNúmero: <code>990455526</code>\nSolo recibe por Plin.",
    },
    {
        "clave": "mexico",
        "nombre": "Transferencia México",
        "moneda": "MXN",
        "datos": (
            "<b>Transferencia México</b>\n"
            "CLABE: <code>722969010589430788</code>\n"
            "Beneficiario: <code>Adrian Alberto Casas Corona</code>\n"
            "Institución: Mercado Pago W\n"
            "Concepto de pago: Servicios"
        ),
    },
    {
        "clave": "paypal",
        "nombre": "PayPal",
        "moneda": "USD",
        "datos": "<b>PayPal</b>\nCorreo: <code>llalium1992@gmail.com</code>",
    },
    {
        "clave": "zelle",
        "nombre": "Zelle",
        "moneda": "USD",
        "datos": (
            "<b>Zelle</b>\n"
            "Correo: <code>peterbrito05@gmail.com</code>\n"
            "o teléfono: <code>832-684-3995</code>\n"
            "Depositar en Adv Plus Banking - 5092"
        ),
    },
    {
        "clave": "binance",
        "nombre": "Binance",
        "moneda": "USDT",
        "datos": "<b>Binance</b>\nBinance ID: <code>879101095</code>",
    },
]
