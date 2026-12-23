"""El motor: corre flujos escritos como funciones normales de Python y los retoma donde iban.

Cómo funciona: cada paso deja su resultado en el diario. Cuando una ejecución se retoma (porque durmió, esperó a una persona o se
fue la luz), la función vuelve a correr desde arriba, y los pasos que ya tienen resultado lo devuelven sin ejecutarse otra vez.
Por eso el código del flujo tiene que pedir siempre los mismos pasos en el mismo orden: la hora, el azar y las lecturas de afuera
van dentro de un paso.
"""
import contextvars
import hashlib
import hmac
import json
import logging
import random
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .almacen import TERMINALES, Almacen, a_json, de_json
from .errores import Incierto, NoDeterminista, NoExiste, PasoFallido, PerdioElTurno, Permanente, Reintentar, Suspender, TiempoAgotado
from .fallas import huella_de
from .politica import Politica
from .tiempo import Cron, Reloj, duracion, iso

registro = logging.getLogger("relevo")
_paso_actual = contextvars.ContextVar("relevo_paso", default=None)


def clave_actual():
    """La clave única del paso que corre. Mándala como Idempotency-Key: es la misma en cada reintento y después de un corte."""
    p = _paso_actual.get()
    return p["clave"] if p else None


def intento_actual():
    p = _paso_actual.get()
    return p["intento"] if p else 0


@dataclass
class Flujo:
    nombre: str
    fn: object
    version: int = 1
    cron: Cron = None
    si_se_perdio: str = "correr"
    al_recibir: str = None
    descripcion: str = ""


@dataclass
class Entrada:
    """Una puerta por donde llegan webhooks."""
    origen: str
    evento: object = None      # función(datos) -> identificador del evento; sin ella se usa la huella del cuerpo
    secreto: str = None
    cabecera: str = "X-Signature"
    algoritmo: str = "sha256"
    senales: object = None     # función(datos) -> lista de (nombre, clave, datos)

    def firma_vale(self, cuerpo, cabeceras):
        if not self.secreto:
            return True
        dada = next((v for k, v in cabeceras.items() if k.lower() == self.cabecera.lower()), "")
        esperada = hmac.new(self.secreto.encode(), cuerpo, self.algoritmo).hexdigest()
        return hmac.compare_digest(dada.split("=", 1)[-1].strip().lower(), esperada)


@dataclass(frozen=True)
class Respuesta:
    """Lo que contestó una persona en una aprobación."""
    opcion: str
    por: str = None
    nota: str = None
    vencida: bool = False
    si: bool = field(default=False, compare=False)

    def __bool__(self):
        return self.si


