"""El motor que comparten los ejemplos. Cada archivo corre solo (`relevo correr ejemplos/conciliacion.py`) o todos juntos con demo.py."""
import os

from relevo import Motor

motor = Motor(os.environ.get("RELEVO_BASE", "ejemplos.db"))
