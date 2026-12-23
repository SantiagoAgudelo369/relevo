"""Relevo: automatizaciones que retoman donde iban."""
from .errores import Incierto, NoDeterminista, NoExiste, PasoFallido, Permanente, Reintentar, RelevoError, TiempoAgotado
from .motor import Contexto, Motor, Respuesta, clave_actual, intento_actual
from .obrero import Obrero
from .politica import Politica
from .tiempo import Cron, Horario, Reloj, RelojFalso, duracion

__version__ = "0.3.1"
__all__ = ["Contexto", "Cron", "Horario", "Incierto", "Motor", "NoDeterminista", "NoExiste", "Obrero", "PasoFallido", "Permanente", "Politica", "Reintentar", "Reloj",
           "RelojFalso", "RelevoError", "Respuesta", "TiempoAgotado", "clave_actual", "duracion", "intento_actual"]
