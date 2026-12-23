"""relevo correr mis_flujos.py · relevo ver · relevo fallas · relevo reintentar <id>"""
import argparse
import importlib.util
import json
import logging
import os
import sys
import time
from pathlib import Path

from . import __version__
from .almacen import Almacen
from .errores import RelevoError
from .motor import Motor
from .obrero import Obrero
from .tiempo import duracion, iso


def cargar(ruta):
    """Importa el archivo y devuelve el Motor que haya adentro."""
    ruta = Path(ruta).resolve()
    if not ruta.is_file():
        raise SystemExit(f"no existe {ruta}")
    sys.path.insert(0, str(ruta.parent))
    spec = importlib.util.spec_from_file_location(ruta.stem, ruta)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[ruta.stem] = mod
    spec.loader.exec_module(mod)
    motores = [v for v in vars(mod).values() if isinstance(v, Motor)]
    if len(motores) != 1:
        raise SystemExit(f"{ruta.name} debe tener un solo Motor y tiene {len(motores)}")
    return motores[0]


def _tabla(filas, columnas):
    filas = [[str(f.get(c) if f.get(c) is not None else "") for c in columnas] for f in filas]
    anchos = [max([len(c)] + [min(len(f[i]), 60) for f in filas]) for i, c in enumerate(columnas)]
    for f in [list(columnas)] + filas:
        print("  ".join(v[:60].ljust(a) for v, a in zip(f, anchos)).rstrip())


def _correr(a):
    from .web import Servidor
    m = cargar(a.archivo)
    if a.ensayo:
        m.ensayo = True
    web = None
    if not a.sin_panel:
        web = Servidor(m, a.puerto, a.direccion).arrancar()
        print(f"panel en http://{a.direccion}:{web.puerto}", file=sys.stderr)
    Obrero(m, a.hilos).con_senales().correr()
    if web:
        web.parar()


def _ver(a, alm):
    if a.id:
        e = alm.ejecucion(a.id)
        if a.diagrama:
            from .diagrama import mermaid
            return print(mermaid(e, list(alm.leer_diario(a.id).values()), a.zona))
        print(f"{e['flujo']} v{e['version']} · {e['estado']} · creada {iso(e['creada'], a.zona)}")
        if e["error"]:
            print(e["error"])
        _tabla([{**f, "salida": f["error"] or f["salida"]} for f in alm.leer_diario(a.id).values()], ("ruta", "tipo", "nombre", "estado", "intento", "salida"))
    else:
        filas = alm.buscar(a.estado, a.flujo, a.texto, limite=a.limite)
        _tabla([{**f, "creada": iso(f["creada"], a.zona)[:16]} for f in filas], ("id", "flujo", "estado", "creada", "clave", "error"))


def _repasar(a):
    from .repaso import MALOS, repasar
    if a.contra and not os.path.exists(a.contra):
        raise SystemExit(f"no existe la base {a.contra}")
    filas = repasar(cargar(a.archivo), Almacen(a.contra) if a.contra else None, a.terminadas)
    malas = [f for f in filas if f["resultado"] in MALOS]
    for f in malas:
        print(f"{f['id']}  {f['flujo']} v{f['version']}  {f['resultado']}: {f['detalle']}")
    print(f"{len(filas)} repasadas, {len(malas)} con problemas")
    return 1 if malas else 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="relevo", description="Automatizaciones que retoman donde iban.")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--base", default=os.environ.get("RELEVO_BASE", "relevo.db"), help="archivo de la base (o RELEVO_BASE)")
    p.add_argument("--zona", default="America/Bogota")
    s = p.add_subparsers(dest="orden", required=True)

    c = s.add_parser("correr", help="corre los flujos de un archivo, con panel")
    c.add_argument("archivo"), c.add_argument("--hilos", type=int, default=8), c.add_argument("--puerto", type=int, default=8700)
    c.add_argument("--direccion", default="127.0.0.1"), c.add_argument("--sin-panel", action="store_true"), c.add_argument("--ensayo", action="store_true")
    c = s.add_parser("lanzar", help="crea una ejecución")
    c.add_argument("archivo"), c.add_argument("flujo"), c.add_argument("datos", nargs="?", default="null"), c.add_argument("--clave"), c.add_argument("--ensayo", action="store_true")
    c = s.add_parser("mcp", help="servidor MCP por la entrada estándar")
    c.add_argument("archivo")
    c = s.add_parser("ver", help="lista ejecuciones o muestra una")
    c.add_argument("id", nargs="?"), c.add_argument("--diagrama", action="store_true", help="la ejecución dibujada en Mermaid"), c.add_argument("--estado"), c.add_argument("--flujo"), c.add_argument("--texto"), c.add_argument("--limite", type=int, default=30)
    c = s.add_parser("repasar", help="prueba el código nuevo contra las ejecuciones que ya existen, sin correr nada")
    c.add_argument("archivo"), c.add_argument("--terminadas", type=int, default=0, metavar="N", help="incluye las últimas N que ya acabaron")
    c.add_argument("--contra", metavar="BASE", help="otra base, por ejemplo un respaldo")
    s.add_parser("fallas", help="fallas abiertas, agrupadas")
    for orden, ayuda in (("reintentar", "vuelve a intentar desde el paso que falló"), ("cancelar", "cancela una ejecución")):
        s.add_parser(orden, help=ayuda).add_argument("id")
    c = s.add_parser("resolver", help="dice si un paso en duda alcanzó a hacerse")
    c.add_argument("id"), c.add_argument("respuesta", choices=["se-hizo", "no-se-hizo"]), c.add_argument("--salida", default="null"), c.add_argument("--por")
    s.add_parser("respaldar", help="copia comprobada de la base, sin parar nada").add_argument("destino")
    s.add_parser("podar", help="borra lo terminado hace más de un tiempo, por ejemplo 90d").add_argument("tiempo")
    a = p.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stderr)
    try:
        if a.orden == "correr":
            return _correr(a)
        if a.orden == "mcp":
            from .mcp import servir
            return servir(cargar(a.archivo))
        if a.orden == "repasar":
            return _repasar(a)
        if a.orden == "lanzar":
            print(cargar(a.archivo).lanzar(a.flujo, json.loads(a.datos), clave=a.clave, ensayo=a.ensayo or None))
            return 0
        if not os.path.exists(a.base):
            raise SystemExit(f"no existe la base {a.base}. Dila con --base o con RELEVO_BASE")
        alm = Almacen(a.base)
        if a.orden == "ver":
            _ver(a, alm)
        elif a.orden == "fallas":
            _tabla(alm.todos("SELECT * FROM fallas WHERE estado='abierta' ORDER BY ultima DESC"), ("huella", "flujo", "paso", "veces", "vueltas", "tipo", "mensaje"))
        elif a.orden == "respaldar":
            print(json.dumps(alm.respaldar(a.destino)))
        elif a.orden == "podar":
            print(alm.podar(time.time() - duracion(a.tiempo)))
        elif a.orden == "resolver":
            alm.resolver_duda(a.id, a.respuesta == "se-hizo", time.time(), json.loads(a.salida), a.por)
        else:
            hecho = alm.revivir(a.id, time.time()) if a.orden == "reintentar" else alm.cancelar(a.id, time.time())
            print("listo" if hecho else "no se podía en ese estado")
            return 0 if hecho else 1
    except (RelevoError, ValueError) as x:
        raise SystemExit(str(x)) from None
    return 0


if __name__ == "__main__":
    sys.exit(main())
