import re

from ..errores import Permanente
from ..red import Conexion


class WhatsApp(Conexion):
    """API oficial de Meta (Cloud API). Meta no reconoce Idempotency-Key: un envío sin respuesta queda en duda y no se repite solo."""

    def __init__(self, token, numero_id, version="v23.0", base="https://graph.facebook.com", **k):
        super().__init__(f"{base.rstrip('/')}/{version}/{numero_id}", {"Authorization": f"Bearer {token}"}, tapar=[token], **k)

    def _mandar(self, a, cuerpo):
        a = re.sub(r"\D", "", str(a))
        if not 8 <= len(a) <= 15:
            raise Permanente(f"el teléfono {a!r} no sirve: va con indicativo de país")
        return self.pedir("POST", "/messages", json={"messaging_product": "whatsapp", "to": a, **cuerpo})["messages"][0]["id"]

    def texto(self, a, texto):
        """Solo sirve dentro de las 24 horas siguientes al último mensaje de la persona."""
        return self._mandar(a, {"type": "text", "text": {"body": texto}})

    def plantilla(self, a, nombre, variables=(), idioma="es"):
        p = {"name": nombre, "language": {"code": idioma}}
        if variables:
            p["components"] = [{"type": "body", "parameters": [{"type": "text", "text": str(v)} for v in variables]}]
        return self._mandar(a, {"type": "template", "template": p})


class Telegram(Conexion):
    def __init__(self, token, base="https://api.telegram.org", **k):
        super().__init__(f"{base.rstrip('/')}/bot{token}", tapar=[token], **k)

    def texto(self, chat, texto):
        return self.pedir("POST", "/sendMessage", json={"chat_id": chat, "text": texto})["result"]["message_id"]
