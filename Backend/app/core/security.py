from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    """Convierte una contraseña en texto plano a un hash seguro (bcrypt)."""
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Compara una contraseña en texto plano contra su hash guardado."""
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(data: dict) -> str:
    """
    Genera un JWT que incluye el id del usuario y su rol.
    Este token es lo que la app de escritorio/móvil guarda y envía
    en cada petición para identificarse.
    """
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    """Valida y decodifica un JWT. Devuelve None si es inválido o expiró."""
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None


def generar_token_archivo(ruta_relativa: str, minutos_validez: int = 10) -> str:
    """
    Genera un token de corta duración, atado a UNA ruta de archivo específica,
    para permitir su descarga desde el navegador del sistema operativo (que no
    puede enviar el header Authorization con el JWT de sesión). Usa un "tipo"
    distinto al de los tokens de sesión para que uno no pueda usarse como el otro.
    """
    payload = {
        "ruta": ruta_relativa,
        "tipo": "descarga_archivo",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=minutos_validez),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def verificar_token_archivo(token: str, ruta_relativa: str) -> bool:
    """Confirma que el token es válido, no expiró, es del tipo correcto y corresponde a esa ruta exacta."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return False
    return payload.get("tipo") == "descarga_archivo" and payload.get("ruta") == ruta_relativa


def agregar_token_a_url(archivo_url: str) -> str:
    """Adjunta el token de descarga como query string a una ruta /uploads/... ya generada."""
    return f"{archivo_url}?token={generar_token_archivo(archivo_url)}"
