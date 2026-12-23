# Relevo

Automatizaciones en Python que duran días y retoman donde iban, aunque se vaya la luz, se caiga la red o alguien se demore una semana en contestar.

![El panel con dos semanas de un negocio de ejemplo](docs/panel.png)

```python
from relevo import Motor

motor = Motor("negocio.db")
motor.politica("clientes", horario="lun-vie 8:00-18:00", festivos=["2026-12-25"], tope_dia=200)

@motor.flujo(al_recibir="cotizaciones")
def cotizacion_a_factura(ctx, cot):
    if cot["descuento"] > 0.15 and not ctx.aprobar(f"¿Se aprueba {cot['descuento']:.0%}?", para="gerencia", maximo="2d"):
        return "descuento negado"
    factura = ctx.paso("facturar", crear_factura, cot)
    ctx.paso("avisar", whatsapp, cot["telefono"], factura["enlace"], efecto=True, politica="clientes")
    pago = ctx.esperar("pago", factura["numero"], maximo="8d")
    if not pago:
        ctx.paso("recordar", whatsapp, cot["telefono"], "¿Le llegó bien la factura?", efecto=True, politica="clientes")
    return "pagada" if pago else "recordada"
```

Eso es el flujo completo. Puede pasar una semana dormido y es un renglón en una base de datos. Si el equipo se apaga entre `facturar` y `avisar`, al volver sigue en `avisar`: la factura no se hace otra vez.

## Para qué sirve

Los scripts de un negocio se dañan casi siempre por lo mismo: se cortan a la mitad y nadie sabe qué alcanzó a salir, mandan lo mismo dos veces, escriben a las 11 de la noche, o fallan callados durante cinco días. Relevo trae resuelto eso:

| Lo que pasa | Lo que hace Relevo |
|---|---|
| Se va la luz a mitad de un proceso | Retoma en el paso siguiente al último que quedó guardado |
| El mismo webhook llega cinco veces | Cuenta una vez, con la firma revisada |
| Un envío se corta y no se sabe si salió | Queda «en duda» y le pregunta a una persona antes de repetirlo |
| Hay que esperar a que alguien apruebe | Duerme sin gastar nada y sigue cuando contesta, o cuando se vence el plazo |
| Falla el cuarto paso de cinco | Deshace los tres anteriores en orden inverso |
| No se le puede escribir a la gente de noche ni en festivos | La política hace esperar al paso hasta que abra el horario |
| El otro servicio dice «muchas peticiones» | Espera lo que le piden y sigue |
| Mil errores del mismo sitio | Son una sola falla con un contador, y avisa una vez |
| Hay que cambiar un flujo que ya está corriendo | Las ejecuciones viejas terminan con su versión |

## Empezar

Python 3.9 o más nuevo. No instala nada más: ni base de datos aparte, ni colas, ni servidor.

```bash
pip install git+https://github.com/SantiagoAgudelo369/relevo
relevo correr mis_flujos.py
```

El panel queda en `http://127.0.0.1:8700`. Para verlo lleno sin escribir una línea:

```bash
git clone https://github.com/SantiagoAgudelo369/relevo && cd relevo
python ejemplos/demo.py
```

## Probar un flujo de una semana en un milisegundo

El banco de pruebas trae un reloj que salta. Y `caos` corta la luz en cada escritura posible, una corrida por corte, y revisa que el final sea siempre el mismo:

```python
from relevo.prueba import Banco, caos

banco = Banco(motor)
i = motor.lanzar("cotizacion_a_factura", {...})
banco.adelantar("9d")
assert banco.ver(i)["salida"] == "recordada"

r = caos(armar, "cotizacion_a_factura", {...})
assert len(r["salidas"]) == 1
```

El propio motor se prueba así, con un flujo que usa todo. Otra prueba mata con `kill -9` ocho veces a tres procesos que comparten la base.

## Lo que trae

- [Motor](docs/guia.md): pasos, esperas, aprobaciones, ramas a la vez, flujos dentro de flujos, cron con zona horaria, versiones.
- [Panel, API y línea de comandos](docs/operar.md): buscar, responder, reintentar, cancelar, métricas para Prometheus, copia en caliente.
- [Revisión antes de publicar](docs/guia.md#cambiar-un-flujo-que-ya-está-corriendo): `relevo repasar` prueba el código nuevo contra todo lo que está en marcha, sin correr un paso.
- [Conexiones](docs/conexiones.md): Kommo, HubSpot, GoHighLevel, WhatsApp Cloud, Telegram y correo.
- [IA al final de la fila](docs/ia-y-examen.md): primero las reglas, después un modelo local o el tuyo, y un examen con casos reales antes de cada cambio.
- [Servidor MCP](docs/operar.md#desde-un-asistente): un asistente puede ver todo y lanzar flujos en modo ensayo.
- [Cinco ejemplos](ejemplos): de la cotización al pago, conciliación bancaria, alta de cliente, recordatorio de cita e informe por sucursal.

## Cuánto aguanta

Medido en una Mac con chip de Apple, Python 3.12, con `python mediciones/medir.py`:

| | |
|---|---|
| Pasos guardados por segundo | 10.000 a 14.700 |
| Desde que se lanza hasta que corre | 1,4 ms (99 de cada 100 por debajo de 3,7 ms) |
| Tomar las que despiertan entre 100.000 dormidas | 0,10 ms |
| 100.000 ejecuciones dormidas | 16 MB en disco |
| Retomar una que ya llevaba 500 pasos | 2 ms |

## Cuándo no usarlo

- **Varios servidores.** Todos los obreros comparten un archivo, así que viven en la misma máquina. Para repartir entre máquinas están [Temporal](https://temporal.io), [Restate](https://restate.dev) o [DBOS](https://dbos.dev).
- **Millones de tareas cortas por hora.** Una cola como Celery o RQ sale mejor.
- **Algo que solo hay que correr cada noche y ya.** Un cron alcanza.

Y un límite que no tiene arreglo: nadie puede garantizar que un mensaje a un sistema ajeno salga exactamente una vez. Relevo garantiza que un paso guardado nunca se repite. Para el que se cortó en el medio, tú escoges: repetirlo con la misma clave de idempotencia, o parar y preguntar. Está explicado en [cómo funciona](docs/como-funciona.md).

## Más

[Cómo funciona por dentro](docs/como-funciona.md), [decisiones](docs/decisiones), [cómo aportar](CONTRIBUTING.md), [seguridad](SECURITY.md), [cambios](CHANGELOG.md), [English](README.en.md).

Licencia MIT. Jeremy Santiago Agudelo.
