from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.dispositivo import ConfiguracionLocal, Dispositivo, SesionSync
from app.models.usuario import Usuario
from app.schemas.dispositivo import ConfiguracionLocalGuardar, DispositivoRegistrar


def registrar_o_actualizar_dispositivo(
    db: Session, usuario_actual: Usuario, datos: DispositivoRegistrar
) -> Dispositivo:
    """
    Se llama justo después del login. Si el 'identificador' (UUID que la app
    genera y guarda localmente al instalarse) ya existe, solo confirma que
    sigue activo. Si es nuevo, lo registra ligado al usuario que inició sesión.
    """
    dispositivo = db.query(Dispositivo).filter(Dispositivo.identificador == datos.identificador).first()

    if dispositivo:
        if not dispositivo.activo:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Este dispositivo fue revocado. Contacta a un administrador.",
            )
        return dispositivo

    dispositivo = Dispositivo(
        usuario_id=usuario_actual.id,
        tipo_dispositivo=datos.tipo_dispositivo,
        identificador=datos.identificador,
        nombre=datos.nombre,
    )
    db.add(dispositivo)
    db.commit()
    db.refresh(dispositivo)
    return dispositivo


def listar_dispositivos(db: Session, usuario_actual: Usuario) -> list[Dispositivo]:
    """
    El Administrador ve todos los dispositivos de la empresa (es quien los
    gestiona/revoca); el Gerente y el Trabajador solo ven los suyos propios
    — la gestión de dispositivos ya no es responsabilidad del Gerente.
    """
    if usuario_actual.rol.codigo == "administrador":
        return db.query(Dispositivo).all()
    return db.query(Dispositivo).filter(Dispositivo.usuario_id == usuario_actual.id).all()


def revocar_dispositivo(db: Session, dispositivo_id: int) -> Dispositivo:
    """Solo el Administrador puede revocar (se valida en el router). Bloquea el dispositivo, no borra su historial."""
    dispositivo = db.query(Dispositivo).filter(Dispositivo.id == dispositivo_id).first()
    if dispositivo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dispositivo no encontrado")

    dispositivo.activo = False
    db.commit()
    db.refresh(dispositivo)
    return dispositivo


def _obtener_dispositivo_propio_o_404(db: Session, dispositivo_id: int, usuario_actual: Usuario) -> Dispositivo:
    """
    Verifica que el dispositivo exista y pertenezca al usuario autenticado
    (el Administrador puede gestionar cualquiera). Sin esto, cualquier usuario
    autenticado podía leer/sobrescribir la config de otro solo adivinando ids.
    """
    dispositivo = db.query(Dispositivo).filter(Dispositivo.id == dispositivo_id).first()
    if dispositivo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dispositivo no encontrado")
    if dispositivo.usuario_id != usuario_actual.id and usuario_actual.rol.codigo != "administrador":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Este dispositivo no te pertenece")
    return dispositivo


def registrar_sync(db: Session, dispositivo_id: int, usuario_actual: Usuario) -> SesionSync:
    _obtener_dispositivo_propio_o_404(db, dispositivo_id, usuario_actual)
    sesion = SesionSync(dispositivo_id=dispositivo_id, usuario_id=usuario_actual.id)
    db.add(sesion)
    db.commit()
    db.refresh(sesion)
    return sesion


def guardar_configuracion_local(
    db: Session, dispositivo_id: int, datos: ConfiguracionLocalGuardar, usuario_actual: Usuario
) -> ConfiguracionLocal:
    _obtener_dispositivo_propio_o_404(db, dispositivo_id, usuario_actual)
    config = (
        db.query(ConfiguracionLocal)
        .filter(ConfiguracionLocal.dispositivo_id == dispositivo_id, ConfiguracionLocal.clave == datos.clave)
        .first()
    )
    if config:
        config.valor = datos.valor
    else:
        config = ConfiguracionLocal(dispositivo_id=dispositivo_id, clave=datos.clave, valor=datos.valor)
        db.add(config)

    db.commit()
    db.refresh(config)
    return config


def obtener_configuracion_local(db: Session, dispositivo_id: int, usuario_actual: Usuario) -> list[ConfiguracionLocal]:
    _obtener_dispositivo_propio_o_404(db, dispositivo_id, usuario_actual)
    return db.query(ConfiguracionLocal).filter(ConfiguracionLocal.dispositivo_id == dispositivo_id).all()
