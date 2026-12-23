"""Festivos nacionales calculados para cualquier año. No hay que bajar una lista cada enero.

    motor.politica("clientes", horario="lun-sab 8:00-18:00", festivos=es_festivo)              # Colombia
    motor.politica("chile", horario="lun-vie 9:00-18:00", zona="America/Santiago", festivos=es_festivo_en("CL"))

Se calculan con la ley que rige hoy, así que un año viejo puede salir con un festivo que todavía no existía. Quedan
por fuera los que no se pueden saber de antes: elecciones, días decretados y festivos de una sola región.
"""
from datetime import date, datetime, timedelta
from functools import lru_cache
from math import cos, radians

FIJOS = ((1, 1), (5, 1), (7, 20), (8, 7), (12, 8), (12, 25))
AL_LUNES = ((1, 6), (3, 19), (6, 29), (8, 15), (10, 12), (11, 1), (11, 11))
DESDE_2026 = (7, 9)  # Virgen de Chiquinquirá, Ley 2578 de 2026; también corre al lunes
DESDE_PASCUA = (-3, -2, 43, 64, 71)  # Jueves y Viernes Santo, Ascensión, Corpus Christi, Sagrado Corazón


def pascua(ano):
    """El Domingo de Resurrección, con el cálculo gregoriano anónimo."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    j = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * j) // 451
    mes, dia = divmod(h + j - 7 * m + 114, 31)
    return date(ano, mes, dia + 1)


@lru_cache(maxsize=64)
def festivos(ano):
    """Colombia, leyes 51 de 1983 y 2578 de 2026. Las fechas festivas de ese año, en orden."""
    corren = AL_LUNES + ((DESDE_2026,) if ano >= 2026 else ())
    lunes = [d + timedelta(days=-d.weekday() % 7) for d in (date(ano, m, d) for m, d in corren)]
    p = pascua(ano)
    return tuple(sorted({*(date(ano, m, d) for m, d in FIJOS), *lunes, *(p + timedelta(days=n) for n in DESDE_PASCUA)}))


def es_festivo(dia):
    return dia in festivos(dia.year)


def _lunes(ano, mes, cual):
    """El primer lunes del mes, el segundo, el tercero..."""
    return date(ano, mes, 1) + timedelta(days=-date(ano, mes, 1).weekday() % 7 + 7 * (cual - 1))


@lru_cache(maxsize=64)
def mexico(ano):
    """Descanso obligatorio, artículo 74 de la Ley Federal del Trabajo. El cambio de gobierno pasó al 1 de octubre en 2024."""
    dias = {date(ano, 1, 1), _lunes(ano, 2, 1), _lunes(ano, 3, 3), date(ano, 5, 1), date(ano, 9, 16), _lunes(ano, 11, 3), date(ano, 12, 25)}
    if ano >= 2024 and (ano - 2024) % 6 == 0:
        dias.add(date(ano, 10, 1))
    return tuple(sorted(dias))


PERU = ((1, 1), (5, 1), (6, 7), (6, 29), (7, 23), (7, 28), (7, 29), (8, 6), (8, 30), (10, 8), (11, 1), (12, 8), (12, 9), (12, 25))


@lru_cache(maxsize=64)
def peru(ano):
    """Decreto Legislativo 713 y las leyes que le sumaron el 7 de junio, el 23 de julio, el 6 de agosto y el 9 de diciembre."""
    return tuple(sorted({*(date(ano, m, d) for m, d in PERU), *(pascua(ano) + timedelta(days=n) for n in (-3, -2))}))


CHILE = ((1, 1), (5, 1), (5, 21), (7, 16), (8, 15), (9, 18), (9, 19), (11, 1), (12, 8), (12, 25))


def _solsticio_de_junio(ano):
    """El día del solsticio en la hora de Chile (UTC-4). Meeus, Astronomical Algorithms, capítulo 27, con sus 24 correcciones."""
    y = (ano - 2000) / 1000
    j = 2451716.56767 + 365241.62603 * y + 0.00325 * y**2 + 0.00888 * y**3 - 0.00030 * y**4
    t = (j - 2451545) / 36525
    w = radians(35999.373 * t - 2.47)
    s = sum(a * cos(radians(b + c * t)) for a, b, c in _CORRECCIONES)
    j += 0.00001 * s / (1 + 0.0334 * cos(w) + 0.0007 * cos(2 * w))
    return (datetime(2000, 1, 1, 12) + timedelta(days=j - 2451545, seconds=-70, hours=-4)).date()  # 70 s entre hora terrestre y civil


_CORRECCIONES = (
    (485, 324.96, 1934.136), (203, 337.23, 32964.467), (199, 342.08, 20.186), (182, 27.85, 445267.112), (156, 73.14, 45036.886),
    (136, 171.52, 22518.443), (77, 222.54, 65928.934), (74, 296.72, 3034.906), (70, 243.58, 9037.513), (58, 119.81, 33718.147),
    (52, 297.17, 150.678), (50, 21.02, 2281.226), (45, 247.54, 29929.562), (44, 325.15, 31555.956), (29, 60.93, 4443.417),
    (18, 155.12, 67555.328), (17, 288.79, 4562.452), (16, 198.04, 62894.029), (14, 199.76, 31436.921), (12, 95.39, 14577.848),
    (12, 287.11, 31931.756), (12, 320.81, 34777.259), (9, 227.73, 1222.114), (8, 15.45, 16859.074))


@lru_cache(maxsize=64)
def chile(ano):
    """Leyes 2.977, 19.668 (traslados al lunes), 20.148, 20.215, 20.299, 20.983 y 21.357."""
    p = pascua(ano)
    dias = {*(date(ano, m, d) for m, d in CHILE), p - timedelta(days=2), p - timedelta(days=1), _solsticio_de_junio(ano)}
    for d in (date(ano, 6, 29), date(ano, 10, 12)):  # martes a jueves pasa al lunes de esa semana; viernes, al lunes siguiente
        dias.add(d + timedelta(days={1: -1, 2: -2, 3: -3, 4: 3}.get(d.weekday(), 0)))
    evangelicas = date(ano, 10, 31)  # martes pasa al viernes anterior; miércoles, al viernes de esa semana
    dias.add(evangelicas + timedelta(days={1: -4, 2: 2}.get(evangelicas.weekday(), 0)))
    if date(ano, 1, 2).weekday() == 0:
        dias.add(date(ano, 1, 2))
    if date(ano, 9, 17).weekday() in (0, 4):
        dias.add(date(ano, 9, 17))
    if date(ano, 9, 20).weekday() == 4:
        dias.add(date(ano, 9, 20))
    return tuple(sorted(dias))


PAISES = {"CO": festivos, "MX": mexico, "PE": peru, "CL": chile}


def es_festivo_en(pais):
    """La función que pide `festivos=` en una política: `es_festivo_en("MX")`."""
    try:
        del_ano = PAISES[pais.upper()]
    except KeyError:
        raise ValueError(f"no tengo los festivos de {pais!r}; están {', '.join(sorted(PAISES))}") from None
    return lambda dia: dia in del_ano(dia.year)
