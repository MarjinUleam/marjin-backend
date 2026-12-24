from sqlalchemy import JSON, Boolean, Column, Date, DateTime, ForeignKey, Integer, String, func, text
from sqlalchemy.orm import relationship

from app.core.database import Base


class Usuario(Base):
    __tablename__ = "usuarios"

    id = Column(Integer, primary_key=True, index=True)
    rol_id = Column(Integer, ForeignKey("roles.id"), nullable=False)
    nombre = Column(String(100), nullable=False)
    cedula = Column(String(20), unique=True, nullable=False)
    email = Column(String(150), unique=True, nullable=False, index=True)
    numero_telefonico = Column(String(20), nullable=True)
    fecha_nacimiento = Column(Date, nullable=True)
    # 'masculino' / 'femenino' / None (no especificado). Se usa solo para
    # mostrar el rol con la forma gramatical correcta en el frontend
    # (Gerente/Gerenta, Trabajador/Trabajadora, Administrador/Administradora);
    # no afecta permisos ni lógica de negocio.
    genero = Column(String(20), nullable=True)
    # Permisos otorgados por el Administrador (ver app/core/permisos.py).
    permisos = Column(JSON, nullable=False, default=list, server_default=text("'[]'"))
    avatar_url = Column(String(500), nullable=True)
    password_hash = Column(String(255), nullable=False)
    activo = Column(Boolean, nullable=False, default=True)
    # True para cuentas recién creadas con contraseña autogenerada (ver
    # routes_usuarios.crear_usuario): obliga a cambiarla antes de poder usar
    # el resto de la app. Se limpia sola en cuanto el usuario cambia su
    # contraseña (PUT /auth/me).
    debe_cambiar_password = Column(Boolean, nullable=False, default=False)
    fecha_creacion = Column(DateTime(timezone=True), server_default=func.now())
    ultimo_acceso = Column(DateTime(timezone=True), nullable=True)

    rol = relationship("Rol", back_populates="usuarios")
