"""Servidor MCP por la entrada estándar: un asistente puede ver y operar los flujos sin tocar la base."""
import json
import sys

from . import __version__
from .web import detalle, flujos

_T, _N = {"type": "string"}, {"type": "integer"}
HERRAMIENTAS = {
    "resumen": ("Cuántas ejecuciones hay por estado, qué espera respuesta y qué está fallando.", {}, []),
    "flujos": ("Los flujos que hay, con su versión y su horario.", {}, []),
    "buscar": ("Busca ejecuciones por estado, flujo o texto (cliente, factura, teléfono).", {"estado": _T, "flujo": _T, "texto": _T, "limite": _N}, []),
    "ver": ("Una ejecución con todos sus pasos.", {"id": _T}, ["id"]),
    "fallas": ("Las fallas abiertas, agrupadas.", {}, []),
    "pendientes": ("Las preguntas que esperan a una persona.", {}, []),
    "lanzar": ("Lanza un flujo en modo ensayo: calcula todo y no manda nada.", {"flujo": _T, "datos": {"type": "object"}, "clave": _T}, ["flujo"]),
    "reintentar": ("Vuelve a intentar una ejecución fallida desde el paso que falló.", {"id": _T}, ["id"]),
}


def _usar(motor, nombre, a):
    alm = motor.almacen
    if nombre == "resumen":
        return alm.resumen(motor.reloj.ahora() - 86400)
    if nombre == "flujos":
        return flujos(motor)
    if nombre == "buscar":
        return alm.buscar(a.get("estado"), a.get("flujo"), a.get("texto"), limite=max(1, int(a.get("limite", 20))))
    if nombre == "ver":
        return detalle(motor, a["id"])
    if nombre == "fallas":
        return alm.todos("SELECT * FROM fallas WHERE estado='abierta' ORDER BY ultima DESC LIMIT 50")
    if nombre == "pendientes":
        return alm.aprobaciones()
    if nombre == "lanzar":  # siempre en ensayo: lo que sale al mundo lo decide una persona desde el panel o el código
        return {"id": motor.lanzar(a["flujo"], a.get("datos"), clave=a.get("clave"), ensayo=True), "ensayo": True}
    if nombre == "reintentar":
        return {"ok": motor.reintentar(a["id"])}
    raise ValueError(f"no hay una herramienta {nombre!r}")


def atender(motor, pedido):
    """Un mensaje JSON-RPC entra y sale su respuesta, o None si era un aviso."""
    id_, metodo, p = pedido.get("id"), pedido.get("method"), pedido.get("params") or {}
    if id_ is None:
        return None
    if metodo == "initialize":
        r = {"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}}, "serverInfo": {"name": "relevo", "version": __version__}}
    elif metodo == "ping":
        r = {}
    elif metodo == "tools/list":
        r = {"tools": [{"name": n, "description": d, "inputSchema": {"type": "object", "properties": props, "required": req}}
                       for n, (d, props, req) in HERRAMIENTAS.items()]}
    elif metodo == "tools/call":
        try:
            r = {"content": [{"type": "text", "text": json.dumps(_usar(motor, p.get("name"), p.get("arguments") or {}), ensure_ascii=False)}]}
        except Exception as x:  # noqa: BLE001  el error se le cuenta al asistente para que corrija
            r = {"content": [{"type": "text", "text": f"{type(x).__name__}: {x}"}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": id_, "error": {"code": -32601, "message": f"no conozco {metodo}"}}
    return {"jsonrpc": "2.0", "id": id_, "result": r}


def servir(motor, entra=None, sale=None):
    entra, sale = entra or sys.stdin, sale or sys.stdout
    for linea in entra:
        if not linea.strip():
            continue
        try:
            r = atender(motor, json.loads(linea))
        except ValueError:
            r = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "eso no es JSON"}}
        if r is not None:
            sale.write(json.dumps(r, ensure_ascii=False) + "\n")
            sale.flush()
