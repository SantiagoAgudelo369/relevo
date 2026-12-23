"""Corre cada archivo de pruebas en su propio proceso, todos a la vez: python tests/a_la_vez.py"""
import subprocess
import sys
import time
from pathlib import Path

raiz = Path(__file__).resolve().parent.parent
t = time.time()
corridas = {p.stem: subprocess.Popen([sys.executable, "-m", "unittest", f"tests.{p.stem}"], cwd=raiz, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
            for p in sorted((raiz / "tests").glob("test_*.py"))}
mal = 0
for nombre, c in corridas.items():
    salida = c.communicate()[0]
    mal += c.returncode != 0
    resumen = [x for x in salida.splitlines() if x.startswith("Ran ")] or ["no corrió"]
    print(f"{'bien' if c.returncode == 0 else 'MAL '} {nombre:20} {resumen[-1]}")
    if c.returncode:
        print(salida[-4000:])
print(f"{time.time() - t:.1f} s")
sys.exit(bool(mal))
