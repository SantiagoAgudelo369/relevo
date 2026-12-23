import time
import unittest

from relevo import Incierto, Motor, Permanente, Reintentar, RelojFalso, clave_actual, intento_actual
from relevo.prueba import Banco


class Base(unittest.TestCase):
    def setUp(self):
        self.avisos = []
        self.m = Motor(reloj=RelojFalso(), semilla=1, al_fallar=self.avisos.append)
        self.b = Banco(self.m)
        self.addCleanup(self.m.almacen.cerrar)

    def estado(self, i):
        return self.b.ver(i)["estado"]


class Pasos(Base):
    def test_reintenta_con_la_misma_clave_y_espera_cada_vez_mas(self):
        vistos = []

        def cobrar():
            vistos.append((clave_actual(), intento_actual(), self.m.reloj.ahora()))
            if len(vistos) < 4:
                raise ConnectionError("se cayó la red")
            return "ok"

        @self.m.flujo
        def f(ctx, _):
            return ctx.paso("cobrar", cobrar, espera="10s")
        i = self.b.correr("f")
        self.assertEqual(self.b.ver(i)["salida"], "ok")
        self.assertEqual(len({c for c, _, _ in vistos}), 1)
        self.assertEqual([n for _, n, _ in vistos], [1, 2, 3, 4])
        pausas = [b[2] - a[2] for a, b in zip(vistos, vistos[1:])]
        self.assertTrue(8 <= pausas[0] <= 12 and 16 <= pausas[1] <= 24 and 32 <= pausas[2] <= 48, pausas)

    def test_un_error_permanente_no_se_repite(self):
        n = []

        @self.m.flujo
        def f(ctx, _):
            ctx.paso("x", lambda: n.append(1) or (_ for _ in ()).throw(Permanente("la cédula no existe")))
        i = self.b.correr("f")
        self.assertEqual((len(n), self.estado(i)), (1, "fallida"))
        self.assertIn("la cédula no existe", self.b.ver(i)["error"])

    def test_espera_lo_que_pide_el_otro_lado(self):
        n = []

        def fn():
            n.append(self.m.reloj.ahora())
            if len(n) == 1:
                raise Reintentar("muchas peticiones", en=300)

        @self.m.flujo
        def f(ctx, _):
            ctx.paso("x", fn)
        self.b.correr("f")
        self.assertGreaterEqual(n[1] - n[0], 300)

    def test_tiempo_maximo(self):
        @self.m.flujo
        def f(ctx, _):
            ctx.paso("lento", time.sleep, 5, tiempo=0.05, reintentos=0)
        a = time.monotonic()
        i = self.b.correr("f")
        self.assertLess(time.monotonic() - a, 2)
        self.assertIn("TiempoAgotado", self.b.ver(i)["error"])

    def test_lo_que_no_es_json_se_dice_claro(self):
        @self.m.flujo
        def f(ctx, _):
            ctx.paso("x", object)
        self.assertIn("se guarda como JSON", self.b.ver(self.b.correr("f"))["error"])

    def test_reintentar_sigue_desde_el_paso_que_fallo(self):
        cuenta, roto = {"a": 0, "b": 0}, [True]

        def paso(n):
            cuenta[n] += 1
            if n == "b" and roto:
                raise Permanente("roto")
            return n

        @self.m.flujo
        def f(ctx, _):
            return ctx.paso("a", paso, "a") + ctx.paso("b", paso, "b")
        i = self.b.correr("f")
        self.assertEqual(self.estado(i), "fallida")
        roto.clear()
        self.assertTrue(self.m.reintentar(i))
        self.b.seguir()
        self.assertEqual((self.b.ver(i)["salida"], cuenta), ("ab", {"a": 1, "b": 2}))
        self.assertFalse(self.m.reintentar(i))

    def test_ensayo_no_toca_el_mundo(self):
        salio = []

        @self.m.flujo
        def f(ctx, _):
            total = ctx.paso("calcular", lambda: 42)
            return [total, ctx.paso("mandar", salio.append, "hola", efecto=True, simular=lambda t: f"mandaría: {t}")]
        i = self.b.correr("f", ensayo=True)
        self.assertEqual((self.b.ver(i)["salida"], salio), ([42, "mandaría: hola"], []))
        self.b.correr("f")
        self.assertEqual(salio, ["hola"])


