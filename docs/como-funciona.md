# Cómo funciona

## Guardar cada resultado y volver a correr

Cada paso tiene una dirección dentro del flujo: `1`, `2`, `4.correo.1`. Antes de correrlo se escribe «corriendo» en el diario, y al terminar se escribe su resultado. Cuando la ejecución se retoma, la función corre otra vez desde arriba y cada paso busca su dirección:

- hay resultado: lo devuelve y no hace nada más;
- no hay nada: es nuevo, se corre;
- dice «corriendo»: el proceso murió con ese paso en la mano. Aquí manda `si_se_corta`.

Dormir, esperar y aprobar funcionan igual. Al llegar ahí la función se suelta con una excepción interna y la ejecución queda como un renglón con su hora de despertar. No hay un hilo esperando.

## Quién tiene el turno

Varios obreros miran la misma tabla. Al tomar una ejecución se guarda hasta cuándo es suya y se le suma uno a su **ficha**. El obrero renueva mientras trabaja. Si muere, el turno vence y otro la toma.

El caso difícil es el que no murió: se quedó pegado, el turno se venció, otro siguió, y ahora despierta y quiere escribir. Cada escritura lleva la ficha con la que empezó. Como ya no coincide, se rechaza.

## La señal que llega en el peor momento

Un flujo mira si llegó el pago, no está, y va a dormir. Si el pago entra justo entre mirar y dormir, se podría perder el aviso. Por eso cada señal marca también a las ejecuciones que están corriendo en ese instante, y la que tenga la marca no se duerme: vuelve a mirar.

## Qué se garantiza y qué no

**Sí:** un paso cuyo resultado quedó guardado no vuelve a correr. Un flujo que se lanzó termina, falla diciendo por qué, o queda esperando algo que se puede ver en el panel. Un webhook repetido cuenta una vez. Una hora de cron sale una vez.

**No:** que un paso cortado a la mitad haya corrido una sola vez en el mundo de afuera. Entre mandar un mensaje y anotar que se mandó hay un instante, y ningún programa puede cerrar ese hueco solo. Hay tres salidas:

1. El otro lado reconoce una clave (Stripe, muchos sistemas de facturación): se deja `"repetir"` y se manda `clave_actual()`.
2. Repetir no hace daño (poner una etapa en un CRM, crear o actualizar por teléfono): se deja `"repetir"`.
3. Repetir hace daño y no hay clave (un WhatsApp, una transferencia): `si_se_corta="parar"`. Queda en duda y decide una persona.

Las conexiones que trae Relevo ya separan los casos cuando la red falla: si la petición nunca salió, se reintenta; si salió y no hubo respuesta, queda en duda.

## Cómo se prueba

`tests/test_caos.py` corre un flujo que usa todo y tira la luz antes y después de cada escritura, una corrida por punto. Todas tienen que terminar igual. Así apareció un error que las pruebas normales no veían: una aprobación que se vencía justo en el corte dejaba la ejecución dando vueltas.

La otra prueba usa procesos de verdad: tres obreros sobre 60 ejecuciones, matados con `kill -9` ocho veces. Al final están las 60, con el resultado correcto, y solo se repitieron pasos que alguno tenía en la mano al morir.

## Los archivos

| Archivo | Qué hace |
|---|---|
| `almacen.py` | todo el SQL: turnos, diario, señales, cupos, cron, fallas |
| `motor.py` | el contexto y la repetición |
| `obrero.py` | toma, renueva y suelta |
| `tiempo.py`, `politica.py` | cron con zona horaria, horarios, topes |
| `red.py`, `conectores/` | HTTP que distingue temporal, permanente e incierto |
| `ia.py`, `examen.py` | reglas primero, modelo después, y casos de prueba |
| `web.py`, `panel/` | panel, API, webhooks, métricas |
| `mcp.py`, `cli.py` | asistentes y terminal |
| `prueba.py` | reloj que salta y cortes de luz |
