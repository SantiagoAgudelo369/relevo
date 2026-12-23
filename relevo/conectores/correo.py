import hashlib
import smtplib
import ssl
from email.message import EmailMessage

from ..errores import Incierto, Permanente
from ..motor import clave_actual
from ..red import ErrorTemporal


class Correo:
    def __init__(self, servidor, usuario, contrasena, de=None, puerto=465, tiempo=30):
        self.servidor, self.usuario, self._contrasena, self.de = servidor, usuario, contrasena, de or usuario
        self.puerto, self.tiempo = puerto, tiempo

    def armar(self, a, asunto, texto, responder_a=None):
        if any("\n" in x or "\r" in x for x in (a, asunto, responder_a or "")):
            raise Permanente("una cabecera del correo no puede llevar saltos de línea")
        m = EmailMessage()
        m["From"], m["To"], m["Subject"] = self.de, a, asunto
        if responder_a:
            m["Reply-To"] = responder_a
        if clave_actual():  # el mismo paso reintentado lleva el mismo identificador, y muchos buzones descartan el repetido
            m["Message-ID"] = f"<{hashlib.sha256(clave_actual().encode()).hexdigest()[:32]}@{self.de.rsplit('@', 1)[-1].strip('>')}>"
        m.set_content(texto)
        return m

    def _entrar(self):
        ctx = ssl.create_default_context()
        if self.puerto == 465:
            s = smtplib.SMTP_SSL(self.servidor, self.puerto, timeout=self.tiempo, context=ctx)
        else:
            s = smtplib.SMTP(self.servidor, self.puerto, timeout=self.tiempo)
            s.starttls(context=ctx)
        s.login(self.usuario, self._contrasena)
        return s

    def enviar(self, a, asunto, texto, responder_a=None):
        m = self.armar(a, asunto, texto, responder_a)
        try:
            s = self._entrar()
        except smtplib.SMTPAuthenticationError:
            raise Permanente("el servidor de correo no aceptó el usuario o la contraseña") from None
        except (smtplib.SMTPException, OSError) as x:
            raise ErrorTemporal(f"no se pudo entrar al servidor de correo: {type(x).__name__}") from None
        try:
            s.send_message(m)
        except smtplib.SMTPRecipientsRefused:
            raise Permanente(f"el servidor rechazó el correo {a}") from None
        except smtplib.SMTPResponseException as x:
            raise (ErrorTemporal if x.smtp_code < 500 else Permanente)(f"el servidor de correo respondió {x.smtp_code}") from None
        except (smtplib.SMTPException, OSError) as x:
            raise Incierto(f"se cortó mientras se enviaba el correo: {type(x).__name__}") from None
        finally:
            s.close()
        return m["Message-ID"]
