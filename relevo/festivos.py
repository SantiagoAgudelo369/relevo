"""Los festivos de Colombia, calculados para cualquier año (leyes 51 de 1983 y 2578 de 2026). No hay que bajar una lista cada enero.

    motor.politica("clientes", horario="lun-sab 8:00-18:00", festivos=es_festivo)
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
