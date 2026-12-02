"""Motor de categorización automática de gastos e ingresos para transactions-service."""

from __future__ import annotations

import re
import unicodedata

CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Alimentación": [
        "supermercado", "super", "mercado", "restaurante", "cafe", "cafeteria", "starbucks",
        "pizza", "hamburguesa", "sushi", "panaderia", "almuerzo", "cena", "desayuno",
        "comida", "rappi", "uber eats", "pedidosya", "didi food", "grocery", "carne",
        "frutas", "verduras", "tacos", "helado", "bar", "cerveza", "bakery",
    ],
    "Transporte": [
        "uber", "didi", "cabify", "taxi", "gasolina", "combustible", "nafta", "metro",
        "autobus", "bus", "tren", "boleto", "peaje", "estacionamiento", "parking",
        "vuelo", "avion", "aerolinea", "mecanico", "llantas", "bici", "transporte",
    ],
    "Vivienda": [
        "alquiler", "renta", "hipoteca", "arriendo", "condominio", "expensas",
        "mantenimiento hogar", "muebles", "ferreteria", "hogar", "casa", "departamento",
    ],
    "Servicios": [
        "luz", "electricidad", "agua", "gas", "internet", "wifi", "fibra", "telefono",
        "celular", "movil", "plan", "recarga", "seguro", "banco", "comision", "impuesto",
    ],
    "Entretenimiento": [
        "netflix", "spotify", "disney", "hbo", "max", "prime video", "youtube", "cine",
        "teatro", "concierto", "juego", "steam", "playstation", "xbox", "nintendo",
        "suscripcion", "evento", "fiesta", "viaje", "hotel", "airbnb",
    ],
    "Salud": [
        "farmacia", "medicina", "medicamento", "medico", "doctor", "clinica", "hospital",
        "dentista", "odontologo", "optica", "lentes", "gimnasio", "gym", "terapia",
        "psicologo", "laboratorio", "analisis", "salud",
    ],
    "Compras": [
        "amazon", "mercadolibre", "ropa", "zapatos", "tenis", "zapatillas", "camisa",
        "pantalon", "tienda", "mall", "centro comercial", "electronica", "celular nuevo",
        "regalo", "perfume", "cosmeticos", "shein", "zara",
    ],
    "Educación": [
        "curso", "udemy", "coursera", "platzi", "libro", "libros", "universidad",
        "colegio", "matricula", "taller", "certificacion", "idioma", "ingles", "clase",
    ],
}

INCOME_KEYWORDS: dict[str, list[str]] = {
    "Salario": ["salario", "sueldo", "nomina", "quincena", "pago mensual", "aguinaldo", "bono"],
    "Freelance": ["freelance", "cliente", "proyecto", "consultoria", "factura", "honorarios"],
    "Inversiones": ["dividendo", "interes", "rendimiento", "acciones", "cripto", "plazo fijo", "etf"],
}


def normalize_text(text: str) -> str:
    """Normaliza texto en minúsculas sin acentos ni espacios redundantes."""
    normalized = unicodedata.normalize("NFD", text.lower())
    without_accents = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", without_accents).strip()


def auto_categorize(description: str, tx_type: str = "expense") -> tuple[str, str | None]:
    """Determina la categoría más específica para una descripción dada."""
    norm = normalize_text(description)
    mapping = INCOME_KEYWORDS if tx_type == "income" else CATEGORY_KEYWORDS
    default_cat = "Otros Ingresos" if tx_type == "income" else "Otros"

    if not norm:
        return default_cat, None

    # Preferir coincidencias más largas primero (p. ej. "uber eats" antes que "uber").
    candidates: list[tuple[int, str, str]] = []
    for category, keywords in mapping.items():
        for kw in keywords:
            if kw in norm:
                candidates.append((len(kw), category, kw))

    if candidates:
        candidates.sort(key=lambda item: item[0], reverse=True)
        _, best_category, matched_kw = candidates[0]
        return best_category, matched_kw

    return default_cat, None
