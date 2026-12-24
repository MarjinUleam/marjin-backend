from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import decode_access_token
from app.core.permisos import Permiso, puede
from app.models.usuario import Usuario

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/v1/auth/login")


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> Usuario:
    """
    Decodifica el JWT enviado por la app, busca al usuario en la base
    de datos y lo entrega a la ruta. Si el token es inválido, expiró,
    o el usuario fue desactivado, corta la petición con 401.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="No se pudo validar la sesión",
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decode_access_token(token)
    if payload is None:
        raise credentials_exception

    usuario_id = payload.get("sub")
    # Los ids de sesión son strings de enteros positivos de PostgreSQL.
    # Un JWT firmado con sub mal formado debe responder 401, nunca ValueError/500.
    if not isinstance(usuario_id, str) or not usuario_id.isascii() or not usuario_id.isdecimal():
        raise credentials_exception
    if len(usuario_id) > 10 or not 0 < int(usuario_id) <= 2_147_483_647:
        raise credentials_exception

    usuario = (
        db.query(Usuario).options(joinedload(Usuario.rol))
        .filter(Usuario.id == int(usuario_id)).first()
    )
    if usuario is None or not usuario.activo:
        raise credentials_exception

    return usuario


def requerir_gerente(usuario: Usuario = Depends(get_current_user)) -> Usuario:
    """
    Dependencia adicional para endpoints exclusivos del Gerente: todo lo
    relacionado con el negocio en sí (clientes, tareas, pagos, archivos,
    calendario). El Gerente NO administra cuentas de usuario ni dispositivos
    — eso es del Administrador (ver requerir_administrador).
    Se usa así: @router.post(..., dependencies=[Depends(requerir_gerente)])
    """
    if usuario.rol.codigo != "gerente":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Esta acción solo puede realizarla el gerente de la empresa",
        )
    return usuario


def requerir_permiso(permiso: Permiso):
    """Gerente, o trabajador a quien el Administrador le otorgó ese permiso."""
    def dependencia(usuario: Usuario = Depends(get_current_user)) -> Usuario:
        if not puede(usuario, permiso):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="No tienes permiso para realizar esta acción"
            )
        return usuario

    dependencia.permiso = permiso
    return dependencia

def requerir_administrador(usuario: Usuario = Depends(get_current_user)) -> Usuario:
    """
    Dependencia adicional para endpoints exclusivos del Administrador:
    gestión de cuentas de usuario (crear, editar, contraseñas, activar/
    desactivar, eliminar) y de dispositivos (revocar acceso). El
    Administrador no ve clientes, tareas, pagos ni archivos del negocio.
    Se usa así: @router.post(..., dependencies=[Depends(requerir_administrador)])
    """
    if usuario.rol.codigo != "administrador":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Esta acción solo puede realizarla un administrador",
        )
    return usuario


def requerir_gerente_o_administrador(usuario: Usuario = Depends(get_current_user)) -> Usuario:
    """
    Dependencia para lo poco que sí necesitan ver AMBOS roles elevados. Hoy
    solo aplica a listar_usuarios: el Gerente no administra cuentas, pero sí
    necesita saber qué trabajadores existen para asignarles tareas o
    reasignarles clientes (por nombre, no por id de memoria).
    """
    if usuario.rol.codigo not in ("gerente", "administrador"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Esta acción solo puede realizarla el gerente o un administrador",
        )
    return usuario
