from sqlalchemy import Boolean, Column, Integer, Numeric, String, Text

from app.core.database import Base


class CategoriaTarea(Base):
    """
    "Tarea frecuente" de cara al usuario: una plantilla reutilizable (nombre,
    descripción y precio sugeridos) para los trámites que la gestoría repite
    seguido entre varios clientes (ej. "Declaración IVA mensual" a $25). Al
    crear una tarea nueva, elegir una de estas autocompleta título/
    descripción/monto en vez de escribirlos a mano cada vez.

    Ya existía esta tabla (vinculada a Tarea.categoria_id) pero nunca se
    terminó de exponer — no tenía ni descripción ni precio ni una pantalla
    para administrarla.
    """
    __tablename__ = "categoria_tareas"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String(100), unique=True, nullable=False)
    descripcion_sugerida = Column(Text, nullable=True)
    precio_sugerido = Column(Numeric(10, 2), nullable=True)
    activo = Column(Boolean, nullable=False, default=True)
    # Qué clase de tarea genera (declaracion | retiro | deposito | otro): decide
    # qué datos pide el formulario (un retiro exige el banco y el monto) — la
    # "mayor estructura" que pidió la empresa para las tareas repetitivas.
    tipo = Column(String(30), nullable=False, default="otro", server_default="otro")
    clasificacion = Column(String(20), nullable=True)  # tributario | bancario | otro; si no, se deduce del tipo
    # Para trámites chicos y repetitivos (ej. "Retiro" a $0.50) donde no tiene
    # sentido pedir un documento adjunto ni un comprobante de pago — se
    # cuadran con el conteo físico de Caja al final del día, no uno por uno.
    requiere_documentos = Column(Boolean, nullable=False, default=True, server_default="true")
    # Nombre histórico: exige confirmación de la gerente para el cobro de
    # una tarea propia. El archivo del comprobante es opcional.
    requiere_comprobante = Column(Boolean, nullable=False, default=True, server_default="true")
    # Solo aplica a retiro/depósito: si una trabajadora se crea la tarea a sí
    # misma, en vez de esperar a que abra el detalle y toque "Registrar
    # movimiento", el movimiento bancario (Caja <-> banco) queda registrado
    # solo, igual que ya pasa con el cobro del servicio.
    requiere_confirmar_movimiento = Column(Boolean, nullable=False, default=True, server_default="true")
