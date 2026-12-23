# Relevo

Python automations that run for days and pick up where they left off, through power cuts, network failures and people who take a week to answer.

![The dashboard with two weeks of a sample business](docs/panel.png)

Relevo is a durable workflow engine in one Python package with zero dependencies. State lives in a single SQLite file. You write plain functions; every step result is journaled, and after a crash the function replays from the journal and continues at the first unfinished step.

```python
from relevo import Motor

motor = Motor("business.db")
motor.politica("customers", horario="lun-vie 8:00-18:00", tope_dia=200)   # office hours + daily cap

@motor.flujo(al_recibir="quotes")                                          # triggered by a signed webhook
def quote_to_invoice(ctx, quote):
    if quote["discount"] > 0.15 and not ctx.aprobar("Approve discount?", maximo="2d"):   # wait for a person
        return "rejected"
    invoice = ctx.paso("invoice", create_invoice, quote)                   # journaled step with retries
    ctx.paso("notify", send_whatsapp, invoice, efecto=True, politica="customers")
    paid = ctx.esperar("payment", invoice["number"], maximo="8d")          # durable signal with timeout
    return "paid" if paid else "overdue"
```

The API is in Spanish on purpose: it was written for small businesses in Latin America and the people who automate them. Here is the vocabulary:

| Method | Meaning |
|---|---|
| `ctx.paso` | run and journal a step (retries, backoff, timeout, compensation) |
| `ctx.dormir` | durable sleep |
| `ctx.esperar` / `motor.senal` | wait for / send a signal |
| `ctx.aprobar` | ask a person and wait |
| `ctx.paralelo` | fan out branches and join |
| `ctx.hijo` / `ctx.lanzar` | child workflow, awaited / detached |
| `ctx.valor`, `ctx.ahora`, `ctx.azar` | journaled value, clock and randomness |
| `ctx.parche` | change a workflow that already has runs in flight |

What you get:

- **Crash safety you can test.** `relevo.prueba.caos` kills the process at every single commit, one run per cut, and checks that the outcome is always the same. The engine's own suite also `kill -9`s three workers sharing a database.
- **Fenced leases.** A worker that stalls and wakes up late cannot write.
- **An honest answer to "did it go out?"** A POST that dies without a response marks the step *in doubt* and asks a person. It is never repeated blindly.
- **Policies.** Office hours, holidays, daily caps and rate limits, enforced by the engine.
- **Dry run.** `ensayo=True` runs everything except steps marked as effects.
- **Replay check before you deploy.** `relevo repasar flows.py` replays every run in flight against the new code, without executing a step, and exits with 1 if the change would break any.
- **Dashboard, REST API, webhooks (HMAC and dedup), Prometheus metrics, CLI and MCP server**, all from the standard library.
- **Connectors** for Kommo, HubSpot, GoHighLevel, WhatsApp Cloud API, Telegram and SMTP.

Try it: `python ejemplos/demo.py` simulates two weeks of a shop in under a second and opens the dashboard.

It runs on one machine. If you need several, look at Temporal, Restate or DBOS.

MIT license. Jeremy Santiago Agudelo.
