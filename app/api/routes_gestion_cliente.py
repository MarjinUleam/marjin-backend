from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user, requerir_permiso
from app.schemas.gestion_cliente import NotaCrear, NotaRespuesta, CargoDefinir, CobroRegistrar
from app.services import gestion_cliente_service as servicio

router = APIRouter(prefix="/api/v1/clientes", tags=["Ficha del contribuyente"])


@router.get("/{cliente_id}/notas", response_model=list[NotaRespuesta])
def notas(cliente_id: int, db: Session = Depends(get_db), usuario=Depends(get_current_user)):
    return servicio.notas(db, usuario, cliente_id)


@router.post("/{cliente_id}/notas", response_model=NotaRespuesta, status_code=201)
def agregar_nota(cliente_id: int, datos: NotaCrear, db: Session = Depends(get_db), usuario=Depends(get_current_user)):
    return servicio.agregar_nota(db, usuario, cliente_id, datos)


@router.get("/{cliente_id}/mensualidades/{anio}")
def mensualidades(cliente_id: int, anio: int, db: Session = Depends(get_db), usuario=Depends(requerir_permiso("cobros"))):
    return servicio.cobros_anuales(db, usuario, cliente_id, anio)


@router.put("/{cliente_id}/mensualidades/{anio}/{mes}")
def definir(cliente_id: int, anio: int, mes: int, datos: CargoDefinir, db: Session = Depends(get_db), usuario=Depends(requerir_permiso("cobros"))):
    return servicio.definir_cargo(db, usuario, cliente_id, anio, mes, datos)


@router.post("/{cliente_id}/mensualidades/{anio}/{mes}/recibos", status_code=201)
def cobrar(cliente_id: int, anio: int, mes: int, datos: CobroRegistrar, db: Session = Depends(get_db), usuario=Depends(requerir_permiso("cobros"))):
    return servicio.registrar_cobro(db, usuario, cliente_id, anio, mes, datos)
