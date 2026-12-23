from sqlalchemy import Column, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import relationship
from app.core.database import Base


class NotaCliente(Base):
    __tablename__ = "notas_cliente"
    id = Column(Integer, primary_key=True)
    cliente_id = Column(Integer, ForeignKey("clientes.id"), nullable=False, index=True)
    autor_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    contenido = Column(Text, nullable=False)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    autor = relationship("Usuario")

    @property
    def autor_nombre(self):
        return self.autor.nombre


class CargoMensual(Base):
    __tablename__ = "cargos_mensuales"
    __table_args__ = (UniqueConstraint("cliente_id", "anio", "mes", name="uq_cargo_cliente_periodo"),)
    id = Column(Integer, primary_key=True)
    cliente_id = Column(Integer, ForeignKey("clientes.id"), nullable=False, index=True)
    anio = Column(Integer, nullable=False)
    mes = Column(Integer, nullable=False)
    monto = Column(Numeric(12, 2), nullable=False)


class ReciboMensual(Base):
    __tablename__ = "recibos_mensuales"
    id = Column(Integer, primary_key=True)
    cargo_id = Column(Integer, ForeignKey("cargos_mensuales.id"), nullable=False, index=True)
    movimiento_id = Column(Integer, ForeignKey("movimientos_dinero.id"), nullable=False, unique=True)
    solicitud_id = Column(String(36), nullable=False, unique=True)
    movimiento = relationship("MovimientoDinero")
