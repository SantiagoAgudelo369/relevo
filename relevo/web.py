"""Panel, API y webhooks en un solo servidor, con la biblioteca estándar.

Sin clave solo atiende en este mismo equipo. Para abrirlo a la red hay que ponerle una (RELEVO_CLAVE).
"""
import hmac
import json
import logging
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .almacen import de_json
from .errores import NoExiste

registro = logging.getLogger("relevo")
PANEL = Path(__file__).parent / "panel"
ARCHIVOS = {"/": ("index.html", "text/html"), "/panel.js": ("panel.js", "text/javascript"), "/panel.css": ("panel.css", "text/css")}
LOCALES = {"127.0.0.1", "localhost", "::1"}
MAXIMO = 2_000_000
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Servidor:
    def __init__(self, motor, puerto=8700, direccion="127.0.0.1", clave=None):
        self.motor, self.clave = motor, clave or os.environ.get("RELEVO_CLAVE") or None
        if direccion not in LOCALES:
            if not self.clave:
                raise ValueError("para atender fuera de este equipo hay que poner una clave (RELEVO_CLAVE)")
            abiertas = [e.origen for e in motor.entradas.values() if not e.secreto]
            if abiertas:
                raise ValueError(f"estas entradas no tienen con qué revisar la firma y quedarían abiertas a cualquiera: {', '.join(abiertas)}")
        self.http = ThreadingHTTPServer((direccion, puerto), type("Manejador", (_Manejador,), {"servidor": self}))
        self.http.daemon_threads = True
        self.puerto = self.http.server_address[1]
        self._parar = threading.Event()

    def arrancar(self):
        threading.Thread(target=self.http.serve_forever, args=(0.1,), daemon=True, name="relevo-web").start()
        return self

    def parar(self):
        self._parar.set()
        self.http.shutdown()
        self.http.server_close()


def detalle(motor, id_):
    a = motor.almacen
    e = a.ejecucion(id_)
    e["pasos"] = [{**f, "salida": de_json(f["salida"])} for f in a.leer_diario(id_).values()]
    e["hijas"] = a.todos("SELECT id, flujo, estado FROM ejecuciones WHERE padre=? ORDER BY id", id_)
    e["aprobaciones"] = [x for x in a.aprobaciones() if x["ejecucion"] == id_]
    return e


def flujos(motor):
    out = []
    for n in sorted(motor.flujos):
        f = motor.ultima(n)
        out.append({"nombre": n, "version": f.version, "descripcion": f.descripcion, "cron": f.cron and f.cron.texto, "al_recibir": f.al_recibir})
    return out


def obreros_vivos(motor):
    ahora = motor.reloj.ahora()
    return sum(ahora - o["latido"] < 90 for o in motor.almacen.todos("SELECT latido FROM obreros"))


def metricas(motor):
    r = motor.almacen.resumen(motor.reloj.ahora() - 86400)
    lineas = ["# TYPE relevo_ejecuciones gauge"] + [f'relevo_ejecuciones{{estado="{k}"}} {v}' for k, v in sorted(r["estados"].items())]
    for nombre, tipo, v in (("aprobaciones_abiertas", "gauge", r["aprobaciones"]), ("fallas_abiertas", "gauge", r["fallas"]),
                            ("webhooks_repetidos_total", "counter", r["repetidas"]), ("cortes_recuperados_total", "counter", r["cortes"]),
                            ("obreros_vivos", "gauge", obreros_vivos(motor))):
        lineas += [f"# TYPE relevo_{nombre} {tipo}", f"relevo_{nombre} {v}"]
    return "\n".join(lineas) + "\n"


