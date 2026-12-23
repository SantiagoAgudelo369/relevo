"""Confirma una cita por WhatsApp. Si la persona la mueve o la cancela, los recordatorios viejos no salen."""
from relevo.ia import decidir

from base import motor
from mundo_falso import whatsapp

motor.politica("mensajes", por_minuto=30)
RESPUESTAS = {"va": [r"\bs[ií]\b", r"confirm", r"ah[ií] estar[eé]", r"listo"], "mover": [r"otro d[ií]a", r"cambi", r"mover", r"reprogram"], "no va": [r"\bno puedo\b", r"cancel"]}


@motor.flujo(al_recibir="agenda")
def recordatorio_de_cita(ctx, cita):
    """Recuerda un día y una hora antes, y entiende lo que contestan."""
    ctx.etiquetar(cliente=cita["nombre"])
    for antes, texto in ((86400, "Mañana es su cita. ¿Nos confirma?"), (3600, "Su cita es en una hora.")):
        falta = cita["hora"] - antes - ctx.ahora()
        if falta <= 0:
            continue  # la agendaron con menos tiempo: ese recordatorio ya no tiene sentido
        cambio = ctx.esperar("cita cambió", cita["id"], maximo=falta)
        if cambio:
            return {"resultado": cambio["que"]}
        ctx.paso(f"mandar: {texto}", whatsapp, cita["telefono"], texto, efecto=True, politica="mensajes", si_se_corta="parar")
        if antes == 86400:
            dijo = ctx.esperar("respuesta", cita["telefono"], maximo="4h")
            r = ctx.paso("entender", decidir, dijo["texto"], RESPUESTAS) if dijo else {"opcion": None}
            if r["opcion"] == "no va":
                return {"resultado": "canceló"}
            if r["opcion"] == "mover" or (dijo and r["opcion"] is None):
                que = ctx.aprobar(f"{cita['nombre']} contestó: «{dijo['texto']}». ¿Qué se hace con la cita?", ["dejarla", "moverla"], para="recepción", maximo="3h", si_vence="dejarla")
                if que.opcion == "moverla":
                    return {"resultado": "se movió", "por": que.por}
    return {"resultado": "recordada"}
