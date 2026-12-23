from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class Dispositivo(Base):
    __tablename__ = "dispositivos"

    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    tipo_dispositivo = Column(String(20), nullable=False)  # "escritorio" | "movil"
    identificador = Column(String(255), unique=True, nullable=False)  # UUID generado por la app al instalarse
    nombre = Column(String(100), nullable=True)  # ej: "Laptop de Elena" (para que el administrador lo reconozca)
    activo = Column(Boolean, nullable=False, default=True)  # el administrador puede revocarlo poniéndolo en False
    fecha_registro = Column(DateTime(timezone=True), server_default=func.now())

    usuario = relationship("Usuario")


class SesionSync(Base):
    __tablename__ = "sesiones_sync"

    id = Column(Integer, primary_key=True, index=True)
    dispositivo_id = Column(Integer, ForeignKey("dispositivos.id"), nullable=False, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    fecha_sync = Column(DateTime(timezone=True), server_default=func.now())


class ConfiguracionLocal(Base):
    __tablename__ = "configuracion_local"
    __table_args__ = (UniqueConstraint("dispositivo_id", "clave", name="uq_dispositivo_clave"),)

    id = Column(Integer, primary_key=True, index=True)
    dispositivo_id = Column(Integer, ForeignKey("dispositivos.id"), nullable=False, index=True)
    clave = Column(String(100), nullable=False)
    valor = Column(Text, nullable=True)
