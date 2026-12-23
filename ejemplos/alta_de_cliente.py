"""Alta de un cliente en varios sistemas. Si uno falla, se deshace lo anterior y no quedan cuentas a medias."""
from relevo import Permanente, clave_actual

from base import motor
from mundo_falso import azar, whatsapp

CUPO = {"numeros": 3}


def comprar_numero(_ciudad):
    if CUPO["numeros"] == 0:
        raise Permanente("el proveedor no tiene números en esa ciudad")
    CUPO["numeros"] -= 1
    return f"+57601{azar.randint(1000000, 9999999)}"


def soltar_numero(_numero):
    CUPO["numeros"] += 1


@motor.flujo
def alta_de_cliente(ctx, c):
    """Crea cuenta, carpeta, calendario y número. O queda todo, o no queda nada."""
    ctx.etiquetar(cliente=c["nombre"])
    cuenta = ctx.paso("crear cuenta", lambda: f"cta-{clave_actual()[-4:]}", deshacer=lambda r: f"borrada {r}")
    r = ctx.paralelo({
        "carpeta": lambda x: x.paso("crear carpeta", lambda: f"/clientes/{cuenta}", deshacer=lambda r: f"borrada {r}"),
        "calendario": lambda x: x.paso("crear calendario", lambda: f"cal-{cuenta}", deshacer=lambda r: f"borrado {r}"),
    })
    numero = ctx.paso("comprar número", comprar_numero, c["ciudad"], deshacer=soltar_numero)
    ctx.paso("avisar", whatsapp, c["telefono"], "Su cuenta quedó lista.", efecto=True)
    ctx.dormir("7d")
    ctx.paso("preguntar cómo va", whatsapp, c["telefono"], "¿Cómo le ha ido esta semana?", efecto=True)
    return {"cuenta": cuenta, "numero": numero, **r}
