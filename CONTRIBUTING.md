# Cómo aportar

Sirven los errores con un caso que los repita, las conexiones nuevas y las correcciones a la documentación.

```bash
git clone https://github.com/SantiagoAgudelo369/relevo && cd relevo
python tests/a_la_vez.py        # todo, en paralelo, en unos segundos
python ejemplos/demo.py         # el panel con datos
```

No hay nada que instalar. Antes de mandar un cambio:

- Trae una prueba que falla sin él.
- Si toca el diario o los turnos, pasa por `caos`.
- No agrega dependencias ([por qué](docs/decisiones/README.md#004-solo-la-biblioteca-estándar)).
- Funciona en Python 3.9.
- Los nombres y los mensajes van en español, y un error dice qué hacer.

Si el cambio es grande, abre primero un issue y lo hablamos.
