"""Errores que el motor entiende. Todo lo demás se trata como una falla que vale la pena reintentar."""


class RelevoError(Exception):
    """Base de los errores de Relevo."""


class Permanente(RelevoError):
    """No sirve reintentar: el dato está mal, falta un permiso o el recurso no existe."""


class Reintentar(RelevoError):
    """El otro lado pidió esperar. `en` son los segundos que hay que esperar (por ejemplo, el Retry-After de un 429)."""

    def __init__(self, mensaje="", en=None):
        super().__init__(mensaje or "reintentar más tarde")
        self.en = en


class PasoFallido(RelevoError):
    """Un paso agotó sus intentos. Se puede atrapar dentro del flujo para tomar otro camino."""

    def __init__(self, paso, tipo, mensaje, intentos):
        super().__init__(f"«{paso}» falló después de {intentos} {'intento' if intentos == 1 else 'intentos'}: {tipo}: {mensaje}")
        self.paso, self.tipo, self.mensaje, self.intentos = paso, tipo, mensaje, intentos


class TiempoAgotado(RelevoError):
    """El paso se demoró más que su límite."""


class NoDeterminista(RelevoError):
    """El código del flujo cambió mientras una ejecución iba por la mitad, y lo guardado ya no coincide con lo que pide."""


class PerdioElTurno(RelevoError):
    """Otro obrero tomó esta ejecución. El que llega tarde no puede escribir."""


class NoExiste(RelevoError):
    """No hay un flujo, una ejecución o una aprobación con ese nombre."""


class Suspender(BaseException):
    """Interna: el flujo se detiene aquí y se retoma después. Hereda de BaseException para que un `except Exception` no la atrape."""

    def __init__(self, estado, despertar=None):
        super().__init__(estado)
        self.estado, self.despertar = estado, despertar


class Incierto(RelevoError):
    """Se mandó algo y no se sabe si llegó. El paso queda en duda: repetirlo a ciegas podría duplicar un envío."""
