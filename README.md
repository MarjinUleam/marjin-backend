# MARJIN — Backend

API de MARJIN, sistema para planificar y dar seguimiento al trabajo contable y tributario de una gestoría. Está hecha con FastAPI, SQLAlchemy, PostgreSQL y migraciones Alembic. La aplicación de escritorio vive en el repositorio `marjin-desktop`.

## Estructura

```text
app/        API (rutas, servicios, repositorios, modelos)
alembic/    Migraciones de la base de datos
scripts/    Importaciones puntuales
tests/      Pruebas
seed.py     Roles y cuentas iniciales
docker/     Instalación con Docker: la API en un contenedor; PostgreSQL, tareas diarias y respaldos en el servidor
deploy/     Instalación nativa en Ubuntu/Debian con systemd (sin Docker)
docs/       Guía de instalación en máquinas virtuales
```

## Instalación en un servidor

Elige una vía:

- **Docker** (con PostgreSQL ya instalado en el servidor): `cd docker && bash iniciar.sh`. Ver [docs/Guia_instalacion_MARJIN_Docker.md](docs/Guia_instalacion_MARJIN_Docker.md).
- **Docker en Windows:** ver [docs/Guia_servidor_Windows.md](docs/Guia_servidor_Windows.md).
- **Nativa:** `sudo bash deploy/instalar.sh` en Ubuntu 24.04 o Debian 12.

Ambas generan las claves al azar, aplican las migraciones y crean las cuentas iniciales de Gerente y Administrador (contraseña de prueba `12345678`, que se obliga a cambiar en el primer acceso).

## Desarrollo local

```bash
python -m venv venv
./venv/bin/pip install -r requirements-dev.txt     # en Windows: .\venv\Scripts\python.exe -m pip ...
cp .env.example .env                               # completa DATABASE_URL y SECRET_KEY
./venv/bin/python -m alembic upgrade head
./venv/bin/python seed.py
./venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Documentación interactiva en `http://127.0.0.1:8000/docs`. Pruebas: `python -m pytest -q` (usa SQLite en memoria).

## Datos privados

El lote de clientes `datos/clientes_preparados.json` **no forma parte de este repositorio** (contiene datos reales). El importador `scripts/cargar_clientes.py` acepta su ruta con `--archivo`.

## Pruebas de integración con el escritorio

`tests/integracion_roles_postgres.py` necesita el escritorio. Clona `marjin-desktop` junto a este repositorio, ejecuta `npm ci` allí o indica su ruta con la variable `MARJIN_DESKTOP_DIR`.

## Licencia

Todos los derechos reservados. Ver [LICENSE](LICENSE).
