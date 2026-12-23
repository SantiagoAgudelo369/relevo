"""Festivos nacionales calculados para cualquier año. No hay que bajar una lista cada enero.

    motor.politica("clientes", horario="lun-sab 8:00-18:00", festivos=es_festivo)              # Colombia
    motor.politica("mexico", horario="lun-vie 9:00-18:00", zona="America/Mexico_City", festivos=es_festivo_en("MX"))

Se calculan con la ley que rige hoy, así que un año viejo puede salir con un festivo que todavía no existía. Quedan
por fuera los que no se pueden saber de antes: elecciones, días decretados y festivos de una sola región.
"""
from datetime import date, timedelta
from functools import lru_cache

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


PAISES = {"CO": festivos, "MX": mexico, "PE": peru}


def es_festivo_en(pais):
    """La función que pide `festivos=` en una política: `es_festivo_en("MX")`."""
    try:
        del_ano = PAISES[pais.upper()]
    except KeyError:
        raise ValueError(f"no tengo los festivos de {pais!r}; están {', '.join(sorted(PAISES))}") from None
    return lambda dia: dia in del_ano(dia.year)
