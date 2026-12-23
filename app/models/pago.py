from sqlalchemy import Column, DateTime, ForeignKey, Integer, Numeric, String, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class Pago(Base):
    __tablename__ = "pagos"

    id = Column(Integer, primary_key=True, index=True)
    tarea_id = Column(Integer, ForeignKey("tareas.id"), nullable=False, index=True)
    monto = Column(Numeric(10, 2), nullable=False)
    estado = Column(String(20), nullable=False, default="pendiente")  # pendiente|pagado
    fecha_pago = Column(DateTime(timezone=True), nullable=True)
    marcado_por_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)

    comprobantes = relationship("ComprobantePago", back_populates="pago")
    tarea = relationship("Tarea")
    # Dinero que se ha recibido por este pago (ver MovimientoDinero, concepto
    # "cobro"): quién lo recibió, cuánto y en qué cuenta quedó.
    movimientos = relationship("MovimientoDinero", back_populates="pago", foreign_keys="MovimientoDinero.pago_id")

    @property
    def recibos(self) -> list:
        return [m for m in self.movimientos if not m.anulado and m.concepto == "cobro"]

    @property
    def total_recibido(self):
        return sum((m.monto for m in self.recibos), 0)

    @property
    def tarea_titulo(self) -> str | None:
        return self.tarea.titulo if self.tarea else None

    @property
    def cliente_nombre(self) -> str | None:
        return self.tarea.cliente_nombre if self.tarea else None

    @property
    def cliente_id(self) -> int | None:
        return self.tarea.cliente_id if self.tarea else None

    @property
    def cliente_documento(self) -> str | None:
        return self.tarea.cliente_documento if self.tarea else None

    @property
    def usuario_asignado_nombre(self) -> str | None:
        return self.tarea.usuario_asignado_nombre if self.tarea else None

    @property
    def usuario_asignado_id(self) -> int | None:
        return self.tarea.usuario_asignado_id if self.tarea else None


class ComprobantePago(Base):
    __tablename__ = "comprobantes_pago"

    id = Column(Integer, primary_key=True, index=True)
    pago_id = Column(Integer, ForeignKey("pagos.id"), nullable=False, index=True)
    archivo_url = Column(String(500), nullable=False)
    subido_por_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    fecha_subida = Column(DateTime(timezone=True), server_default=func.now())

    pago = relationship("Pago", back_populates="comprobantes")
