"""Los festivos de Colombia, calculados para cualquier año (Ley 51 de 1983). No hay que bajar una lista cada enero.

    motor.politica("clientes", horario="lun-sab 8:00-18:00", festivos=es_festivo)
"""
from datetime import date, timedelta
from functools import lru_cache

FIJOS = ((1, 1), (5, 1), (7, 20), (8, 7), (12, 8), (12, 25))
AL_LUNES = ((1, 6), (3, 19), (6, 29), (8, 15), (10, 12), (11, 1), (11, 11))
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
    """Las fechas festivas de ese año, en orden."""
    lunes = [d + timedelta(days=-d.weekday() % 7) for d in (date(ano, m, d) for m, d in AL_LUNES)]
    p = pascua(ano)
    return tuple(sorted({*(date(ano, m, d) for m, d in FIJOS), *lunes, *(p + timedelta(days=n) for n in DESDE_PASCUA)}))


def es_festivo(dia):
    return dia in festivos(dia.year)
