"""Peticiones HTTP que le dicen al motor si vale la pena reintentar."""
import http.client
import json as _json
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .errores import Incierto, Permanente, Reintentar, RelevoError
from .motor import clave_actual


class ErrorTemporal(RelevoError):
    """El otro lado falló, pero puede funcionar en un rato."""


class Interruptor:
    """Después de varias fallas seguidas deja de insistir un rato, como el taco de la luz."""

    def __init__(self, fallas=5, descanso=30.0, reloj=time.monotonic):
        self.fallas, self.descanso, self._reloj = fallas, descanso, reloj
        self._seguidas, self._abre, self._cerrojo = 0, float("-inf"), threading.Lock()

    def revisar(self):
        with self._cerrojo:
            falta = self._abre - self._reloj()
        if falta > 0:
            raise Reintentar(f"el servicio viene fallando; se intenta de nuevo en {falta:.0f} s", en=falta)

    def anotar(self, bien):
        with self._cerrojo:
            self._seguidas = 0 if bien else self._seguidas + 1
            if self._seguidas >= self.fallas:
                self._abre, self._seguidas = self._reloj() + self.descanso, 0


class _SinRedirigir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # una redirección podría llevarse el token a otro sitio
        return None


class Conexion:
    """
    tapar          textos que nunca deben salir en un error (tokens)
    respeta_clave  True si el otro lado reconoce la cabecera Idempotency-Key: entonces repetir un POST no duplica
    """

    def __init__(self, base, cabeceras=None, tiempo=20, tapar=(), interruptor=None, respeta_clave=False):
        self.base, self.cabeceras, self.tiempo, self.respeta_clave = base.rstrip("/"), dict(cabeceras or {}), tiempo, respeta_clave
        self._tapar = [t for t in tapar if t]
        self.interruptor = interruptor or Interruptor()
        self._abrir = urllib.request.build_opener(_SinRedirigir).open

    def _limpio(self, texto):
        for t in self._tapar:
            texto = texto.replace(t, "***")
        return texto

    def pedir(self, metodo, ruta, json=None, params=None, cabeceras=None, repetible=None):
        """Devuelve el JSON de la respuesta (None si viene vacía).

        repetible  un POST que se puede mandar dos veces sin daño (una búsqueda, un «crear o actualizar»)
        """
        self.interruptor.revisar()
        url = self.base + ruta
        if params:
            url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}, doseq=True)
        cab = {"Accept": "application/json", "User-Agent": "relevo", **self.cabeceras, **(cabeceras or {})}
        cuerpo = None
        if json is not None:
            cuerpo = _json.dumps(json, ensure_ascii=False).encode()
            cab["Content-Type"] = "application/json"
        if metodo != "GET" and clave_actual():
            cab.setdefault("Idempotency-Key", clave_actual())
        if repetible is None:
            repetible = metodo != "POST" or self.respeta_clave
        que = self._limpio(f"{metodo} {self.base}{ruta}")
        try:
            with self._abrir(urllib.request.Request(url, cuerpo, cab, method=metodo), timeout=self.tiempo) as r:
                crudo = r.read()
        except urllib.error.HTTPError as x:
            with x:
                detalle = self._limpio(x.read(600).decode("utf-8", "replace")).strip()
            self.interruptor.anotar(x.code < 500)
            pausa = x.headers.get("Retry-After", "")
            if x.code == 429 or (x.code == 503 and pausa):
                raise Reintentar(f"{que} pidió esperar ({x.code})", en=float(pausa) if pausa.replace(".", "", 1).isdigit() else None) from None
            if x.code >= 500 or x.code in (408, 425):
                raise ErrorTemporal(f"{que} respondió {x.code}: {detalle}") from None
            raise Permanente(f"{que} respondió {x.code}: {detalle}") from None
        except (OSError, http.client.HTTPException) as x:
            self.interruptor.anotar(False)
            causa = getattr(x, "reason", x)
            nunca_salio = isinstance(causa, (ConnectionRefusedError, socket.gaierror))
            mensaje = self._limpio(f"{que} no respondió: {causa or type(causa).__name__}")
            if repetible or nunca_salio:
                raise ErrorTemporal(mensaje) from None
            raise Incierto(mensaje) from None
        self.interruptor.anotar(True)
        if not crudo.strip():
            return None
        try:
            return _json.loads(crudo)
        except ValueError:
            mensaje = f"{que} respondió algo que no es JSON: {self._limpio(crudo[:120].decode('utf-8', 'replace'))}"
            raise (ErrorTemporal if repetible else Incierto)(mensaje) from None
