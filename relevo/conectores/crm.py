from ..red import Conexion


def _sin_vacios(d):
    return {k: v for k, v in d.items() if v is not None}


class Kommo(Conexion):
    """API v4 de Kommo. `cuenta` es el subdominio: https://<cuenta>.kommo.com"""

    def __init__(self, cuenta, token, base=None, **k):
        super().__init__(base or f"https://{cuenta}.kommo.com", {"Authorization": f"Bearer {token}"}, tapar=[token], **k)

    def crear_lead(self, nombre, precio=None, embudo=None, etapa=None, contacto=None):
        lead = _sin_vacios({"name": nombre, "price": precio, "pipeline_id": embudo, "status_id": etapa})
        if contacto:
            lead["_embedded"] = {"contacts": [{"id": contacto}]}
        return self.pedir("POST", "/api/v4/leads", json=[lead])["_embedded"]["leads"][0]["id"]

    def mover_lead(self, lead, etapa, embudo=None, precio=None):
        return self.pedir("PATCH", f"/api/v4/leads/{int(lead)}", json=_sin_vacios({"status_id": etapa, "pipeline_id": embudo, "price": precio}))

    def nota(self, lead, texto):
        return self.pedir("POST", f"/api/v4/leads/{int(lead)}/notes", json=[{"note_type": "common", "params": {"text": texto}}])

    def tarea(self, lead, texto, para):
        """`para` es la hora límite en segundos (epoch)."""
        return self.pedir("POST", "/api/v4/tasks", json=[{"text": texto, "complete_till": int(para), "entity_id": int(lead), "entity_type": "leads"}])

    def buscar_contacto(self, texto):
        r = self.pedir("GET", "/api/v4/contacts", params={"query": texto, "limit": 1})
        return r["_embedded"]["contacts"][0] if r else None


class HubSpot(Conexion):
    """API v3 de objetos de HubSpot, con el token de una app privada."""

    def __init__(self, token, base="https://api.hubapi.com", **k):
        super().__init__(base, {"Authorization": f"Bearer {token}"}, tapar=[token], **k)

    def contacto_por_correo(self, correo):
        filtro = {"filters": [{"propertyName": "email", "operator": "EQ", "value": correo}]}
        r = self.pedir("POST", "/crm/v3/objects/contacts/search", json={"filterGroups": [filtro], "limit": 1}, repetible=True)
        return r["results"][0] if r["results"] else None

    def crear(self, objeto, propiedades):
        return self.pedir("POST", f"/crm/v3/objects/{objeto}", json={"properties": propiedades})["id"]

    def cambiar(self, objeto, id_, propiedades):
        return self.pedir("PATCH", f"/crm/v3/objects/{objeto}/{id_}", json={"properties": propiedades})

    def mover_negocio(self, negocio, etapa):
        return self.cambiar("deals", negocio, {"dealstage": etapa})


class GoHighLevel(Conexion):
    """API 2.0 de GoHighLevel, con el token de una integración privada de la subcuenta."""

    def __init__(self, token, ubicacion, base="https://services.leadconnectorhq.com", **k):
        super().__init__(base, {"Authorization": f"Bearer {token}", "Version": "2021-07-28"}, tapar=[token], **k)
        self.ubicacion = ubicacion

    def contacto(self, **datos):
        """Crea o actualiza por teléfono o correo."""
        return self.pedir("POST", "/contacts/upsert", json={"locationId": self.ubicacion, **datos}, repetible=True)["contact"]["id"]

    def etiquetar(self, contacto, *etiquetas):
        return self.pedir("POST", f"/contacts/{contacto}/tags", json={"tags": list(etiquetas)}, repetible=True)

    def nota(self, contacto, texto):
        return self.pedir("POST", f"/contacts/{contacto}/notes", json={"body": texto})

    def mover_oportunidad(self, oportunidad, etapa, estado=None):
        return self.pedir("PUT", f"/opportunities/{oportunidad}", json=_sin_vacios({"pipelineStageId": etapa, "status": estado}))
