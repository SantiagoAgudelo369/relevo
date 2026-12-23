# Guía del motor

Un flujo es una función que recibe un contexto y los datos con los que se lanzó.

```python
from relevo import Motor
motor = Motor("negocio.db")

@motor.flujo
def saludo(ctx, d):
    return ctx.paso("saludar", lambda: f"hola {d['nombre']}")

motor.lanzar("saludo", {"nombre": "Ana"}, clave="saludo-ana", etiquetas={"cliente": "Ana"})
```

`clave` hace que lanzar dos veces lo mismo dé la misma ejecución. `etiquetas` es lo que se ve y se busca en el panel.

## La única regla

La función puede correr varias veces desde arriba. Lo que ya está guardado se devuelve sin ejecutarse, así que el código tiene que pedir **los mismos pasos en el mismo orden**. Lo que cambia de una vez a otra va por el contexto:

| Esto cambia | Se escribe así |
|---|---|
| `time.time()` | `ctx.ahora()` |
| `random.random()` | `ctx.azar()` |
| leer un archivo, una API, una tabla | `ctx.paso("leer", fn)` o `ctx.valor("tasa", fn)` |

Si el código se sale de esa regla, la ejecución falla con `NoDeterminista` y dice en qué punto.

## Pasos

```python
ctx.paso("cobrar", cobrar, factura, reintentos=4, espera="1s", tiempo="30s")
```

| Opción | Para qué | Si no se pone |
|---|---|---|
| `reintentos` | intentos además del primero | 4 |
| `espera`, `factor`, `espera_max` | cuánto se espera entre intentos, con algo de azar | 1 s, el doble cada vez, hasta 10 min |
| `tiempo` | máximo por intento | sin límite |
| `efecto` | toca el mundo de afuera: en modo ensayo no corre | `False` |
| `simular` | lo que devuelve en ensayo, valor o función | `None` |
| `politica` | el nombre de una política que tiene que cumplir | ninguna |
| `si_se_corta` | `"repetir"` o `"parar"`, si el proceso murió con el paso en la mano | `"repetir"` |
| `deshacer` | función que recibe el resultado y lo devuelve atrás | ninguna |

Lo que devuelve un paso se guarda como JSON.

Un paso que corre puede pedir `clave_actual()`: es la misma en todos los intentos y después de un corte. Mándala como `Idempotency-Key` y el otro lado reconoce el repetido.

Los errores deciden qué sigue:

- `Permanente("la cédula no existe")`: no se reintenta.
- `Reintentar("muchas peticiones", en=60)`: se espera por lo menos ese tiempo, y gasta menos paciencia.
- `Incierto("no hubo respuesta")`: la ejecución queda **en duda** hasta que una persona diga si alcanzó a salir.
- Cualquier otro: se reintenta.

## Esperar

```python
ctx.dormir("3d")
pago = ctx.esperar("pago", factura["numero"], maximo="8d", si_vence=None)
r = ctx.aprobar("¿Se manda?", opciones=["sí", "no", "mañana"], para="gerencia", maximo="1d", si_vence="no")
if r: ...            # la primera opción cuenta como un sí
r.opcion, r.por, r.nota, r.vencida
```

La señal se manda con `motor.senal("pago", "FE-1040", {"valor": 90000})`. Si llega antes de que alguien la espere, se guarda.

## Varias cosas a la vez

```python
r = ctx.paralelo({
    "crm":    lambda c: c.paso("mover", mover, negocio),
    "correo": lambda c: (c.dormir("1h"), c.paso("mandar", mandar))[1],
})
r["correo"]
```

Cada rama usa su propio `c`. Si una falla, se espera a que las otras terminen y después se deshace todo lo que haya que deshacer.

`ctx.hijo("otro_flujo", datos)` corre otro flujo y espera su resultado. `ctx.lanzar("otro_flujo", datos, en="2h")` lo deja andando y sigue.

## Deshacer

```python
cuenta = ctx.paso("crear cuenta", crear_cuenta, d, deshacer=borrar_cuenta)
numero = ctx.paso("comprar número", comprar, deshacer=soltar)
```

Si después algo falla, corre `soltar(numero)` y luego `borrar_cuenta(cuenta)`. La ejecución queda `deshecha`. Si no se pudo deshacer algo, queda `fallida` y el error dice qué.

## Políticas

```python
motor.politica("clientes", horario="lun-vie 8:00-18:00, sab 9:00-13:00", zona="America/Bogota",
               festivos=["2026-12-25"], tope_dia=200, por_minuto=20)
```

`festivos` puede ser una lista de fechas o una función que recibe una fecha y dice si es festivo. Los de Colombia, México, Perú y Chile ya vienen calculados para cualquier año:

```python
from relevo.festivos import es_festivo, es_festivo_en
motor.politica("clientes", horario="lun-sab 8:00-18:00", festivos=es_festivo)  # Colombia
motor.politica("mexico", horario="lun-vie 9:00-18:00", zona="America/Mexico_City", festivos=es_festivo_en("MX"))
```

El paso que no cabe espera su turno y la ejecución queda dormida hasta entonces.

## Horarios

```python
@motor.flujo(cron="15 7 * * 1-5", zona="America/Bogota", si_se_perdio="saltar")
```

Con varios obreros, cada hora sale una sola vez. Si el equipo estuvo apagado, al volver corre **una** vez la que se perdió, o ninguna con `"saltar"`.

## Webhooks

```python
FIRMA = os.environ["FIRMA_TIENDA"]
motor.entrada("tienda", evento=lambda d: d["id"], secreto=FIRMA, cabecera="X-Signature",
              senales=lambda d: [("pago", d["factura"], d)])

@motor.flujo(al_recibir="tienda")
def pedido(ctx, d): ...
```

Llegan a `POST /entrada/tienda`. `evento` dice qué los hace iguales; sin él se compara el cuerpo entero.

## Cambiar un flujo que ya está corriendo

Dos caminos:

- **Versión nueva.** `@motor.flujo("cobro", version=2)` y se deja la 1 en el código hasta que no quede ninguna viva. Cada ejecución termina con la suya.
- **Parche.** `if ctx.parche("con encuesta"): ctx.paso("encuesta", ...)`. Da `True` en las que pasan por ahí por primera vez y `False` en las que ya habían pasado.

Antes de publicar, pregunta si el cambio daña lo que está en marcha:

```bash
relevo repasar flujos.py
```

```
1a29fc51822ef2ad498  pedido v1  cambió: en el punto 1 quedó guardado paso «cobrar» y ahora el código pide paso «avisar». [...]
5000 repasadas, 5000 con problemas
```

Vuelve a pasar cada ejecución viva por el código nuevo con lo que quedó guardado. Ningún paso corre y la base no cambia. Sale con 1 si encuentra algo, así que sirve como última revisión antes de desplegar.

- `--terminadas 200` suma las últimas 200 que ya acabaron.
- `--contra copia.db` usa un respaldo, para revisar desde otro equipo.
- `relevo.repaso.repasar(motor)` devuelve lo mismo dentro de una prueba.

Lo que el flujo haga por fuera de un paso sí corre, igual que en cualquier pasada.

## Ensayo

`Motor(..., ensayo=True)`, `relevo correr flujos.py --ensayo` o `motor.lanzar(..., ensayo=True)`. Los pasos con `efecto=True` no corren: queda guardado lo que habrían devuelto.

## Si mueves plata

`Motor("negocio.db", seguro=True)` espera a que el disco confirme cada escritura. Es más lento, y ni un apagón del equipo completo pierde un paso guardado. Combínalo con `si_se_corta="parar"` en las transferencias.
