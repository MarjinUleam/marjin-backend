from datetime import date

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.fechas import validar_inicio_servicio
from app.core.identificacion import es_documento_valido
from app.core.permisos import puede
from app.core.validaciones import validar_email_opcional, validar_nombre_cliente, validar_telefono_cliente
from app.models.auditoria import Auditoria
from app.models.cliente import Cliente
from app.models.gestion_cliente import NotaCliente
from app.models.usuario import Usuario
from app.repositories import cliente_repository
from app.schemas.cliente import ClienteCrear, ClienteEditar
from app.services import calendario_service, sri_service


def _validar_documento(ruc_cedula: str | None) -> None:
    if not es_documento_valido(ruc_cedula):
        raise HTTPException(400, "El RUC o la cédula ingresados no son válidos")


def _validar_documento_unico(db: Session, ruc_cedula: str, excepto_id: int | None = None) -> None:
    existente = db.query(Cliente.id).filter_by(ruc_cedula=ruc_cedula).first()
    if existente and existente.id != excepto_id:
        raise HTTPException(409, "Ya existe un cliente con ese RUC o cédula")


def _validar_tipo_contribuyente(ruc_cedula: str, tipo: str | None) -> None:
    if tipo == "sociedad" and len(ruc_cedula) != 13:
        raise HTTPException(400, "Una sociedad se registra con RUC, no con cédula")


def _validar_dia_atencion(ruc_cedula: str, dia: int | None) -> None:
    if dia is None:
        return
    noveno = sri_service.obtener_noveno_digito(ruc_cedula)
    referencia = sri_service.DIA_POR_NOVENO_DIGITO.get(noveno)
    if referencia is not None and dia > referencia:
        raise HTTPException(400, f"Elige un día de declaración entre 1 y {referencia} para este RUC")


def _generar_calendario_sri(db: Session, cliente: Cliente, resincronizar: bool = False) -> None:
    """
    Genera el calendario SRI del cliente para el año actual y el siguiente
    (para no depender de que alguien lo regenere manualmente en diciembre).
    Es idempotente y no hace nada si el cliente no tiene RUC (solo cédula).

    `resincronizar=True` se usa al EDITAR (no al crear): si cambió el RUC o
    el régimen tributario, puede haber fechas de IVA ya generadas con el
    régimen viejo (ej. mensuales, cuando ahora le toca semestral) — antes de
    regenerar, se borran las que todavía no vencieron y que nadie convirtió
    en tarea (ver calendario_service.resincronizar_iva_futuro).
    """
    anio_actual = date.today().year
    for anio in (anio_actual, anio_actual + 1):
        if resincronizar:
            calendario_service.resincronizar_iva_futuro(db, cliente, anio)
        calendario_service.generar_vencimientos_de_cliente(db, cliente, anio)
    # Un solo commit para las hasta 26 filas de ambos años (antes: hasta 26
    # commits individuales dentro de esta misma petición de crear/editar cliente).
    db.commit()


def listar_clientes_visibles(db: Session, usuario_actual: Usuario) -> list[Cliente]:
    """La gerente ve todos; el trabajador, los propios y los compartidos."""
    if usuario_actual.rol.codigo not in ("gerente", "trabajador"):
        return []
    if usuario_actual.rol.codigo == "gerente":
        return cliente_repository.obtener_todos(db)
    return cliente_repository.obtener_por_responsable(db, usuario_actual.id)


def obtener_cliente_o_404(db: Session, cliente_id: int, usuario_actual: Usuario) -> Cliente:
    if usuario_actual.rol.codigo not in ("gerente", "trabajador"):
        raise HTTPException(403, "Tu rol no tiene acceso a clientes")
    cliente = cliente_repository.obtener_por_id(db, cliente_id)
    if cliente is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado")

    if not cliente.permite_acceso(usuario_actual):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes acceso a este cliente",
        )
    return cliente


