from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class Auditoria(Base):
    __tablename__ = "auditoria"

    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    accion = Column(String(50), nullable=False, index=True)  # crear|editar|eliminar|exportar|reasignar
    tabla_afectada = Column(String(50), nullable=False, index=True)
    registro_id = Column(Integer, nullable=False)
    detalle = Column(Text, nullable=True)
    # Esta tabla crece con cada mutación del sistema; sin índice, el ORDER BY
    # fecha DESC + LIMIT de /auditoria (routes_auditoria.py) requiere ordenar
    # la tabla completa antes de aplicar el límite.
    fecha = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    usuario = relationship("Usuario")

    @property
    def usuario_nombre(self) -> str | None:
        return self.usuario.nombre if self.usuario else None