class Motor:
    def __init__(self, almacen=None, reloj=None, politicas=(), ensayo=False, al_fallar=None, ramas_a_la_vez=8, semilla=None, seguro=False):
        """`seguro` espera a que el disco confirme cada escritura. Más lento, y ni un apagón del equipo completo pierde un paso."""
        self.almacen = almacen if isinstance(almacen, Almacen) else Almacen(almacen, seguro)
        self.reloj = reloj or Reloj()
        self.politicas = {p.nombre: p for p in politicas}
        self.ensayo = ensayo
        self.al_fallar = al_fallar          # función(falla: dict) que avisa: se llama cuando una falla es nueva o vuelve
        self.ramas_a_la_vez = ramas_a_la_vez
        self.flujos, self.entradas = {}, {}
        self._azar = random.Random(semilla)
        self.despertador = threading.Event()  # lo prende todo lo que crea trabajo nuevo, para que el obrero no espere

    # registro de flujos y entradas -----------------------------------------------------------------------------------

    def flujo(self, nombre=None, *, version=1, cron=None, zona="America/Bogota", si_se_perdio="correr", al_recibir=None):
        """Decorador. `cron` lo lanza a una hora; `al_recibir` lo lanza con cada webhook de esa entrada."""
        if si_se_perdio not in ("correr", "saltar"):
            raise ValueError("si_se_perdio es 'correr' o 'saltar'")

        def poner(fn):
            n = nombre or fn.__name__
            versiones = self.flujos.setdefault(n, {})
            if version in versiones:
                raise ValueError(f"el flujo {n!r} ya tiene una versión {version}")
            versiones[version] = Flujo(n, fn, version, Cron(cron, zona) if cron else None, si_se_perdio, al_recibir,
                                       (fn.__doc__ or "").strip().split("\n")[0])
            return fn
        if callable(nombre):
            fn, nombre = nombre, None
            return poner(fn)
        return poner

    def entrada(self, origen, **k):
        self.entradas[origen] = Entrada(origen, **k)
        return self.entradas[origen]

    def politica(self, nombre, **k):
        self.politicas[nombre] = Politica(nombre, **k)
        return self.politicas[nombre]

    def ultima(self, nombre):
        if nombre not in self.flujos:
            raise NoExiste(f"no hay un flujo {nombre!r}. Los que hay: {', '.join(sorted(self.flujos)) or 'ninguno'}")
        return self.flujos[nombre][max(self.flujos[nombre])]

    # lo que se puede pedir desde afuera ------------------------------------------------------------------------------

    def lanzar(self, flujo, datos=None, *, clave=None, etiquetas=None, ensayo=None, en=None):
        """Crea una ejecución y devuelve su id. Con la misma `clave`, lanzar dos veces da la misma ejecución."""
        nombre = flujo if isinstance(flujo, str) else flujo.__name__
        f = self.ultima(nombre)
        ahora = self.reloj.ahora()
        id_, _ = self.almacen.crear(nombre, f.version, datos, ahora, clave, etiquetas, self.ensayo if ensayo is None else ensayo,
                                    en=None if en is None else ahora + duracion(en))
        self.despertador.set()
        return id_

    def senal(self, nombre, clave, datos=None):
        """Avisa que pasó algo. Si nadie lo espera todavía, queda guardado para el primero que lo pida."""
        self.almacen.senal(nombre, str(clave), datos, self.reloj.ahora())
        self.despertador.set()

    def responder(self, aprobacion, opcion, por, nota=None):
        ok = self.almacen.responder(aprobacion, opcion, por, nota, self.reloj.ahora())
        self.despertador.set()
        return ok

    def cancelar(self, id_, motivo=""):
        ok = self.almacen.cancelar(id_, self.reloj.ahora(), motivo)
        self.despertador.set()
        return ok

    def reintentar(self, id_):
        ok = self.almacen.revivir(id_, self.reloj.ahora())
        self.despertador.set()
        return ok

    def resolver_duda(self, id_, se_hizo, salida=None, por=None):
        self.almacen.resolver_duda(id_, se_hizo, self.reloj.ahora(), salida, por)
        self.despertador.set()

    def recibir(self, origen, cuerpo, cabeceras=None):
        """Procesa un webhook. El mismo evento puede llegar diez veces: cuenta una."""
        e = self.entradas.get(origen)
        if not e:
            raise NoExiste(f"no hay una entrada {origen!r}")
        if not e.firma_vale(cuerpo, cabeceras or {}):
            raise PermissionError("la firma no coincide")
        datos = json.loads(cuerpo) if cuerpo.strip() else {}
        evento = str(e.evento(datos)) if e.evento else hashlib.sha256(cuerpo).hexdigest()
        if self.almacen.entrada_vista(origen, evento):
            return {"repetido": True, "ejecuciones": []}
        # Primero se lanza (con clave, así que repetirlo no duplica) y al final se marca como visto. Si se va la luz en medio,
        # el que manda no recibe respuesta, vuelve a mandar y todo termina igual.
        ids = [self.lanzar(n, datos, clave=f"{origen}:{evento}") for n in self.flujos if self.ultima(n).al_recibir == origen]
        nuevo = self.almacen.guardar_entrada(origen, evento, [(n, str(c), d) for n, c, d in (e.senales(datos) if e.senales else [])], self.reloj.ahora())
        self.despertador.set()
        return {"repetido": not nuevo, "ejecuciones": ids}

    def revisar_crones(self):
        """Lanza lo que ya tocaba. Varios obreros pueden llamarlo a la vez: cada hora sale una sola vez."""
        ids = []
        for n in list(self.flujos):
            f = self.ultima(n)
            if not f.cron:
                continue
            ahora = self.reloj.ahora()
            tocaba = self.almacen.cron_vencido(n, f"{f.cron.texto} {f.cron.zona}", ahora, f.cron.siguiente)
            if tocaba is None or (f.si_se_perdio == "saltar" and ahora - tocaba > 60):
                continue
            ids.append(self.almacen.crear(n, f.version, {"programada": iso(tocaba, f.cron.zona)}, ahora, clave=f"cron:{int(tocaba)}", ensayo=self.ensayo)[0])
        return ids

    # avanzar una ejecución -------------------------------------------------------------------------------------------

    def avanzar(self, id_, ficha):
        """Corre la ejecución hasta que termine o tenga que esperar. Devuelve el estado en que quedó."""
        e = self.almacen.ejecucion(id_)
        f = self.flujos.get(e["flujo"], {}).get(e["version"])
        if f is None:
            self._anotar_falla(e["flujo"], None, "SinCodigo", f"este obrero no tiene la versión {e['version']} de {e['flujo']}", id_)
            self.almacen.soltar(id_, ficha, "dormida", self.reloj.ahora(), despertar=self.reloj.ahora() + 60)
            return "dormida"
        ctx = Contexto(self, e, ficha, self.almacen.leer_diario(id_))
        try:
            try:
                estado, campos = "hecha", {"salida": a_json(f.fn(ctx, e["entrada"]))}
                ctx._sin_sobrantes()
            except (PerdioElTurno, Suspender):
                raise
            except Exception as x:  # noqa: BLE001  lo que se escape del flujo decide cómo termina
                estado, campos = self._cerrar_mal(ctx, e, x)
        except Suspender as s:
            estado, campos = s.estado, {"despertar": s.despertar}
        except PerdioElTurno:
            registro.warning("%s: otro obrero tomó la ejecución", id_)
            return "perdida"
        try:
            self.almacen.soltar(id_, ficha, estado, self.reloj.ahora(), **campos)
        except PerdioElTurno:
            return "perdida"
        self.despertador.set()
        return estado

    def _cerrar_mal(self, ctx, e, x):
        mensaje = f"{type(x).__name__}: {x}" if not isinstance(x, PasoFallido) else str(x)
        if not isinstance(x, PasoFallido):  # los pasos ya dejaron su falla anotada
            self._anotar_falla(e["flujo"], None, type(x).__name__, str(x), e["id"])
        if not ctx._por_deshacer:
            return "fallida", {"error": mensaje}
        malos = []
        for _, ruta, nombre, fn, resultado in sorted(ctx._por_deshacer, key=lambda t: (t[0], _orden(t[1])), reverse=True):
            try:
                ctx._paso(f"~{ruta}", "deshacer", nombre, fn, (resultado,), {}, _Opciones(reintentos=8, espera=2.0))
            except PasoFallido as p:
                malos.append(p.paso)
        if malos:
            return "fallida", {"error": f"{mensaje}. Además no se pudo deshacer: {', '.join(malos)}", "fase": "deshacer"}
        return "deshecha", {"error": mensaje, "fase": "deshacer"}

    def _anotar_falla(self, flujo, paso, tipo, mensaje, ejecucion):
        mensaje = mensaje[:600]
        h = huella_de(flujo, paso, tipo, mensaje)
        novedad = self.almacen.falla(h, flujo, paso, tipo, mensaje, ejecucion, self.reloj.ahora())
        registro.error("%s · %s: %s: %s (%s)", flujo, paso or "flujo", tipo, mensaje, novedad)
        if novedad != "conocida" and self.al_fallar:
            try:
                self.al_fallar({"huella": h, "flujo": flujo, "paso": paso, "tipo": tipo, "mensaje": mensaje, "ejecucion": ejecucion, "novedad": novedad})
            except Exception:  # noqa: BLE001  un aviso que falla no puede dañar la ejecución
                registro.exception("no se pudo avisar la falla")


