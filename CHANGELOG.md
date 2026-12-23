# Cambios

## 0.4.0 (23 de diciembre de 2026)

- Festivos de Colombia: faltaba el del 9 de julio, que rige desde 2026 (Ley 2578).
- Festivos de México, Perú y Chile, con `es_festivo_en("MX")`.

## 0.3.1 (23 de diciembre de 2026)

- Varios procesos pueden estrenar la misma base en el mismo instante. Antes alguno podía morir con «database is locked».

## 0.3.0 (23 de diciembre de 2026)

- `relevo repasar flujos.py` prueba el código nuevo contra las ejecuciones que están corriendo, sin ejecutar nada.

## 0.2.0 (23 de diciembre de 2026)

- Festivos de Colombia calculados para cualquier año (`relevo.festivos`).
- `relevo ver <id> --diagrama` dibuja una ejecución en Mermaid.
- `Motor(..., seguro=True)` espera a que el disco confirme cada escritura.

## 0.1.0 (23 de diciembre de 2026)

Primera versión pública: motor, obrero, panel, API, webhooks, conexiones, IA con reglas, examen, línea de comandos, servidor MCP y banco de pruebas.
