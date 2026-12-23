# Decisiones

Las que costaría cambiar, con lo que se ganó y lo que se perdió en cada una.

## 001. Un archivo SQLite para todo

**Contexto.** Los motores de este tipo piden Postgres, un clúster o un servicio pago. El negocio al que le sirve esto tiene un servidor pequeño y nadie de guardia.

**Decisión.** Diario, colas, cron y cupos viven en un SQLite en modo WAL. Las escrituras van con `BEGIN IMMEDIATE`, así dos obreros nunca toman lo mismo.

**Se gana.** Se instala copiando un archivo. El respaldo es otro archivo. Guardar el resultado y soltar el turno caben en la misma transacción.

**Se pierde.** Un escritor a la vez y una sola máquina. Con `synchronous=NORMAL`, si se va la luz del equipo completo se puede perder la última fracción de segundo. Ese paso vuelve a correr como si se hubiera cortado, y uno con `si_se_corta="parar"` podría no enterarse. Quien mueva plata usa `Motor(..., seguro=True)`, que espera a que el disco confirme cada escritura.

**Cambiaría si** el trabajo no cupiera en un equipo. Por eso todo el SQL está en `almacen.py`.

## 002. La función se repite desde arriba

**Contexto.** Para retomar hay dos caminos: describir el flujo como un grafo de cajas, o escribirlo como código y volver a correrlo con los resultados guardados.

**Decisión.** Código que se repite. Un `if`, un `for` y un `try` son los de Python.

**Se gana.** Se lee de corrido, se prueba con `unittest`, y un ciclo de recordatorios son tres líneas.

**Se pierde.** Hay una regla que aprender: los mismos pasos en el mismo orden. El motor la vigila y dice en qué punto se rompió. Un flujo con miles de pasos se demora más en retomar (500 pasos toman 2 ms); para eso se parte en hijos.

## 003. Lo incierto se le pregunta a una persona

**Contexto.** Un `POST` sale, la conexión se corta y no hay respuesta. Si se reintenta sin pensar, el cliente recibe dos mensajes o dos cobros.

**Decisión.** Existe el estado `en_duda`. La ejecución se detiene, aparece en las fallas, y una persona dice si alcanzó a salir.

**Se gana.** Cero duplicados por adivinar. Queda anotado quién decidió.

**Se pierde.** Alguien tiene que mirar. Por eso solo aplica cuando el otro lado no reconoce una clave de idempotencia y repetir hace daño; en lo demás se reintenta solo.

## 004. Solo la biblioteca estándar

**Contexto.** Esto corre años en un servidor que nadie actualiza. Cada paquete ajeno es una versión que se rompe o un hueco de seguridad.

**Decisión.** Cero dependencias: `sqlite3`, `http.server`, `urllib`, `zoneinfo`. El panel es JavaScript sin compilar.

**Se gana.** Funciona con el Python que ya trae el equipo, desde el 3.9. Se puede leer entero en una tarde.

**Se pierde.** El servidor web es sencillo: va detrás de un proxy si sale a internet, y no está hecho para miles de personas mirando el panel. No hay `async`; los pasos corren en hilos.

## 005. El horario y los topes los cuida el motor

**Contexto.** «No escribirle a nadie después de las seis» suele ser un `if` copiado en cada script. El día que se crea uno nuevo se olvida, y el cliente recibe un mensaje a las 11 de la noche.

**Decisión.** La política tiene nombre y vive en un solo sitio. El paso dice `politica="clientes"` y el motor lo hace esperar. Un nombre que no existe es un error, y una fecha de festivo mal escrita también.

**Se gana.** Cambiar el horario es cambiar una línea. El tope del día se cuenta entre todos los flujos.

**Se pierde.** Quien escribe el flujo tiene que acordarse de poner la política en el paso.

## 006. Probar cortando en cada escritura

**Contexto.** Que algo «aguanta caídas» se dice fácil. Los errores viven entre dos escrituras concretas, y una prueba que mata el proceso al azar casi nunca cae ahí.

**Decisión.** El almacén deja un gancho antes y después de cada `COMMIT`. `caos` corre el flujo una vez por punto, tira una excepción que nada atrapa, arranca de nuevo con la misma base y compara el final.

**Se gana.** Es completo y repetible: si falla en el corte 41, siempre falla en el 41. También sirve para los flujos de quien usa Relevo.

**Se pierde.** Simula que muere el proceso. No simula un disco que miente ni una base dañada.