def crear_cliente(db: Session, datos: ClienteCrear, usuario_actual: Usuario) -> Cliente:
    """
    El Gerente y las trabajadoras dan de alta clientes (quien lo crea queda
    como responsable — una trabajadora añade los suyos, igual que ya hacía en
    el Excel de la oficina). El Administrador no maneja clientes.
    """
    if usuario_actual.rol.codigo not in ("gerente", "trabajador"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tu rol no puede crear clientes")
    if datos.equipo_responsable and not puede(usuario_actual, "reasignar_clientes"):
        raise HTTPException(403, "Solo la gerente puede compartir clientes con todo el equipo")
    if datos.equipo_responsable and datos.usuario_responsable_id is not None:
        raise HTTPException(400, "Selecciona una persona o Todo el equipo")
    _validar_documento(datos.ruc_cedula)
    _validar_documento_unico(db, datos.ruc_cedula)
    validar_nombre_cliente(datos.nombre_cliente)
    _validar_tipo_contribuyente(datos.ruc_cedula, datos.tipo_contribuyente)
    validar_telefono_cliente(datos.telefono)
    validar_email_opcional(datos.email)
    validar_inicio_servicio(datos.inicio_servicio)

    campos = datos.model_dump(exclude={"usuario_responsable_id", "observacion"})
    if datos.regimen_tributario == "rimpe_negocio_popular" and datos.periodicidad_iva not in (None, "no_aplica"):
        raise HTTPException(400, "Para Negocio Popular la periodicidad de IVA debe ser No aplica")
    responsable_id = datos.usuario_responsable_id or usuario_actual.id
    if responsable_id != usuario_actual.id:
        if not puede(usuario_actual, "reasignar_clientes"):
            raise HTTPException(403, "Solo la gerente puede asignar otra responsable")
        responsable = db.query(Usuario).filter_by(id=responsable_id).first()
        if not responsable or not responsable.activo or responsable.rol.codigo != "trabajador":
            raise HTTPException(400, "Selecciona una trabajadora activa")
    if not puede(usuario_actual, "cobros") and any(campos.get(c) is not None for c in ("inicio_servicio", "dia_atencion", "tarifa_mensual")):
        raise HTTPException(403, "Solo la gerente puede definir las condiciones del servicio")
    cliente = Cliente(
        **campos,
        usuario_responsable_id=responsable_id,
        creado_por_id=usuario_actual.id,
    )
    _validar_dia_atencion(cliente.ruc_cedula, datos.dia_atencion)
    db.add(cliente)
    db.flush()
    if datos.observacion and datos.observacion.strip():
        db.add(NotaCliente(cliente_id=cliente.id, autor_id=usuario_actual.id, contenido=datos.observacion.strip()))
    cliente = cliente_repository.guardar(db, cliente)
    _generar_calendario_sri(db, cliente)
    return cliente


def editar_cliente(db: Session, cliente_id: int, datos: ClienteEditar, usuario_actual: Usuario) -> Cliente:
    cliente = obtener_cliente_o_404(db, cliente_id, usuario_actual)
    datos_dict = datos.model_dump(exclude_unset=True)
    # Solo si cambia: un cliente antiguo con documento inválido debe poder editarse.
    if "ruc_cedula" in datos_dict and datos_dict["ruc_cedula"] != cliente.ruc_cedula:
        _validar_documento(datos_dict["ruc_cedula"])
        _validar_documento_unico(db, datos_dict["ruc_cedula"], excepto_id=cliente.id)
    for campo, validar in (("nombre_cliente", validar_nombre_cliente), ("telefono", validar_telefono_cliente),
                           ("email", validar_email_opcional), ("inicio_servicio", validar_inicio_servicio)):
        if campo in datos_dict and datos_dict[campo] != getattr(cliente, campo):
            validar(datos_dict[campo])
    tipo = datos_dict.get("tipo_contribuyente", cliente.tipo_contribuyente)
    documento = datos_dict.get("ruc_cedula", cliente.ruc_cedula)
    if (tipo, documento) != (cliente.tipo_contribuyente, cliente.ruc_cedula):
        _validar_tipo_contribuyente(documento, tipo)
    regimen = datos_dict.get("regimen_tributario", cliente.regimen_tributario)
    periodicidad = datos_dict.get("periodicidad_iva", cliente.periodicidad_iva)
    if regimen == "rimpe_negocio_popular" and periodicidad not in (None, "no_aplica"):
        if "periodicidad_iva" in datos_dict:
            raise HTTPException(400, "Para Negocio Popular la periodicidad de IVA debe ser No aplica")
        datos_dict["periodicidad_iva"] = None
    if not puede(usuario_actual, "cobros") and {"inicio_servicio", "dia_atencion", "tarifa_mensual"} & datos_dict.keys():
        raise HTTPException(403, "Solo la gerente puede cambiar las condiciones del servicio")
    if "dia_atencion" in datos_dict:
        _validar_dia_atencion(datos_dict.get("ruc_cedula", cliente.ruc_cedula), datos_dict["dia_atencion"])
    condiciones = {c: (str(getattr(cliente, c)), str(v)) for c, v in datos_dict.items()
                   if c in {"inicio_servicio", "dia_atencion", "tarifa_mensual", "periodicidad_iva", "regimen_tributario"}
                   and getattr(cliente, c) != v}
    for campo, valor in datos_dict.items():
        setattr(cliente, campo, valor)
    db.add(Auditoria(usuario_id=usuario_actual.id, accion="editar", tabla_afectada="clientes", registro_id=cliente.id,
        detalle="Campos actualizados: " + ", ".join(sorted(datos_dict)) + (f". Condiciones anteriores/nuevas: {condiciones}" if condiciones else "")))
    cliente = cliente_repository.guardar(db, cliente)

    # Si cambió el RUC/cédula, el tipo de contribuyente o el régimen
    # tributario, puede haber obligaciones nuevas que generar (ej. recién se
    # definió si es sociedad o persona natural) o fechas viejas que ya no
    # aplican (ej. pasó a RIMPE y las mensuales que tenía ya no corresponden)
    # — de ahí el resincronizar=True aquí (nunca al crear, no hay nada que
    # limpiar en un cliente nuevo).
    campos_que_afectan_calendario = {"ruc_cedula", "tipo_contribuyente", "regimen_tributario", "periodicidad_iva"}
    if campos_que_afectan_calendario & datos_dict.keys():
        _generar_calendario_sri(db, cliente, resincronizar=True)

    return cliente


def reasignar_cliente(db: Session, cliente_id: int, nuevo_responsable_id: int | None, usuario_actual: Usuario,
                     *, equipo_responsable: bool = False) -> Cliente:
    """
    Solo el Gerente puede llamar a esta función (se valida en el router con
    requerir_gerente). Aquí además dejamos rastro en Auditoría, porque
    reasignar clientes es la acción más sensible del sistema.
    """
    if not puede(usuario_actual, "reasignar_clientes"):
        raise HTTPException(403, "Solo la gerente puede reasignar clientes")
    cliente = db.query(Cliente).filter_by(id=cliente_id).with_for_update().first()
    if cliente is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado")
    # Con el permiso, una trabajadora reasigna los clientes a los que ya tiene acceso.
    if usuario_actual.rol.codigo != "gerente" and not cliente.permite_acceso(usuario_actual):
        raise HTTPException(403, "No tienes acceso a este cliente")
    if equipo_responsable and nuevo_responsable_id is not None:
        raise HTTPException(400, "Selecciona una persona o Todo el equipo")
    if not equipo_responsable:
        responsable = db.query(Usuario).filter_by(id=nuevo_responsable_id).first()
        if responsable is None:
            raise HTTPException(404, "La persona responsable no existe")
        if not responsable.activo or responsable.rol.codigo not in ("gerente", "trabajador"):
            raise HTTPException(400, "Selecciona una persona activa que trabaje con clientes")

    responsable_anterior = cliente.usuario_responsable_id
    anterior = "Todo el equipo" if cliente.equipo_responsable else f"usuario {responsable_anterior}"
    cliente.equipo_responsable = equipo_responsable
    # Conserva la referencia interna para tareas y registros históricos existentes.
    if not equipo_responsable:
        cliente.usuario_responsable_id = nuevo_responsable_id
    nuevo = "Todo el equipo" if equipo_responsable else f"usuario {nuevo_responsable_id}"

    db.add(Auditoria(
        usuario_id=usuario_actual.id,
        accion="reasignar",
        tabla_afectada="clientes",
        registro_id=cliente.id,
        detalle=f"Responsable cambiado de {anterior} a {nuevo}",
    ))
    db.commit()

    return cliente


def compartir_todos(db: Session, usuario_actual: Usuario) -> dict:
    """Comparte los clientes activos actuales y audita el lote en una transacción."""
    if not puede(usuario_actual, "reasignar_clientes"):
        raise HTTPException(403, "Solo la gerente puede compartir clientes con todo el equipo")
    consulta = db.query(Cliente).filter(Cliente.activo.is_(True), Cliente.equipo_responsable.is_(False))
    # "Todos" de una trabajadora son los suyos.
    if usuario_actual.rol.codigo != "gerente":
        consulta = consulta.filter(Cliente.usuario_responsable_id == usuario_actual.id)
    clientes = consulta.order_by(Cliente.id).with_for_update().all()
    for cliente in clientes:
        cliente.equipo_responsable = True
        db.add(Auditoria(usuario_id=usuario_actual.id, accion="reasignar", tabla_afectada="clientes",
                         registro_id=cliente.id,
                         detalle=f"Responsable cambiado de usuario {cliente.usuario_responsable_id} a Todo el equipo (lote)"))
    db.commit()
    return {"actualizados": len(clientes)}
