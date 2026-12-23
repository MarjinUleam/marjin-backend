# Imagen del backend de MARJIN. Contexto de construcción: la raíz del repositorio (ver .dockerignore).
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# tzdata: para que las tareas diarias usen la hora de Ecuador.
RUN apt-get update && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Usuario sin privilegios. La carpeta uploads se crea con su dueño para que el
# volumen con nombre herede el permiso en el primer arranque.
RUN useradd --system --uid 10001 --user-group --home-dir /app --shell /usr/sbin/nologin app \
    && mkdir -p /app/uploads/avatars

COPY --chown=app:app . .
RUN chown -R app:app /app/uploads && rm -rf /app/venv /app/tests /app/.env /app/uploads/*

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=3)" || exit 1

# Las migraciones se aplican antes de levantar la API.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