class _Manejador(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "relevo", ""
    timeout = 60

    def log_message(self, *a):
        registro.debug("web %s", a[0] % a[1:])

    def _responder(self, codigo, cuerpo, tipo="application/json"):
        if not isinstance(cuerpo, bytes):
            cuerpo = (cuerpo if isinstance(cuerpo, str) else json.dumps(cuerpo, ensure_ascii=False)).encode()
        self.send_response(codigo)
        for k, v in (("Content-Type", f"{tipo}; charset=utf-8"), ("Content-Length", str(len(cuerpo))), ("Cache-Control", "no-store"),
                     ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", CSP)):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(cuerpo)

    def _error(self, codigo, mensaje):
        self._responder(codigo, {"error": mensaje})

    def _permiso(self, escribe):
        s = self.servidor
        if s.clave:
            dada = self.headers.get("Authorization", "")
            dada = dada[7:].strip() if dada.startswith("Bearer ") else ""
            return hmac.compare_digest(dada.encode(), s.clave.encode())
        # Sin clave, el nombre que pide el navegador tiene que ser el de este equipo, y para escribir hace falta una cabecera propia.
        # Así una página ajena abierta en el mismo navegador no puede mandar órdenes.
        anfitrion = re.sub(r":\d+$", "", self.headers.get("Host", "")).strip("[]")
        return anfitrion in LOCALES and (not escribe or self.headers.get("X-Relevo") == "1")

    def _cuerpo(self):
        n = self.headers.get("Content-Length") or "0"
        if not n.isdigit() or int(n) > MAXIMO or self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            raise ValueError("el cuerpo es demasiado grande o no dice cuánto mide")
        return self.rfile.read(int(n))

    def _atender(self, fn):
        try:
            return fn()
        except NoExiste as x:
            return self._error(404, str(x))
        except PermissionError as x:
            return self._error(401, str(x))
        except KeyError as x:
            return self._error(400, f"falta {x}")
        except (ValueError, TypeError) as x:
            return self._error(400, str(x))
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:  # noqa: BLE001
            registro.exception("error atendiendo %s", urlsplit(self.path).path)
            return self._error(500, "error interno")

    def do_GET(self):
        self._atender(self._leer)

    def do_POST(self):
        self._atender(self._escribir)

    def _leer(self):
        u = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        m, a = self.servidor.motor, self.servidor.motor.almacen
        if u.path in ARCHIVOS:
            nombre, tipo = ARCHIVOS[u.path]
            return self._responder(200, (PANEL / nombre).read_bytes(), tipo)
        if u.path == "/salud":
            vivos = obreros_vivos(m)
            return self._responder(200 if vivos else 503, {"obreros": vivos})
        if not self._permiso(False):
            raise PermissionError("falta la clave")
        if u.path == "/metricas":
            return self._responder(200, metricas(m), "text/plain; version=0.0.4")
        if u.path == "/api/resumen":
            return self._responder(200, {**a.resumen(m.reloj.ahora() - 86400), "ahora": m.reloj.ahora(), "flujos": flujos(m), "ensayo": m.ensayo})
        if u.path == "/api/ejecuciones":
            return self._responder(200, a.buscar(q.get("estado"), q.get("flujo"), q.get("texto"), q.get("antes"), max(1, int(q.get("limite", 100)))))
        r = re.fullmatch(r"/api/ejecuciones/([0-9a-f]+)", u.path)
        if r:
            return self._responder(200, detalle(m, r[1]))
        if u.path == "/api/aprobaciones":
            return self._responder(200, a.aprobaciones(q.get("todas") != "1"))
        if u.path == "/api/fallas":
            return self._responder(200, a.todos("SELECT * FROM fallas ORDER BY estado, ultima DESC LIMIT 200"))
        if u.path == "/api/vivo":
            return self._vivo()
        raise NoExiste("no existe")

    def _escribir(self):
        ruta, m = urlsplit(self.path).path, self.servidor.motor
        cuerpo = self._cuerpo()
        r = re.fullmatch(r"/entrada/([\w-]+)", ruta)
        if r:  # se protege con su propia firma
            return self._responder(200, m.recibir(r[1], cuerpo, dict(self.headers.items())))
        if not self._permiso(True):
            raise PermissionError("falta la clave")
        d = json.loads(cuerpo) if cuerpo.strip() else {}
        if not isinstance(d, dict):
            raise ValueError("se esperaba un objeto JSON")
        if ruta == "/api/ejecuciones":
            return self._responder(201, {"id": m.lanzar(d["flujo"], d.get("datos"), clave=d.get("clave"), etiquetas=d.get("etiquetas"),
                                                        ensayo=d.get("ensayo"), en=d.get("en"))})
        if ruta == "/api/senales":
            m.senal(d["nombre"], d["clave"], d.get("datos"))
            return self._responder(200, {"ok": True})
        r = re.fullmatch(r"/api/ejecuciones/([0-9a-f]+)/(reintentar|cancelar|resolver)", ruta)
        if r and r[2] == "resolver":
            m.resolver_duda(r[1], bool(d["se_hizo"]), d.get("salida"), d.get("por"))
            return self._responder(200, {"ok": True})
        if r:
            return self._responder(200, {"ok": m.reintentar(r[1]) if r[2] == "reintentar" else m.cancelar(r[1], d.get("motivo", ""))})
        r = re.fullmatch(r"/api/aprobaciones/([^/]+)", ruta)
        if r:
            return self._responder(200, {"ok": m.responder(unquote(r[1]), d["opcion"], d.get("por") or "panel", d.get("nota"))})
        r = re.fullmatch(r"/api/fallas/([0-9a-f]+)/cerrar", ruta)
        if r:
            return self._responder(200, {"ok": m.almacen.cerrar_falla(r[1], d.get("por") or "panel", d.get("nota", ""))})
        raise NoExiste("no existe")

    def _vivo(self):
        """Avisa al panel cuando algo cambió (server-sent events). El panel decide qué volver a pedir."""
        self.send_response(200)
        for k, v in (("Content-Type", "text/event-stream"), ("Cache-Control", "no-store"), ("Connection", "close")):
            self.send_header(k, v)
        self.end_headers()
        self.close_connection = True
        a, antes, latido = self.servidor.motor.almacen, None, time.monotonic()
        while not self.servidor._parar.is_set():
            f = a.uno("SELECT (SELECT MAX(actualizada) FROM ejecuciones) e, (SELECT MAX(orden) FROM diario) d,"
                      " (SELECT COUNT(*) FROM aprobaciones WHERE estado='abierta') a, (SELECT SUM(veces) FROM fallas WHERE estado='abierta') f")
            if f != antes:
                self.wfile.write(b"data: cambio\n\n")
                antes, latido = f, time.monotonic()
            elif time.monotonic() - latido > 15:
                self.wfile.write(b": sigo aqui\n\n")
                latido = time.monotonic()
            time.sleep(0.5)
