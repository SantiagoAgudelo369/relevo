"""Todo lo que Relevo sabe vive aquí: un archivo SQLite en modo WAL.

Reglas que este módulo cuida:
- Cada escritura de una ejecución comprueba la ficha del turno. Un obrero que se durmió y despertó tarde no puede escribir.
- Un aviso que llega mientras la ejecución corre no se pierde: queda marcado y la despierta apenas suelta el turno.
"""
import json
import os
import random
import secrets
import sqlite3
import tempfile
import threading
import time
from contextlib import contextmanager

from .errores import NoExiste, PerdioElTurno

MIGRACIONES = ["""
CREATE TABLE ejecuciones(
  id TEXT PRIMARY KEY, flujo TEXT NOT NULL, version INTEGER NOT NULL, estado TEXT NOT NULL, fase TEXT NOT NULL DEFAULT 'normal',
  entrada TEXT, salida TEXT, error TEXT, clave TEXT, etiquetas TEXT NOT NULL DEFAULT '{}', ensayo INTEGER NOT NULL DEFAULT 0,
  padre TEXT, creada REAL NOT NULL, actualizada REAL NOT NULL, terminada REAL, despertar REAL,
  arriendo_de TEXT, arriendo_hasta REAL, ficha INTEGER NOT NULL DEFAULT 0, aviso INTEGER NOT NULL DEFAULT 0, cortes INTEGER NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX ej_clave ON ejecuciones(flujo, clave) WHERE clave IS NOT NULL;
CREATE INDEX ej_despertar ON ejecuciones(despertar) WHERE despertar IS NOT NULL;
CREATE INDEX ej_arriendo ON ejecuciones(arriendo_hasta) WHERE estado = 'corriendo';
CREATE INDEX ej_estado ON ejecuciones(estado, creada);
CREATE INDEX ej_flujo ON ejecuciones(flujo, creada);
CREATE INDEX ej_padre ON ejecuciones(padre) WHERE padre IS NOT NULL;
CREATE TABLE diario(
  orden INTEGER PRIMARY KEY AUTOINCREMENT, ejecucion TEXT NOT NULL REFERENCES ejecuciones(id) ON DELETE CASCADE,
  ruta TEXT NOT NULL, tipo TEXT NOT NULL, nombre TEXT NOT NULL, estado TEXT NOT NULL, intento INTEGER NOT NULL DEFAULT 0,
  salida TEXT, error_tipo TEXT, error TEXT, inicio REAL, fin REAL, despertar REAL, espera TEXT, nota TEXT,
  UNIQUE(ejecucion, ruta));
CREATE INDEX di_espera ON diario(nombre, espera) WHERE tipo = 'esperar' AND estado = 'esperando';
CREATE TABLE senales(
  id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL, clave TEXT NOT NULL, datos TEXT, creada REAL NOT NULL, tomada_por TEXT);
CREATE INDEX se_libre ON senales(nombre, clave, id) WHERE tomada_por IS NULL;
CREATE TABLE aprobaciones(
  id TEXT PRIMARY KEY, ejecucion TEXT NOT NULL REFERENCES ejecuciones(id) ON DELETE CASCADE, ruta TEXT NOT NULL, pregunta TEXT NOT NULL,
  detalle TEXT, opciones TEXT NOT NULL, para TEXT, estado TEXT NOT NULL, respuesta TEXT, por TEXT, nota TEXT,
  creada REAL NOT NULL, vence REAL, respondida REAL);
CREATE INDEX ap_abiertas ON aprobaciones(creada) WHERE estado = 'abierta';
CREATE TABLE cupos(nombre TEXT PRIMARY KEY, usados INTEGER NOT NULL, vence REAL NOT NULL);
CREATE TABLE crones(flujo TEXT PRIMARY KEY, texto TEXT NOT NULL, siguiente REAL NOT NULL);
CREATE TABLE entradas(origen TEXT NOT NULL, evento TEXT NOT NULL, recibida REAL NOT NULL, repetida INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(origen, evento)) WITHOUT ROWID;
CREATE TABLE fallas(
  huella TEXT PRIMARY KEY, flujo TEXT NOT NULL, paso TEXT, tipo TEXT NOT NULL, mensaje TEXT NOT NULL, estado TEXT NOT NULL,
  veces INTEGER NOT NULL, vueltas INTEGER NOT NULL DEFAULT 0, primera REAL NOT NULL, ultima REAL NOT NULL, ejecucion TEXT, cerrada_por TEXT, nota TEXT);
""", """
CREATE TABLE obreros(nombre TEXT PRIMARY KEY, desde REAL NOT NULL, latido REAL NOT NULL, hilos INTEGER NOT NULL, hechas INTEGER NOT NULL DEFAULT 0);
"""]

