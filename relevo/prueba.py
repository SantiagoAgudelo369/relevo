"""Banco de pruebas: corre un flujo con el tiempo acelerado y corta la luz donde se quiera."""
import os
import shutil
import tempfile

from .almacen import TERMINALES, Almacen
from .motor import Motor
from .tiempo import RelojFalso


class SeFueLaLuz(BaseException):
    """Simula que el proceso murió en ese instante. Ningún `except Exception` la atrapa, igual que en la vida real."""


class Banco:
    """
    banco = Banco(motor)
    id_ = banco.correr("cobro", {"factura": 412})      # avanza hasta que termine o espere a alguien
    banco.motor.senal("pago", 412, {"valor": 90000})
    banco.seguir()
    """

    def __init__(self, motor=None, **k):
        self.motor = motor or Motor(reloj=RelojFalso(), semilla=1, **k)
        if not isinstance(self.motor.reloj, RelojFalso):
            raise ValueError("el banco necesita un motor con RelojFalso")

    def correr(self, flujo, datos=None, **k):
        id_ = self.motor.lanzar(flujo, datos, **k)
        self.seguir()
        return id_

    def turno(self, n=1):
        """Toma y avanza lo que ya está listo, sin mover el reloj. Devuelve cuántas avanzó."""
        listas = self.motor.almacen.reclamar("banco", self.motor.reloj.ahora(), 60, n)
        for id_, ficha in listas:
            self.motor.avanzar(id_, ficha)
        return len(listas)

    def seguir(self, hasta=None, tope=10_000):
        """Avanza todo y salta en el tiempo hasta el próximo despertar. Con `hasta` (epoch) no pasa de esa hora."""
        for _ in range(tope):
            self.motor.revisar_crones()
            if self.turno():
                continue
            e = self.motor.almacen.uno("SELECT MIN(t) t FROM (SELECT MIN(despertar) t FROM ejecuciones WHERE despertar IS NOT NULL"
                                       " UNION ALL SELECT MIN(arriendo_hasta) FROM ejecuciones WHERE estado='corriendo')")["t"]
            crones = self.motor.almacen.uno("SELECT MIN(siguiente) t FROM crones")["t"] if hasta is not None else None
            prox = min((t for t in (e, crones) if t is not None), default=None)
            if prox is None or (hasta is not None and prox > hasta):
                if hasta is not None:
                    self.motor.reloj.ir_a(hasta)
                return
            self.motor.reloj.ir_a(prox)
        raise RuntimeError("el flujo no termina: ¿un ciclo sin fin?")

    def adelantar(self, tiempo):
        from .tiempo import duracion
        self.seguir(hasta=self.motor.reloj.ahora() + duracion(tiempo))

    def ver(self, id_):
        return self.motor.almacen.ejecucion(id_)

    def pasos(self, id_):
        return [(f["tipo"], f["nombre"], f["estado"]) for f in self.motor.almacen.leer_diario(id_).values()]


def caos(armar, flujo, datos=None, durante=None, tope=2_000):
    """Corta la luz en cada escritura posible, una corrida por corte, y revisa que siempre termine igual.

    armar(almacen, reloj) -> Motor con los flujos registrados. Se llama otra vez después de cada corte, como cuando arranca un proceso nuevo.
    durante(banco)        opcional: manda señales o respuestas cuando la ejecución queda esperando.

    Devuelve {"cortes": cuántos puntos se probaron, "salidas": los resultados distintos que hubo}. Lo sano es una sola salida.
    """
    salidas, cortes = [], 0
    for objetivo in range(tope):
        carpeta = tempfile.mkdtemp(prefix="relevo-caos-")
        ruta = os.path.join(carpeta, "r.db")
        try:
            reloj, cuenta, cayo = RelojFalso(), {"n": 0}, False

            def corte(_momento, objetivo=objetivo, cuenta=cuenta):
                cuenta["n"] += 1
                if cuenta["n"] == objetivo:
                    raise SeFueLaLuz(objetivo)
            alm = Almacen(ruta)
            banco = Banco(armar(alm, reloj))
            banco.motor.ramas_a_la_vez = 1
            id_ = banco.motor.lanzar(flujo, datos, clave="caos")
            alm.corte = corte
            for _ in range(50):
                try:
                    banco.seguir()
                    if banco.ver(id_)["estado"] in TERMINALES or not durante:
                        break
                    durante(banco)
                except SeFueLaLuz:
                    cayo = True
                    alm.corte = None
                    alm.cerrar()
                    alm = Almacen(ruta)
                    banco = Banco(armar(alm, reloj))
                    banco.motor.ramas_a_la_vez = 1
            e = banco.ver(id_)
            alm.cerrar()
            r = (e["estado"], e["salida"], e["error"])
            if r not in salidas:
                salidas.append(r)
            if not cayo and objetivo:
                return {"cortes": cortes, "salidas": salidas}
            cortes += cayo
        finally:
            shutil.rmtree(carpeta, ignore_errors=True)
    raise RuntimeError(f"más de {tope} puntos de corte")
