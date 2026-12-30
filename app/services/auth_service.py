from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import create_access_token, verify_password
from app.models.usuario import Usuario


def autenticar_usuario(db: Session, email: str, password: str) -> Usuario | None:
    """Verifica credenciales. Devuelve el usuario si son correctas, None si no."""
    # Una cuenta antigua puede tener mayúsculas en el correo guardado.
    usuario = db.query(Usuario).filter(func.lower(Usuario.email) == email.strip().lower()).order_by(Usuario.id).first()
    if not usuario or not usuario.activo:
        return None
    if not verify_password(password, usuario.password_hash):
        return None
    return usuario


def generar_token_para_usuario(usuario: Usuario, db: Session) -> str:
    """Crea el JWT y actualiza la marca de último acceso."""
    usuario.ultimo_acceso = datetime.now(timezone.utc)
    db.commit()

    return create_access_token(
        data={"sub": str(usuario.id), "rol": usuario.rol.codigo}
    )
