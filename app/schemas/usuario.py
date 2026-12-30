from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, EmailStr, ConfigDict, model_validator

from app.core.permisos import Permiso
from app.core.validaciones import Password, exigir_no_nulos, texto_obligatorio, texto_opcional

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
    nombre: texto_obligatorio(100)
    cedula: texto_obligatorio(20)
    numero_telefonico: texto_obligatorio(20)
    rol_id: int
    permisos: list[Permiso] = []


class UsuarioReasignarTodo(BaseModel):
    nuevo_responsable_id: int


class UsuarioEditar(BaseModel):
    nombre: texto_obligatorio(100) | None = None
    cedula: texto_obligatorio(20) | None = None
    email: EmailStr | None = None
    numero_telefonico: texto_opcional(20) = None
    fecha_nacimiento: date | None = None
    rol_id: int | None = None
    genero: Genero | None = None
    permisos: list[Permiso] | None = None
    password: Password | None = None

    @model_validator(mode="after")
    def conservar_obligatorios(self):
        return exigir_no_nulos(self, "nombre", "cedula", "email", "rol_id")


class UsuarioRespuesta(UsuarioBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    # Al leer no se vuelve a validar: un correo antiguo no debe impedir ver la lista.
    email: str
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
