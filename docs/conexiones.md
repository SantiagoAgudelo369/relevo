# Conexiones

```python
from relevo.conectores import Kommo, WhatsApp

kommo = Kommo("mi-cuenta", os.environ["KOMMO_TOKEN"])
wa = WhatsApp(os.environ["WA_TOKEN"], numero_id="1055...")

ctx.paso("mover", kommo.mover_lead, 5512, etapa=142, efecto=True)
ctx.paso("avisar", wa.plantilla, cliente["telefono"], "recordatorio", ["Ana", "3:00 p. m."], efecto=True, si_se_corta="parar")
```

| | Trae |
|---|---|
| `Kommo` | crear y mover leads, notas, tareas, buscar contacto |
| `HubSpot` | buscar contacto por correo, crear y cambiar objetos, mover negocios |
| `GoHighLevel` | crear o actualizar contacto, etiquetas, notas, mover oportunidad |
| `WhatsApp` | texto y plantillas por la API oficial de Meta |
| `Telegram` | texto |
| `Correo` | SMTP con el mismo identificador en cada reintento |

Son delgadas a propósito. Lo que falte sale por la misma puerta: `kommo.pedir("GET", "/api/v4/leads", params={"limit": 50})`.

## Hacer una propia

```python
from relevo.red import Conexion

class Facturador(Conexion):
    def __init__(self, token):
        super().__init__("https://api.facturador.example", {"Authorization": f"Bearer {token}"}, tapar=[token], respeta_clave=True)

    def crear(self, cliente, valor):
        return self.pedir("POST", "/facturas", json={"cliente": cliente, "valor": valor})
```

`tapar` borra el token de cualquier mensaje de error. `respeta_clave=True` dice que el otro lado reconoce `Idempotency-Key`, que Relevo manda sola.

Qué hace con cada respuesta:

| Respuesta | Qué pasa |
|---|---|
| 429, o 503 con `Retry-After` | espera lo que pidan y sigue |
| 5xx, 408, 425 | reintenta |
| otro 4xx | falla sin reintentar |
| no conectó | reintenta |
| salió y no hubo respuesta | `GET`, `PUT` y `PATCH` se reintentan; un `POST` queda en duda, salvo `respeta_clave` o `repetible=True` |
| cinco fallas seguidas | deja descansar al servicio 30 segundos |

No sigue redirecciones: podrían llevarse el token a otro sitio.

Los conectores se prueban contra un servidor de mentira que responde mal de todas esas formas. Antes de usar uno en serio, córrelo con tu cuenta en un caso pequeño.
