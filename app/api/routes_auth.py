import time
from collections import defaultdict

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.security import hash_password, verify_password
from app.core.storage import guardar_archivo
from app.core.validaciones import validar_celular
from app.models.usuario import Usuario
from app.schemas.auth import MiPerfilEditar, TokenResponse, UsuarioActual
from app.services.auth_service import autenticar_usuario, generar_token_para_usuario

router = APIRouter(prefix="/api/v1/auth", tags=["Autenticación"])

EXTENSIONES_IMAGEN_PERMITIDAS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

# Límite de intentos fallidos de login por email, en memoria del proceso.
# Suficiente para un solo deploy (Railway, una instancia); si en el futuro
# se corre más de una instancia a la vez habría que mover esto a algo
# compartido (ej. Redis) porque cada proceso llevaría su propio contador.
TAMANO_MAXIMO_AVATAR = 5 * 1024 * 1024

LIMITE_INTENTOS_LOGIN = 5
VENTANA_INTENTOS_LOGIN_SEGUNDOS = 300
_intentos_fallidos_login: dict[str, list[float]] = defaultdict(list)


def _intentos_recientes(email: str) -> list[float]:
    ahora = time.time()
    intentos = [t for t in _intentos_fallidos_login.get(email, []) if ahora - t < VENTANA_INTENTOS_LOGIN_SEGUNDOS]
    _intentos_fallidos_login[email] = intentos
    return intentos


def _usuario_actual_respuesta(usuario: Usuario) -> UsuarioActual:
    return UsuarioActual(
        id=usuario.id,
        nombre=usuario.nombre,
        email=usuario.email,
        # El código fijo, no el nombre editable: todo el frontend usa este
        # valor para lógica de rol (navegación, permisos de UI, etiquetaRol),
        # así que renombrar el rol en la base de datos no debe cambiarlo.
        rol=usuario.rol.codigo,
        genero=usuario.genero,
        numero_telefonico=usuario.numero_telefonico,
        avatar_url=usuario.avatar_url,
        debe_cambiar_password=usuario.debe_cambiar_password,
        permisos=usuario.permisos or [],
    )


@router.post("/login", response_model=TokenResponse)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """
    Recibe email (como 'username') y password vía formulario estándar OAuth2.
    Esto es lo que espera FastAPI/Swagger, y es compatible con cualquier
    cliente HTTP (la app de escritorio o móvil solo arma ese form).
    """
    email = form_data.username.strip().lower()

    if len(_intentos_recientes(email)) >= LIMITE_INTENTOS_LOGIN:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiados intentos fallidos. Intenta de nuevo en unos minutos.",
        )

    usuario = autenticar_usuario(db, email, form_data.password)
    if not usuario:
        _intentos_fallidos_login[email].append(time.time())
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Correo o contraseña incorrectos",
        )

    _intentos_fallidos_login.pop(email, None)
    token = generar_token_para_usuario(usuario, db)
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UsuarioActual)
def obtener_usuario_actual(usuario: Usuario = Depends(get_current_user)):
    return _usuario_actual_respuesta(usuario)


@router.put("/me", response_model=UsuarioActual)
def actualizar_mi_perfil(
    datos: MiPerfilEditar,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    """
    A diferencia de PUT /usuarios/{id} (solo Administrador, para administrar
    a otros), este endpoint es para que CUALQUIER usuario autenticado edite
    su propia cuenta. Por diseño no permite cambiar email ni rol.
    """
    if datos.password:
        # Sin esto, quien debe cambiar la contraseña temporal podría volver a poner la misma.
        if verify_password(datos.password, usuario.password_hash):
            raise HTTPException(status_code=400, detail="La contraseña nueva debe ser distinta de la actual")
        usuario.password_hash = hash_password(datos.password)
        usuario.debe_cambiar_password = False
    if datos.numero_telefonico is not None and datos.numero_telefonico != usuario.numero_telefonico:
        validar_celular(datos.numero_telefonico)
        usuario.numero_telefonico = datos.numero_telefonico

    db.commit()
    db.refresh(usuario)
    return _usuario_actual_respuesta(usuario)


@router.post("/me/avatar", response_model=UsuarioActual)
def subir_mi_avatar(
    archivo: UploadFile = File(...),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    extension = "." + archivo.filename.rsplit(".", 1)[-1].lower() if "." in archivo.filename else ""
    if extension not in EXTENSIONES_IMAGEN_PERMITIDAS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Formato de imagen no soportado. Usa PNG, JPG, WEBP o GIF.",
        )

    usuario.avatar_url = guardar_archivo(
        archivo,
        subcarpeta="avatars",
        extensiones_permitidas=EXTENSIONES_IMAGEN_PERMITIDAS,
        tamano_maximo_bytes=TAMANO_MAXIMO_AVATAR,
    )
    db.commit()
    db.refresh(usuario)
    return _usuario_actual_respuesta(usuario)


@router.delete("/me/avatar", response_model=UsuarioActual)
def eliminar_mi_avatar(db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    usuario.avatar_url = None
    db.commit()
    db.refresh(usuario)
    return _usuario_actual_respuesta(usuario)
