from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, Numeric, String, false, func
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.services import sri_service


class Cliente(Base):
    __tablename__ = "clientes"

    id = Column(Integer, primary_key=True, index=True)
    nombre_cliente = Column(String(150), nullable=False)
    ruc_cedula = Column(String(20), unique=True, nullable=False)
    # "sociedad" | "persona_natural" | None. Solo tiene sentido para clientes
    # con RUC (13 dígitos): determina el mes de la declaración anual de
    # Impuesto a la Renta (abril para sociedades, marzo para personas
    # naturales). Sin este dato no se genera esa fecha, pero el IVA/
    # Retenciones mensual sí se calcula igual sin necesitarlo.
    tipo_contribuyente = Column(String(20), nullable=True)
    # "general" | "rimpe_emprendedor" | "rimpe_negocio_popular" | None (None
    # se trata como "general" — ver sri_service.py). Cambia CUÁNTO IVA le
    # corresponde: general declara mensual, RIMPE Emprendedor declara
    # semestral, RIMPE Negocio Popular no declara el 104 en absoluto (paga
    # cuota fija). Antes de este campo, el sistema generaba IVA mensual para
    # TODO cliente con RUC sin importar su régimen — quedaba mal para RIMPE.
    regimen_tributario = Column(String(30), nullable=True)
    # Referencia opcional en texto libre. Se conserva al prellenar el medio
    # de una declaración; no determina sus plazos ni su flujo de trabajo.
    medio_declaracion = Column(String(150), nullable=True)
    # En qué sistema factura el cliente (ej. "OMEGA", "Facturador SRI",
    # "Integral"), o incluso el enlace al portal si es uno propio. Es un dato
    # puramente informativo (viene del Excel real que llevaban las
    # trabajadoras), igual que el medio de declaración.
    sistema_facturacion = Column(String(150), nullable=True)
    telefono = Column(String(20), nullable=True)
    email = Column(String(150), nullable=True)
    usuario_responsable_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    equipo_responsable = Column(Boolean, nullable=False, default=False, server_default=false())
    creado_por_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    activo = Column(Boolean, nullable=False, default=True)
    fecha_registro = Column(DateTime(timezone=True), server_default=func.now())
    inicio_servicio = Column(Date, nullable=True)
    dia_atencion = Column(Integer, nullable=True)
    tarifa_mensual = Column(Numeric(12, 2), nullable=True)
    periodicidad_iva = Column(String(20), nullable=True)

    @property
    def noveno_digito(self) -> int | None:
        return sri_service.obtener_noveno_digito(self.ruc_cedula)

    @property
    def dia_vencimiento_referencia(self) -> int | None:
        return sri_service.DIA_POR_NOVENO_DIGITO.get(self.noveno_digito)

    @property
    def frecuencia_iva(self):
        if self.regimen_tributario == "por_confirmar":
            return "pendiente"
        if self.regimen_tributario == "rimpe_negocio_popular":
            return "no_aplica"
        return self.periodicidad_iva or ("semestral" if self.regimen_tributario == "rimpe_emprendedor" else "mensual")

    responsable = relationship("Usuario", foreign_keys=[usuario_responsable_id])
    creador = relationship("Usuario", foreign_keys=[creado_por_id])

    @property
    def responsable_nombre(self) -> str | None:
        if self.equipo_responsable:
            return "Todo el equipo"
        return self.responsable.nombre if self.responsable else None

    def permite_acceso(self, usuario) -> bool:
        rol = usuario.rol.codigo
        return rol == "gerente" or (rol == "trabajador" and (
            self.equipo_responsable or self.usuario_responsable_id == usuario.id
        ))

    @property
    def creador_nombre(self) -> str | None:
        return self.creador.nombre if self.creador else None
