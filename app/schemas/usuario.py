from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, EmailStr, ConfigDict, Field

from app.core.permisos import Permiso

Genero = Literal["masculino", "femenino"]

# 1. Esquema anidado para devolver los datos del Rol
class RolBasico(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nombre: str
    # Identificador fijo — ver Rol.codigo en el modelo. Es lo que el frontend
    # debe usar para lógica de rol; `nombre` es solo la etiqueta a mostrar.
    codigo: str

class UsuarioBase(BaseModel):
    nombre: str
    cedula: str
    email: EmailStr
    numero_telefonico: str | None = None
    fecha_nacimiento: date | None = None
    # Ver Usuario.genero en el modelo: solo afecta cómo se muestra el rol.
    genero: Genero | None = None


class UsuarioCrear(UsuarioBase):
    # Hereda nombre, cedula y email. Solo definimos lo extra o lo que se vuelve obligatorio.
    # La contraseña temporal se genera al crear la cuenta y se muestra
    # una sola vez al Administrador para entregarla a la persona.
    numero_telefonico: str
    rol_id: int
    permisos: list[Permiso] = []


class UsuarioReasignarTodo(BaseModel):
    nuevo_responsable_id: int


class UsuarioEditar(BaseModel):
    nombre: str | None = None
    cedula: str | None = None
    email: EmailStr | None = None
    numero_telefonico: str | None = None
    fecha_nacimiento: date | None = None
    rol_id: int | None = None
    genero: Genero | None = None
    permisos: list[Permiso] | None = None
    password: str | None = Field(default=None, min_length=6)


class UsuarioRespuesta(UsuarioBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rol_id: int
    activo: bool
    avatar_url: str | None = None
    permisos: list[str] = []
    fecha_creacion: datetime
    ultimo_acceso: datetime | None = None
    
    # 2. Agregamos la relación para que FastAPI envíe el objeto rol anidado
    rol: RolBasico | None = None


class UsuarioCrearRespuesta(UsuarioRespuesta):
    # Disponible únicamente en la respuesta de creación.
    password_temporal: str
