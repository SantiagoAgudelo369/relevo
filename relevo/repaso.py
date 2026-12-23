"""Prueba el código nuevo contra las ejecuciones que ya existen, sin correr un solo paso."""
from .almacen import TERMINALES
from .errores import NoDeterminista, PasoFallido, Suspender
from .motor import Contexto

MALOS = ("cambió", "sin código", "se cae")


class _Repaso(Contexto):
    """Lee el diario y nada más: donde se acaba lo guardado, se detiene."""

    def __init__(self, *a, raiz=None, **k):
        super().__init__(*a, raiz=raiz, **k)
        self._cambios = raiz._cambios if raiz else []

    def _previo(self, ruta, tipo, nombre):
        try:
            f = super()._previo(ruta, tipo, nombre)
        except NoDeterminista as x:
            self._cambios.append(str(x))  # el flujo podría atraparla, y en un paralelo la tapa otra rama que siga esperando
            raise
        if not f or (tipo != "paralelo" and f["estado"] not in ("hecho", "ensayo", "fallo")):
            raise Suspender("dormida")
        return f

    def _anotar(self, *a, **campos):
        raise Suspender("dormida")

    def etiquetar(self, **etiquetas):
        pass


def _repasar_una(motor, almacen, id_):
    e = almacen.ejecucion(id_)
    f = motor.flujos.get(e["flujo"], {}).get(e["version"])
    if f is None:
        return e, "sin código", f"el código nuevo no trae la versión {e['version']} de {e['flujo']}"
    ctx = _Repaso(motor, e, None, almacen.leer_diario(id_))
    try:
        f.fn(ctx, e["entrada"])
        ctx._sin_sobrantes()
        fin = ("igual", "")
    except Suspender:
        fin = ("sigue", "")
    except NoDeterminista as x:
        fin = ("cambió", str(x))
    except PasoFallido:
        fin = ("igual", "")
    except Exception as x:  # noqa: BLE001  lo que se escape del flujo es justo lo que se busca
        error = f"{type(x).__name__}: {x}"
        fin = ("igual", "") if error == e["error"] else ("se cae", error)
    return (e, "cambió", ctx._cambios[0]) if ctx._cambios else (e, *fin)


def repasar(motor, almacen=None, terminadas=0):
    """Vuelve a pasar cada ejecución viva por el código de `motor` usando lo que ya quedó guardado.

    No corre pasos, no escribe en la base y no manda nada. Devuelve una lista de diccionarios con id, flujo, version, estado, resultado y detalle:

    igual        llegó al mismo final
    sigue        coincide hasta donde iba, y de ahí en adelante corre lo nuevo
    cambió       el código pide algo distinto de lo guardado: esa ejecución quedaría fallida
    sin código   falta la versión con la que empezó
    se cae       el flujo lanza un error que antes no lanzaba

    `terminadas` suma las últimas N que ya acabaron, para probar con más casos.
    """
    alm, marcas = almacen or motor.almacen, ",".join("?" * len(TERMINALES))
    ids = alm.todos(f"SELECT id FROM ejecuciones WHERE estado NOT IN ({marcas}) ORDER BY id", *TERMINALES)
    if terminadas:
        ids += alm.todos(f"SELECT id FROM ejecuciones WHERE estado IN ({marcas}) ORDER BY id DESC LIMIT ?", *TERMINALES, terminadas)
    salida = []
    for i in ids:
        e, resultado, detalle = _repasar_una(motor, alm, i["id"])
        salida.append({"id": e["id"], "flujo": e["flujo"], "version": e["version"], "estado": e["estado"], "resultado": resultado, "detalle": detalle})
    return salida
