FROM python:3.13-slim
RUN useradd --create-home --uid 10001 relevo && mkdir /datos && chown relevo /datos
COPY . /relevo
RUN pip install --no-cache-dir /relevo
USER relevo
WORKDIR /datos
VOLUME /datos
EXPOSE 8700
HEALTHCHECK --interval=30s --timeout=5s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8700/salud', timeout=4)"]
# Monta tus flujos en /datos/flujos.py y pasa RELEVO_CLAVE
CMD ["relevo", "correr", "/datos/flujos.py", "--direccion", "0.0.0.0"]
