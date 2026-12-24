from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, requerir_permiso
from app.models.usuario import Usuario
from app.schemas.cliente import ClienteCrear, ClienteEditar, ClienteReasignar, ClienteRespuesta
from app.services import cliente_service

router = APIRouter(prefix="/api/v1/clientes", tags=["Clientes"])


@router.get("", response_model=list[ClienteRespuesta])
def listar_clientes(db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return cliente_service.listar_clientes_visibles(db, usuario)


@router.patch("/compartir-equipo", dependencies=[Depends(requerir_permiso("reasignar_clientes"))])
def compartir_clientes(db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return cliente_service.compartir_todos(db, usuario)


@router.get("/{cliente_id}", response_model=ClienteRespuesta)
def obtener_cliente(cliente_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return cliente_service.obtener_cliente_o_404(db, cliente_id, usuario)


@router.post("", response_model=ClienteRespuesta, status_code=201)
def crear_cliente(datos: ClienteCrear, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return cliente_service.crear_cliente(db, datos, usuario)


@router.put("/{cliente_id}", response_model=ClienteRespuesta)
def editar_cliente(
    cliente_id: int,
    datos: ClienteEditar,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return cliente_service.editar_cliente(db, cliente_id, datos, usuario)


@router.patch("/{cliente_id}/reasignar", response_model=ClienteRespuesta, dependencies=[Depends(requerir_permiso("reasignar_clientes"))])
def reasignar_cliente(
    cliente_id: int,
    datos: ClienteReasignar,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return cliente_service.reasignar_cliente(db, cliente_id, datos.nuevo_responsable_id, usuario,
                                           equipo_responsable=datos.equipo_responsable)
