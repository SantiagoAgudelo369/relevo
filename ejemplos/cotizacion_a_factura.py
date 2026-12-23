"""De la cotización aceptada a la plata en el banco.

Pide permiso si el descuento es grande, factura, avisa al cliente en horario de oficina, espera el pago y cobra con paciencia.
Puede durar un mes entero dormido sin ocupar nada.
"""
from relevo import clave_actual

from base import motor
from mundo_falso import buscar_cliente, crear_factura, mover_en_crm, pesos, whatsapp

motor.politica("clientes", horario="lun-vie 8:00-18:00, sab 9:00-13:00", tope_dia=200, por_minuto=20)


@motor.flujo(al_recibir="cotizaciones")
def cotizacion_a_factura(ctx, cot):
    """Factura una cotización aceptada y espera el pago."""
    ctx.etiquetar(cliente=cot["cliente"], negocio=cot["negocio"])
    cliente = ctx.paso("buscar cliente", buscar_cliente, cot["nit"])
    if cot["descuento"] > 0.15:
        r = ctx.aprobar(f"¿Se aprueba {cot['descuento']:.0%} de descuento a {cot['cliente']}?", para="gerencia", detalle=cot, maximo="2d", si_vence="no")
        if not r:
            ctx.paso("marcar perdida", mover_en_crm, cot["negocio"], "Descuento negado", efecto=True)
            return {"resultado": "descuento negado", "por": r.por}

    valor = round(cot["valor"] * (1 - cot["descuento"]))
    factura = ctx.paso("facturar", lambda: crear_factura(cliente, valor, clave_actual()), efecto=True, simular={"numero": "FE-ensayo", "valor": valor})
    ctx.paralelo({
        "crm": lambda c: c.paso("mover a Facturado", mover_en_crm, cot["negocio"], "Facturado", efecto=True),
        "aviso": lambda c: c.paso("mandar factura", whatsapp, cliente["telefono"], f"Hola, le comparto la factura {factura['numero']} por {pesos(valor)}.",
                                  efecto=True, politica="clientes", si_se_corta="parar"),
    })
    for dias, texto in (("8d", "¿Le llegó bien la factura?"), ("7d", "La factura vence esta semana."), ("5d", "La factura ya venció.")):
        pago = ctx.esperar("pago", factura["numero"], maximo=dias)
        if pago:
            ctx.paso("mover a Pagado", mover_en_crm, cot["negocio"], "Pagado", efecto=True)
            return {"resultado": "pagada", "factura": factura["numero"], "valor": pago["valor"]}
        ctx.paso(f"recordar ({texto})", whatsapp, cliente["telefono"], f"{texto} ({factura['numero']})", efecto=True, politica="clientes", si_se_corta="parar")
    ctx.lanzar("cobro_a_mano", {"factura": factura["numero"], "cliente": cot["cliente"]})
    return {"resultado": "sin pagar", "factura": factura["numero"]}


@motor.flujo
def cobro_a_mano(ctx, d):
    """Le pasa una factura vencida a una persona."""
    ctx.etiquetar(cliente=d["cliente"])
    return ctx.aprobar(f"{d['factura']} de {d['cliente']} sigue sin pagarse. ¿Qué se hace?", ["llamar", "acuerdo de pago", "dejar así"], para="cartera").opcion
