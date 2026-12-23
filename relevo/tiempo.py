"""Duraciones, relojes, horarios y cron con zona horaria."""
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

_UNIDAD = {"ms": 0.001, "s": 1, "seg": 1, "m": 60, "min": 60, "h": 3600, "d": 86400, "sem": 604800}
_TROZO = re.compile(r"(\d+(?:[.,]\d+)?)\s*(ms|seg|sem|min|s|m|h|d)")
DIAS = {n: i for i, par in enumerate([("lun", "mon"), ("mar", "tue"), ("mie", "wed"), ("jue", "thu"), ("vie", "fri"), ("sab", "sat"), ("dom", "sun")]) for n in par}
MESES = {n: i + 1 for i, par in enumerate([("ene", "jan"), ("feb",), ("mar",), ("abr", "apr"), ("may",), ("jun",), ("jul",), ("ago", "aug"), ("sep",), ("oct",), ("nov",), ("dic", "dec")]) for n in par}


def duracion(x):
    """Segundos a partir de 90, "2h30m", "3 d", "500ms" o un timedelta."""
    if isinstance(x, timedelta):
        x = x.total_seconds()
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        if x < 0:
            raise ValueError("una duración no puede ser negativa")
        return float(x)
    t = str(x).strip().lower()
    partes = _TROZO.findall(t)
    if not partes or _TROZO.sub("", t).strip():
        raise ValueError(f"no entiendo la duración {x!r}; usa algo como '45s', '2h30m' o '3d'")
    return sum(float(n.replace(",", ".")) * _UNIDAD[u] for n, u in partes)


class Reloj:
    """La hora de verdad."""

    def ahora(self):
        return time.time()


class RelojFalso(Reloj):
    """Un reloj que solo avanza cuando se le pide. Con él, dormir tres días tarda milisegundos en las pruebas."""

    def __init__(self, inicio="2026-01-05T09:00:00-05:00"):
        self._t = datetime.fromisoformat(inicio).timestamp() if isinstance(inicio, str) else float(inicio)

    def ahora(self):
        return self._t

    def avanzar(self, d):
        self._t += duracion(d)
        return self._t

    def ir_a(self, t):
        self._t = max(self._t, t)
        return self._t


def _campo(texto, desde, hasta, nombres=None):
    nombres = nombres or {}
    out = set()
    for trozo in texto.lower().split(","):
        rango, _, salto = trozo.partition("/")
        paso = int(salto) if salto else 1
        if paso < 1:
            raise ValueError(f"el salto de {trozo!r} tiene que ser 1 o más")
        if rango in ("*", ""):
            a, b = desde, hasta
        else:
            a, _, b = rango.partition("-")
            a = nombres[a] if a in nombres else int(a)
            b = (nombres[b] if b in nombres else int(b)) if b else (hasta if salto else a)
        if not (desde <= a <= hasta and desde <= b <= hasta):
            raise ValueError(f"{trozo!r} está fuera del rango {desde}-{hasta}")
        out.update(range(a, b + 1, paso) if a <= b else [*range(a, hasta + 1, paso), *range(desde, b + 1, paso)])
    return out


