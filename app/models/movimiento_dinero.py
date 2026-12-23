from datetime import date

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class MovimientoDinero(Base):
    """
    Una línea del libro de movimientos: dinero que entra (ingreso) o sale
    (egreso) de UNA cuenta. Una transferencia entre cuentas (por ejemplo un
    cliente que deposita: sale del banco y entra a la Caja) son dos movimientos que comparten
    grupo_transferencia.

    Un movimiento nunca se borra ni se edita: si estuvo mal se ANULA (con
    motivo y quién lo anuló) y deja de contar en los saldos, pero queda en el
    libro. Es lo que da trazabilidad al dinero.
    """

    __tablename__ = "movimientos_dinero"

    id = Column(Integer, primary_key=True, index=True)
    cuenta_id = Column(Integer, ForeignKey("cuentas_dinero.id"), nullable=False, index=True)
    tipo = Column(String(10), nullable=False)  # ingreso | egreso
    concepto = Column(String(20), nullable=False)  # cobro | deposito | retiro | transferencia | gasto | otro
    monto = Column(Numeric(12, 2), nullable=False)
    fecha = Column(Date, nullable=False, default=date.today, index=True)
    # Quién manejó el dinero (recibió el cobro, hizo el depósito, retiró de caja...).
    responsable_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    # Quién lo anotó en el sistema (puede ser distinto: el Gerente anota por otra persona).
    registrado_por_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    cliente_id = Column(Integer, ForeignKey("clientes.id"), nullable=True, index=True)
    tarea_id = Column(Integer, ForeignKey("tareas.id"), nullable=True, index=True)
    pago_id = Column(Integer, ForeignKey("pagos.id"), nullable=True, index=True)
    grupo_transferencia = Column(String(36), nullable=True, index=True)
    observacion = Column(Text, nullable=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now())

    anulado = Column(Boolean, nullable=False, default=False, server_default="false")
    anulado_motivo = Column(Text, nullable=True)
    anulado_por_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    anulado_en = Column(DateTime(timezone=True), nullable=True)

    cuenta = relationship("CuentaDinero")
    responsable = relationship("Usuario", foreign_keys=[responsable_id])
    registrado_por = relationship("Usuario", foreign_keys=[registrado_por_id])
    anulado_por = relationship("Usuario", foreign_keys=[anulado_por_id])
    cliente = relationship("Cliente")
    tarea = relationship("Tarea", foreign_keys=[tarea_id])
    pago = relationship("Pago", back_populates="movimientos", foreign_keys=[pago_id])

    @property
    def cuenta_nombre(self) -> str | None:
        return self.cuenta.nombre if self.cuenta else None

    @property
    def responsable_nombre(self) -> str | None:
        return self.responsable.nombre if self.responsable else None

    @property
    def registrado_por_nombre(self) -> str | None:
        return self.registrado_por.nombre if self.registrado_por else None

    @property
    def anulado_por_nombre(self) -> str | None:
        return self.anulado_por.nombre if self.anulado_por else None

    @property
    def cliente_nombre(self) -> str | None:
        return self.cliente.nombre_cliente if self.cliente else None

    @property
    def cliente_documento(self) -> str | None:
        return self.cliente.ruc_cedula if self.cliente else None

    @property
    def tarea_titulo(self) -> str | None:
        return self.tarea.titulo if self.tarea else None
