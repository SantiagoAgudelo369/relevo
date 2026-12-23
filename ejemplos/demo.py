"""Dos semanas de un negocio inventado, en un segundo, y después el panel para mirarlas.

    python ejemplos/demo.py            llena la base y abre el panel en http://127.0.0.1:8700
    python ejemplos/demo.py --llenar   solo llena la base
"""
import json
import os
import random
import sys
import time
from datetime import datetime, timedelta

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
os.environ.setdefault("RELEVO_BASE", "demo.db")

import alta_de_cliente  # noqa: E402,F401
import conciliacion  # noqa: E402,F401
import cotizacion_a_factura  # noqa: E402,F401
import informe_semanal  # noqa: E402,F401
import recordatorio_de_cita  # noqa: E402,F401
from base import motor  # noqa: E402
import mundo_falso  # noqa: E402
from mundo_falso import NOMBRES, facturas  # noqa: E402

from relevo import Incierto, Obrero, Reloj, RelojFalso  # noqa: E402
from relevo.prueba import Banco  # noqa: E402
from relevo.red import ErrorTemporal  # noqa: E402
from relevo.web import Servidor  # noqa: E402

GENTE = ["Marcela Ríos", "Jhon Quintero", "Luz Dary Peña", "Óscar Vélez", "Diana Cano", "Hernán Soto", "Paula Arango", "Wilson Mejía", "Rosa Gil", "Iván Duarte"]
DICEN = ["Sí, ahí estaré", "listo gracias", "no puedo ese día, me toca viajar", "me la puede cambiar para el jueves?", "Confirmo", "y eso queda por el parque?"]


def llenar(dias=14, semilla=11):
    azar, hoy = random.Random(semilla), datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    fin = time.time()
    motor.reloj = RelojFalso((hoy - timedelta(days=dias)).timestamp())

    def tropezar(que):
        motor.reloj.avanzar(azar.uniform(0.15, 2.5))
        suerte = azar.random()
        if que == "whatsapp" and suerte < 0.012:
            raise Incierto("WhatsApp no respondió después de recibir el mensaje")
        if suerte > 0.95:
            raise ErrorTemporal(f"{que} respondió 502")
    mundo_falso.al_llamar.append(tropezar)
    banco, n = Banco(motor), 0
    motor.entrada("cotizaciones", evento=lambda d: d["negocio"])
    motor.entrada("agenda", evento=lambda d: d["id"])
    while motor.reloj.ahora() + 3600 < fin:
        h = datetime.fromtimestamp(motor.reloj.ahora())
        if h.weekday() < 6 and 7 <= h.hour < 19:
            n = _llega_trabajo(azar, n, h)
            _la_gente_contesta(azar, fin - motor.reloj.ahora() > 40 * 3600)
        banco.adelantar("1h")
    mundo_falso.al_llamar.clear()
    motor.reloj = Reloj()
    return motor


def _llega_trabajo(azar, n, h):
    if azar.random() < 0.42:
        n += 1
        nit = azar.choice(list(NOMBRES))
        cuerpo = json.dumps({"negocio": 7000 + n, "nit": nit, "cliente": NOMBRES[nit], "valor": azar.randint(3, 48) * 50_000,
                             "descuento": azar.choice([0, 0, 0.05, 0.1, 0.2, 0.3])}).encode()
        for _ in range(azar.choice([1, 1, 1, 2, 3])):  # el formulario a veces manda lo mismo varias veces
            motor.recibir("cotizaciones", cuerpo)
    if azar.random() < 0.38:
        n += 1
        motor.recibir("agenda", json.dumps({"id": f"cita-{n}", "nombre": azar.choice(GENTE), "telefono": f"57310{n:07d}",
                                            "hora": motor.reloj.ahora() + azar.randint(20, 90) * 3600}).encode())
    if h.hour == 9 and h.day % 3 == 0:
        motor.lanzar("alta_de_cliente", {"nombre": NOMBRES[azar.choice(list(NOMBRES))], "ciudad": "Medellín", "telefono": "573001112233"})
    if h.hour == 10 and h.weekday() == 3:
        motor.lanzar("informe_semanal", {"dano": azar.choice([[], ["Bello"]])})
    if h.hour == 7:
        motor.lanzar("conciliacion", {"movimientos": [{"id": f"mov-{n}-{k}", "valor": v, "texto": t} for k, (v, t) in enumerate(_movimientos(azar))],
                                      "facturas": list(facturas.values())[-12:]})
    return n


def _movimientos(azar):
    for f in list(facturas.values())[-8:]:
        if azar.random() < 0.45:
            yield f["valor"], azar.choice([f"TRANSF {f['numero']}", "CONSIGNACION OFICINA 214", "PSE PAGOS"])
    if azar.random() < 0.5:
        yield azar.randint(2, 9) * 10_000, "TRANSFERENCIA SIN REFERENCIA"


def _la_gente_contesta(azar, contestan):
    alm = motor.almacen
    for f in alm.todos("SELECT nombre, espera FROM diario WHERE tipo='esperar' AND estado='esperando'"):
        if f["nombre"] == "respuesta" and azar.random() < 0.6:
            motor.senal("respuesta", f["espera"], {"texto": azar.choice(DICEN)})
        elif f["nombre"] == "pago" and azar.random() < 0.016:
            motor.senal("pago", f["espera"], {"valor": azar.randint(3, 40) * 50_000})
    for a in alm.aprobaciones():
        if contestan and azar.random() < 0.09:  # lo del último día queda pendiente, para verlo en el panel
            motor.responder(a["id"], azar.choice(a["opciones"]), azar.choice(["Marcela", "Andrés", "Caja"]))


if __name__ == "__main__":
    base = os.environ["RELEVO_BASE"]
    if not motor.almacen.buscar(limite=1):
        llenar()
    r = motor.almacen.resumen(0)
    print(f"{base}: {sum(r['estados'].values())} ejecuciones · {r['estados']}")
    if "--llenar" not in sys.argv:
        web = Servidor(motor).arrancar()
        print(f"panel en http://127.0.0.1:{web.puerto}")
        Obrero(motor).con_senales().correr()
