"""Mide Relevo en este equipo: python mediciones/medir.py"""
import os
import platform
import resource
import statistics
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from relevo import Motor, Obrero, RelojFalso  # noqa: E402
from relevo.almacen import Almacen  # noqa: E402


def memoria():
    n = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return n / (1 << 20 if sys.platform == "darwin" else 1 << 10)


def pasos_por_segundo(carpeta, hilos, flujos=600, pasos=5):
    m = Motor(os.path.join(carpeta, f"p{hilos}.db"))

    @m.flujo
    def f(ctx, _):
        for k in range(pasos):
            ctx.paso(f"p{k}", lambda: None)
    for _ in range(flujos):
        m.lanzar("f")
    t = time.perf_counter()
    Obrero(m, hilos).correr(hasta_vaciar=True)
    s = time.perf_counter() - t
    assert m.almacen.uno("SELECT COUNT(*) n FROM ejecuciones WHERE estado='hecha'")["n"] == flujos
    m.almacen.cerrar()
    return flujos * pasos / s


def demora_en_arrancar(carpeta, veces=200):
    m = Motor(os.path.join(carpeta, "d.db"))
    listo, demoras = threading.Event(), []

    @m.flujo
    def f(ctx, _):
        demoras.append(time.perf_counter() - inicio[0])
        listo.set()
    o, inicio = Obrero(m, 2), [0]
    h = threading.Thread(target=o.correr)
    h.start()
    time.sleep(0.2)
    for _ in range(veces):
        listo.clear()
        inicio[0] = time.perf_counter()
        m.lanzar("f")
        listo.wait(5)
    o.parar()
    h.join()
    m.almacen.cerrar()
    demoras.sort()
    return statistics.median(demoras) * 1000, demoras[int(len(demoras) * 0.99)] * 1000


def dormidas(carpeta, n=100_000):
    """Mete n ejecuciones dormidas y mira cuánto tarda encontrar las que despiertan."""
    ruta = os.path.join(carpeta, "z.db")
    a = Almacen(ruta)
    with a.tx() as c:
        c.executemany("INSERT INTO ejecuciones(id,flujo,version,estado,creada,actualizada,despertar) VALUES(?,'f',1,'dormida',0,0,?)", ((f"{i:09x}", 1000.0 + i) for i in range(n)))
    antes, t = memoria(), time.perf_counter()
    for k in range(200):
        assert len(a.reclamar("o", 1000.0 + k * 8 + 7, 60, 8)) == 8
    ms = (time.perf_counter() - t) / 200 * 1000
    a.cerrar()
    return ms, os.path.getsize(ruta) / (1 << 20), memoria() - antes


def retomar(carpeta, pasos=500):
    """Cuánto tarda una ejecución de muchos pasos en volver a donde iba."""
    m = Motor(os.path.join(carpeta, "r.db"), reloj=RelojFalso())
    marca = []

    @m.flujo
    def f(ctx, _):
        for k in range(pasos):
            ctx.paso("p", lambda k=k: k)
        marca.append(time.perf_counter())
        ctx.dormir("1h")
    m.lanzar("f")
    [(i, ficha)] = m.almacen.reclamar("o", m.reloj.ahora(), 60)
    m.avanzar(i, ficha)
    m.reloj.avanzar(3600)
    [(i, ficha)] = m.almacen.reclamar("o", m.reloj.ahora(), 60)
    t = time.perf_counter()
    m.avanzar(i, ficha)
    m.almacen.cerrar()
    return (marca[1] - t) * 1000


if __name__ == "__main__":
    print(f"{platform.system()} {platform.machine()}, Python {platform.python_version()}, SQLite {__import__('sqlite3').sqlite_version}")
    with tempfile.TemporaryDirectory() as d:
        for h in (1, 8):
            print(f"{pasos_por_segundo(d, h):8.0f} pasos guardados por segundo con {h} hilo{'s' if h > 1 else ''}")
        m, p = demora_en_arrancar(d)
        print(f"{m:8.1f} ms desde lanzar hasta que corre (99 de cada 100 por debajo de {p:.1f} ms)")
        ms, mb, ram = dormidas(d)
        print(f"{ms:8.2f} ms para tomar las 8 que despiertan entre 100.000 dormidas ({mb:.0f} MB en disco, {ram:.0f} MB de memoria)")
        print(f"{retomar(d):8.1f} ms para retomar una ejecución que ya llevaba 500 pasos")
