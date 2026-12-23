import os
import subprocess
import sys
import tempfile
import unittest


class LineaDeComandos(unittest.TestCase):
    def test_de_punta_a_punta(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory() as d:
            base = os.path.join(d, "r.db")
            with open(os.path.join(d, "flujos.py"), "w", encoding="utf-8") as f:
                f.write(f"from relevo import Motor, Permanente\nmotor = Motor({base!r})\n@motor.flujo\ndef saludo(ctx, d):\n"
                        "    if d == 'mal':\n        raise Permanente('no se puede')\n    return ctx.paso('hola', lambda: f'hola {d}')\n")

            def relevo(*a):
                r = subprocess.run([sys.executable, "-m", "relevo", "--base", base, *a], cwd=d, env={**os.environ, "PYTHONPATH": raiz, "PYTHONUTF8": "1"},
                                   capture_output=True, text=True, encoding="utf-8")
                return r.returncode, r.stdout + r.stderr
            i = relevo("lanzar", "flujos.py", "saludo", '"Ana"')[1].strip()
            self.assertIn("pendiente", relevo("ver")[1])
            self.assertIn("saludo v1", relevo("ver", i)[1])
            self.assertEqual(relevo("cancelar", i), (0, "listo\n"))
            self.assertEqual(relevo("reintentar", i)[0], 1)
            self.assertIn('"ejecuciones": 1', relevo("respaldar", os.path.join(d, "c.db"))[1])
            self.assertIn("no hay un flujo", relevo("lanzar", "flujos.py", "nada")[1])
            self.assertIn("no hay una ejecución", relevo("ver", "zz")[1])
            self.assertNotIn("Traceback", relevo("lanzar", "flujos.py", "saludo", "{mal")[1])
            relevo("lanzar", "flujos.py", "saludo", '"Eva"')
            self.assertEqual(relevo("repasar", "flujos.py"), (0, "1 repasadas, 0 con problemas\n"))
            with open(os.path.join(d, "otros.py"), "w", encoding="utf-8") as f:
                f.write(f"from relevo import Motor\nmotor = Motor({base!r})\n")
            self.assertIn("sin código", relevo("repasar", "otros.py")[1])
            self.assertEqual(relevo("repasar", "otros.py")[0], 1)
            self.assertIn("no existe la base", relevo("repasar", "flujos.py", "--contra", "nada.db")[1])
