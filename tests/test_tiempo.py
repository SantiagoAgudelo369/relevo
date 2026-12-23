import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from relevo import Cron, Horario, Motor, Permanente, RelojFalso, duracion
from relevo.prueba import Banco

BOG, NY = ZoneInfo("America/Bogota"), ZoneInfo("America/New_York")


def t(zona, *a):
    return datetime(*a, tzinfo=zona).timestamp()


class Tiempo(unittest.TestCase):
    def test_duraciones(self):
        for texto, vale in (("90s", 90), ("15m", 900), ("2h", 7200), ("1d", 86400), ("1h30m", 5400), (5, 5), (0.5, 0.5)):
            self.assertEqual(duracion(texto), vale)
        for malo in ("", "3 vacas", "-5m", "h", None):
            with self.assertRaises((ValueError, TypeError)):
                duracion(malo)

    def test_cron(self):
        c = Cron("30 7 * * 1-5", "America/Bogota")
        self.assertEqual(c.siguiente(t(BOG, 2026, 12, 25, 8)), t(BOG, 2026, 12, 28, 7, 30))  # viernes a lunes
        self.assertEqual(c.siguiente(t(BOG, 2026, 12, 28, 7, 30)), t(BOG, 2026, 12, 29, 7, 30))  # nunca el mismo momento
        self.assertEqual(Cron("0 0 29 2 *").siguiente(t(BOG, 2026, 1, 1)), t(BOG, 2028, 2, 29))
        for malo in ("* * * *", "61 * * * *", "* * 31 2 *", "a * * * *", "*/0 * * * *"):
            with self.assertRaises(ValueError, msg=malo):
                Cron(malo).siguiente(0)

    def test_cambio_de_hora(self):
        c = Cron("30 2 * * *", "America/New_York")
        vistos, x = [], t(NY, 2026, 3, 7, 0)
        for _ in range(3):
            x = c.siguiente(x)
            vistos.append(datetime.fromtimestamp(x, NY).day)
        self.assertEqual(len(set(vistos)), len(vistos))  # el día sin 2:30 no la inventa dos veces
        c = Cron("30 1 * * *", "America/New_York")
        a = c.siguiente(t(NY, 2026, 11, 1, 0))
        b = c.siguiente(a)
        self.assertEqual(datetime.fromtimestamp(b, NY).day, 2)  # el día con dos 1:30 corre una sola vez

    def test_horario(self):
        h = Horario("lun-vie 8:00-18:00, sab 9:00-13:00", "America/Bogota", ["2026-12-25"])
        self.assertEqual(h.siguiente(t(BOG, 2026, 12, 24, 10)), t(BOG, 2026, 12, 24, 10))
        self.assertEqual(h.siguiente(t(BOG, 2026, 12, 24, 19)), t(BOG, 2026, 12, 26, 9))  # el 25 es festivo
        self.assertEqual(h.siguiente(t(BOG, 2026, 12, 26, 13)), t(BOG, 2026, 12, 28, 8))

    def test_politicas_en_un_flujo(self):
        m = Motor(reloj=RelojFalso(t(BOG, 2026, 12, 21, 17, 59)), semilla=1)
        self.addCleanup(m.almacen.cerrar)
        m.politica("clientes", horario="lun-vie 8:00-18:00", tope_dia=2)
        salio = []

        @m.flujo
        def aviso(ctx, n):
            ctx.paso("mandar", lambda: salio.append((n, m.reloj.ahora())), politica="clientes")
        b = Banco(m)
        for n in range(5):
            m.lanzar("aviso", n)
            m.reloj.avanzar(20)
        b.seguir()
        dias = [datetime.fromtimestamp(x, BOG).strftime("%d %H") for _, x in salio]
        self.assertEqual(len(salio), 5)
        self.assertEqual([dias.count(d) for d in sorted(set(dias))], [2, 2, 1])
        for _, x in salio:
            self.assertTrue(8 <= datetime.fromtimestamp(x, BOG).hour < 18)

    def test_una_politica_que_no_existe_se_dice(self):
        m = Motor(reloj=RelojFalso())
        self.addCleanup(m.almacen.cerrar)

        @m.flujo
        def f(ctx, _):
            ctx.paso("x", lambda: 1, politica="nada")
        i = Banco(m).correr("f")
        self.assertIn("nada", m.almacen.ejecucion(i)["error"])
        self.assertTrue(issubclass(Permanente, Exception))
