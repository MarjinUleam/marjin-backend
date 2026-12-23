from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, requerir_gerente
from app.core.storage import guardar_archivo
from app.models.usuario import Usuario
from app.models.pago import Pago
from app.schemas.dinero import ReciboCrear
from app.schemas.pago import ComprobanteRespuesta, PagoCrear, PagoMarcar, PagoRespuesta
from app.services import pago_service, tarea_service

router = APIRouter(prefix="/api/v1/pagos", tags=["Pagos"])


@router.get("", response_model=list[PagoRespuesta])
def listar_pagos(
    estado: str | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return pago_service.listar_pagos_visibles(db, usuario, estado)


@router.get("/por-tarea/{tarea_id}", response_model=PagoRespuesta)
def obtener_pago_de_tarea(tarea_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return pago_service.obtener_pago_de_tarea(db, tarea_id, usuario)


@router.post("/por-tarea/{tarea_id}", response_model=PagoRespuesta, status_code=201)
def crear_pago_para_tarea(
    tarea_id: int,
    datos: PagoCrear,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return pago_service.crear_pago_para_tarea(db, tarea_id, datos.monto, usuario)


@router.patch("/{pago_id}/marcar", response_model=PagoRespuesta)
def marcar_pago(
    pago_id: int,
    datos: PagoMarcar,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return pago_service.marcar_pago(db, pago_id, datos.estado, usuario)


@router.post("/{pago_id}/recibos", response_model=PagoRespuesta, status_code=201)
def registrar_recibo(
    pago_id: int,
    datos: ReciboCrear,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    """Anota quién recibió cuánto por este pago (y en qué cuenta quedó el dinero)."""
    return pago_service.registrar_recibo(db, pago_id, datos, usuario)


@router.post("/{pago_id}/comprobantes", response_model=ComprobanteRespuesta, status_code=201)
def subir_comprobante(
    pago_id: int,
    archivo: UploadFile = File(...),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    pago = db.get(Pago, pago_id)
    if pago is None:
        raise HTTPException(404, "Pago no encontrado")
    tarea_service.obtener_tarea_financiera_o_404(db, pago.tarea_id, usuario)
    archivo_url = guardar_archivo(archivo, subcarpeta="comprobantes")
    return pago_service.subir_comprobante(db, pago_id, archivo_url, usuario)


@router.delete("/{pago_id}/comprobantes/{comprobante_id}", status_code=204, dependencies=[Depends(requerir_gerente)])
def eliminar_comprobante(pago_id: int, comprobante_id: int, db: Session = Depends(get_db)):
    pago_service.eliminar_comprobante(db, pago_id, comprobante_id)
