import os
import tempfile
import unittest

from relevo import Motor, Permanente, RelojFalso
from relevo.prueba import Banco
from relevo.repaso import MALOS, repasar


class Repaso(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base, self.corridos = os.path.join(d.name, "r.db"), []

    def codigo(self, fn, nombre="pedido", version=1):
        m = Motor(self.base, reloj=RelojFalso(), semilla=1)
        self.addCleanup(m.almacen.cerrar)
        m.flujo(nombre, version=version)(fn)
        return m

    def paso(self, ctx, nombre, sale=None):
        return ctx.paso(nombre, lambda: self.corridos.append(nombre) or sale)

    def viejo(self, ctx, d):
        self.paso(ctx, "cobrar")
        self.paso(ctx, "avisar")
        ctx.esperar("entrega")
        self.paso(ctx, "encuesta")

    def resultado(self, nuevo, **k):
        r = repasar(self.codigo(nuevo), **k)
        self.assertEqual(len(r), 1)
        return r[0]["resultado"], r[0]["detalle"]

    def foto(self, m):
        return [m.almacen.todos(f"SELECT * FROM {t} ORDER BY 1") for t in ("ejecuciones", "diario", "senales", "aprobaciones", "fallas")]

    def test_el_mismo_codigo_sigue_y_no_corre_ni_escribe_nada(self):
        m = self.codigo(self.viejo)
        Banco(m).correr("pedido")
        self.assertEqual(self.corridos, ["cobrar", "avisar"])
        antes = self.foto(m)
        self.assertEqual(self.resultado(self.viejo), ("sigue", ""))
        self.assertEqual(self.corridos, ["cobrar", "avisar"])
        self.assertEqual(self.foto(m), antes)

    def test_dice_cual_paso_cambio_de_puesto(self):
        def nuevo(ctx, d):
            self.paso(ctx, "avisar")
            self.paso(ctx, "cobrar")
        Banco(self.codigo(self.viejo)).correr("pedido")
        r, detalle = self.resultado(nuevo)
        self.assertEqual(r, "cambió")
        self.assertIn("«cobrar»", detalle)
        self.assertIn("«avisar»", detalle)
        self.assertEqual(self.corridos, ["cobrar", "avisar"])

    def test_quitar_un_paso_del_final_tambien_se_nota(self):
        Banco(self.codigo(self.viejo)).correr("pedido")
        self.assertEqual(self.resultado(lambda ctx, d: self.paso(ctx, "cobrar"))[0], "cambió")

    def test_con_parche_el_cambio_pasa(self):
        def nuevo(ctx, d):
            self.paso(ctx, "cobrar")
            if ctx.parche("con factura"):
                self.paso(ctx, "facturar")
            self.paso(ctx, "avisar")
            ctx.esperar("entrega")
        Banco(self.codigo(self.viejo)).correr("pedido")
        self.assertEqual(self.resultado(nuevo), ("sigue", ""))

    def test_un_except_del_flujo_no_tapa_el_cambio(self):
        def nuevo(ctx, d):
            try:
                self.paso(ctx, "otro")
            except Exception:  # noqa: BLE001
                return
        Banco(self.codigo(self.viejo)).correr("pedido")
        self.assertEqual(self.resultado(nuevo)[0], "cambió")

    def test_una_rama_que_espera_no_tapa_a_la_que_cambio(self):
        def ramas(segundo):
            return lambda ctx, d: ctx.paralelo({"a": lambda c: c.esperar("firma"), "b": lambda c: self.paso(c, segundo)})
        Banco(self.codigo(ramas("bodega"))).correr("pedido")
        self.assertEqual(self.resultado(ramas("bodega")), ("sigue", ""))
        self.assertEqual(self.resultado(ramas("transporte"))[0], "cambió")

    def test_falta_la_version_con_la_que_empezo(self):
        Banco(self.codigo(self.viejo)).correr("pedido")
        r = repasar(self.codigo(self.viejo, version=2))
        self.assertEqual([x["resultado"] for x in r], ["sin código"])

    def test_un_error_nuevo_del_flujo(self):
        def nuevo(ctx, d):
            self.paso(ctx, "cobrar")
            return d["cliente"]
        Banco(self.codigo(self.viejo)).correr("pedido", {})
        self.assertEqual(self.resultado(nuevo), ("se cae", "KeyError: 'cliente'"))

    def test_las_terminadas_se_repasan_si_se_piden(self):
        def malo(ctx, d):
            self.paso(ctx, "cobrar")
            raise Permanente("sin cupo")
        Banco(self.codigo(malo)).correr("pedido")
        self.assertEqual(repasar(self.codigo(malo)), [])
        self.assertEqual(self.resultado(malo, terminadas=5), ("igual", ""))

    def test_los_malos_son_los_que_dañarian_algo(self):
        self.assertNotIn("igual", MALOS)
        self.assertNotIn("sigue", MALOS)


if __name__ == "__main__":
    unittest.main()
