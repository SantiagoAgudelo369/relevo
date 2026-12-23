import json
import os
import re
import tempfile
import unittest

from relevo import Permanente
from relevo.examen import examinar, leer_casos
from relevo.ia import decidir, extraer, validar

ESQUEMA = {"monto": int, "banco": ["Bancolombia", "Davivienda"], "nota?": str}


def monto(t):
    m = re.search(r"\d[\d.]*", t)
    return m and {"monto": int(m[0].replace(".", ""))}


class IA(unittest.TestCase):
    def test_si_las_reglas_alcanzan_el_modelo_no_se_llama(self):
        def modelo(_):
            raise AssertionError("no debía llamarse")
        r = extraer("45.000 en Bancolombia", ESQUEMA, [monto, lambda t: {"banco": "Bancolombia"}], modelo)
        self.assertEqual(r, {"datos": {"monto": 45000, "banco": "Bancolombia", "nota": None}, "via": "reglas"})

    def test_el_modelo_se_corrige_y_la_regla_manda(self):
        respuestas = ['claro: {"banco": "Nequi", "monto": 1}', '{"banco": "Davivienda", "monto": 1}']
        pedidos = []
        r = extraer("45.000 en el rojo", ESQUEMA, [monto], lambda p: pedidos.append(p) or respuestas.pop(0))
        self.assertEqual(r, {"datos": {"monto": 45000, "banco": "Davivienda", "nota": None}, "via": "modelo"})
        self.assertIn("Nequi", pedidos[1])

    def test_nunca_pasa_algo_invalido(self):
        for mala in ("no sé", "{", "[1]", '{"monto": "mil", "banco": "Davivienda"}', '{"monto": true, "banco": "Davivienda"}'):
            with self.subTest(mala), self.assertRaises(Permanente):
                extraer("nada", ESQUEMA, modelo=lambda _p, m=mala: m)
        with self.assertRaises(Permanente):
            extraer("nada", ESQUEMA)
        self.assertEqual(validar({"x": 3}, {"x": float}), {"x": 3.0})

    def test_decidir(self):
        op = {"cancelar": [r"cancel"], "agendar": [r"agend", r"cita"]}
        self.assertEqual(decidir("quiero agendar", op), {"opcion": "agendar", "via": "reglas"})
        self.assertEqual(decidir("cancelar mi cita", op), {"opcion": None, "via": "dudoso"})
        self.assertEqual(decidir("cancelar mi cita", op, lambda _: '{"opcion": "cancelar"}'), {"opcion": "cancelar", "via": "modelo"})


class Examen(unittest.TestCase):
    def test_lo_que_dana_un_caso_no_pasa(self):
        with tempfile.TemporaryDirectory() as d:
            casos, base = os.path.join(d, "casos.jsonl"), os.path.join(d, "base.json")
            with open(casos, "w", encoding="utf-8") as f:
                for i, (e, s) in enumerate([("a", "A"), ("b", "B"), ("ñ", "N")]):
                    f.write(json.dumps({"id": f"c{i}", "entrada": e, "espera": s}) + "\n")
            r = examinar(str.upper, casos, base)
            self.assertEqual((r["pasa"], r["bien"], r["antes"], r["nuevos_mal"]), (True, 2, None, ["c2"]))
            peor = examinar(lambda t: "N" if t == "ñ" else "A", casos, base)
            self.assertEqual((peor["pasa"], peor["se_danaron"], peor["se_arreglaron"]), (False, ["c1"], ["c2"]))
            mejor = examinar(lambda t: "N" if t == "ñ" else t.upper(), casos, base)
            self.assertEqual((mejor["pasa"], mejor["bien"], mejor["antes"]), (True, 3, 2))

    def test_casos_mal_escritos(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "c.jsonl")
            for texto, dice in (('{"entrada": 1}\n', "línea 1"), ('{"id":"x","entrada":1,"espera":1}\n' * 2, "mismo id")):
                with open(ruta, "w", encoding="utf-8") as f:
                    f.write(texto)
                with self.assertRaisesRegex(ValueError, dice):
                    leer_casos(ruta)
