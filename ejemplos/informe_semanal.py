"""Arma el informe de cada sucursal por separado y sigue aunque una falle."""
from relevo import PasoFallido
from relevo.red import ErrorTemporal

from base import motor
from mundo_falso import azar

SUCURSALES = ["Centro", "Laureles", "Envigado", "Bello"]


def ventas_de(sucursal, dano=()):
    if sucursal in dano:
        raise ErrorTemporal(f"la caja de {sucursal} no responde (código {azar.randint(500, 599)})")
    return {"sucursal": sucursal, "ventas": azar.randint(40, 90) * 100_000, "devoluciones": azar.randint(0, 6)}


@motor.flujo
def ventas_de_sucursal(ctx, d):
    """Lee la caja de una sucursal."""
    return ctx.paso("leer caja", ventas_de, d["sucursal"], d.get("dano", []), reintentos=2, espera="1m")


@motor.flujo(cron="30 6 * * 1")
def informe_semanal(ctx, d):
    """Junta las ventas de todas las sucursales el lunes a las 6:30."""
    d = d or {}

    def una(nombre):
        def rama(c):
            try:
                return c.hijo("ventas_de_sucursal", {"sucursal": nombre, "dano": d.get("dano", [])}, etiquetas={"sucursal": nombre})
            except PasoFallido as x:
                return {"sucursal": nombre, "error": x.mensaje[:80]}
        return rama
    filas = ctx.paralelo([una(s) for s in SUCURSALES])
    buenas = [f for f in filas if "error" not in f]
    return {"total": sum(f["ventas"] for f in buenas), "filas": filas, "faltan": [f["sucursal"] for f in filas if "error" in f]}
