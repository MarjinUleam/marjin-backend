from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class CalendarioVencimientoSRI(Base):
    """
    Una fecha límite de declaración ante el SRI para un cliente puntual,
    calculada a partir del noveno dígito de su RUC (ver app/services/sri_service.py).
    Se genera automáticamente (al crear/editar un cliente con RUC, o vía el
    job diario) — no es una tabla de captura manual.
    """

    __tablename__ = "calendario_vencimientos_sri"
    __table_args__ = (
        UniqueConstraint(
            "cliente_id", "tipo_declaracion", "periodo_anio", "periodo_mes",
            name="uq_vencimiento_cliente_periodo",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    cliente_id = Column(Integer, ForeignKey("clientes.id"), nullable=False, index=True)
    tipo_declaracion = Column(String(30), nullable=False)  # "iva_mensual" | "renta_anual"
    periodo_anio = Column(Integer, nullable=False)  # año fiscal al que corresponde la obligación
    periodo_mes = Column(Integer, nullable=True)  # 1-12 para iva_mensual; None para renta_anual
    noveno_digito = Column(Integer, nullable=False)  # guardado para trazabilidad/auditoría
    fecha_vencimiento = Column(Date, nullable=False, index=True)
    fecha_generacion = Column(DateTime(timezone=True), server_default=func.now())

    cliente = relationship("Cliente")
    # Una tarea puede (opcionalmente) haberse creado a partir de este
    # vencimiento — ver tarea_service.crear_tarea_desde_vencimiento. viewonly
    # porque quien controla la relación (tiene la FK) es Tarea.calendario_vencimiento_id.
    tarea = relationship("Tarea", back_populates="calendario_vencimiento", uselist=False, viewonly=True)

    @property
    def cliente_nombre(self) -> str | None:
        return self.cliente.nombre_cliente if self.cliente else None

    @property
    def fecha_atencion(self):
        dia = self.cliente.dia_atencion if self.cliente else None
        return min(self.fecha_vencimiento, self.fecha_vencimiento.replace(day=dia)) if dia else self.fecha_vencimiento

    @property
    def tarea_id(self) -> int | None:
        return self.tarea.id if self.tarea else None

    @property
    def tarea_estado(self) -> str | None:
        return self.tarea.estado if self.tarea else None
