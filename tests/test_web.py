import hashlib
import hmac
import http.client
import json
import unittest

from relevo import Motor, Permanente, RelojFalso
from relevo.prueba import Banco
from relevo.web import Servidor


class Web(unittest.TestCase):
    def setUp(self):
        self.m = Motor(reloj=RelojFalso(), semilla=1)
        self.m.entrada("tienda", evento=lambda d: d["id"], secreto="clave-de-prueba", senales=lambda d: [("pago", d["factura"], d)])

        @self.m.flujo(al_recibir="tienda")
        def pedido(ctx, d):
            """Atiende un pedido de la tienda."""
            return d["factura"]

        @self.m.flujo
        def cobro(ctx, d):
            return bool(ctx.aprobar("¿Cobro?")) and ctx.esperar("pago", d)["id"]

        @self.m.flujo
        def malo(ctx, _):
            ctx.paso("x", lambda: (_ for _ in ()).throw(Permanente("<b>no</b>")))
        self.b = Banco(self.m)
        self.s = Servidor(self.m, 0).arrancar()
        self.addCleanup(self.m.almacen.cerrar)
        self.addCleanup(self.s.parar)

    def pedir(self, metodo, ruta, cuerpo=None, puerto=None, **cab):
        c = http.client.HTTPConnection("127.0.0.1", puerto or self.s.puerto, timeout=5)
        cab = {k.replace("_", "-"): v for k, v in cab.items()}
        c.request(metodo, ruta, cuerpo if isinstance(cuerpo, (bytes, type(None))) else json.dumps(cuerpo), {"X-Relevo": "1", **cab})
        r = c.getresponse()
        t = r.read()
        c.close()
        return r.status, (json.loads(t) if "json" in r.headers["Content-Type"] else t.decode())

    def test_webhook_firmado_y_repetido(self):
        cuerpo = json.dumps({"id": "ev1", "factura": 412}).encode()
        firma = hmac.new(b"clave-de-prueba", cuerpo, hashlib.sha256).hexdigest()
        self.assertEqual(self.pedir("POST", "/entrada/tienda", cuerpo)[0], 401)
        self.assertEqual(self.pedir("POST", "/entrada/tienda", cuerpo + b" ", X_Signature=firma)[0], 401)
        r = [self.pedir("POST", "/entrada/tienda", cuerpo, X_Signature=f"sha256={firma}") for _ in range(3)]
        self.assertEqual([x[1]["repetido"] for x in r], [False, True, True])
        self.assertEqual(len(self.m.almacen.buscar(flujo="pedido")), 1)
        self.assertEqual(len(self.m.almacen.todos("SELECT * FROM senales")), 1)
        self.assertEqual(self.pedir("POST", "/entrada/otra", cuerpo)[0], 404)

    def test_operar_desde_el_panel(self):
        codigo, r = self.pedir("POST", "/api/ejecuciones", {"flujo": "cobro", "datos": 412, "etiquetas": {"cliente": "La 80"}})
        self.assertEqual(codigo, 201)
        self.b.seguir()
        [ap] = self.pedir("GET", "/api/aprobaciones")[1]
        self.assertEqual(self.pedir("POST", f"/api/aprobaciones/{ap['id']}", {"opcion": "sí", "por": "Ana"}), (200, {"ok": True}))
        self.pedir("POST", "/api/senales", {"nombre": "pago", "clave": 412, "datos": {"id": "p9"}})
        self.b.seguir()
        e = self.pedir("GET", f"/api/ejecuciones/{r['id']}")[1]
        self.assertEqual((e["estado"], e["salida"], [p["estado"] for p in e["pasos"]]), ("hecha", "p9", ["hecho", "hecho"]))
        self.assertEqual(len(self.pedir("GET", "/api/ejecuciones?texto=La%2080")[1]), 1)
        self.assertEqual(self.pedir("GET", "/api/ejecuciones?texto=%25")[1], [])  # el % se busca como letra

    def test_fallas_y_metricas(self):
        i = self.b.correr("malo")
        [f] = self.pedir("GET", "/api/fallas")[1]
        self.assertEqual(self.pedir("POST", f"/api/ejecuciones/{i}/reintentar", {}), (200, {"ok": True}))
        self.assertEqual(self.pedir("POST", f"/api/fallas/{f['huella']}/cerrar", {"por": "Ana"}), (200, {"ok": True}))
        t = self.pedir("GET", "/metricas")[1]
        self.assertIn("relevo_fallas_abiertas 0", t)
        self.assertEqual(self.pedir("GET", "/salud")[0], 503)  # no hay obrero

    def test_errores_del_que_llama(self):
        for metodo, ruta, cuerpo, codigo in (("POST", "/api/ejecuciones", {}, 400), ("POST", "/api/ejecuciones", {"flujo": "no"}, 404), ("POST", "/api/ejecuciones", b"{", 400),
                                             ("POST", "/api/ejecuciones", [1], 400), ("GET", "/api/ejecuciones/ffff", None, 404), ("GET", "/api/ejecuciones?limite=x", None, 400),
                                             ("GET", "/../cli.py", None, 404), ("POST", "/nada", {}, 404)):
            with self.subTest(ruta=ruta, cuerpo=cuerpo):
                self.assertEqual(self.pedir(metodo, ruta, cuerpo)[0], codigo)

    def test_una_pagina_ajena_no_puede_mandar_ordenes(self):
        self.assertEqual(self.pedir("POST", "/api/ejecuciones", {"flujo": "cobro"}, X_Relevo="0")[0], 401)
        self.assertEqual(self.pedir("GET", "/api/resumen", Host="malo.example")[0], 401)

    def test_con_clave(self):
        s = Servidor(self.m, 0, clave="s3creta").arrancar()
        self.addCleanup(s.parar)
        self.assertEqual(self.pedir("GET", "/api/resumen", puerto=s.puerto)[0], 401)
        self.assertEqual(self.pedir("GET", "/api/resumen", puerto=s.puerto, Authorization="Bearer s3creta")[0], 200)

    def test_no_se_abre_a_la_red_sin_proteccion(self):
        with self.assertRaisesRegex(ValueError, "RELEVO_CLAVE"):
            Servidor(self.m, 0, "0.0.0.0")
        self.m.entrada("abierta")
        with self.assertRaisesRegex(ValueError, "abierta"):
            Servidor(self.m, 0, "0.0.0.0", clave="x")

    def test_avisa_en_vivo(self):
        c = http.client.HTTPConnection("127.0.0.1", self.s.puerto, timeout=5)
        c.request("GET", "/api/vivo")
        r = c.getresponse()
        self.assertEqual(r.readline(), b"data: cambio\n")
        r.readline()
        self.m.lanzar("cobro", 1)
        self.assertEqual(r.readline(), b"data: cambio\n")
        c.close()
