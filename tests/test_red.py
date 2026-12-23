import unittest

from relevo import Incierto, Permanente, Reintentar
from relevo.conectores import Correo, GoHighLevel, HubSpot, Kommo, Telegram, WhatsApp
from relevo.red import Conexion, ErrorTemporal, Interruptor
from tests.servidor_falso import ServidorFalso


class Red(unittest.TestCase):
    def test_cada_respuesta_mala_se_traduce_bien(self):
        casos = [((429, {}, {"Retry-After": "7"}), Reintentar), ((503, {}, {"Retry-After": "3"}), Reintentar), ((500, {"e": 1}, {}), ErrorTemporal),
                 ((404, {"e": "no"}, {}), Permanente), ((302, {}, {"Location": "http://otro.example"}), Permanente), ("corta", ErrorTemporal), ("basura", ErrorTemporal)]
        for respuesta, error in casos:
            with self.subTest(respuesta), ServidorFalso([respuesta]) as s, self.assertRaises(error) as x:
                Conexion(s.base).pedir("GET", "/x")
            if respuesta[0] == 429:
                self.assertEqual(x.exception.en, 7)

    def test_un_post_sin_respuesta_queda_en_duda(self):
        for modo in ("cuelga", "corta", "basura"):
            with self.subTest(modo), ServidorFalso([modo]) as s, self.assertRaises(Incierto):
                Conexion(s.base, tiempo=0.4).pedir("POST", "/mensajes", json={})
        with ServidorFalso(["corta"]) as s, self.assertRaises(ErrorTemporal):
            Conexion(s.base, respeta_clave=True).pedir("POST", "/mensajes", json={})

    def test_si_ni_siquiera_conecto_se_puede_repetir(self):
        with self.assertRaises(ErrorTemporal):
            Conexion("http://127.0.0.1:9").pedir("POST", "/x", json={})

    def test_el_token_no_sale_en_los_errores(self):
        with ServidorFalso([(400, {"dijiste": "abc-123-xyz"}, {})]) as s, self.assertRaises(Permanente) as x:
            Telegram("abc-123-xyz", base=s.base).texto(1, "hola")
        self.assertNotIn("abc-123-xyz", str(x.exception))
        self.assertIn("***", str(x.exception))

    def test_interruptor(self):
        hora = [0.0]
        i = Interruptor(fallas=3, descanso=30, reloj=lambda: hora[0])
        with ServidorFalso(siempre=(500, {}, {})) as s:
            c = Conexion(s.base, interruptor=i)
            for _ in range(3):
                with self.assertRaises(ErrorTemporal):
                    c.pedir("GET", "/")
            with self.assertRaises(Reintentar):
                c.pedir("GET", "/")
            self.assertEqual(len(s.pedidos), 3)  # la cuarta ni salió
            hora[0], s.siempre = 31.0, (200, {"ok": 1}, {})
            self.assertEqual(c.pedir("GET", "/"), {"ok": 1})


class Conectores(unittest.TestCase):
    def pedir(self, respuesta, armar, usar):
        with ServidorFalso([(200, respuesta, {})]) as s:
            return usar(armar(s.base)), s.pedidos[0]

    def test_kommo(self):
        r, p = self.pedir({"_embedded": {"leads": [{"id": 55}]}}, lambda b: Kommo("x", "t", base=b), lambda k: k.crear_lead("Panadería", precio=100, etapa=3))
        self.assertEqual((r, p["ruta"], p["json"]), (55, "/api/v4/leads", [{"name": "Panadería", "price": 100, "status_id": 3}]))
        self.assertEqual(p["cabeceras"]["Authorization"], "Bearer t")
        _, p = self.pedir({}, lambda b: Kommo("x", "t", base=b), lambda k: k.mover_lead("55", 142))
        self.assertEqual((p["metodo"], p["ruta"], p["json"]), ("PATCH", "/api/v4/leads/55", {"status_id": 142}))

    def test_hubspot(self):
        r, p = self.pedir({"results": []}, lambda b: HubSpot("t", base=b), lambda h: h.contacto_por_correo("a@b.co"))
        self.assertIsNone(r)
        self.assertEqual(p["json"]["filterGroups"][0]["filters"][0]["value"], "a@b.co")
        _, p = self.pedir({}, lambda b: HubSpot("t", base=b), lambda h: h.mover_negocio(9, "closedwon"))
        self.assertEqual((p["metodo"], p["ruta"]), ("PATCH", "/crm/v3/objects/deals/9"))

    def test_gohighlevel(self):
        r, p = self.pedir({"contact": {"id": "c1"}}, lambda b: GoHighLevel("t", "loc", base=b), lambda g: g.contacto(phone="+573001112233"))
        self.assertEqual((r, p["json"]), ("c1", {"locationId": "loc", "phone": "+573001112233"}))
        self.assertEqual(p["cabeceras"]["Version"], "2021-07-28")

    def test_whatsapp(self):
        r, p = self.pedir({"messages": [{"id": "w1"}]}, lambda b: WhatsApp("t", "99", base=b), lambda w: w.plantilla("+57 300 111 2233", "recordatorio", ["Ana", 3]))
        self.assertEqual((r, p["ruta"], p["json"]["to"]), ("w1", "/v23.0/99/messages", "573001112233"))
        self.assertEqual([x["text"] for x in p["json"]["template"]["components"][0]["parameters"]], ["Ana", "3"])
        with self.assertRaises(Permanente):
            WhatsApp("t", "99").texto("123", "hola")

    def test_correo_no_deja_meter_cabeceras(self):
        c = Correo("s", "yo@x.co", "p")
        self.assertEqual(c.armar("a@b.co", "Hola", "texto")["To"], "a@b.co")
        with self.assertRaises(Permanente):
            c.armar("a@b.co", "Hola\nBcc: otro@x.co", "texto")