@dataclass
class Cron:
    """Cron de cinco campos con zona horaria.

    Una hora que no existe por el cambio de horario se salta, y una que ocurre dos veces corre una sola vez.
    """
    texto: str
    zona: str = "America/Bogota"
    _c: tuple = field(init=False, repr=False, default=())

    ALIAS = {"@cada_hora": "0 * * * *", "@diario": "0 0 * * *", "@semanal": "0 0 * * lun", "@mensual": "0 0 1 * *"}

    def __post_init__(self):
        p = self.ALIAS.get(self.texto, self.texto).split()
        if len(p) != 5:
            raise ValueError(f"un cron lleva cinco campos y {self.texto!r} trae {len(p)}")
        # En cron el domingo es 0 (o 7); aquí se convierte a lunes = 0.
        dias = {str(k): v for k, v in DIAS.items()}
        semana = {(d - 1) % 7 for d in _campo(p[4], 0, 7, {k: (v + 1) % 7 for k, v in dias.items()})}
        self._c = (_campo(p[0], 0, 59), _campo(p[1], 0, 23), _campo(p[2], 1, 31), _campo(p[3], 1, 12, MESES), semana, p[2] != "*", p[4] != "*")
        self._z = ZoneInfo(self.zona)

    def _dia_vale(self, d):
        _, _, dias, meses, semana, hay_dia, hay_semana = self._c
        if d.month not in meses:
            return False
        a, b = d.day in dias, d.weekday() in semana
        return (a or b) if hay_dia and hay_semana else (a and b)

    def siguiente(self, desde):
        """El próximo momento (epoch) después de `desde` (epoch)."""
        local = datetime.fromtimestamp(desde, self._z).replace(tzinfo=None, second=0, microsecond=0) + timedelta(minutes=1)
        minutos, horas = sorted(self._c[0]), sorted(self._c[1])
        dia = local.date()
        for _ in range(366 * 8):
            if self._dia_vale(dia):
                for h in horas:
                    for m in minutos:
                        t = datetime(dia.year, dia.month, dia.day, h, m)
                        if t < local:
                            continue
                        real = t.replace(tzinfo=self._z)
                        e = real.timestamp()
                        if e > desde and datetime.fromtimestamp(e, self._z).replace(tzinfo=None) == t:
                            return e
            dia += timedelta(days=1)
        raise ValueError(f"el cron {self.texto!r} no ocurre en los próximos ocho años")


@dataclass
class Horario:
    """Ventana permitida: Horario("lun-sab 8:00-18:00, dom 9:00-12:00", festivos={date(2026, 12, 25)})."""
    texto: str
    zona: str = "America/Bogota"
    festivos: object = ()

    def __post_init__(self):
        self._z = ZoneInfo(self.zona)
        self._v = {i: [] for i in range(7)}
        if not callable(self.festivos):  # una fecha mal escrita se dice aquí, y no el día en que el robot escribe en Navidad
            self.festivos = frozenset(d if isinstance(d, date) else date.fromisoformat(d) for d in self.festivos)
        for trozo in self.texto.lower().replace("á", "a").replace("é", "e").split(","):
            m = re.fullmatch(r"\s*([a-z]{3})(?:-([a-z]{3}))?\s+(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})\s*", trozo)
            if not m or m[1] not in DIAS or (m[2] and m[2] not in DIAS):
                raise ValueError(f"no entiendo el horario {trozo.strip()!r}; usa 'lun-vie 8:00-18:00'")
            a, b = int(m[3]) * 60 + int(m[4]), int(m[5]) * 60 + int(m[6])
            if not 0 <= a < b <= 1440:
                raise ValueError(f"la ventana {trozo.strip()!r} empieza después de que termina")
            i, f = DIAS[m[1]], DIAS[m[2]] if m[2] else DIAS[m[1]]
            for d in range(i, (f if f >= i else f + 7) + 1):
                self._v[d % 7].append((a, b))

    def _cerrado(self, d: date):
        return self.festivos(d) if callable(self.festivos) else d in self.festivos

    def siguiente(self, t):
        """`t` si está dentro de la ventana; si no, el momento en que abre."""
        ahora = datetime.fromtimestamp(t, self._z)
        for k in range(400):
            dia = ahora.date() + timedelta(days=k)
            if self._cerrado(dia):
                continue
            for a, b in sorted(self._v[dia.weekday()]):
                medianoche = datetime(dia.year, dia.month, dia.day, tzinfo=self._z)
                ini = medianoche.replace(hour=a // 60, minute=a % 60).timestamp()
                fin = (medianoche.replace(hour=b // 60, minute=b % 60) if b < 1440 else medianoche + timedelta(days=1)).timestamp()
                if t < fin:
                    return max(t, ini)
        raise ValueError("el horario no abre en más de un año")


def iso(t, zona=None):
    if t is None:
        return None
    return datetime.fromtimestamp(t, ZoneInfo(zona) if zona else timezone.utc).isoformat(timespec="milliseconds")
