from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class Tarea(Base):
    __tablename__ = "tareas"

    id = Column(Integer, primary_key=True, index=True)
    # Nulo para un retiro, un depósito u otra tarea que no sea de un cliente
    # registrado (alguien que llega a hacer una operación suelta, sin
    # facturarle a nadie de la gestoría). Una declaración sí exige cliente
    # siempre — se valida en tarea_service.crear_tarea, no aquí.
    cliente_id = Column(Integer, ForeignKey("clientes.id"), nullable=True, index=True)
    categoria_id = Column(Integer, ForeignKey("categoria_tareas.id"), nullable=True)
    usuario_asignado_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    asignado_por_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    calendario_vencimiento_id = Column(Integer, ForeignKey("calendario_vencimientos_sri.id"), nullable=True)
    titulo = Column(String(200), nullable=False)
    descripcion = Column(Text, nullable=True)
    # pendiente | en_proceso | requisitos_listos | completada | cancelada.
    # "requisitos_listos" solo aplica a declaraciones: la trabajadora reunió
    # todo lo necesario y queda esperando a que el Gerente declare.
    estado = Column(String(20), nullable=False, default="pendiente", index=True)
    fecha_asignacion = Column(DateTime(timezone=True), server_default=func.now())
    fecha_vencimiento = Column(Date, nullable=True, index=True)
    fecha_completado = Column(DateTime(timezone=True), nullable=True)

    # Qué clase de trabajo es. "declaracion" es la única con flujo propio
    # (requisitos -> declarada, ver tarea_service); el resto se trabaja y se
    # completa normal. Se guarda como texto, no como enum de base de datos,
    # para poder sumar tipos nuevos sin una migración.
    tipo = Column(String(30), nullable=False, default="otro", server_default="otro")
    # tributario | bancario | otro — solo para clasificar y filtrar.
    clasificacion = Column(String(20), nullable=False, default="otro", server_default="otro", index=True)
    requisitos_completos_en = Column(DateTime(timezone=True), nullable=True)
    requisitos_completos_por_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    declarado_en = Column(DateTime(timezone=True), nullable=True)
    declarado_por_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    medio_declaracion = Column(String(150), nullable=True)  # referencia en texto libre

    # Solo para tareas de tipo retiro/deposito: en qué cuenta se hace y cuánto.
    # Es el dato de la operación bancaria, no un cobro al cliente (por eso no
    # genera un Pago). El dinero que de verdad se mueve queda en el libro de
    # movimientos (MovimientoDinero.tarea_id).
    cuenta_id = Column(Integer, ForeignKey("cuentas_dinero.id"), nullable=True)
    monto_operacion = Column(Numeric(12, 2), nullable=True)

    # Checklist de una declaración de IVA (solo tiene sentido con tipo
    # "declaracion"): los 4 pasos que las trabajadoras llevaban en el Excel
    # de la oficina, uno por uno, en texto libre ("Hasta agosto", "No tiene").
    # No es un estado cerrado (sí/no) porque en el Excel real es una nota
    # corta, no un booleano — ver tarea_service.actualizar_checklist_declaracion.
    paso_compras_subidas = Column(String(150), nullable=True)
    paso_facturas_descargadas = Column(String(150), nullable=True)
    paso_ventas_registradas = Column(String(150), nullable=True)
    paso_retenciones = Column(String(150), nullable=True)

    cliente = relationship("Cliente")
    categoria = relationship("CategoriaTarea")
    cuenta = relationship("CuentaDinero")
    usuario_asignado = relationship("Usuario", foreign_keys=[usuario_asignado_id])
    asignado_por = relationship("Usuario", foreign_keys=[asignado_por_id])
    requisitos_completos_por = relationship("Usuario", foreign_keys=[requisitos_completos_por_id])
    declarado_por = relationship("Usuario", foreign_keys=[declarado_por_id])
    calendario_vencimiento = relationship("CalendarioVencimientoSRI", back_populates="tarea")
    historial = relationship(
        "HistorialTarea",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="HistorialTarea.fecha, HistorialTarea.id",
    )

    # Propiedades de solo lectura: permiten que la API devuelva el nombre
    # legible además del id, sin duplicar el dato en la base de datos.
    @property
    def aportantes(self):
        return getattr(self, "_aportantes", [])

    @property
    def cliente_nombre(self) -> str | None:
        return self.cliente.nombre_cliente if self.cliente else None

    @property
    def usuario_asignado_nombre(self) -> str | None:
        return self.usuario_asignado.nombre if self.usuario_asignado else None

    @property
    def asignado_por_nombre(self) -> str | None:
        return self.asignado_por.nombre if self.asignado_por else None

    @property
    def cliente_documento(self) -> str | None:
        return self.cliente.ruc_cedula if self.cliente else None

    @property
    def cliente_responsable_id(self) -> int | None:
        return self.cliente.usuario_responsable_id if self.cliente else None

    @property
    def cliente_equipo_responsable(self) -> bool:
        return bool(self.cliente and self.cliente.equipo_responsable)

    @property
    def cuenta_nombre(self) -> str | None:
        return self.cuenta.nombre if self.cuenta else None

    @property
    def cliente_medio_declaracion(self) -> str | None:
        return self.cliente.medio_declaracion if self.cliente else None

    @property
    def cliente_sistema_facturacion(self) -> str | None:
        return self.cliente.sistema_facturacion if self.cliente else None

    @property
    def categoria_requiere_documentos(self) -> bool:
        """Sin tarea frecuente, el valor por defecto es el más seguro: sí hace falta."""
        return self.categoria.requiere_documentos if self.categoria else True

    @property
    def requisitos_completos_por_nombre(self) -> str | None:
        return self.requisitos_completos_por.nombre if self.requisitos_completos_por else None

    @property
    def declarado(self) -> bool:
        return self.declarado_en is not None

    @property
    def declarado_por_nombre(self) -> str | None:
        return self.declarado_por.nombre if self.declarado_por else None

    @property
    def tipo_declaracion_sri(self) -> str | None:
        """
        "iva_mensual" | "iva_semestral" | "renta_anual" si esta tarea viene
        de un vencimiento del Calendario SRI, None si es una tarea genérica.
        El frontend usa esto para mostrar la guía de pasos correspondiente
        en el detalle.
        """
        return self.calendario_vencimiento.tipo_declaracion if self.calendario_vencimiento else None

    @property
    def grupo_declaracion(self) -> str | None:
        """
        "empresas" | "mensual" | "semestral" | "otras": a cuál de las 3
        hojas del Excel de la oficina (EMPRESAS/MENSUAL/SEMESTRAL)
        correspondería esta declaración — EMPRESAS y MENSUAL son las dos de
        cadencia mensual, separadas por si el cliente es una sociedad o una
        persona natural; SEMESTRAL es RIMPE Emprendedor. "otras" es lo que
        no calza en esa división de 3 hojas (ej. Impuesto a la Renta anual,
        que es anual, no mensual/semestral). None si la tarea ni siquiera es
        una declaración.
        """
        if self.tipo != "declaracion":
            return None

        tipo_sri = self.tipo_declaracion_sri
        if tipo_sri == "iva_mensual":
            return "empresas" if self._cliente_es_sociedad() else "mensual"
        if tipo_sri == "iva_semestral":
            return "semestral"
        if tipo_sri == "renta_anual":
            return "otras"

        # Sin vencimiento de Calendario enganchado (declaración creada a
        # mano, no generada por el job): se infiere de cómo está configurado
        # el cliente hoy, igual que haría el Calendario si la generara.
        frecuencia = self.cliente.frecuencia_iva if self.cliente else "mensual"
        if frecuencia == "semestral":
            return "semestral"
        if frecuencia == "mensual":
            return "empresas" if self._cliente_es_sociedad() else "mensual"
        return "otras"  # ej. rimpe_negocio_popular, que no declara IVA

    @property
    def periodo_anio(self) -> int | None:
        return self.calendario_vencimiento.periodo_anio if self.calendario_vencimiento else None

    @property
    def periodo_mes(self) -> int | None:
        return self.calendario_vencimiento.periodo_mes if self.calendario_vencimiento else None

    def _cliente_es_sociedad(self) -> bool:
        return bool(self.cliente and self.cliente.tipo_contribuyente == "sociedad")