class EnDuda(Base):
    def armar(self):
        self.mandados = []

        def mandar():
            self.mandados.append(1)
            if len(self.mandados) == 1:
                raise Incierto("se cortó la conexión después de mandar")
            return "msg-2"

        @self.m.flujo
        def f(ctx, _):
            return ctx.paso("mandar", mandar)
        i = self.b.correr("f")
        self.assertEqual((self.estado(i), len(self.mandados)), ("en_duda", 1))
        return i

    def test_si_se_hizo_no_se_repite(self):
        i = self.armar()
        self.m.resolver_duda(i, True, "msg-1", "Ana")
        self.b.seguir()
        self.assertEqual((self.b.ver(i)["salida"], len(self.mandados)), ("msg-1", 1))

    def test_si_no_se_hizo_se_manda(self):
        i = self.armar()
        self.m.resolver_duda(i, False, por="Ana")
        self.b.seguir()
        self.assertEqual((self.b.ver(i)["salida"], len(self.mandados)), ("msg-2", 2))


class Esperas(Base):
    def test_dormir_y_senal(self):
        @self.m.flujo
        def f(ctx, d):
            ctx.dormir("3d")
            return ctx.esperar("pago", d["factura"], maximo="5d", si_vence="no pagó")
        a, b = (self.m.lanzar("f", {"factura": n}) for n in (1, 2))
        self.m.senal("pago", 1, {"valor": 90000})  # llega antes de que alguien la espere
        self.b.seguir()
        self.assertEqual([self.b.ver(x)["salida"] for x in (a, b)], [{"valor": 90000}, "no pagó"])

    def test_aprobacion(self):
        @self.m.flujo
        def f(ctx, d):
            r = ctx.aprobar("¿Mando el descuento?", detalle=d, para="gerencia", maximo="2d", si_vence="no")
            return ["mandado", r.por] if r else ["quieto", r.vencida]
        a, b, c = (self.m.lanzar("f", {"valor": n}) for n in range(3))
        for _ in range(3):
            self.b.turno()
        ap = {x["ejecucion"]: x["id"] for x in self.m.almacen.aprobaciones()}
        self.assertTrue(self.m.responder(ap[a], "sí", "Ana"))
        self.assertFalse(self.m.responder(ap[a], "no", "Luis"))  # ya contestaron
        with self.assertRaises(ValueError):
            self.m.responder(ap[b], "tal vez", "Ana")
        self.m.responder(ap[b], "no", "Ana")
        self.b.seguir()
        self.assertEqual([self.b.ver(x)["salida"] for x in (a, b, c)], [["mandado", "Ana"], ["quieto", False], ["quieto", True]])

    def test_cron_no_repite_ni_se_pone_al_dia_a_lo_loco(self):
        corridas = []

        @self.m.flujo(cron="0 8 * * *")
        def diario(ctx, d):
            corridas.append(d["programada"][:10])
        self.b.adelantar("3d")
        self.assertEqual(len(corridas), 3)
        self.m.reloj.avanzar(10 * 86400)  # el equipo estuvo apagado diez días
        self.m.revisar_crones(), self.m.revisar_crones()
        self.b.turno(5)
        self.assertEqual(len(corridas), 4)


class Ramas(Base):
    def test_paralelo_junta_y_deshace_en_orden_inverso(self):
        hechos = []

        def hacer(x):
            hechos.append(f"+{x}")
            return x

        @self.m.flujo
        def f(ctx, falla):
            ctx.paso("crm", hacer, "crm", deshacer=lambda r: hechos.append(f"-{r}"))
            self.m.reloj.avanzar(1)

            def cobro(c):
                c.dormir("1h")
                if falla:
                    c.paso("cobrar", lambda: (_ for _ in ()).throw(Permanente("tarjeta vencida")))
                return "cobrado"
            r = ctx.paralelo({"correo": lambda c: c.paso("correo", hacer, "correo", deshacer=lambda r: hechos.append(f"-{r}")), "cobro": cobro})
            return r
        i = self.b.correr("f", False)
        self.assertEqual(self.b.ver(i)["salida"], {"correo": "correo", "cobro": "cobrado"})
        hechos.clear()
        i = self.b.correr("f", True)
        self.assertEqual((self.estado(i), hechos), ("deshecha", ["+crm", "+correo", "-correo", "-crm"]))
        self.assertIn("tarjeta vencida", self.b.ver(i)["error"])

    def test_mas_de_diez_pasos_se_deshacen_en_orden(self):
        orden = []

        @self.m.flujo
        def f(ctx, _):
            for n in range(12):
                ctx.paso(f"p{n}", lambda n=n: n, deshacer=orden.append)
            raise Permanente("ya no")
        self.b.correr("f")
        self.assertEqual(orden, list(range(11, -1, -1)))

    def test_paralelo_vacio_y_lista(self):
        @self.m.flujo
        def f(ctx, _):
            return [ctx.paralelo({}), ctx.paralelo([lambda c, n=n: c.paso("doble", lambda: n * 2) for n in range(5)])]
        self.assertEqual(self.b.ver(self.b.correr("f"))["salida"], [{}, [0, 2, 4, 6, 8]])

    def test_hijo_y_su_falla(self):
        @self.m.flujo
        def hijo(ctx, n):
            ctx.dormir("1h")
            if n < 0:
                raise Permanente("negativo")
            return n * 2

        @self.m.flujo
        def padre(ctx, n):
            return ctx.hijo("hijo", n)
        self.assertEqual(self.b.ver(self.b.correr("padre", 4))["salida"], 8)
        i = self.b.correr("padre", -1)
        self.assertEqual(self.estado(i), "fallida")
        self.assertIn("negativo", self.b.ver(i)["error"])

    def test_cancelar_arrastra_a_los_hijos(self):
        @self.m.flujo
        def hijo(ctx, _):
            ctx.esperar("nunca")

        @self.m.flujo
        def padre(ctx, _):
            ctx.hijo("hijo")
        i = self.b.correr("padre")
        self.assertTrue(self.m.cancelar(i, "ya no"))
        self.assertEqual([e["estado"] for e in self.m.almacen.buscar()], ["cancelada", "cancelada"])

    def test_si_no_se_puede_deshacer_lo_dice(self):
        def no():
            raise Permanente("el CRM no deja borrar")

        @self.m.flujo
        def f(ctx, _):
            ctx.paso("crear", lambda: 1, deshacer=lambda _r: no())
            raise Permanente("falló después")
        i = self.b.correr("f")
        self.assertEqual(self.estado(i), "fallida")
        self.assertIn("no se pudo deshacer: deshacer crear", self.b.ver(i)["error"])


