"""CRM, facturación, banco y WhatsApp de mentira, para que los ejemplos corran sin cuentas ni llaves.

En un caso real estas funciones se cambian por las de `relevo.conectores` o por las tuyas. El flujo queda igual.
"""
import random

azar = random.Random(7)
enviados, facturas, crm = [], {}, {}
al_llamar = []  # la demostración mete aquí demoras y tropiezos


def _afuera(que):
    for f in al_llamar:
        f(que)


def pesos(n):
    return f"${n:,}".replace(",", ".")


def whatsapp(a, texto):
    _afuera("whatsapp")
    enviados.append((a, texto))
    return f"wamid.{len(enviados):05d}"


def buscar_cliente(nit):
    _afuera("clientes")
    return {"nit": nit, "nombre": NOMBRES.get(nit, f"Cliente {nit}"), "telefono": f"57300{int(nit) % 10**7:07d}"}


def mover_en_crm(negocio, etapa):
    _afuera("crm")
    antes = crm.get(negocio)
    crm[negocio] = etapa
    return {"negocio": negocio, "antes": antes, "ahora": etapa}


def crear_factura(cliente, valor, clave):
    """Un sistema de facturación serio reconoce la clave: pedir dos veces la misma factura devuelve la misma."""
    _afuera("facturación")
    if clave not in facturas:
        facturas[clave] = {"numero": f"FE-{1040 + len(facturas)}", "cliente": cliente["nombre"], "valor": valor}
    return facturas[clave]


NOMBRES = {"900123": "Panadería La 80", "900456": "Ferretería El Tornillo", "900789": "Óptica Visión Clara", "901222": "Lavandería Burbuja",
           "901333": "Repuestos Don Hugo", "901444": "Vivero Las Heliconias", "901555": "Papelería Escolar", "901666": "Taller Moto Express"}
