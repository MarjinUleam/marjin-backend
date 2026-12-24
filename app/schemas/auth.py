from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UsuarioActual(BaseModel):
    id: int
    nombre: str
    email: str
    # El código fijo del rol ("gerente"/"administrador"/"trabajador" — ver
    # Rol.codigo), no la etiqueta editable. Los frontends lo usan para
    # decidir navegación/permisos de UI y como clave de etiquetaRol().
    rol: str
    genero: str | None = None
    numero_telefonico: str | None = None
    avatar_url: str | None = None
    # El frontend usa esto para mandar al usuario a cambiar su contraseña
    # antes de dejarlo usar el resto de la app (ver login.js).
    debe_cambiar_password: bool = False
    # Lo que el Administrador le otorgó además de lo propio de su rol.
    permisos: list[str] = []


class MiPerfilEditar(BaseModel):
    """
    A propósito NO incluye email ni rol_id: eso solo lo puede cambiar el
    Administrador vía /usuarios/{id}, para que nadie se auto-asigne otro rol.
    """
    password: str | None = Field(default=None, min_length=6)
    numero_telefonico: str | None = None
