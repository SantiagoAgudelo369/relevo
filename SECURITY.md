# Seguridad

Si encuentras un hueco, usa [un aviso privado de GitHub](https://github.com/SantiagoAgudelo369/relevo/security/advisories/new). Un issue lo ve todo el mundo.

Lo que conviene saber:

- El archivo de flujos es código tuyo y corre con tus permisos. Relevo no lo aísla.
- La base guarda lo que entra y sale de cada paso, sin cifrar. No devuelvas contraseñas ni tokens desde un paso, dale permisos `600` y cuida las copias.
- El panel sin clave solo atiende en el mismo equipo. Con clave, ponle HTTPS delante.
- Los webhooks se revisan con HMAC. Una entrada sin esa revisión deja que cualquiera que llegue al puerto lance el flujo.
- Lo que escriba un cliente es texto ajeno. El panel nunca lo interpreta como HTML. Si se lo pasas a un modelo de IA, no dejes que su respuesta mueva plata sin una aprobación.
