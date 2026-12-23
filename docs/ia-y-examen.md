# IA al final de la fila

Mucho de lo que se le manda a un modelo lo resuelve una regla: gratis, en microsegundos y siempre igual. `extraer` corre primero las reglas y solo llama al modelo por lo que falte.

```python
from relevo.ia import extraer, decidir, ollama

ESQUEMA = {"monto": int, "banco": ["Bancolombia", "Davivienda", "BBVA"], "nota?": str}

r = extraer(mensaje, ESQUEMA, reglas=[sacar_monto, sacar_banco], modelo=ollama("qwen2.5:3b"))
r["datos"], r["via"]      # "reglas" o "modelo"
```

- Lo que sacó una regla manda sobre lo que diga el modelo.
- La respuesta se revisa contra el esquema. Si no cumple, se le devuelve una vez con el motivo. Si sigue mal, el paso falla.
- `modelo` es cualquier función que recibe un texto y devuelve otro. `ollama()` usa uno que corre en tu equipo.
- El texto de afuera va entre marcas y con la orden de no obedecerlo. Eso baja el riesgo y no lo quita: lo que un modelo decida sobre el texto de un extraño pasa por `ctx.aprobar` antes de tocar plata.

`decidir` es para escoger entre opciones. Si ganan dos o ninguna, es dudoso.

```python
decidir("quiero cancelar", {"cancelar": [r"cancel"], "agendar": [r"agend"]})
```

## El examen

Cambiar una regla arregla un caso y daña otros tres. Antes de cambiarla, presenta el examen con los casos que ya se conocen:

```python
from relevo.examen import examinar

r = examinar(mi_funcion, "casos.jsonl", base="aprobado.json")
r["pasa"], r["bien"], r["casos"], r["se_danaron"], r["se_arreglaron"]
```

`casos.jsonl` tiene un caso por línea: `{"id": "c1", "entrada": "...", "espera": ...}`. Si algo que estaba bien se dañó, no pasa y la base queda como estaba. Cada error que aparezca en la vida real se vuelve un caso más.
