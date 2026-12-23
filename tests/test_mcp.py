import io
import json
import unittest

from relevo import Motor, RelojFalso
from relevo.mcp import servir


class Asistente(unittest.TestCase):
    def setUp(self):
        self.m = Motor(reloj=RelojFalso(), semilla=1)
        self.addCleanup(self.m.almacen.cerrar)
        self.m.flujo("cobro")(lambda ctx, d: ctx.aprobar("¿Cobro?").opcion)

    def test_conversacion_completa(self):
        entra = io.StringIO("\n".join(json.dumps(x) for x in (
            {"id": 1, "method": "initialize", "params": {}}, {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"},
            {"id": 3, "method": "tools/call", "params": {"name": "lanzar", "arguments": {"flujo": "cobro", "datos": {"x": 1}}}},
            {"id": 4, "method": "tools/call", "params": {"name": "ver", "arguments": {"id": "zz"}}}, {"id": 5, "method": "raro"})) + "\nbasura\n")
        sale = io.StringIO()
        servir(self.m, entra, sale)
        r = [json.loads(x) for x in sale.getvalue().splitlines()]
        self.assertEqual([x["id"] for x in r], [1, 2, 3, 4, 5, None])
        self.assertTrue(r[3]["result"]["isError"])
        self.assertEqual(self.m.almacen.buscar()[0]["ensayo"], 1)  # por aquí todo sale en ensayo
