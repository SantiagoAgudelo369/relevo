"""Agrupa las fallas iguales. Mil errores del mismo sitio son una sola falla que ocurrió mil veces."""
import hashlib
import re

_CAMBIA = [
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<uuid>"),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?"), "<fecha>"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "<correo>"),
    (re.compile(r"https?://\S+"), "<enlace>"),
    (re.compile(r"\b(?=[0-9a-z]*\d)[0-9a-f]{12,}\b", re.I), "<id>"),
    (re.compile(r"\d+([.,]\d+)*"), "<n>"),
]


def normal(mensaje):
    """El mensaje sin lo que cambia de un caso a otro."""
    for rx, por in _CAMBIA:
        mensaje = rx.sub(por, mensaje)
    return re.sub(r"\s+", " ", mensaje).strip()[:300]


def huella_de(flujo, paso, tipo, mensaje):
    return hashlib.sha256("\x1f".join((flujo, paso or "", tipo, normal(mensaje))).encode()).hexdigest()[:12]