TERMINALES = ("hecha", "fallida", "deshecha", "cancelada")


def a_json(x):
    try:
        return json.dumps(x, ensure_ascii=False, separators=(",", ":"))
    except TypeError as e:
        raise TypeError(f"lo que entra y sale de un paso se guarda como JSON, y esto no se puede guardar: {e}") from None


def de_json(t):
    return None if t is None else json.loads(t)


def _a_wal(c, maximo=30.0):
    """Pasar a WAL una base recién creada pide el archivo entero, y si otro proceso también la está estrenando
    SQLite contesta «bloqueada» de una vez, sin gastar el busy_timeout. Por eso la espera se hace aquí."""
    limite = time.monotonic() + maximo
    while True:
        try:
            c.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError as x:
            if "locked" not in str(x) or time.monotonic() > limite:
                raise
            time.sleep(random.uniform(0.001, 0.015))


class Almacen:
    def __init__(self, ruta=None, seguro=False):
        self._temporal, self._sincronia = None, "FULL" if seguro else "NORMAL"
        if ruta is None:
            self._temporal = tempfile.TemporaryDirectory(prefix="relevo-")
            ruta = os.path.join(self._temporal.name, "relevo.db")
        self.ruta = os.fspath(ruta)
        self._libres, self._cerrojo, self._cerrado = [], threading.Lock(), False
        self.corte = None  # las pruebas ponen aquí una función que simula que se va la luz: corte("antes" | "despues")
        self._migrar()

    # conexiones ------------------------------------------------------------------------------------------------------

    @contextmanager
    def _con(self):
        """Presta una conexión. Hay tantas como hilos trabajando a la vez, y se reusan."""
        with self._cerrojo:
            if self._cerrado:
                raise RuntimeError("el almacén ya se cerró")
            c = self._libres.pop() if self._libres else None
        if c is None:
            c = sqlite3.connect(self.ruta, timeout=30, isolation_level=None, check_same_thread=False)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA busy_timeout=30000")
            _a_wal(c)
            c.execute(f"PRAGMA synchronous={self._sincronia}")
            c.execute("PRAGMA foreign_keys=ON")
        try:
            yield c
        finally:
            with self._cerrojo:
                guardar = not self._cerrado
                if guardar:
                    self._libres.append(c)
            if not guardar:
                c.close()

    def cerrar(self):
        with self._cerrojo:
            libres, self._libres, self._cerrado = self._libres, [], True
        for c in libres:
            c.close()
        if self._temporal:
            self._temporal.cleanup()

    @contextmanager
    def tx(self):
        with self._con() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
                if self.corte:
                    self.corte("antes")
                c.execute("COMMIT")
            except BaseException:
                if c.in_transaction:
                    c.execute("ROLLBACK")
                raise
        if self.corte:
            self.corte("despues")

    def _migrar(self):
        with self._con() as c:
            v = c.execute("PRAGMA user_version").fetchone()[0]
            if v > len(MIGRACIONES):
                raise RuntimeError(f"{self.ruta} lo creó una versión más nueva de Relevo (esquema {v}, esta conoce {len(MIGRACIONES)})")
            while v < len(MIGRACIONES):
                c.execute("BEGIN IMMEDIATE")
                v = c.execute("PRAGMA user_version").fetchone()[0]  # otro proceso pudo migrar mientras esperábamos
                if v < len(MIGRACIONES):
                    for orden in MIGRACIONES[v].split(";"):
                        if orden.strip():
                            c.execute(orden)
                    v += 1
                    c.execute(f"PRAGMA user_version = {v}")
                c.execute("COMMIT")

    def uno(self, sql, *p):
        with self._con() as c:
            f = c.execute(sql, p).fetchone()
        return dict(f) if f else None

    def todos(self, sql, *p):
        with self._con() as c:
            return [dict(f) for f in c.execute(sql, p).fetchall()]

    # ejecuciones -----------------------------------------------------------------------------------------------------

    def crear(self, flujo, version, entrada, ahora, clave=None, etiquetas=None, ensayo=False, padre=None, en=None):
        """(id, es_nueva). Con la misma `clave` para el mismo flujo devuelve la que ya existía."""
        nuevo = f"{int(ahora * 1000):011x}{secrets.token_hex(4)}"
        with self.tx() as c:
            if clave is not None:
                f = c.execute("SELECT id FROM ejecuciones WHERE flujo=? AND clave=?", (flujo, clave)).fetchone()
                if f:
                    return f["id"], False
            c.execute("INSERT INTO ejecuciones(id,flujo,version,estado,entrada,clave,etiquetas,ensayo,padre,creada,actualizada,despertar)"
                      " VALUES(?,?,?,'pendiente',?,?,?,?,?,?,?,?)",
                      (nuevo, flujo, version, a_json(entrada), clave, a_json(etiquetas or {}), int(ensayo), padre, ahora, ahora, ahora if en is None else en))
        return nuevo, True

    def ejecucion(self, id_):
        f = self.uno("SELECT * FROM ejecuciones WHERE id=?", id_)
        if not f:
            raise NoExiste(f"no hay una ejecución {id_!r}")
        for k in ("entrada", "salida", "etiquetas"):
            f[k] = de_json(f[k])
        return f

    def reclamar(self, obrero, ahora, dura, n=1):
        """Toma hasta `n` ejecuciones que ya deben correr, o las de un obrero que dejó de dar señales."""
        with self.tx() as c:
            filas = c.execute(
                "SELECT id, ficha, estado FROM ("
                " SELECT id, ficha, estado, despertar AS t FROM ejecuciones WHERE despertar IS NOT NULL AND despertar<=?"
                " UNION ALL SELECT id, ficha, estado, arriendo_hasta AS t FROM ejecuciones WHERE estado='corriendo' AND arriendo_hasta<=?"
                ") ORDER BY t LIMIT ?", (ahora, ahora, n)).fetchall()
            for f in filas:
                c.execute("UPDATE ejecuciones SET estado='corriendo', arriendo_de=?, arriendo_hasta=?, ficha=ficha+1, aviso=0, despertar=NULL,"
                          " cortes=cortes+?, actualizada=? WHERE id=?",
                          (obrero, ahora + dura, int(f["estado"] == "corriendo"), ahora, f["id"]))
        return [(f["id"], f["ficha"] + 1) for f in filas]

    def _turno(self, c, id_, ficha):
        f = c.execute("SELECT ficha, estado, aviso FROM ejecuciones WHERE id=?", (id_,)).fetchone()
        if not f or f["ficha"] != ficha or f["estado"] != "corriendo":
            raise PerdioElTurno(f"la ejecución {id_} ya la tiene otro obrero")
        return f

    def renovar(self, id_, ficha, hasta):
        with self.tx() as c:
            self._turno(c, id_, ficha)
            c.execute("UPDATE ejecuciones SET arriendo_hasta=? WHERE id=?", (hasta, id_))

    def soltar(self, id_, ficha, estado, ahora, despertar=None, salida=None, error=None, fase=None):
        """Termina el turno. Si es terminal, despierta al padre en la misma escritura."""
        with self.tx() as c:
            f = self._turno(c, id_, ficha)
            fin = estado in TERMINALES
            if f["aviso"] and not fin:
                despertar = ahora
            c.execute("UPDATE ejecuciones SET estado=?, despertar=?, salida=COALESCE(?,salida), error=COALESCE(?,error), fase=COALESCE(?,fase),"
                      " arriendo_de=NULL, arriendo_hasta=NULL, aviso=0, actualizada=?, terminada=? WHERE id=?",
                      (estado, None if fin else despertar, salida, error, fase, ahora, ahora if fin else None, id_))
            if fin:
                self._cerrar_aprobaciones(c, id_, ahora)
                p = c.execute("SELECT padre FROM ejecuciones WHERE id=?", (id_,)).fetchone()["padre"]
                if p:
                    self._avisar(c, p, ahora)

    @staticmethod
    def _cerrar_aprobaciones(c, id_, ahora):
        c.execute("UPDATE aprobaciones SET estado='vencida', respondida=? WHERE ejecucion=? AND estado='abierta'", (ahora, id_))

    @staticmethod
    def _avisar(c, id_, ahora):
        c.execute("UPDATE ejecuciones SET despertar=? WHERE id=? AND estado IN ('esperando','dormida')", (ahora, id_))
        c.execute("UPDATE ejecuciones SET aviso=1 WHERE id=? AND estado='corriendo'", (id_,))

    def cancelar(self, id_, ahora, motivo=""):
        with self.tx() as c:
            f = c.execute("SELECT estado, padre FROM ejecuciones WHERE id=?", (id_,)).fetchone()
            if not f:
                raise NoExiste(f"no hay una ejecución {id_!r}")
            if f["estado"] in TERMINALES:
                return False
            # subir la ficha deja sin turno al obrero que la esté corriendo
            c.execute("UPDATE ejecuciones SET estado='cancelada', error=?, ficha=ficha+1, despertar=NULL, arriendo_de=NULL, arriendo_hasta=NULL,"
                      " actualizada=?, terminada=? WHERE id=?", (motivo or "cancelada a mano", ahora, ahora, id_))
            self._cerrar_aprobaciones(c, id_, ahora)
            hijos = [h["id"] for h in c.execute("SELECT id FROM ejecuciones WHERE padre=?", (id_,))]
            if f["padre"]:
                self._avisar(c, f["padre"], ahora)
        for h in hijos:
            self.cancelar(h, ahora, "se canceló la que la lanzó")
        return True

    def revivir(self, id_, ahora):
        """Vuelve a intentar una ejecución fallida desde el paso que falló. Lo que ya salió bien no se repite."""
        with self.tx() as c:
            f = c.execute("SELECT estado, fase FROM ejecuciones WHERE id=?", (id_,)).fetchone()
            if not f:
                raise NoExiste(f"no hay una ejecución {id_!r}")
            if f["estado"] not in ("fallida", "en_duda") or f["fase"] == "deshacer":
                return False
            c.execute("DELETE FROM diario WHERE ejecucion=? AND estado IN ('fallo','en_duda')", (id_,))
            c.execute("UPDATE ejecuciones SET estado='pendiente', error=NULL, despertar=?, terminada=NULL, actualizada=? WHERE id=?", (ahora, ahora, id_))
        return True

    def resolver_duda(self, id_, se_hizo, ahora, salida=None, por=None):
        """Una persona dice si el paso cortado alcanzó a hacerse. Si se hizo, se anota su resultado; si no, se repite."""
        with self.tx() as c:
            f = c.execute("SELECT ruta FROM diario WHERE ejecucion=? AND estado='en_duda'", (id_,)).fetchone()
            if not f:
                raise NoExiste(f"la ejecución {id_} no tiene un paso en duda")
            if se_hizo:
                c.execute("UPDATE diario SET estado='hecho', salida=?, fin=?, nota=? WHERE ejecucion=? AND ruta=?",
                          (a_json(salida), ahora, f"confirmado por {por or 'una persona'}", id_, f["ruta"]))
            else:
                c.execute("DELETE FROM diario WHERE ejecucion=? AND ruta=?", (id_, f["ruta"]))
            c.execute("UPDATE ejecuciones SET estado='pendiente', error=NULL, despertar=?, terminada=NULL, actualizada=? WHERE id=?", (ahora, ahora, id_))

    # diario ----------------------------------------------------------------------------------------------------------

    def leer_diario(self, id_):
        return {f["ruta"]: f for f in self.todos("SELECT * FROM diario WHERE ejecucion=? ORDER BY orden", id_)}

    def anotar(self, id_, ficha, ruta, tipo, nombre, estado, **campos):
        campos = {"tipo": tipo, "nombre": nombre, "estado": estado, **campos}
        with self.tx() as c:
            self._turno(c, id_, ficha)
            self._anotar(c, id_, ruta, campos)

    @staticmethod
    def _anotar(c, id_, ruta, campos):
        cols = list(campos)
        c.execute(f"INSERT INTO diario(ejecucion,ruta,{','.join(cols)}) VALUES(?,?{',?' * len(cols)})"
                  f" ON CONFLICT(ejecucion,ruta) DO UPDATE SET {','.join(f'{k}=excluded.{k}' for k in cols)}", (id_, ruta, *campos.values()))

    # señales, aprobaciones y cupos -----------------------------------------------------------------------------------

    def senal(self, nombre, clave, datos, ahora):
        with self.tx() as c:
            return self._senal(c, nombre, clave, datos, ahora)

    def _senal(self, c, nombre, clave, datos, ahora):
        s = c.execute("INSERT INTO senales(nombre,clave,datos,creada) VALUES(?,?,?,?)", (nombre, clave, a_json(datos), ahora)).lastrowid
        for f in c.execute("SELECT DISTINCT ejecucion FROM diario WHERE tipo='esperar' AND estado='esperando' AND nombre=? AND espera=?", (nombre, clave)).fetchall():
            self._avisar(c, f["ejecucion"], ahora)
        # quien corre ahora mismo todavía no ha dejado escrito que espera: se le avisa por si acaso
        c.execute("UPDATE ejecuciones SET aviso=1 WHERE estado='corriendo'")
        return s

    def etiquetar(self, id_, ficha, nuevas):
        with self.tx() as c:
            self._turno(c, id_, ficha)
            e = json.loads(c.execute("SELECT etiquetas FROM ejecuciones WHERE id=?", (id_,)).fetchone()["etiquetas"])
            e.update(nuevas)
            c.execute("UPDATE ejecuciones SET etiquetas=? WHERE id=?", (a_json(e), id_))
        return e

    def tomar_senal(self, id_, ficha, ruta, nombre, clave, ahora, inicio):
        with self.tx() as c:
            self._turno(c, id_, ficha)
            s = c.execute("SELECT id, datos FROM senales WHERE nombre=? AND clave=? AND tomada_por IS NULL ORDER BY id LIMIT 1", (nombre, clave)).fetchone()
            if not s:
                return None
            c.execute("UPDATE senales SET tomada_por=? WHERE id=?", (id_, s["id"]))
            self._anotar(c, id_, ruta, {"tipo": "esperar", "nombre": nombre, "estado": "hecho", "espera": clave, "salida": s["datos"],
                                        "inicio": inicio, "fin": ahora, "despertar": None})
            return s["datos"]

    def pedir_aprobacion(self, id_, ficha, ruta, pregunta, detalle, opciones, para, ahora, vence):
        ap = f"{id_}-{ruta}"
        with self.tx() as c:
            self._turno(c, id_, ficha)
            c.execute("INSERT OR IGNORE INTO aprobaciones(id,ejecucion,ruta,pregunta,detalle,opciones,para,estado,creada,vence) VALUES(?,?,?,?,?,?,?,'abierta',?,?)",
                      (ap, id_, ruta, pregunta, a_json(detalle), a_json(opciones), para, ahora, vence))
            self._anotar(c, id_, ruta, {"tipo": "aprobar", "nombre": pregunta, "estado": "esperando", "espera": ap, "inicio": ahora, "despertar": vence})
        return ap

    def responder(self, ap, respuesta, por, nota, ahora):
        with self.tx() as c:
            f = c.execute("SELECT * FROM aprobaciones WHERE id=?", (ap,)).fetchone()
            if not f:
                raise NoExiste(f"no hay una aprobación {ap!r}")
            if f["estado"] != "abierta":
                return False
            if respuesta not in json.loads(f["opciones"]):
                raise ValueError(f"{respuesta!r} no es una de las opciones: {', '.join(json.loads(f['opciones']))}")
            c.execute("UPDATE aprobaciones SET estado='respondida', respuesta=?, por=?, nota=?, respondida=? WHERE id=?", (respuesta, por, nota, ahora, ap))
            self._avisar(c, f["ejecucion"], ahora)
        return True

    def aprobaciones(self, abiertas=True, limite=200):
        filas = self.todos("SELECT a.*, e.flujo, e.etiquetas FROM aprobaciones a JOIN ejecuciones e ON e.id=a.ejecucion "
                           + ("WHERE a.estado='abierta' " if abiertas else "") + "ORDER BY a.creada DESC LIMIT ?", limite)
        for f in filas:
            f["detalle"], f["opciones"], f["etiquetas"] = de_json(f["detalle"]), de_json(f["opciones"]), de_json(f["etiquetas"])
        return filas

    def apartar_cupos(self, cupos):
        """Aparta uno en todos o en ninguno. Devuelve None si alcanzó, o cuándo vuelve a haber."""
        if not cupos:
            return None
        with self.tx() as c:
            for nombre, tope, vence in cupos:
                f = c.execute("SELECT usados FROM cupos WHERE nombre=?", (nombre,)).fetchone()
                if (f["usados"] if f else 0) >= tope:
                    return vence
            for nombre, _, vence in cupos:
                c.execute("INSERT INTO cupos VALUES(?,1,?) ON CONFLICT(nombre) DO UPDATE SET usados=usados+1", (nombre, vence))
        return None

    # cron, entradas y obreros ----------------------------------------------------------------------------------------

    def cron_vencido(self, flujo, texto, ahora, siguiente):
        """El momento que tocaba, si ya pasó. `siguiente(t)` calcula el próximo. Un solo obrero se lo lleva."""
        with self.tx() as c:
            f = c.execute("SELECT texto, siguiente FROM crones WHERE flujo=?", (flujo,)).fetchone()
            if not f or f["texto"] != texto:
                c.execute("INSERT INTO crones VALUES(?,?,?) ON CONFLICT(flujo) DO UPDATE SET texto=excluded.texto, siguiente=excluded.siguiente",
                          (flujo, texto, siguiente(ahora)))
                return None
            if f["siguiente"] > ahora:
                return None
            c.execute("UPDATE crones SET siguiente=? WHERE flujo=?", (siguiente(ahora), flujo))
            return f["siguiente"]

    def entrada_vista(self, origen, evento):
        with self.tx() as c:
            return c.execute("UPDATE entradas SET repetida=repetida+1 WHERE origen=? AND evento=?", (origen, evento)).rowcount == 1

    def guardar_entrada(self, origen, evento, senales, ahora):
        """Marca la entrada como vista y deja sus señales en la misma escritura: o quedan las dos cosas o ninguna."""
        with self.tx() as c:
            if c.execute("INSERT OR IGNORE INTO entradas(origen,evento,recibida) VALUES(?,?,?)", (origen, evento, ahora)).rowcount == 0:
                c.execute("UPDATE entradas SET repetida=repetida+1 WHERE origen=? AND evento=?", (origen, evento))
                return False
            for nombre, clave, datos in senales:
                self._senal(c, nombre, clave, datos, ahora)
        return True

    def latir(self, nombre, hilos, hechas, ahora):
        with self.tx() as c:
            c.execute("INSERT INTO obreros VALUES(?,?,?,?,?) ON CONFLICT(nombre) DO UPDATE SET latido=excluded.latido, hechas=excluded.hechas, hilos=excluded.hilos",
                      (nombre, ahora, ahora, hilos, hechas))

    def despedir(self, nombre):
        with self.tx() as c:
            c.execute("DELETE FROM obreros WHERE nombre=?", (nombre,))

    def proximo_despertar(self):
        return self.uno("SELECT MIN(t) t FROM (SELECT MIN(despertar) t FROM ejecuciones WHERE despertar IS NOT NULL"
                        " UNION ALL SELECT MIN(siguiente) FROM crones)")["t"]

    # fallas ----------------------------------------------------------------------------------------------------------

    def falla(self, huella, flujo, paso, tipo, mensaje, ejecucion, ahora):
        """Devuelve 'nueva', 'volvio' o 'conocida'."""
        with self.tx() as c:
            f = c.execute("SELECT estado FROM fallas WHERE huella=?", (huella,)).fetchone()
            if not f:
                c.execute("INSERT INTO fallas(huella,flujo,paso,tipo,mensaje,estado,veces,primera,ultima,ejecucion) VALUES(?,?,?,?,?,'abierta',1,?,?,?)",
                          (huella, flujo, paso, tipo, mensaje, ahora, ahora, ejecucion))
                return "nueva"
            volvio = f["estado"] == "cerrada"
            c.execute("UPDATE fallas SET veces=veces+1, vueltas=vueltas+?, estado='abierta', mensaje=?, ultima=?, ejecucion=? WHERE huella=?",
                      (int(volvio), mensaje, ahora, ejecucion, huella))
            return "volvio" if volvio else "conocida"

    def cerrar_falla(self, huella, por, nota=""):
        with self.tx() as c:
            return c.execute("UPDATE fallas SET estado='cerrada', cerrada_por=?, nota=? WHERE huella=? AND estado='abierta'", (por, nota, huella)).rowcount == 1

    # consultas del panel ---------------------------------------------------------------------------------------------

    def buscar(self, estado=None, flujo=None, texto=None, antes=None, limite=100):
        donde, p = [], []
        if estado:
            donde.append("estado=?"), p.append(estado)
        if flujo:
            donde.append("flujo=?"), p.append(flujo)
        if texto:
            limpio = texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            donde.append("(id=? OR clave LIKE ? ESCAPE '\\' OR etiquetas LIKE ? ESCAPE '\\' OR entrada LIKE ? ESCAPE '\\')"), p.extend([texto] + [f"%{limpio}%"] * 3)
        if antes:
            donde.append("id<?"), p.append(antes)
        filas = self.todos("SELECT id,flujo,version,estado,fase,clave,etiquetas,ensayo,padre,creada,actualizada,terminada,despertar,error,cortes FROM ejecuciones "
                           + ("WHERE " + " AND ".join(donde) if donde else "") + " ORDER BY id DESC LIMIT ?", *p, min(int(limite), 500))
        for f in filas:
            f["etiquetas"] = de_json(f["etiquetas"])
        return filas

    def resumen(self, desde):
        return {"estados": {f["estado"]: f["n"] for f in self.todos("SELECT estado, COUNT(*) n FROM ejecuciones GROUP BY estado")},
                "por_flujo": self.todos("SELECT flujo, COUNT(*) total, SUM(estado='hecha') hechas, SUM(estado IN ('fallida','deshecha','en_duda')) mal,"
                                        " AVG(CASE WHEN estado='hecha' THEN terminada-creada END) promedio FROM ejecuciones WHERE creada>=? GROUP BY flujo ORDER BY total DESC", desde),
                "aprobaciones": self.uno("SELECT COUNT(*) n FROM aprobaciones WHERE estado='abierta'")["n"],
                "fallas": self.uno("SELECT COUNT(*) n FROM fallas WHERE estado='abierta'")["n"],
                "repetidas": self.uno("SELECT COALESCE(SUM(repetida),0) n FROM entradas")["n"],
                "cortes": self.uno("SELECT COALESCE(SUM(cortes),0) n FROM ejecuciones")["n"],
                "obreros": self.todos("SELECT * FROM obreros ORDER BY nombre"),
                "crones": self.todos("SELECT * FROM crones ORDER BY siguiente")}

    # mantenimiento ---------------------------------------------------------------------------------------------------

    def podar(self, antes_de):
        """Borra lo terminado antes de esa hora. Lo que sigue vivo no se toca."""
        with self.tx() as c:
            n = c.execute(f"DELETE FROM ejecuciones WHERE terminada<? AND estado IN {TERMINALES} AND NOT EXISTS"
                          " (SELECT 1 FROM ejecuciones p WHERE p.id=ejecuciones.padre AND p.terminada IS NULL)", (antes_de,)).rowcount
            c.execute("DELETE FROM senales WHERE creada<? AND tomada_por IS NOT NULL", (antes_de,))
            c.execute("DELETE FROM entradas WHERE recibida<?", (antes_de,))
            c.execute("DELETE FROM cupos WHERE vence<?", (antes_de,))
        return n

    def respaldar(self, destino):
        """Copia en caliente y comprobada: abre la copia, revisa que esté íntegra y compara los conteos."""
        temporal = f"{os.fspath(destino)}.parcial"
        if os.path.exists(temporal):
            os.unlink(temporal)
        d = sqlite3.connect(temporal)
        try:
            with self._con() as c:
                c.backup(d)
            if d.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("la copia salió dañada")
            n = {t: d.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("ejecuciones", "diario", "senales", "aprobaciones", "fallas")}
        finally:
            d.close()
        os.replace(temporal, destino)
        return n
