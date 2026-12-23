# Relevo

Automatizaciones en Python que duran días y retoman donde iban, aunque se vaya la luz.

```python
from relevo import Motor
motor = Motor("negocio.db")

@motor.flujo
def cobro(ctx, factura):
    ctx.paso("mandar", mandar_factura, factura)
    pago = ctx.esperar("pago", factura["numero"], maximo="8d")
    return "pagada" if pago else ctx.paso("recordar", recordar, factura)
```

La [guía](docs/guia.md) explica cómo se escribe un flujo y [cómo funciona](docs/como-funciona.md) lo cuenta por dentro.

Licencia MIT. Jeremy Santiago Agudelo.
