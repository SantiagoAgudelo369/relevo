# Operar

## Correr

```bash
relevo correr flujos.py                     # obrero y panel
relevo correr flujos.py --sin-panel --hilos 4
relevo correr flujos.py --ensayo            # no sale nada hacia afuera
```

Se pueden levantar varios a la vez sobre la misma base, en la misma máquina. Para dejarlo fijo hay una [unidad de systemd](../despliegue/relevo.service) y un [Dockerfile](../despliegue/Dockerfile).

Con `Ctrl+C` o `SIGTERM` deja de tomar trabajo y termina lo que tiene en la mano.

## El panel

La tecla `/` busca, `j` y `k` bajan y suben. A la izquierda están las preguntas por responder y las fallas abiertas. Al lado de cada ejecución se ve cuánto tardó cada paso y qué devolvió.

**En duda** quiere decir que un envío se cortó y no se sabe si alcanzó a salir. Se revisa en el otro sistema y se responde «Sí alcanzó a salir» o «No salió, repetir».

Sin clave, el panel solo atiende en el mismo equipo. Para abrirlo a la red:

```bash
RELEVO_CLAVE=... relevo correr flujos.py --direccion 0.0.0.0
```

y delante un proxy con HTTPS. Si una entrada de webhooks no tiene con qué revisar la firma, Relevo se niega a abrirse.

## La terminal

```bash
relevo ver --estado fallida
relevo ver 1a29fc51822ef2ad498
relevo ver 1a29fc51822ef2ad498 --diagrama
relevo fallas
relevo repasar flujos.py
relevo reintentar <id>
relevo resolver <id> se-hizo --por Ana
relevo respaldar copia.db
relevo podar 90d
```

`respaldar` copia en caliente, abre la copia y revisa que esté íntegra. `--diagrama` escribe la ejecución en Mermaid: se pega en GitHub, Notion u Obsidian y sale dibujada. `repasar` prueba el código nuevo contra lo que está corriendo ([cómo](guia.md#cambiar-un-flujo-que-ya-está-corriendo)). La base se dice con `--base` o con `RELEVO_BASE`.

## La API

| Ruta | |
|---|---|
| `GET /api/resumen` | conteos, flujos, obreros |
| `GET /api/ejecuciones?estado=&flujo=&texto=` | buscar |
| `GET /api/ejecuciones/<id>` | una, con sus pasos |
| `POST /api/ejecuciones` | `{"flujo", "datos", "clave", "etiquetas", "ensayo", "en"}` |
| `POST /api/ejecuciones/<id>/reintentar` | también `cancelar` y `resolver` |
| `POST /api/senales` | `{"nombre", "clave", "datos"}` |
| `GET /api/aprobaciones` | las que esperan respuesta |
| `POST /api/aprobaciones/<id>` | `{"opcion", "por", "nota"}` |
| `GET /api/fallas` | agrupadas |
| `POST /api/fallas/<huella>/cerrar` | si vuelve a pasar, avisa otra vez |
| `POST /entrada/<nombre>` | webhooks |
| `GET /salud` | 200 si hay un obrero vivo, 503 si no |
| `GET /metricas` | Prometheus |

Con clave va `Authorization: Bearer <clave>`. Sin clave, los `POST` llevan `X-Relevo: 1`: una página ajena abierta en el mismo navegador no puede ponerla.

## Que avise cuando algo se daña

```python
def avisar(falla):      # llega una vez por falla nueva y otra si vuelve después de cerrarla
    telegram.texto(MI_CHAT, f"{falla['flujo']}: {falla['mensaje']}")

motor = Motor("negocio.db", al_fallar=avisar)
```

Pon también un monitor externo mirando `/salud`. Un vigilante que vive en el mismo equipo se muere con él.

## Desde un asistente

```json
{"mcpServers": {"relevo": {"command": "relevo", "args": ["mcp", "/ruta/flujos.py"]}}}
```

Puede ver, buscar, reintentar y lanzar. Lo que lanza sale siempre en ensayo, y no puede contestar aprobaciones: esas son de una persona.
