import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest

from relevo.almacen import MIGRACIONES, Almacen
from relevo.errores import PerdioElTurno


class ElAlmacen(unittest.TestCase):
    def setUp(self):
        self.a = Almacen()
        self.addCleanup(self.a.cerrar)

    def test_la_misma_clave_es_la_misma_ejecucion(self):
        ids = set()

        def lanzar():
            for _ in range(20):
                ids.add(self.a.crear("f", 1, None, 1.0, clave="factura-1")[0])
        hilos = [threading.Thread(target=lanzar) for _ in range(6)]
        [h.start() for h in hilos], [h.join() for h in hilos]
        self.assertEqual(len(ids), 1)

    def test_dos_obreros_nunca_toman_la_misma(self):
        for i in range(200):
            self.a.crear("f", 1, i, 1.0)
        tomadas, cerrojo = [], threading.Lock()

        def obrero(nombre):
            while True:
                t = self.a.reclamar(nombre, 2.0, 60, 7)
                if not t:
                    return
                with cerrojo:
                    tomadas.extend(i for i, _ in t)
        hilos = [threading.Thread(target=obrero, args=(f"o{n}",)) for n in range(8)]
        [h.start() for h in hilos], [h.join() for h in hilos]
        self.assertEqual((len(tomadas), len(set(tomadas))), (200, 200))

    def test_el_que_llega_tarde_no_escribe(self):
        i, _ = self.a.crear("f", 1, None, 1.0)
        [(_, vieja)] = self.a.reclamar("lento", 1.0, 10)
        [(_, nueva)] = self.a.reclamar("rapido", 20.0, 10)
        with self.assertRaises(PerdioElTurno):
            self.a.anotar(i, vieja, "1", "paso", "cobrar", "hecho")
        with self.assertRaises(PerdioElTurno):
            self.a.soltar(i, vieja, "hecha", 21.0)
        with self.assertRaises(PerdioElTurno):
            self.a.renovar(i, vieja, 99.0)
        self.a.anotar(i, nueva, "1", "paso", "cobrar", "hecho")
        self.assertEqual(self.a.ejecucion(i)["cortes"], 1)

    def test_una_senal_mientras_corre_no_se_pierde(self):
        i, _ = self.a.crear("f", 1, None, 1.0)
        [(_, f)] = self.a.reclamar("o", 1.0, 10)
        self.assertIsNone(self.a.tomar_senal(i, f, "1", "pago", "7", 1.0, 1.0))
        self.a.senal("pago", "7", {"v": 1}, 1.5)          # llega entre mirar y dejar escrito que espera
        self.a.anotar(i, f, "1", "esperar", "pago", "esperando", espera="7")
        self.a.soltar(i, f, "esperando", 2.0)
        self.assertEqual(self.a.ejecucion(i)["despertar"], 2.0)

    def test_una_senal_se_entrega_una_vez(self):
        self.a.senal("pago", "7", 1, 1.0)
        a, b = (self.a.crear("f", 1, n, 1.0)[0] for n in range(2))
        f = dict(self.a.reclamar("o", 1.0, 10, 2))
        self.assertEqual(self.a.tomar_senal(a, f[a], "1", "pago", "7", 1.0, 1.0), "1")
        self.assertIsNone(self.a.tomar_senal(b, f[b], "1", "pago", "7", 1.0, 1.0))

    def test_cupos_todo_o_nada(self):
        self.assertIsNone(self.a.apartar_cupos([("dia", 5, 100.0), ("minuto", 1, 60.0)]))
        self.assertEqual(self.a.apartar_cupos([("dia", 5, 100.0), ("minuto", 1, 60.0)]), 60.0)
        self.assertEqual(self.a.uno("SELECT usados FROM cupos WHERE nombre='dia'")["usados"], 1)

    def test_copia_comprobada_y_poda(self):
        i, _ = self.a.crear("f", 1, None, 1.0)
        viva, _ = self.a.crear("f", 1, None, 1.0, en=999.0)
        [(_, f)] = self.a.reclamar("o", 1.0, 10)
        self.a.anotar(i, f, "1", "paso", "x", "hecho")
        self.a.soltar(i, f, "hecha", 2.0)
        with tempfile.TemporaryDirectory() as d:
            destino = os.path.join(d, "copia.db")
            self.assertEqual(self.a.respaldar(destino)["ejecuciones"], 2)
            copia = Almacen(destino)
            self.assertEqual(copia.ejecucion(i)["estado"], "hecha")
            copia.cerrar()
        self.assertEqual(self.a.podar(50.0), 1)
        self.assertEqual(self.a.ejecucion(viva)["estado"], "pendiente")
        self.assertEqual(self.a.todos("SELECT * FROM diario"), [])

    def test_no_abre_una_base_mas_nueva(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "x.db")
            c = sqlite3.connect(ruta)
            c.execute(f"PRAGMA user_version = {len(MIGRACIONES) + 1}")
            c.close()
            with self.assertRaisesRegex(RuntimeError, "más nueva"):
                Almacen(ruta)

    def test_modo_seguro(self):
        for seguro, nivel in ((False, 1), (True, 2)):
            a = Almacen(seguro=seguro)
            self.assertEqual(a.uno("PRAGMA synchronous")["synchronous"], nivel)
            a.cerrar()

    def test_varios_procesos_estrenan_la_base_a_la_vez(self):
        codigo = ("import sys, time\nfrom relevo.almacen import Almacen\nprint('listo', flush=True)\nsys.stdin.readline()\n"
                  "for ruta in sys.argv[1:]:\n    Almacen(ruta).resumen(0)")
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory() as d:
            rutas = [os.path.join(d, f"{n}.db") for n in range(20)]
            procesos = [subprocess.Popen([sys.executable, "-c", codigo, *rutas], cwd=raiz, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, text=True) for _ in range(6)]
            for p in procesos:
                p.stdout.readline()  # espera a que todos hayan cargado, para que salgan juntos
            for p in procesos:
                p.stdin.write("ya\n")
                p.stdin.flush()
            self.assertEqual([p.communicate()[1] for p in procesos], [""] * 6)
