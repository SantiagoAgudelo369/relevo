"""Examen con casos reales: antes de cambiar una regla o una instrucción, el cambio presenta los casos que ya se conocen."""
import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor


def leer_casos(ruta):
    """Un caso por línea: {"id": "...", "entrada": ..., "espera": ...}"""
    casos = []
    with open(ruta, encoding="utf-8") as f:
        for i, linea in enumerate(f, 1):
            if linea.strip():
                c = json.loads(linea)
                if "entrada" not in c or "espera" not in c:
                    raise ValueError(f"{ruta}, línea {i}: a cada caso le hacen falta «entrada» y «espera»")
                casos.append({**c, "id": str(c.get("id", i))})
    repetidos = [k for k, n in Counter(c["id"] for c in casos).items() if n > 1]
    if repetidos:
        raise ValueError(f"hay casos con el mismo id: {', '.join(repetidos[:5])}")
    return casos


def _igual(sale, espera):
    return sale == espera


def presentar(fn, casos, comparar=_igual, a_la_vez=8):
    def uno(c):
        try:
            sale = fn(c["entrada"])
            return c["id"], bool(comparar(sale, c["espera"])), sale
        except Exception as x:  # noqa: BLE001  un caso que revienta es un caso malo
            return c["id"], False, f"{type(x).__name__}: {x}"
    with ThreadPoolExecutor(a_la_vez) as p:
        res = list(p.map(uno, casos))
    return {"casos": len(res), "bien": sum(b for _, b, _ in res), "detalle": {i: {"bien": b, "sale": s} for i, b, s in res}}


def comparar_con(anterior, ahora):
    """Qué se dañó y qué se arregló frente a la última versión aprobada."""
    a, b = (anterior or {}).get("detalle", {}), ahora["detalle"]
    return {"se_danaron": [i for i in b if a.get(i, {}).get("bien") and not b[i]["bien"]],
            "se_arreglaron": [i for i in b if i in a and not a[i]["bien"] and b[i]["bien"]],
            "nuevos_mal": [i for i in b if i not in a and not b[i]["bien"]]}


def examinar(fn, casos, base, comparar=_igual, tolera=0):
    """Presenta el examen y decide. Si pasa, esa nota queda como la nueva base."""
    casos = leer_casos(casos) if isinstance(casos, (str, os.PathLike)) else casos
    anterior = None
    if os.path.exists(base):
        with open(base, encoding="utf-8") as f:
            anterior = json.load(f)
    nota = presentar(fn, casos, comparar)
    cambio = comparar_con(anterior, nota)
    pasa = len(cambio["se_danaron"]) <= tolera
    if pasa:
        parcial = f"{os.fspath(base)}.parcial"
        with open(parcial, "w", encoding="utf-8") as f:
            json.dump(nota, f, ensure_ascii=False, indent=1, default=str)
        os.replace(parcial, base)
    return {"pasa": pasa, "bien": nota["bien"], "casos": nota["casos"], "antes": anterior and anterior["bien"], **cambio}
