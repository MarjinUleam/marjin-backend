from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.usuario import Usuario
from app.schemas.avance import AvanceRespuesta, ColaboradoresActualizar, HistorialAvanceRespuesta, PasoActualizar, RevisionMes
from app.services import avance_service

router = APIRouter(prefix="/api/v1/avances", tags=["Control de avances"])


@router.get("", response_model=list[AvanceRespuesta])
def listar(anio: int = Query(ge=2000, le=2100), mes: int = Query(ge=1, le=12),
           db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return avance_service.listar(db, usuario, anio, mes)


@router.get("/{cliente_id}/{anio}/{mes}", response_model=AvanceRespuesta)
def obtener(cliente_id: int, anio: int, mes: int, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return avance_service.obtener(db, usuario, cliente_id, anio, mes)


@router.get("/referencia/{avance_id}", response_model=AvanceRespuesta)
def referencia(avance_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return avance_service.obtener_referencia(db, usuario, avance_id)


@router.patch("/{cliente_id}/{anio}/{mes}", response_model=AvanceRespuesta)
def actualizar(cliente_id: int, anio: int, mes: int, datos: PasoActualizar,
               db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return avance_service.actualizar(db, usuario, cliente_id, anio, mes, datos)


@router.put("/{cliente_id}/{anio}/{mes}/colaboradores", response_model=AvanceRespuesta)
def colaboradores(cliente_id: int, anio: int, mes: int, datos: ColaboradoresActualizar,
                  db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return avance_service.colaboradores(db, usuario, cliente_id, anio, mes, datos)


@router.get("/{cliente_id}/{anio}/{mes}/historial", response_model=list[HistorialAvanceRespuesta])
def historial(cliente_id: int, anio: int, mes: int, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return avance_service.historial(db, usuario, cliente_id, anio, mes)


@router.post("/{cliente_id}/{anio}/{mes}/revision", response_model=AvanceRespuesta)
def revision(cliente_id: int, anio: int, mes: int, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return avance_service.enviar_revision(db, usuario, cliente_id, anio, mes)


@router.post("/{cliente_id}/{anio}/{mes}/revision-mensual", response_model=AvanceRespuesta)
def revision_mensual(cliente_id: int, anio: int, mes: int, datos: RevisionMes,
                    db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return avance_service.revisar_mes(db, usuario, cliente_id, anio, mes, datos.version)


@router.post("/{cliente_id}/{anio}/{mes}/revisar-mes", response_model=AvanceRespuesta)
def aprobar_mes(cliente_id: int, anio: int, mes: int, datos: RevisionMes,
                db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return avance_service.revisar_mes(db, usuario, cliente_id, anio, mes, datos.version, aprobar=True)
