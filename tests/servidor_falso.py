"""Un servidor HTTP que se porta mal a pedido, para probar las conexiones sin salir a internet."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class ServidorFalso:
    """guion: lista de respuestas en orden. Cada una es (codigo, cuerpo, cabeceras) o una de "cuelga", "corta", "basura"."""

    def __init__(self, guion=(), siempre=(200, {"ok": True}, {})):
        self.guion, self.siempre, self.pedidos = list(guion), siempre, []
        externo = self

        class M(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _todo(self):
                n = int(self.headers.get("Content-Length") or 0)
                cuerpo = self.rfile.read(n)
                externo.pedidos.append({"metodo": self.command, "ruta": self.path, "cabeceras": dict(self.headers.items()), "json": json.loads(cuerpo) if cuerpo else None})
                r = externo.guion.pop(0) if externo.guion else externo.siempre
                if callable(r):
                    r = r(externo.pedidos[-1])
                if r == "cuelga":
                    time.sleep(1.5)
                    return
                if r == "corta":
                    self.connection.close()
                    return
                codigo, datos, cab = (200, b"<html>mantenimiento</html>", {}) if r == "basura" else r
                datos = datos if isinstance(datos, bytes) else json.dumps(datos).encode()
                self.send_response(codigo)
                for k, v in {"Content-Length": str(len(datos)), **cab}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(datos)
            do_GET = do_POST = do_PATCH = do_PUT = _todo

            def handle_one_request(self):
                try:
                    super().handle_one_request()
                except (ValueError, OSError):
                    self.close_connection = True
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), M)
        self.http.daemon_threads = True
        self.base = f"http://127.0.0.1:{self.http.server_address[1]}"

    def __enter__(self):
        threading.Thread(target=self.http.serve_forever, args=(0.01,), daemon=True).start()
        return self

    def __exit__(self, *a):
        self.http.shutdown()
        self.http.server_close()
