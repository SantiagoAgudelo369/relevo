import importlib
import os
import sys
import tempfile
import unittest

from relevo import RelojFalso
from relevo.prueba import Banco

EJEMPLOS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ejemplos")


class Ejemplos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        os.environ["RELEVO_BASE"] = os.path.join(cls.dir.name, "e.db")
        sys.path.insert(0, EJEMPLOS)
        cls.mundo = importlib.import_module("mundo_falso")
        for n in ("cotizacion_a_factura", "conciliacion", "alta_de_cliente", "recordatorio_de_cita", "informe_semanal"):
            setattr(cls, n, importlib.import_module(n))
        cls.m = importlib.import_module("base").motor
        cls.m.reloj = RelojFalso()
        cls.b = Banco(cls.m)

    @classmethod
    def tearDownClass(cls):
        cls.m.almacen.cerrar()
        sys.path.remove(EJEMPLOS)
        os.environ.pop("RELEVO_BASE")
        cls.dir.cleanup()

    def setUp(self):
        self.mundo.enviados.clear()

    def ahora(self):
        return self.m.reloj.ahora()

    def test_cotizacion_pagada(self):
        i = self.m.lanzar("cotizacion_a_factura", {"negocio": 1, "nit": "900123", "cliente": "La 80", "valor": 1_000_000, "descuento": 0.1})
        self.b.adelantar("9d")
        factura = next(f["numero"] for f in self.mundo.facturas.values() if f["valor"] == 900_000)
        self.m.senal("pago", factura, {"valor": 900_000})
        self.b.adelantar("1h")
        self.assertEqual(self.b.ver(i)["salida"], {"resultado": "pagada", "factura": factura, "valor": 900_000})
        self.assertEqual(len(self.mundo.enviados), 2)  # la factura y un recordatorio; después de pagar no se le escribe más
        self.assertEqual(self.mundo.crm[1], "Pagado")

    def test_descuento_sin_respuesta(self):
        i = self.b.correr("cotizacion_a_factura", {"negocio": 2, "nit": "900123", "cliente": "La 80", "valor": 100, "descuento": 0.3})
        self.assertEqual(self.b.ver(i)["salida"]["resultado"], "descuento negado")
        self.assertEqual(self.mundo.enviados, [])

    def test_cruce(self):
        fs = [{"numero": f"FE-{n}", "cliente": c, "valor": v} for n, c, v in ((1, "A", 100), (2, "A", 250), (3, "B", 100), (4, "B", 70))]
        ms = [{"id": "m1", "valor": 100, "texto": "PAGO FE-3"}, {"id": "m2", "valor": 350, "texto": "TRANSF"}, {"id": "m3", "valor": 999, "texto": "?"}]
        r = self.conciliacion.cruzar(ms, fs)
        self.assertEqual(r["parejas"], [{"movimiento": "m1", "facturas": ["FE-3"]}, {"movimiento": "m2", "facturas": ["FE-1", "FE-2"]}])
        self.assertEqual(([m["id"] for m in r["sin_cruzar"]], r["facturas_abiertas"]), (["m3"], ["FE-4"]))

    def test_alta_a_medias_no_deja_restos(self):
        self.alta_de_cliente.CUPO["numeros"] = 1
        datos = {"nombre": "La 80", "ciudad": "Medellín", "telefono": "573001112233"}
        a, b = self.b.correr("alta_de_cliente", datos), self.b.correr("alta_de_cliente", datos)
        self.assertEqual([self.b.ver(x)["estado"] for x in (a, b)], ["hecha", "deshecha"])
        self.assertEqual(sum(t == "deshacer" for t, _, _ in self.b.pasos(b)), 3)

    def cita(self, n, horas):
        return {"id": f"c{n}", "nombre": "Ana", "telefono": f"57300000000{n}", "hora": self.ahora() + horas * 3600}

    def test_cita_que_se_mueve_no_recibe_recordatorios_viejos(self):
        i = self.m.lanzar("recordatorio_de_cita", self.cita(1, 48))
        self.m.senal("cita cambió", "c1", {"que": "se movió"})
        self.b.seguir()
        self.assertEqual((self.b.ver(i)["salida"], self.mundo.enviados), ({"resultado": "se movió"}, []))

    def test_cita_confirmada_y_cancelada(self):
        a, b = (self.m.lanzar("recordatorio_de_cita", self.cita(n, 48)) for n in (2, 3))
        self.m.senal("respuesta", "573000000002", {"texto": "Sí, ahí estaré"})
        self.m.senal("respuesta", "573000000003", {"texto": "no puedo, me toca viajar"})
        self.b.seguir()
        self.assertEqual([self.b.ver(x)["salida"]["resultado"] for x in (a, b)], ["recordada", "canceló"])
        self.assertEqual([t for t, _ in self.mundo.enviados].count("573000000003"), 1)

    def test_cita_de_ultima_hora(self):
        self.b.correr("recordatorio_de_cita", self.cita(4, 2))
        self.assertEqual([x for _, x in self.mundo.enviados], ["Su cita es en una hora."])

    def test_informe_sigue_si_una_sucursal_falla(self):
        r = self.b.ver(self.b.correr("informe_semanal", {"dano": ["Bello"]}))["salida"]
        self.assertEqual((r["faltan"], len(r["filas"])), (["Bello"], 4))
        self.assertEqual(r["total"], sum(f["ventas"] for f in r["filas"] if "ventas" in f))
