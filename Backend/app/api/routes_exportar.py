from datetime import date

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.usuario import Usuario
from app.services import exportar_service

router = APIRouter(prefix="/api/v1/exportar", tags=["Exportar"])


def _respuesta_csv(contenido: str, nombre_archivo: str) -> Response:
    return Response(
        content=contenido,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{nombre_archivo}"'},
    )


@router.get("/clientes")
def exportar_clientes(db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    csv_texto = exportar_service.exportar_clientes_csv(db, usuario)
    return _respuesta_csv(csv_texto, f"clientes_{date.today().isoformat()}.csv")


@router.get("/tareas")
def exportar_tareas(db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    csv_texto = exportar_service.exportar_tareas_csv(db, usuario)
    return _respuesta_csv(csv_texto, f"tareas_{date.today().isoformat()}.csv")


@router.get("/pagos")
def exportar_pagos(
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    csv_texto = exportar_service.exportar_pagos_csv(db, usuario, fecha_desde, fecha_hasta)
    if fecha_desde and fecha_hasta:
        nombre_archivo = f"pagos_{fecha_desde.isoformat()}_a_{fecha_hasta.isoformat()}.csv"
    else:
        nombre_archivo = f"pagos_{date.today().isoformat()}.csv"
    return _respuesta_csv(csv_texto, nombre_archivo)
