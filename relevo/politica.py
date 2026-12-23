"""Cuándo y cuánto puede salir hacia afuera."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .tiempo import Horario


@dataclass
class Politica:
    """Se le pone a los pasos que tocan el mundo (mensajes, cobros, cambios en un CRM).

    horario     "lun-sab 8:00-18:00": fuera de esa ventana el paso espera, sin perderse
    tope_dia    cuántos salen por día; el siguiente espera a la medianoche de la zona
    por_minuto  ritmo máximo, repartido entre todos los obreros
    """
    nombre: str
    horario: str = None
    zona: str = "America/Bogota"
    festivos: object = ()
    tope_dia: int = None
    por_minuto: int = None

    def __post_init__(self):
        self._h = Horario(self.horario, self.zona, self.festivos) if self.horario else None

    def cuando(self, almacen, ahora):
        """Aparta un cupo y devuelve None, o el momento en que hay que volver a intentar."""
        if self._h:
            abre = self._h.siguiente(ahora)
            if abre > ahora:
                return abre
        z = ZoneInfo(self.zona)
        cupos = []
        if self.tope_dia is not None:
            hoy = datetime.fromtimestamp(ahora, z)
            manana = (hoy.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).timestamp()
            cupos.append((f"{self.nombre}:dia:{hoy:%Y-%m-%d}", self.tope_dia, manana))
        if self.por_minuto is not None:
            ventana = int(ahora // 60)
            cupos.append((f"{self.nombre}:min:{ventana}", self.por_minuto, (ventana + 1) * 60))
        libre = almacen.apartar_cupos(cupos)
        if libre is None:
            return None
        return self._h.siguiente(libre) if self._h else libre
