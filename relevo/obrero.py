"""El obrero toma ejecuciones, las avanza y renueva su turno mientras trabaja. Pueden correr varios, en varios procesos."""
import logging
import os
import signal
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .errores import PerdioElTurno

registro = logging.getLogger("relevo")


class Obrero:
    def __init__(self, motor, hilos=8, turno=60, nombre=None):
        self.motor, self.hilos, self.turno = motor, hilos, turno
        self.nombre = nombre or f"{socket.gethostname().split('.')[0]}-{os.getpid()}"
        self._parar = threading.Event()
        self._vivas, self._cerrojo = {}, threading.Lock()
        self.hechas = 0

    def _trabajar(self, id_, ficha):
        try:
            self.motor.avanzar(id_, ficha)
            with self._cerrojo:
                self.hechas += 1
        except Exception:  # noqa: BLE001  un error del motor no puede tumbar al obrero; el turno vence y otro la toma
            registro.exception("%s: error del motor", id_)
        finally:
            with self._cerrojo:
                self._vivas.pop(id_, None)
            self.motor.despertador.set()

    def _latir(self):
        """Renueva los turnos cada tercio de su duración. Usa el reloj de verdad porque mide procesos vivos."""
        while not self._parar.wait(self.turno / 3) or self._vivas:
            try:
                self.motor.almacen.latir(self.nombre, self.hilos, self.hechas, self.motor.reloj.ahora())
                for id_, ficha in list(self._vivas.items()):
                    try:
                        self.motor.almacen.renovar(id_, ficha, self.motor.reloj.ahora() + self.turno)
                    except PerdioElTurno:
                        pass  # la cancelaron o la tomó otro; al escribir, el motor se da cuenta
            except Exception:  # noqa: BLE001
                registro.exception("no se pudo renovar el turno")
            if self._parar.is_set():
                time.sleep(0.2)

    def correr(self, hasta_vaciar=False):
        """Bloquea. Con `hasta_vaciar` termina cuando no queda nada listo ni programado para el siguiente segundo."""
        m = self.motor
        m.almacen.latir(self.nombre, self.hilos, 0, m.reloj.ahora())
        latido = threading.Thread(target=self._latir, daemon=True, name="relevo-latido")
        latido.start()
        try:
            with ThreadPoolExecutor(self.hilos, thread_name_prefix="relevo") as pool:
                while not self._parar.is_set():
                    m.despertador.clear()
                    m.revisar_crones()
                    with self._cerrojo:
                        libres = self.hilos - len(self._vivas)
                    tomadas = m.almacen.reclamar(self.nombre, m.reloj.ahora(), self.turno, libres) if libres > 0 else []
                    for id_, ficha in tomadas:
                        with self._cerrojo:
                            self._vivas[id_] = ficha
                        pool.submit(self._trabajar, id_, ficha)
                    if tomadas and len(tomadas) == libres:
                        m.despertador.wait(0.05)
                        continue
                    prox = m.almacen.proximo_despertar()
                    falta = 1.0 if prox is None else max(0.0, min(1.0, prox - m.reloj.ahora()))
                    if hasta_vaciar and not self._vivas and (prox is None or prox - m.reloj.ahora() > 1):
                        break
                    m.despertador.wait(falta or 0.01)
        finally:
            self._parar.set()
            latido.join(2)
            m.almacen.despedir(self.nombre)

    def parar(self, *_):
        """Deja de tomar trabajo y termina lo que tiene en la mano."""
        self._parar.set()
        self.motor.despertador.set()

    def con_senales(self):
        for s in (signal.SIGINT, signal.SIGTERM):
            signal.signal(s, self.parar)
        return self