@dataclass
class _Opciones:
    reintentos: int = 4
    espera: float = 1.0
    factor: float = 2.0
    espera_max: float = 600.0
    tiempo: float = None
    efecto: bool = False
    politica: str = None
    si_se_corta: str = "repetir"
    simular: object = None


class Contexto:
    """Lo que recibe el flujo. Cada método deja su resultado en el diario."""

    def __init__(self, motor, ejecucion, ficha, diario, prefijo="", raiz=None):
        self._m, self._e, self._ficha, self._d, self._prefijo = motor, ejecucion, ficha, diario, prefijo
        self._n = 0
        self._por_deshacer = raiz._por_deshacer if raiz else []
        self._usadas = raiz._usadas if raiz else set()

    @property
    def id(self):
        return self._e["id"]

    @property
    def ensayo(self):
        return bool(self._e["ensayo"])

    @property
    def etiquetas(self):
        return dict(self._e["etiquetas"])

    # interno ---------------------------------------------------------------------------------------------------------

    def _ruta(self):
        self._n += 1
        return f"{self._prefijo}{self._n}"

    def _previo(self, ruta, tipo, nombre):
        self._usadas.add(ruta)
        f = self._d.get(ruta)
        if f and (f["tipo"], f["nombre"]) != (tipo, nombre):
            raise NoDeterminista(f"en el punto {ruta} quedó guardado {f['tipo']} «{f['nombre']}» y ahora el código pide {tipo} «{nombre}». "
                                 "Publica el cambio como una versión nueva del flujo o usa ctx.parche()")
        return f

    def _sin_sobrantes(self):
        faltan = [r for r, f in self._d.items() if r not in self._usadas and f["tipo"] not in ("deshacer", "parche")]
        if faltan:
            raise NoDeterminista(f"el flujo terminó sin pedir {len(faltan)} pasos que ya estaban guardados (el primero: «{self._d[faltan[0]]['nombre']}»)")

    def _anotar(self, ruta, tipo, nombre, estado, **campos):
        self._m.almacen.anotar(self.id, self._ficha, ruta, tipo, nombre, estado, **campos)
        self._d[ruta] = {**self._d.get(ruta, {"intento": 0, "salida": None, "despertar": None, "fin": None}), "tipo": tipo, "nombre": nombre, "estado": estado, **campos}

    def _ahora(self):
        return self._m.reloj.ahora()

    # pasos -----------------------------------------------------------------------------------------------------------

    def paso(self, nombre, fn, *args, reintentos=4, espera="1s", factor=2.0, espera_max="10m", tiempo=None, efecto=False, politica=None,
             si_se_corta="repetir", simular=None, deshacer=None, **kw):
        """Corre `fn(*args, **kw)` y guarda lo que devuelve. En la próxima pasada lo devuelve sin correrlo.

        efecto        toca el mundo de afuera: en modo ensayo no corre y devuelve `simular`
        politica      nombre de la política (horario, tope del día, ritmo) que tiene que cumplir para salir
        si_se_corta   "repetir" si la función aguanta correr dos veces (usa clave_actual()); "parar" si no: queda en duda para una persona
        deshacer      función(resultado) que se corre, en orden inverso, si el flujo termina mal
        """
        if si_se_corta not in ("repetir", "parar"):
            raise ValueError("si_se_corta es 'repetir' o 'parar'")
        if politica is not None and politica not in self._m.politicas:
            raise NoExiste(f"no hay una política {politica!r}")
        o = _Opciones(reintentos, duracion(espera), factor, duracion(espera_max), None if tiempo is None else duracion(tiempo), efecto, politica, si_se_corta, simular)
        ruta = self._ruta()
        res = self._paso(ruta, "paso", nombre, fn, args, kw, o)
        if deshacer and self._d[ruta]["estado"] == "hecho":
            self._por_deshacer.append((self._d[ruta]["fin"], ruta, f"deshacer {nombre}", deshacer, res))
        return res

    def _paso(self, ruta, tipo, nombre, fn, args, kw, o):
        p, alm = self._previo(ruta, tipo, nombre), self._m.almacen
        intento = p["intento"] if p else 0
        if p:
            if p["estado"] in ("hecho", "ensayo"):
                return de_json(p["salida"])
            if p["estado"] == "fallo":
                raise PasoFallido(nombre, p["error_tipo"], p["error"], intento)
            if p["estado"] == "en_duda":
                raise Suspender("en_duda")
            if p["estado"] in ("reintento", "esperando") and p["despertar"] > self._ahora():
                raise Suspender("dormida", p["despertar"])
            if p["estado"] == "corriendo" and o.si_se_corta == "parar":
                self._dudar(ruta, tipo, nombre, "se cortó a mitad de un paso que no se puede repetir")
        if o.efecto and self.ensayo:
            sim = o.simular(*args, **kw) if callable(o.simular) else o.simular
            self._anotar(ruta, tipo, nombre, "ensayo", salida=a_json(sim), inicio=self._ahora(), fin=self._ahora(), nota="modo ensayo: no salió")
            return sim
        if o.politica:
            t = self._m.politicas[o.politica].cuando(alm, self._ahora())
            if t is not None:
                self._anotar(ruta, tipo, nombre, "esperando", despertar=t, inicio=self._ahora(), nota=f"espera por la política «{o.politica}»")
                raise Suspender("dormida", t)
        intento += 1
        self._anotar(ruta, tipo, nombre, "corriendo", intento=intento, inicio=self._ahora(), despertar=None)
        ficha = _paso_actual.set({"clave": f"{self.id}:{ruta}", "intento": intento})
        try:
            salida = a_json(self._llamar(nombre, fn, args, kw, o.tiempo))
        except (Suspender, PerdioElTurno):
            raise
        except Incierto as x:
            self._dudar(ruta, tipo, nombre, str(x))
        except Exception as x:  # noqa: BLE001  cualquier error del paso se guarda y decide si hay otro intento
            self._fallo(ruta, tipo, nombre, intento, x, o)
        finally:
            _paso_actual.reset(ficha)
        self._anotar(ruta, tipo, nombre, "hecho", salida=salida, fin=self._ahora(), error=None, error_tipo=None)
        return de_json(salida)  # lo mismo que verá una pasada posterior: una tupla llega como lista las dos veces

    def _dudar(self, ruta, tipo, nombre, motivo):
        self._anotar(ruta, tipo, nombre, "en_duda", nota=f"{motivo}; una persona tiene que decir si alcanzó a hacerse")
        self._m._anotar_falla(self._e["flujo"], nombre, "EnDuda", motivo, self.id)
        raise Suspender("en_duda")

    @staticmethod
    def _llamar(nombre, fn, args, kw, limite):
        if limite is None:
            return fn(*args, **kw)
        caja, ctx = {}, contextvars.copy_context()

        def correr():
            try:
                caja["ok"] = ctx.run(fn, *args, **kw)
            except BaseException as x:  # noqa: BLE001
                caja["mal"] = x
        h = threading.Thread(target=correr, daemon=True, name=f"relevo-{nombre}")
        h.start()
        h.join(limite)
        if h.is_alive():
            raise TiempoAgotado(f"pasaron {limite:g} segundos y no terminó")
        if "mal" in caja:
            raise caja["mal"]
        return caja["ok"]

    def _fallo(self, ruta, tipo, nombre, intento, x, o):
        ahora, espera_pedida = self._ahora(), getattr(x, "en", None) if isinstance(x, Reintentar) else None
        # un «espera un momento» del otro lado gasta menos paciencia que un error de verdad
        tope = (o.reintentos + 1) * (5 if isinstance(x, Reintentar) else 1)
        detalle = {"error_tipo": type(x).__name__, "error": str(x)[:2000], "intento": intento}
        if isinstance(x, (Permanente, TypeError)) or intento >= tope:
            self._anotar(ruta, tipo, nombre, "fallo", fin=ahora, **detalle)
            self._m._anotar_falla(self._e["flujo"], nombre, detalle["error_tipo"], detalle["error"], self.id)
            raise PasoFallido(nombre, detalle["error_tipo"], detalle["error"], intento) from x
        pausa = min(o.espera * o.factor ** (intento - 1), o.espera_max) * self._m._azar.uniform(0.8, 1.2)
        if espera_pedida is not None:
            pausa = max(pausa, espera_pedida)
        self._anotar(ruta, tipo, nombre, "reintento", despertar=ahora + pausa, **detalle)
        raise Suspender("dormida", ahora + pausa) from x

    def valor(self, nombre, fn):
        """Guarda algo que cambia cada vez que se pregunta: una fecha, un número al azar, una lectura rápida."""
        ruta = self._ruta()
        p = self._previo(ruta, "valor", nombre)
        if p:
            return de_json(p["salida"])
        t = a_json(fn())
        self._anotar(ruta, "valor", nombre, "hecho", salida=t, inicio=self._ahora(), fin=self._ahora())
        return de_json(t)

    def ahora(self):
        """La hora (epoch) en que el flujo pasó por aquí la primera vez."""
        return self.valor("ahora", self._ahora)

    def azar(self):
        return self.valor("azar", self._m._azar.random)

    # esperas ---------------------------------------------------------------------------------------------------------

    def dormir(self, tiempo):
        """Duerme sin ocupar nada: diez mil flujos dormidos son diez mil renglones."""
        ruta, nombre = self._ruta(), str(tiempo)
        p, ahora = self._previo(ruta, "dormir", nombre), self._ahora()
        if p and p["estado"] == "hecho":
            return
        t = p["despertar"] if p else ahora + duracion(tiempo)
        if t > ahora:
            if not p:
                self._anotar(ruta, "dormir", nombre, "esperando", despertar=t, inicio=ahora)
            raise Suspender("dormida", t)
        self._anotar(ruta, "dormir", nombre, "hecho", fin=ahora, **({} if p else {"inicio": ahora}))

    def esperar(self, nombre, clave=None, maximo=None, si_vence=None):
        """Espera una señal con ese nombre y esa clave (por defecto, el id de la ejecución). Devuelve sus datos."""
        ruta, clave = self._ruta(), self.id if clave is None else str(clave)
        p, ahora = self._previo(ruta, "esperar", nombre), self._ahora()
        if p and p["estado"] == "hecho":
            return de_json(p["salida"])
        inicio = p["inicio"] if p else ahora
        datos = self._m.almacen.tomar_senal(self.id, self._ficha, ruta, nombre, clave, ahora, inicio)
        if datos is not None:
            self._d[ruta] = {"tipo": "esperar", "nombre": nombre, "estado": "hecho", "salida": datos, "fin": ahora}
            return de_json(datos)
        vence = p["despertar"] if p else (None if maximo is None else ahora + duracion(maximo))
        if vence is not None and vence <= ahora:
            self._anotar(ruta, "esperar", nombre, "hecho", salida=a_json(si_vence), fin=ahora, nota="venció sin llegar")
            return de_json(a_json(si_vence))
        if not p:
            self._anotar(ruta, "esperar", nombre, "esperando", espera=clave, despertar=vence, inicio=ahora)
        raise Suspender("esperando", vence)

    def aprobar(self, pregunta, opciones=("sí", "no"), para=None, detalle=None, maximo=None, si_vence=None):
        """Le pregunta a una persona y espera. La primera opción cuenta como un sí: `if ctx.aprobar("¿Mando el descuento?"): ...`"""
        opciones = list(opciones)
        if si_vence is not None and si_vence not in opciones:
            raise ValueError("si_vence tiene que ser una de las opciones")
        ruta = self._ruta()
        p, ahora = self._previo(ruta, "aprobar", pregunta), self._ahora()
        if p and p["estado"] == "hecho":
            r = de_json(p["salida"])
        else:
            if not p:
                vence = None if maximo is None else ahora + duracion(maximo)
                self._m.almacen.pedir_aprobacion(self.id, self._ficha, ruta, pregunta, detalle, opciones, para, ahora, vence)
                raise Suspender("esperando", vence)
            f = self._m.almacen.uno("SELECT * FROM aprobaciones WHERE id=?", p["espera"])
            if f["estado"] == "respondida":
                r = {"opcion": f["respuesta"], "por": f["por"], "nota": f["nota"], "vencida": False}
            elif f["estado"] == "vencida":  # se marcó vencida y se fue la luz antes de anotarlo en el diario
                r = {"opcion": si_vence, "por": None, "nota": None, "vencida": True}
            elif f["vence"] is not None and f["vence"] <= ahora:
                with self._m.almacen.tx() as c:
                    if c.execute("UPDATE aprobaciones SET estado='vencida', respondida=? WHERE id=? AND estado='abierta'", (ahora, f["id"])).rowcount == 0:
                        raise Suspender("dormida", ahora)  # contestaron en este mismo instante: se vuelve a leer
                r = {"opcion": si_vence, "por": None, "nota": None, "vencida": True}
            else:
                raise Suspender("esperando", f["vence"])
            self._anotar(ruta, "aprobar", pregunta, "hecho", salida=a_json(r), fin=ahora)
        return Respuesta(**r, si=r["opcion"] == opciones[0])

    # ramas e hijos ---------------------------------------------------------------------------------------------------

    def paralelo(self, ramas, a_la_vez=None):
        """Corre varias ramas a la vez y espera a todas. Recibe {nombre: función(ctx)} o una lista; devuelve lo mismo con los resultados."""
        como_lista = not isinstance(ramas, dict)
        ramas = {str(i): r for i, r in enumerate(ramas)} if como_lista else dict(ramas)
        if any("." in n or not n for n in ramas):
            raise ValueError("el nombre de una rama no puede estar vacío ni llevar puntos")
        ruta, nombre = self._ruta(), ", ".join(ramas) or "sin ramas"
        p = self._previo(ruta, "paralelo", nombre)
        if not p:
            self._anotar(ruta, "paralelo", nombre, "corriendo", inicio=self._ahora())
        sub = {n: type(self)(self._m, self._e, self._ficha, self._d, f"{ruta}.{n}.", raiz=self) for n in ramas}

        def correr(n):
            try:
                return "ok", ramas[n](sub[n])
            except BaseException as x:  # noqa: BLE001  se decide abajo, cuando todas terminen su tramo
                return "mal", x
        hilos = min(a_la_vez or self._m.ramas_a_la_vez, len(ramas) or 1)
        if hilos == 1:
            res = {n: correr(n) for n in ramas}
        else:
            with ThreadPoolExecutor(hilos, thread_name_prefix="relevo-rama") as pool:
                fut = {n: pool.submit(contextvars.copy_context().run, correr, n) for n in ramas}
                res = {n: f.result() for n, f in fut.items()}
        malas = [x for e, x in res.values() if e == "mal"]
        for x in malas:
            if not isinstance(x, (Exception, Suspender)) or isinstance(x, PerdioElTurno):
                raise x
        dormidas = [x for x in malas if isinstance(x, Suspender)]
        if dormidas:  # aunque una rama haya fallado, se espera a las otras para saber qué hay que deshacer
            t = [x.despertar for x in dormidas if x.despertar is not None]
            estados = {x.estado for x in dormidas}
            raise Suspender("en_duda" if "en_duda" in estados and not t else "dormida" if "dormida" in estados else "esperando", min(t) if t else None)
        if not p or p["estado"] != "hecho":
            self._anotar(ruta, "paralelo", nombre, "hecho", fin=self._ahora())
        if malas:
            raise malas[0]
        return [r for _, r in res.values()] if como_lista else {n: r for n, (_, r) in res.items()}

    def hijo(self, flujo, datos=None, etiquetas=None):
        """Corre otro flujo como parte de este y devuelve su resultado."""
        ruta = self._ruta()
        p = self._previo(ruta, "hijo", flujo)
        if p and p["estado"] == "hecho":
            return de_json(p["salida"])
        if p and p["estado"] == "fallo":
            raise PasoFallido(flujo, p["error_tipo"], p["error"], 1)
        alm, ahora = self._m.almacen, self._ahora()
        h, nueva = alm.crear(flujo, self._m.ultima(flujo).version, datos, ahora, clave=f"{self.id}:{ruta}", etiquetas=etiquetas, ensayo=self.ensayo, padre=self.id)
        e = alm.ejecucion(h)
        if not p and not nueva and e["estado"] in ("fallida", "en_duda"):
            alm.revivir(h, ahora)  # al padre lo reintentaron: el hijo también sigue desde donde falló
            e = alm.ejecucion(h)
        if e["estado"] == "hecha":
            self._anotar(ruta, "hijo", flujo, "hecho", salida=a_json(e["salida"]), espera=h, fin=ahora, **({} if p else {"inicio": ahora}))
            return e["salida"]
        if e["estado"] in TERMINALES:
            self._anotar(ruta, "hijo", flujo, "fallo", espera=h, fin=ahora, error_tipo="HijoFallido", error=f"{h} quedó {e['estado']}: {e['error']}")
            raise PasoFallido(flujo, "HijoFallido", f"{h} quedó {e['estado']}: {e['error']}", 1)
        if not p:
            self._anotar(ruta, "hijo", flujo, "esperando", espera=h, inicio=ahora)
            self._m.despertador.set()
        raise Suspender("esperando")

    def lanzar(self, flujo, datos=None, etiquetas=None, en=None):
        """Lanza otro flujo y sigue sin esperarlo. Devuelve su id."""
        ruta = self._ruta()
        p = self._previo(ruta, "lanzar", flujo)
        if p:
            return de_json(p["salida"])
        ahora = self._ahora()
        h, _ = self._m.almacen.crear(flujo, self._m.ultima(flujo).version, datos, ahora, clave=f"{self.id}:{ruta}", etiquetas=etiquetas, ensayo=self.ensayo,
                                     en=None if en is None else ahora + duracion(en))
        self._anotar(ruta, "lanzar", flujo, "hecho", salida=a_json(h), inicio=ahora, fin=ahora)
        self._m.despertador.set()
        return h

    # otros -----------------------------------------------------------------------------------------------------------

    def etiquetar(self, **etiquetas):
        """Pone datos que se ven y se buscan en el panel: ctx.etiquetar(cliente="Panadería La 80")."""
        if any(self._e["etiquetas"].get(k) != v for k, v in etiquetas.items()):
            self._e["etiquetas"] = self._m.almacen.etiquetar(self.id, self._ficha, etiquetas)

    def parche(self, nombre):
        """True en las ejecuciones nuevas y False en las que ya habían pasado por aquí sin él. Sirve para cambiar un flujo que está corriendo."""
        ruta = f"parche:{self._prefijo}{nombre}"
        if ruta in self._d:
            return True
        if f"{self._prefijo}{self._n + 1}" in self._d:
            return False
        self._anotar(ruta, "parche", nombre, "hecho", inicio=self._ahora(), fin=self._ahora())
        return True


def _orden(ruta):
    """Para que el paso 10 vaya después del 2 aunque hayan terminado en el mismo instante."""
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in ruta.split(".")]

