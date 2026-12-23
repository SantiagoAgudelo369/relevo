"""Cruza los movimientos del banco con las facturas y solo le pregunta a una persona por los que no cuadran."""
from itertools import combinations

from base import motor
from mundo_falso import pesos


def cruzar(movimientos, facturas):
    """Uno a uno por valor y referencia; después, un pago que cubre hasta tres facturas del mismo cliente."""
    libres, parejas, sueltos = {f["numero"]: f for f in facturas}, [], []
    for m in movimientos:
        iguales = [f for f in libres.values() if f["valor"] == m["valor"]]
        por_ref = [f for f in iguales if f["numero"] in m["texto"]]
        if por_ref or len(iguales) == 1:
            f = (por_ref or iguales)[0]
            parejas.append({"movimiento": m["id"], "facturas": [f["numero"]]})
            del libres[f["numero"]]
        else:
            sueltos.append(m)
    quedan = []
    for m in sueltos:
        juegos = [c for n in (2, 3) for c in combinations(libres.values(), n)
                  if sum(f["valor"] for f in c) == m["valor"] and len({f["cliente"] for f in c}) == 1]
        if len(juegos) == 1:
            parejas.append({"movimiento": m["id"], "facturas": [f["numero"] for f in juegos[0]]})
            for f in juegos[0]:
                del libres[f["numero"]]
        else:
            quedan.append({**m, "candidatas": sorted({f["numero"] for j in juegos for f in j} | {f["numero"] for f in libres.values() if f["valor"] == m["valor"]})})
    return {"parejas": parejas, "sin_cruzar": quedan, "facturas_abiertas": sorted(libres)}


@motor.flujo(cron="15 7 * * 1-5")
def conciliacion(ctx, d):
    """Cruza el banco con las facturas cada mañana."""
    r = ctx.paso("cruzar", cruzar, d.get("movimientos", []), d.get("facturas", []))
    ctx.etiquetar(cruzados=f"{len(r['parejas'])} de {len(d.get('movimientos', []))}")
    a_mano = []
    for m in r["sin_cruzar"]:
        resp = ctx.aprobar(f"Entraron {pesos(m['valor'])} ({m['texto']}). ¿De qué factura son?", [*m["candidatas"], "ninguna"], para="contabilidad", detalle=m)
        a_mano.append({"movimiento": m["id"], "factura": resp.opcion, "por": resp.por})
    return {**r, "a_mano": a_mano}
