from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, requerir_administrador
from app.models.dispositivo import Dispositivo
from app.models.usuario import Usuario
from app.schemas.dispositivo import (
    ConfiguracionLocalGuardar,
    ConfiguracionLocalRespuesta,
    DispositivoRegistrar,
    DispositivoRespuesta,
)
from app.services import dispositivo_service

router = APIRouter(prefix="/api/v1/dispositivos", tags=["Dispositivos"])


@router.post("", response_model=DispositivoRespuesta, status_code=201)
def registrar_dispositivo(
    datos: DispositivoRegistrar,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    """
    La app de escritorio/móvil llama esto justo después del login, enviando
    un identificador (UUID) que ella misma genera y guarda localmente la
    primera vez que se instala.
    """
    return dispositivo_service.registrar_o_actualizar_dispositivo(db, usuario, datos)


@router.get("", response_model=list[DispositivoRespuesta])
def listar_dispositivos(db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return dispositivo_service.listar_dispositivos(db, usuario)


@router.get("/verificar/{identificador}")
def verificar_dispositivo(identificador: str, db: Session = Depends(get_db)):
    """
    Endpoint SIN autenticación de usuario, pensado para que la app llame esto
    al arrancar (antes incluso de mostrar el login) y confirme si este equipo
    sigue autorizado. Si devuelve activo=false, la app debe bloquear su uso
    y mostrar un mensaje para contactar a un administrador.
    """
    dispositivo = db.query(Dispositivo).filter(Dispositivo.identificador == identificador).first()
    if dispositivo is None:
        return {"registrado": False, "activo": True}  # dispositivo nuevo, aún no registrado
    return {"registrado": True, "activo": dispositivo.activo}


@router.patch("/{dispositivo_id}/revocar", response_model=DispositivoRespuesta, dependencies=[Depends(requerir_administrador)])
def revocar_dispositivo(dispositivo_id: int, db: Session = Depends(get_db)):
    return dispositivo_service.revocar_dispositivo(db, dispositivo_id)


@router.post("/{dispositivo_id}/sync", status_code=201)
def registrar_sync(dispositivo_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    dispositivo_service.registrar_sync(db, dispositivo_id, usuario)
    return {"detalle": "Sincronización registrada"}


@router.put("/{dispositivo_id}/configuracion", response_model=ConfiguracionLocalRespuesta)
def guardar_configuracion(
    dispositivo_id: int,
    datos: ConfiguracionLocalGuardar,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return dispositivo_service.guardar_configuracion_local(db, dispositivo_id, datos, usuario)


@router.get("/{dispositivo_id}/configuracion", response_model=list[ConfiguracionLocalRespuesta])
def obtener_configuracion(
    dispositivo_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return dispositivo_service.obtener_configuracion_local(db, dispositivo_id, usuario)
