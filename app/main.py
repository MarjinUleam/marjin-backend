from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import DataError, IntegrityError

from app.core.storage import CARPETA_ARCHIVOS
from app.core.validaciones import mensaje_de_errores
from app.api import routes_gestion_cliente, routes_resumen_gerente
from app.api import (
    routes_avances,
    routes_archivos,
    routes_auditoria,
    routes_auth,
    routes_calendario,
    routes_categorias_tarea,
    routes_clientes,
    routes_configuracion,
    routes_descargas,
    routes_dinero,
    routes_dispositivos,
    routes_documentos,
    routes_exportar,
    routes_notificaciones,
    routes_pagos,
    routes_recursos,
    routes_roles,
    routes_tareas,
    routes_usuarios,
)

app = FastAPI(
    title="Marjin API",
    description="Backend para gestoría tributaria: tareas, clientes, pagos, calendario SRI y notificaciones.",
    version="1.0.0",
)

# CORS: la app de escritorio (Electron) y la app móvil consumen esta API
# desde "orígenes" distintos a un navegador tradicional, así que se permite
# amplio acceso a nivel de CORS; el control real de seguridad ocurre vía JWT
# (enviado como header Authorization, no como cookie). Por eso
# allow_credentials debe quedar en False: la autenticación no usa cookies, y
# combinar wildcard con credenciales solo agrega superficie de ataque sin
# ningún beneficio real para este cliente.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
def datos_invalidos(_: Request, error: RequestValidationError):
    """`detail` es siempre un texto: el escritorio lo muestra tal cual."""
    return JSONResponse(status_code=422, content={"detail": mensaje_de_errores(error.errors())})


# Última red: lo que ninguna regla detectó antes y rechazó la base de datos es
# un dato incorrecto, no un fallo del servidor.
@app.exception_handler(IntegrityError)
def conflicto_de_datos(_: Request, error: IntegrityError):
    return JSONResponse(status_code=409, content={"detail": "Los datos se repiten o hacen referencia a un registro que no existe"})


@app.exception_handler(DataError)
def dato_fuera_de_rango(_: Request, error: DataError):
    return JSONResponse(status_code=400, content={"detail": "Algún dato es demasiado largo o está fuera del rango permitido"})


app.include_router(routes_avances.router)
app.include_router(routes_auth.router)
app.include_router(routes_roles.router)
app.include_router(routes_usuarios.router)
app.include_router(routes_clientes.router)
app.include_router(routes_gestion_cliente.router)
app.include_router(routes_resumen_gerente.router)
app.include_router(routes_tareas.router)
app.include_router(routes_categorias_tarea.router)
app.include_router(routes_pagos.router)
app.include_router(routes_dinero.router)
app.include_router(routes_documentos.router)
app.include_router(routes_recursos.router)
app.include_router(routes_calendario.router)
app.include_router(routes_dispositivos.router)
app.include_router(routes_auditoria.router)
app.include_router(routes_notificaciones.router)
app.include_router(routes_archivos.router)
app.include_router(routes_configuracion.router)
app.include_router(routes_exportar.router)

# Los avatares son de baja sensibilidad (fotos de perfil, visibles entre
# compañeros de trabajo en toda la app vía <img>, que no puede enviar el
# JWT de sesión) y se sirven públicos bajo /uploads/avatars/<archivo>.
_CARPETA_AVATARS = CARPETA_ARCHIVOS / "avatars"
_CARPETA_AVATARS.mkdir(parents=True, exist_ok=True)
app.mount("/uploads/avatars", StaticFiles(directory=_CARPETA_AVATARS), name="avatars")

# Documentos, comprobantes y recursos SÍ son confidenciales (información
# tributaria/financiera del cliente): se sirven solo con un token de
# descarga firmado y de corta duración (ver app/api/routes_descargas.py),
# nunca como estático público. Debe registrarse después del mount de
# avatars de arriba para que ese prefijo más específico gane primero.
# Ver también la ADVERTENCIA en app/core/storage.py sobre almacenamiento
# efímero en producción.
app.include_router(routes_descargas.router)


@app.get("/")
def estado():
    """Endpoint simple para verificar que el servidor está vivo (health check)."""
    return {"estado": "ok", "servicio": "Marjin API"}
