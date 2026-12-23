"""Corta la luz en cada escritura posible y revisa que el final sea el mismo."""
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from collections import Counter

from relevo import Motor, Permanente, clave_actual
from relevo.prueba import caos


class SeVaLaLuz(unittest.TestCase):
    def test_un_flujo_completo_termina_igual_en_cada_corte(self):
        claves = []

        def armar(alm, reloj):
            m = Motor(alm, reloj, semilla=1)
            m.politica("clientes", horario="lun-vie 8:00-18:00", tope_dia=50)

            @m.flujo
            def hijo(ctx, n):
                ctx.dormir("5m")
                return n + 1

            @m.flujo
            def todo(ctx, d):
                hora = ctx.ahora()
                azar = ctx.azar()
                a = ctx.paso("cobrar", lambda: claves.append(clave_actual()) or d["valor"], politica="clientes")
                ctx.dormir("3d")
                pago = ctx.esperar("pago", d["factura"], maximo="5d")
                r = ctx.paralelo({"crm": lambda c: c.paso("crm", lambda: 1), "correo": lambda c: (c.dormir("1h"), c.paso("correo", lambda: 2))[1]})
                h = ctx.hijo("hijo", 10)
                q = ctx.aprobar("¿Cierro?", maximo="2d", si_vence="no")
                return [a, pago, r, h, q.opcion, hora > 0, 0 <= azar < 1]
            return m

        def durante(b):
            alm = b.motor.almacen
            if alm.aprobaciones():
                b.motor.responder(alm.aprobaciones()[0]["id"], "sí", "Ana")
        r = caos(armar, "todo", {"valor": 5, "factura": 7}, durante)
        self.assertGreater(r["cortes"], 70)
        self.assertEqual(r["salidas"], [("hecha", [5, None, {"crm": 1, "correo": 2}, 11, "no", True, True], None)])

    def test_deshacer_tambien_aguanta_cortes(self):
        def armar(alm, reloj):
            m = Motor(alm, reloj, semilla=1)

            @m.flujo
            def alta(ctx, _):
                for n in ("cuenta", "calendario", "numero"):
                    ctx.paso(n, lambda n=n: n, deshacer=lambda r: r)
                ctx.paso("activar", lambda: (_ for _ in ()).throw(Permanente("no hay cupo")))
            return m
        r = caos(armar, "alta")
        # el mensaje puede decir uno o dos intentos, según dónde cayó el corte; el final es el mismo
        self.assertEqual({s[0] for s in r["salidas"]}, {"deshecha"})
        self.assertGreater(r["cortes"], 20)

    def test_un_paso_que_no_se_puede_repetir_nunca_corre_dos_veces(self):
        corridas = []

        def armar(alm, reloj):
            m = Motor(alm, reloj, semilla=1)

            @m.flujo
            def f(ctx, _):
                ctx.paso("transferir", lambda: corridas.append(clave_actual()), si_se_corta="parar")
            return m
        r = caos(armar, "f")
        self.assertEqual({s[0] for s in r["salidas"]}, {"hecha", "en_duda"})
        self.assertEqual(max(Counter(corridas).values()), 1)


OBRERO = '''
import sqlite3, sys, time
sys.path.insert(0, {raiz!r})
from relevo import Motor, Obrero, clave_actual
m = Motor({base!r})
def efecto(n):
    time.sleep(0.01)
    c = sqlite3.connect({afuera!r}, timeout=30)
    c.execute("INSERT INTO efectos VALUES(?, ?)", (clave_actual(), n)); c.commit(); c.close()
    return n
@m.flujo
def f(ctx, n):
    for k in range(4):
        ctx.paso(f"p{{k}}", efecto, n)
    ctx.dormir("0.2s")
    return sum(ctx.paralelo([lambda c: c.paso("a", efecto, n), lambda c: c.paso("b", efecto, n)]))
if __name__ == "__main__":
    Obrero(m, hilos=4, turno=1.5).correr()
'''


class ProcesosDeVerdad(unittest.TestCase):
    def test_matar_obreros_a_la_fuerza(self):
        """Tres procesos trabajan sobre la misma base y se matan con kill -9 una y otra vez. Al final no falta ni sobra nada."""
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory() as d:
            base, afuera, codigo = (os.path.join(d, x) for x in ("r.db", "afuera.db", "obrero.py"))
            with open(codigo, "w", encoding="utf-8") as f:
                f.write(OBRERO.format(raiz=raiz, base=base, afuera=afuera))
            c = sqlite3.connect(afuera)
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("CREATE TABLE efectos(clave TEXT, n INTEGER)")
            c.commit()
            m = Motor(base)
            m.flujo("f")(lambda ctx, n: None)
            ids = [m.lanzar("f", n) for n in range(60)]

            def nuevo():
                return subprocess.Popen([sys.executable, codigo], stderr=subprocess.DEVNULL)
            vivos = [nuevo() for _ in range(3)]
            muertes, limite = 0, time.time() + 60
            try:
                while time.time() < limite:
                    hechas = m.almacen.uno("SELECT COUNT(*) n FROM ejecuciones WHERE estado='hecha'")["n"]
                    if hechas == len(ids):
                        break
                    time.sleep(0.25)
                    if muertes < 8:
                        vivos[muertes % 3].send_signal(signal.SIGKILL)
                        vivos[muertes % 3].wait()
                        vivos[muertes % 3] = nuevo()
                        muertes += 1
            finally:
                for p in vivos:
                    p.kill()
                    p.wait()
            estados = Counter(e["estado"] for e in m.almacen.todos("SELECT estado FROM ejecuciones"))
            self.assertEqual(estados, {"hecha": 60})
            self.assertEqual([m.almacen.ejecucion(i)["salida"] for i in ids], [2 * n for n in range(60)])
            efectos = Counter(k for (k,) in c.execute("SELECT clave FROM efectos"))
            self.assertEqual(len(efectos), 60 * 6)                      # cada paso se hizo
            repetidos = sum(v - 1 for v in efectos.values())
            self.assertLessEqual(repetidos, muertes * 8)                # solo se repite lo que un proceso tenía en la mano al morir
            self.assertGreater(m.almacen.uno("SELECT SUM(cortes) n FROM ejecuciones")["n"], 0)
            c.close()
            m.almacen.cerrar()
