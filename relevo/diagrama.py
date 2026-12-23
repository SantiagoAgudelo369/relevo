"""Dibuja una ejecución en Mermaid, que GitHub, Notion y Obsidian muestran como un diagrama."""
from .tiempo import iso

FORMAS = {"aprobar": ('{{"', '"}}'), "esperar": ('(["', '"])'), "dormir": ('(["', '"])'), "hijo": ('[["', '"]]'), "lanzar": ('[["', '"]]')}
CLASES = {"hecho": "bien", "ensayo": "bien", "fallo": "mal", "en_duda": "mal"}


def _limpio(texto):
    return "".join(f"#{ord(c)};" if c in '"<>#&;`|{}[]' else " " if c in "\r\n" else c for c in texto)[:120]


def mermaid(ejecucion, pasos, zona="America/Bogota"):
    """`pasos` son los renglones del diario. Las ramas que corrieron a la vez salen en paralelo y se vuelven a juntar."""
    lineas, uniones = ["flowchart TD", f'  inicio(("{_limpio(ejecucion["flujo"])}"))'], []

    def nodo(p):
        abre, cierra = FORMAS.get(p["tipo"], ('["', '"]'))
        cuando = f" · {iso(p['fin'], zona)[5:16].replace('T', ' ')}" if p["fin"] else ""
        i = "p" + p["ruta"].replace(".", "_").replace("~", "d").replace(" ", "_")
        i = "".join(c if c.isalnum() and c.isascii() or c == "_" else f"x{ord(c)}" for c in i)
        lineas.append(f"  {i}{abre}{_limpio(p['nombre'])}{_limpio(cuando)}{cierra}:::{CLASES.get(p['estado'], 'espera')}")
        return i

    def tramo(prefijo, antes):
        """Conecta los pasos de un nivel y devuelve los nodos donde termina."""
        nivel = [p for p in pasos if p["tipo"] not in ("parche", "valor") and p["ruta"].startswith(prefijo) and "." not in p["ruta"][len(prefijo):]]
        for p in nivel:
            i = nodo(p)
            uniones.extend(f"  {a} --> {i}" for a in antes)
            antes = [i]
            if p["tipo"] == "paralelo":
                ramas = dict.fromkeys(q["ruta"][len(p["ruta"]) + 1:].split(".")[0] for q in pasos if q["ruta"].startswith(p["ruta"] + "."))
                antes = [f for r in ramas for f in tramo(f"{p['ruta']}.{r}.", [i])] or [i]
        return antes
    tramo("", ["inicio"])
    colores = ["  classDef bien fill:#dff0e6,stroke:#2f7d5b,color:#123f36", "  classDef mal fill:#f8dedb,stroke:#b3322b,color:#5a1512", "  classDef espera fill:#fdf1d3,stroke:#c07a00,color:#4a3000"]
    return "\n".join(lineas + uniones + colores)
