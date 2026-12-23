import unittest

from relevo import Motor, Permanente, RelojFalso
from relevo.diagrama import mermaid
from relevo.prueba import Banco


class Diagrama(unittest.TestCase):
    def test_ramas_y_textos_raros(self):
        m = Motor(reloj=RelojFalso(), semilla=1)
        self.addCleanup(m.almacen.cerrar)

        @m.flujo
        def f(ctx, _):
            ctx.ahora()
            ctx.paso('decir "hola" <b>', lambda: 1)
            ctx.paralelo({"ñame": lambda c: c.paso("a", lambda: 1), "b": lambda c: (c.dormir("1h"), c.paso("c", lambda: 1))})
            ctx.paso("fin", lambda: (_ for _ in ()).throw(Permanente("no")))
        b = Banco(m)
        i = b.correr("f")
        t = mermaid(b.ver(i), list(m.almacen.leer_diario(i).values()))
        self.assertIn("flowchart TD", t)
        self.assertNotIn("<b>", t)
        self.assertNotIn("ahora", t)                      # lo que solo es un dato no se dibuja
        nodos = {x.split("[")[0].split("(")[0].strip() for x in t.splitlines() if ":::" in x}
        flechas = [x.split() for x in t.splitlines() if "-->" in x]
        self.assertEqual(len(nodos), 6)
        self.assertEqual(nodos, {f[2] for f in flechas})   # todo nodo está conectado
        self.assertTrue(all(n.isascii() and n.replace("_", "").isalnum() for n in nodos), nodos)
        self.assertEqual(sum(f[2] == "p4" for f in flechas), 2)  # las dos ramas vuelven a juntarse
        self.assertIn(":::mal", t)
