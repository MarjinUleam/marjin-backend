from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, CheckConstraint, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class AvanceMensual(Base):
    __tablename__ = "avances_mensuales"
    __table_args__ = (
        UniqueConstraint("cliente_id", "anio", "mes", name="uq_avance_cliente_mes"),
        CheckConstraint("mes BETWEEN 1 AND 12", name="ck_avance_mes"),
        CheckConstraint("anio BETWEEN 2000 AND 2100", name="ck_avance_anio"),
    )
    id = Column(Integer, primary_key=True)
    cliente_id = Column(Integer, ForeignKey("clientes.id"), nullable=False, index=True)
    anio = Column(Integer, nullable=False)
    mes = Column(Integer, nullable=False)
    version = Column(Integer, nullable=False, default=0, server_default="0")
    pasos = Column(JSON, nullable=False, default=dict)
    actualizado_en = Column(DateTime(timezone=True), nullable=True)
    revision_enviada_en = Column(DateTime(timezone=True), nullable=True)
    revision_enviada_por_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    revision_revisada_en = Column(DateTime(timezone=True), nullable=True)
    revision_revisada_por_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    revision_enviada_por = relationship("Usuario", foreign_keys=[revision_enviada_por_id])
    revision_revisada_por = relationship("Usuario", foreign_keys=[revision_revisada_por_id])
    colaboradores = relationship("AvanceColaborador", cascade="all, delete-orphan", passive_deletes=True)


class AvanceColaborador(Base):
    __tablename__ = "avance_colaboradores"
    avance_id = Column(Integer, ForeignKey("avances_mensuales.id", ondelete="CASCADE"), primary_key=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), primary_key=True)
    usuario = relationship("Usuario")


class HistorialAvance(Base):
    __tablename__ = "historial_avances"
    id = Column(Integer, primary_key=True)
    avance_id = Column(Integer, ForeignKey("avances_mensuales.id", ondelete="CASCADE"), nullable=False, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    accion = Column(String(30), nullable=False)
    paso = Column(String(40), nullable=True)
    anterior = Column(JSON, nullable=True)
    nuevo = Column(JSON, nullable=True)
    detalle = Column(Text, nullable=False)
    fecha = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    usuario = relationship("Usuario")

    @property
    def usuario_nombre(self):
        return self.usuario.nombre if self.usuario else None
