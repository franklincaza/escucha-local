# Backend de Escucha Local: transcripción (faster-whisper), separación de hablantes
# opcional (pyannote) y notas con IA. Contexto de build = raíz del proyecto.
#
# ffmpeg se instala vía imageio-ffmpeg (binario estático en el wheel de pip,
# sin apt-get) para que el build funcione en entornos con red restringida como Docker/WSL.
FROM python:3.12-slim

ARG CON_HABLANTES=false
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ESCUCHA_RAIZ=/app \
    ESCUCHA_HOST_LOCAL=host.docker.internal

WORKDIR /app
COPY backend/requirements.txt backend/requirements-hablantes.txt /tmp/
RUN pip install -r /tmp/requirements.txt \
 && if [ "$CON_HABLANTES" = "true" ]; then \
      pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu \
      && pip install -r /tmp/requirements-hablantes.txt ; \
    fi \
 && python -c "import imageio_ffmpeg, shutil; shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), '/usr/local/bin/ffmpeg')"

COPY nucleo /app/nucleo
COPY backend /app/backend

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/salud', timeout=4)" || exit 1
CMD ["uvicorn", "backend.api:app", "--host", "0.0.0.0", "--port", "8000"]