class Cambios(Base):
    def test_avisa_si_el_codigo_cambio_en_mitad(self):
        self.m.flujo("f")(lambda ctx, _: (ctx.paso("a", lambda: 1), ctx.dormir("1d"), ctx.paso("b", lambda: 2)))
        i = self.m.lanzar("f")
        self.b.turno()
        self.m.flujos.clear()
        self.m.flujo("f")(lambda ctx, _: (ctx.paso("otra cosa", lambda: 1), ctx.dormir("1d")))
        self.b.seguir()
        self.assertEqual(self.estado(i), "fallida")
        self.assertIn("NoDeterminista", self.b.ver(i)["error"])

    def test_cada_ejecucion_termina_con_su_version(self):
        self.m.flujo("f", version=1)(lambda ctx, _: (ctx.dormir("1d"), "vieja")[1])
        i = self.m.lanzar("f")
        self.b.turno()
        self.m.flujo("f", version=2)(lambda ctx, _: "nueva")
        j = self.m.lanzar("f")
        self.b.seguir()
        self.assertEqual([self.b.ver(x)["salida"] for x in (i, j)], ["vieja", "nueva"])

    def test_parche(self):
        self.m.flujo("f")(lambda ctx, _: [ctx.dormir("1d"), ctx.paso("fin", lambda: "x")])
        i = self.m.lanzar("f")
        self.b.turno()
        self.m.flujos.clear()

        def f(ctx, _):
            extra = ctx.paso("extra", lambda: "nuevo") if ctx.parche("con extra") else None
            ctx.dormir("1d")
            return [extra, ctx.paso("fin", lambda: "x")]
        self.m.flujo("f")(f)
        j = self.m.lanzar("f")
        self.b.seguir()
        self.assertEqual([self.b.ver(x)["salida"] for x in (i, j)], [[None, "x"], ["nuevo", "x"]])


class Fallas(Base):
    def test_mil_errores_iguales_son_una_falla(self):
        @self.m.flujo
        def f(ctx, n):
            ctx.paso("buscar", lambda: (_ for _ in ()).throw(Permanente(f"el cliente {n} no existe")))
        for n in range(30):
            self.b.correr("f", n)
        [falla] = self.m.almacen.todos("SELECT * FROM fallas")
        self.assertEqual((falla["veces"], len(self.avisos)), (30, 1))
        self.m.almacen.cerrar_falla(falla["huella"], "Ana")
        self.b.correr("f", 99)
        self.assertEqual([a["novedad"] for a in self.avisos], ["nueva", "volvio"])

    def test_un_aviso_roto_no_dana_nada(self):
        self.m.al_fallar = lambda f: 1 / 0
        self.m.flujo("f")(lambda ctx, _: ctx.paso("x", lambda: (_ for _ in ()).throw(Permanente("no"))))
        with self.assertLogs("relevo"):
            self.assertEqual(self.estado(self.b.correr("f")), "fallida")
