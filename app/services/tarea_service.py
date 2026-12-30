import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.fechas import hoy_ecuador, validar_fecha_tarea
from app.core.permisos import puede
from app.models.auditoria import Auditoria
from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.categoria_tarea import CategoriaTarea
from app.models.cliente import Cliente
from app.models.cuenta_dinero import CuentaDinero
from app.models.historial_tarea import HistorialTarea
from app.models.notificacion import Notificacion
from app.models.movimiento_dinero import MovimientoDinero
from app.models.pago import Pago
from app.models.rol import Rol
from app.models.tarea import Tarea
from app.models.usuario import Usuario
from app.repositories import tarea_repository
from app.schemas.tarea import TareaChecklist, TareaCrear, TareaEditar
from app.schemas.pago import PagoCrear
from app.services import sri_service
from app.services.notificacion_service import crear_notificacion

# Clasificación que se le da a una tarea cuando quien la crea no elige una.
CLASIFICACION_POR_TIPO = {"declaracion": "tributario", "retiro": "bancario", "deposito": "bancario", "otro": "otro"}
# Tareas que son una operación en un banco: exigen banco y monto.
TIPOS_BANCARIOS = {"retiro", "deposito"}
ETIQUETA_TIPO_BANCARIO = {"retiro": "retiro", "deposito": "depósito"}

ETIQUETA_ESTADO = {
    "pendiente": "Pendiente",
    "en_proceso": "En proceso",
    "requisitos_listos": "Requisitos listos",
    "completada": "Completada",
    "cancelada": "Cancelada",
}
ETIQUETA_MEDIO = {"sri": "el SRI", "omega": "Omega", "otro": "otro medio"}
ETIQUETA_CAMPO = {
    "titulo": "título",
    "descripcion": "descripción",
    "fecha_vencimiento": "fecha de vencimiento",
    "categoria_id": "tarea frecuente",
    "clasificacion": "clasificación",
}


def _es_gerente(usuario: Usuario) -> bool:
    return usuario.rol.codigo == "gerente"


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _registrar_historial(db: Session, tarea_id: int, usuario_id: int, accion: str, detalle: str | None = None) -> None:
    """
    Solo agrega la fila a la sesión: quien llama la confirma junto con el
    cambio que registra (un único commit), así el historial y la tarea nunca
    quedan desincronizados.
    """
    db.add(HistorialTarea(tarea_id=tarea_id, usuario_id=usuario_id, accion=accion, detalle=detalle))


def _con_observacion(detalle: str, observacion: str | None) -> str:
    observacion = (observacion or "").strip()
    return f"{detalle}. Observación: {observacion}" if observacion else detalle


def _gerentes_activos(db: Session) -> list[Usuario]:
    return (
        db.query(Usuario)
        .join(Rol, Usuario.rol_id == Rol.id)
        .filter(Rol.codigo == "gerente", Usuario.activo == True)  # noqa: E712
        .all()
    )


def _notificar_gerentes(db: Session, tarea: Tarea, tipo: str, mensaje: str, excluir_id: int | None = None) -> None:
    for gerente in _gerentes_activos(db):
        if gerente.id != excluir_id:
            crear_notificacion(
                db,
                usuario_destino_id=gerente.id,
                tipo=tipo,
                referencia_id=tarea.id,
                referencia_tipo="tarea",
                mensaje=mensaje,
            )


def listar_trabajadores_activos(db: Session) -> list[Usuario]:
    """
    Candidatos para reasignar una tarea. Lo necesita también la trabajadora
    que quiere pasarle la suya a una compañera — y ella no puede consultar la
    lista completa de usuarios (eso es del Gerente y el Administrador), así
    que este listado expone solo id y nombre.
    """
    return (
        db.query(Usuario)
        .join(Rol, Usuario.rol_id == Rol.id)
        .filter(Rol.codigo == "trabajador", Usuario.activo == True)  # noqa: E712
        .order_by(Usuario.nombre)
        .all()
    )


def _trabajador_con_menos_carga(db: Session) -> Usuario | None:
    """
    De las trabajadoras activas, la que menos tareas abiertas tiene (ni
    completada ni cancelada); desempate por id para que el resultado sea
    estable. Se usa cuando el Calendario SRI genera una declaración sola y
    el responsable fijo del cliente ya no está activo — hay que repartirla
    igual, sin dejar el cliente sin nadie.
    """
    trabajadores = listar_trabajadores_activos(db)
    if not trabajadores:
        return None

    conteos = dict(
        db.query(Tarea.usuario_asignado_id, func.count(Tarea.id))
        .filter(
            Tarea.usuario_asignado_id.in_([t.id for t in trabajadores]),
            Tarea.estado.notin_(["completada", "cancelada"]),
        )
        .group_by(Tarea.usuario_asignado_id)
        .all()
    )
    return min(trabajadores, key=lambda t: (conteos.get(t.id, 0), t.id))


def listar_tareas_visibles(
    db: Session, usuario_actual: Usuario, estado: str | None = None, cliente_id: int | None = None
) -> list[Tarea]:
    """
    Gerente ve todas las tareas; Trabajador ve las suyas y las de IVA compartidas (un administrador
    nunca tiene tareas asignadas, así que naturalmente no ve ninguna).
    """
    if _es_gerente(usuario_actual):
        return tarea_repository.obtener_todas(db, estado, cliente_id)
    if usuario_actual.rol.codigo != "trabajador":
        return []
    return tarea_repository.obtener_por_asignado(db, usuario_actual.id, estado, cliente_id, incluir_equipo=True)


def listar_clientes_para_declaraciones(db: Session, usuario_actual: Usuario):
    if usuario_actual.rol.codigo not in ("gerente", "trabajador"):
        raise HTTPException(403, "Tu rol no trabaja con declaraciones")
    return db.query(Cliente.id, Cliente.nombre_cliente, Cliente.ruc_cedula).filter(
        Cliente.activo.is_(True)
    ).order_by(Cliente.nombre_cliente, Cliente.id).all()


def obtener_tarea_o_404(db: Session, tarea_id: int, usuario_actual: Usuario) -> Tarea:
    if usuario_actual.rol.codigo not in ("gerente", "trabajador"):
        raise HTTPException(403, "Tu rol no trabaja con tareas")
    tarea = tarea_repository.obtener_por_id(db, tarea_id)
    if tarea is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarea no encontrada")

    es_asignado = tarea.usuario_asignado_id == usuario_actual.id
    equipo = usuario_actual.rol.codigo == "trabajador" and tarea.tipo == "declaracion"
    if not _es_gerente(usuario_actual) and not es_asignado and not equipo:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No tienes acceso a esta tarea")
    return tarea


def obtener_tarea_financiera_o_404(db: Session, tarea_id: int, usuario_actual: Usuario) -> Tarea:
    """Preparar una declaración compartida no da acceso a sus cobros."""
    if usuario_actual.rol.codigo not in ("gerente", "trabajador"):
        raise HTTPException(403, "Tu rol no maneja dinero")
    tarea = tarea_repository.obtener_por_id(db, tarea_id, cargar_aportes=False)
    if tarea is None:
        raise HTTPException(404, "Tarea no encontrada")
    # Quien confirma pagos necesita ver el de cualquier tarea.
    if not puede(usuario_actual, "confirmar_pagos") and tarea.usuario_asignado_id != usuario_actual.id:
        raise HTTPException(403, "No tienes acceso a los pagos de esta tarea")
    return tarea


def resolver_asignado_declaracion(db: Session, cliente: Cliente, usuario_actual: Usuario) -> Usuario:
    responsable = cliente.responsable if cliente else None
    if responsable and responsable.activo and responsable.rol.codigo == "trabajador":
        return responsable
    if usuario_actual.activo and usuario_actual.rol.codigo == "trabajador":
        return usuario_actual
    asignado = _trabajador_con_menos_carga(db)
    if asignado:
        return asignado
    # La referencia interna no debe impedir que la gerente prepare una
    # declaración cuando todavía no hay trabajadoras activas.
    if usuario_actual.activo and _es_gerente(usuario_actual):
        return usuario_actual
    raise HTTPException(400, "No hay una persona activa para registrar esta declaración")


def _validar_es_trabajador_activo(db: Session, usuario_id: int) -> Usuario:
    """
    Las tareas son trabajo operativo: solo se le pueden asignar a un
    Trabajador, nunca al Gerente ni al Administrador (el Gerente no es
    dueño de las tareas: interviene en ellas, por ejemplo declarando). Se usa
    tanto al crear una tarea a mano como al generarla desde un vencimiento del
    Calendario SRI o al reasignarla.
    """
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if usuario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="El usuario a asignar no existe")
    if usuario.rol.codigo != "trabajador":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Las tareas solo se pueden asignar a un Trabajador, no a un Gerente ni a un Administrador",
        )
    if not usuario.activo:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No puedes asignar una tarea a un usuario inactivo")
    return usuario


def _validar_categoria(db: Session, categoria_id: int | None) -> None:
    if categoria_id is None:
        return
    categoria = db.get(CategoriaTarea, categoria_id)
    if categoria is None or not categoria.activo:
        raise HTTPException(400, "La tarea frecuente elegida no existe o está desactivada")


def _validar_operacion_bancaria(db: Session, datos: TareaCrear) -> CuentaDinero | None:
    """
    Los retiros y depósitos son la "tarea frecuente estructurada" que pidió la
    empresa: no se pueden crear sin decir en qué banco y por cuánto. Los demás
    tipos no llevan esos datos.
    """
    if datos.tipo not in TIPOS_BANCARIOS:
        if datos.cuenta_id is not None or datos.monto_operacion is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El banco y el monto de la operación solo aplican a retiros y depósitos",
            )
        return None

    etiqueta = ETIQUETA_TIPO_BANCARIO[datos.tipo]
    if datos.cuenta_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Indica en qué banco se hace el {etiqueta}")
    if datos.monto_operacion is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Indica el monto del {etiqueta}")
    cuenta = db.query(CuentaDinero).filter(CuentaDinero.id == datos.cuenta_id).first()
    if cuenta is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="El banco elegido no existe")
    if cuenta.tipo != "banco":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Elige un banco (la Caja no es una cuenta bancaria)")
    if not cuenta.activa:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f'El banco "{cuenta.nombre}" está desactivado')
    return cuenta


def crear_tarea(db: Session, datos: TareaCrear, usuario_actual: Usuario) -> Tarea:
    """
    El Gerente crea tareas para cualquier trabajadora; una trabajadora solo
    para sí misma y solo sobre sus propios clientes (el mismo alcance que ya
    tiene para verlos). El Administrador no crea tareas. El cliente es
    opcional salvo en una declaración (ver más abajo).
    """
    rol = usuario_actual.rol.codigo
    if rol not in ("gerente", "trabajador"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tu rol no puede crear tareas")

    # Un retiro, un depósito u otra tarea sin cliente registrado (alguien que
    # llega a hacer una operación suelta) puede quedar sin cliente — una
    # declaración, no: siempre es de un cliente real.
    cliente = None
    if datos.cliente_id is None:
        if datos.tipo == "declaracion":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Las declaraciones necesitan un cliente")
    else:
        cliente = db.query(Cliente).filter(Cliente.id == datos.cliente_id).first()
        if cliente is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado")
        if not cliente.activo:
            raise HTTPException(400, "El cliente está inactivo")
        if rol == "trabajador" and datos.tipo != "declaracion" and not cliente.permite_acceso(usuario_actual):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Solo puedes crear tareas para tus propios clientes")

    vencimiento = None
    if datos.calendario_vencimiento_id is not None:
        vencimiento = db.get(CalendarioVencimientoSRI, datos.calendario_vencimiento_id)
        if vencimiento is None:
            raise HTTPException(404, "Vencimiento no encontrado")
        if datos.tipo != "declaracion" or cliente is None or vencimiento.cliente_id != cliente.id:
            raise HTTPException(400, "El vencimiento debe corresponder a una declaración del mismo cliente")

    # La fecha oficial del SRI se respeta aunque ya haya pasado (declaración atrasada).
    if vencimiento is None or datos.fecha_vencimiento != vencimiento.fecha_vencimiento:
        validar_fecha_tarea(datos.fecha_vencimiento)

    if rol == "trabajador" and datos.usuario_asignado_id not in (None, usuario_actual.id):
        raise HTTPException(403, "Solo puedes crear tareas para ti misma")
    if datos.tipo == "declaracion" and datos.usuario_asignado_id is None:
        asignado = resolver_asignado_declaracion(db, cliente, usuario_actual)
    elif rol == "gerente":
        if datos.usuario_asignado_id is None:
            raise HTTPException(400, "Indica a qué trabajador asignarle la tarea")
        asignado = _validar_es_trabajador_activo(db, datos.usuario_asignado_id)
    else:
        asignado = usuario_actual

    cuenta = _validar_operacion_bancaria(db, datos)
    _validar_categoria(db, datos.categoria_id)

    datos_dict = datos.model_dump()
    # En un retiro/depósito, el monto de la operación (cuenta.monto_operacion)
    # es la plata del cliente, no un cobro — pero sí puede haber un cobro
    # aparte por el servicio (ej. $0.50 por hacer el retiro), que si se
    # indica genera un Pago igual que en cualquier otra tarea.
    monto = datos_dict.pop("monto", None)
    if monto is not None:
        if rol != "gerente" and (
            asignado.id != usuario_actual.id or (cliente is not None and not cliente.permite_acceso(usuario_actual))
        ):
            raise HTTPException(403, "Puedes preparar la declaración compartida, pero no registrar cobros de otra responsable")
        try:
            monto = PagoCrear(monto=monto).monto
        except ValidationError:
            raise HTTPException(400, "El monto del cobro debe ser positivo, finito y tener como máximo dos decimales") from None
    datos_dict.pop("usuario_asignado_id")
    clasificacion = datos_dict.pop("clasificacion") or CLASIFICACION_POR_TIPO.get(datos.tipo, "otro")

    if vencimiento is not None:
        # Comparte el bloqueo del cliente con la creación desde Calendario y el job.
        db.query(Cliente.id).filter_by(id=cliente.id).with_for_update().one()
        existente = db.query(Tarea).filter_by(calendario_vencimiento_id=vencimiento.id).first()
        if existente:
            if existente.tipo != "declaracion" or existente.cliente_id != cliente.id:
                raise HTTPException(409, "La tarea vinculada no corresponde a este vencimiento")
            return obtener_tarea_o_404(db, existente.id, usuario_actual)

    # Lo que una trabajadora escribe para sí misma (retiro, depósito o
    # cualquier otra tarea) es trabajo que ya hizo, no un pendiente a futuro —
    # a diferencia de lo que le asigna el Gerente. Las declaraciones quedan
    # fuera: tienen su propio flujo (requisitos -> declarada, solo el
    # Gerente) y no se pueden completar de un solo paso.
    es_propia = asignado.id == usuario_actual.id
    ya_completada = es_propia and datos.tipo != "declaracion"

    tarea = Tarea(
        **datos_dict,
        clasificacion=clasificacion,
        usuario_asignado_id=asignado.id,
        asignado_por_id=usuario_actual.id,
        estado="completada" if ya_completada else "pendiente",
        fecha_completado=_ahora() if ya_completada else None,
    )
    db.add(tarea)
    db.flush()  # para tener tarea.id antes de colgarle el pago y el historial

    caja = None
    if ya_completada and (monto is not None or cuenta is not None):
        caja = db.query(CuentaDinero).filter(CuentaDinero.tipo == "caja").first()

    if monto is not None:
        pago = Pago(tarea_id=tarea.id, monto=monto, estado="pendiente")
        db.add(pago)
        if ya_completada:
            # Lo que cobra por su cuenta ya lo cobró en el momento (ej. $0.50
            # por hacer el retiro): no tiene sentido dejarlo pendiente
            # esperando un "registrar dinero recibido" aparte. Va directo a
            # la Caja, como el efectivo que acaba de recibir.
            db.flush()  # para tener pago.id
            if caja is not None:
                db.add(MovimientoDinero(
                    cuenta_id=caja.id,
                    tipo="ingreso",
                    concepto="cobro",
                    monto=monto,
                    fecha=hoy_ecuador(),
                    responsable_id=usuario_actual.id,
                    registrado_por_id=usuario_actual.id,
                    cliente_id=tarea.cliente_id,
                    tarea_id=tarea.id,
                    pago_id=pago.id,
                    observacion="Cobro del servicio, recibido al momento.",
                ))
            # El nombre histórico de la opción se conserva por compatibilidad:
            # define si el cobro de una tarea propia espera confirmación de
            # la gerente. Adjuntar comprobante siempre es opcional.
            requiere_confirmacion = tarea.categoria.requiere_comprobante if tarea.categoria else True
            if not requiere_confirmacion:
                pago.estado = "pagado"
                pago.marcado_por_id = usuario_actual.id
                pago.fecha_pago = _ahora()

    if cuenta is not None and ya_completada and caja is not None:
        # Sin tarea frecuente, por defecto SÍ hace falta confirmar el
        # movimiento a mano (el valor más seguro) — solo se salta si la
        # plantilla elegida lo permite.
        requiere_confirmar = tarea.categoria.requiere_confirmar_movimiento if tarea.categoria else True
        if not requiere_confirmar:
            origen, destino = (caja, cuenta) if datos.tipo == "retiro" else (cuenta, caja)
            grupo = str(uuid.uuid4())
            comunes = dict(
                concepto=datos.tipo,  # "retiro" | "deposito", igual que ya nombra dinero_service
                monto=datos.monto_operacion,
                fecha=hoy_ecuador(),
                responsable_id=usuario_actual.id,
                registrado_por_id=usuario_actual.id,
                cliente_id=tarea.cliente_id,
                tarea_id=tarea.id,
                grupo_transferencia=grupo,
                observacion="Movimiento bancario de la operación, registrado al momento.",
            )
            db.add(MovimientoDinero(cuenta_id=origen.id, tipo="egreso", **comunes))
            db.add(MovimientoDinero(cuenta_id=destino.id, tipo="ingreso", **comunes))

    detalle_creacion = (
        f"Creada por {usuario_actual.nombre} para sí misma"
        if es_propia
        else f"Creada por {usuario_actual.nombre} y asignada a {asignado.nombre}"
    )
    if cuenta is not None:
        detalle_creacion += f" ({ETIQUETA_TIPO_BANCARIO[datos.tipo]} de ${datos.monto_operacion} en {cuenta.nombre})"
    if ya_completada:
        detalle_creacion += " — ya completada"
    _registrar_historial(db, tarea.id, usuario_actual.id, "creada", detalle_creacion)
    db.commit()
    db.refresh(tarea)

    if not es_propia:
        crear_notificacion(
            db,
            usuario_destino_id=tarea.usuario_asignado_id,
            tipo="tarea_asignada",
            referencia_id=tarea.id,
            referencia_tipo="tarea",
            mensaje=f'Se te asignó la tarea "{tarea.titulo}"',
        )
    return tarea


def editar_tarea(db: Session, tarea_id: int, datos: TareaEditar, usuario_actual: Usuario) -> Tarea:
    """
    El Gerente edita cualquier tarea; una trabajadora solo las que ella misma
    se creó (una tarea que le asignó el Gerente no la puede reescribir).
    """
    tarea = obtener_tarea_o_404(db, tarea_id, usuario_actual)
    es_propia = tarea.asignado_por_id == usuario_actual.id and tarea.usuario_asignado_id == usuario_actual.id
    if not _es_gerente(usuario_actual) and not es_propia:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo el Gerente, o quien se creó la tarea a sí misma, puede editarla",
        )

    modificados = []
    for campo, valor in datos.model_dump(exclude_unset=True).items():
        if getattr(tarea, campo) != valor:
            if campo == "fecha_vencimiento":
                validar_fecha_tarea(valor)
            elif campo == "categoria_id":
                _validar_categoria(db, valor)
            setattr(tarea, campo, valor)
            modificados.append(ETIQUETA_CAMPO.get(campo, campo))

    if modificados:
        _registrar_historial(db, tarea.id, usuario_actual.id, "editada", f"Se modificó: {', '.join(modificados)}")
    return tarea_repository.guardar(db, tarea)


def actualizar_checklist_declaracion(db: Session, tarea_id: int, datos: TareaChecklist, usuario_actual: Usuario) -> Tarea:
    """
    Los 4 pasos de la declaración de IVA (compras subidas, facturas
    descargadas, ventas registradas, retenciones), en texto libre — lo mismo
    que las trabajadoras llevaban en el Excel de la oficina.

    Todo el equipo puede continuar la preparación. Cada cambio conserva
    su autora y los textos anterior/nuevo en el historial.
    """
    tarea = obtener_tarea_o_404(db, tarea_id, usuario_actual)
    if tarea.tipo != "declaracion":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El checklist de declaración solo aplica a tareas de tipo declaración",
        )
    if tarea.declarado:
        raise HTTPException(409, "La declaración ya fue presentada. La gerente debe reabrirla antes de modificar su preparación")
    cambios = []
    for campo, valor in datos.model_dump(exclude_unset=True).items():
        anterior = getattr(tarea, campo)
        if anterior != valor:
            setattr(tarea, campo, valor)
            cambios.append(f"{campo}: {anterior or 'Sin registrar'} → {valor or 'Sin registrar'}")
    if cambios:
        _registrar_historial(db, tarea.id, usuario_actual.id, "checklist", "; ".join(cambios))
    return tarea_repository.guardar(db, tarea)


ESTADOS_VALIDOS_TABLERO = {"pendiente", "en_proceso", "requisitos_listos", "completada"}


def cambiar_estado(
    db: Session, tarea_id: int, nuevo_estado: str, usuario_actual: Usuario, observacion: str | None = None
) -> Tarea:
    """
    Mueve una tarea entre las columnas del tablero Kanban (y también
    completar_tarea, como caso particular). "cancelada" queda fuera a
    propósito: no hay todavía un flujo de cancelación con motivo.

    Las declaraciones tienen su propio flujo: "requisitos listos" lo marca
    quien la trabaja y "completada" solo lo puede hacer el Gerente,
    declarándola (ver marcar_requisitos_listos y declarar_tarea).
    """
    if nuevo_estado not in ESTADOS_VALIDOS_TABLERO:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Estado inválido")

    tarea = obtener_tarea_o_404(db, tarea_id, usuario_actual)
    if tarea.estado == nuevo_estado:
        return tarea

    if nuevo_estado == "requisitos_listos":
        return marcar_requisitos_listos(db, tarea_id, usuario_actual, observacion)

    es_declaracion = tarea.tipo == "declaracion"
    if nuevo_estado == "completada" and es_declaracion:
        return declarar_tarea(db, tarea_id, usuario_actual, None, observacion)
    if tarea.estado == "completada" and es_declaracion and not puede(usuario_actual, "declarar"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo el Gerente puede reabrir una declaración que ya fue presentada",
        )

    anterior = tarea.estado
    tarea.estado = nuevo_estado
    if nuevo_estado == "completada":
        tarea.fecha_completado = _ahora()
    else:
        tarea.fecha_completado = None  # se está reabriendo, ya no aplica la fecha de cierre anterior
        tarea.declarado_en = None
        tarea.declarado_por_id = None
        tarea.medio_declaracion = None
    if nuevo_estado in ("pendiente", "en_proceso"):
        tarea.requisitos_completos_en = None
        tarea.requisitos_completos_por_id = None

    _registrar_historial(
        db,
        tarea.id,
        usuario_actual.id,
        "estado",
        _con_observacion(
            f"{ETIQUETA_ESTADO.get(anterior, anterior)} → {ETIQUETA_ESTADO.get(nuevo_estado, nuevo_estado)}", observacion
        ),
    )
    tarea = tarea_repository.guardar(db, tarea)

    if nuevo_estado == "completada" and anterior != "completada" and tarea.asignado_por_id != usuario_actual.id:
        crear_notificacion(
            db,
            usuario_destino_id=tarea.asignado_por_id,
            tipo="tarea_completada",
            referencia_id=tarea.id,
            referencia_tipo="tarea",
            mensaje=f'{usuario_actual.nombre} completó la tarea "{tarea.titulo}"',
        )
    return tarea


def completar_tarea(db: Session, tarea_id: int, usuario_actual: Usuario, observacion: str | None = None) -> Tarea:
    return cambiar_estado(db, tarea_id, "completada", usuario_actual, observacion)


def marcar_requisitos_listos(
    db: Session, tarea_id: int, usuario_actual: Usuario, observacion: str | None = None
) -> Tarea:
    """
    Paso de la trabajadora en una declaración: ya reunió todo lo necesario y
    queda esperando a que el Gerente la presente.
    """
    tarea = obtener_tarea_o_404(db, tarea_id, usuario_actual)
    if tarea.tipo != "declaracion":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Los requisitos solo aplican a las declaraciones")
    if tarea.estado == "completada":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esta declaración ya fue presentada")
    vencimiento = tarea.calendario_vencimiento
    if vencimiento and vencimiento.tipo_declaracion in ("iva_mensual", "iva_semestral"):
        # El detalle y el tablero deben comprobar la misma preparación que
        # Control de avances, incluyendo los seis meses de un semestre.
        from app.services import avance_service
        avance_service.enviar_revision(db, usuario_actual, tarea.cliente_id,
            vencimiento.periodo_anio, vencimiento.periodo_mes)
        db.refresh(tarea)
        return tarea
    if tarea.estado == "requisitos_listos":
        return tarea

    tarea.estado = "requisitos_listos"
    tarea.requisitos_completos_en = _ahora()
    tarea.requisitos_completos_por_id = usuario_actual.id
    _registrar_historial(
        db, tarea.id, usuario_actual.id, "requisitos_listos", _con_observacion("Requisitos completos", observacion)
    )
    tarea = tarea_repository.guardar(db, tarea)

    _notificar_gerentes(
        db,
        tarea,
        "requisitos_listos",
        f'{usuario_actual.nombre} dejó listos los requisitos de "{tarea.titulo}" ({tarea.cliente_nombre}): ya se puede declarar',
        excluir_id=usuario_actual.id,
    )
    return tarea


def declarar_tarea(
    db: Session, tarea_id: int, usuario_actual: Usuario, medio: str | None, observacion: str | None = None
) -> Tarea:
    """
    Solo el Gerente presenta la declaración. Al hacerlo la tarea queda
    completada y marcada como declarada, con quién, cuándo y dónde (SRI u
    Omega — si no se indica, el que tenga configurado el cliente).
    """
    if not puede(usuario_actual, "declarar"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo el Gerente puede declarar. Marca los requisitos como listos y él la presentará",
        )
    tarea = obtener_tarea_o_404(db, tarea_id, usuario_actual)
    if tarea.tipo != "declaracion":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Solo las tareas de tipo declaración se declaran")
    if tarea.declarado:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esta declaración ya fue presentada")

    medio_final = medio or (tarea.cliente.medio_declaracion if tarea.cliente else None) or "sri"
    ahora = _ahora()
    tarea.estado = "completada"
    tarea.fecha_completado = ahora
    tarea.declarado_en = ahora
    tarea.declarado_por_id = usuario_actual.id
    tarea.medio_declaracion = medio_final
    _registrar_historial(
        db,
        tarea.id,
        usuario_actual.id,
        "declarada",
        _con_observacion(f"Declarada por {usuario_actual.nombre} en {ETIQUETA_MEDIO.get(medio_final, medio_final)}", observacion),
    )
    tarea = tarea_repository.guardar(db, tarea)

    crear_notificacion(
        db,
        usuario_destino_id=tarea.usuario_asignado_id,
        tipo="tarea_declarada",
        referencia_id=tarea.id,
        referencia_tipo="tarea",
        mensaje=f'{usuario_actual.nombre} declaró "{tarea.titulo}" ({tarea.cliente_nombre}) en {ETIQUETA_MEDIO.get(medio_final, medio_final)}',
    )
    return tarea


def reasignar_tarea(db: Session, tarea_id: int, nuevo_usuario_id: int, motivo: str, usuario_actual: Usuario) -> Tarea:
    """
    Pasa la tarea a otra trabajadora. La puede hacer el Gerente con cualquier
    tarea, o la trabajadora que la tiene cuando no la puede terminar. El
    motivo es obligatorio y queda en el historial.
    """
    tarea = obtener_tarea_o_404(db, tarea_id, usuario_actual)  # gerente o quien la tiene asignada
    if not _es_gerente(usuario_actual) and tarea.usuario_asignado_id != usuario_actual.id:
        raise HTTPException(403, "Solo la persona asignada o el gerente pueden reasignar la tarea")
    if tarea.estado == "completada":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No se puede reasignar una tarea ya completada")
    if nuevo_usuario_id == tarea.usuario_asignado_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La tarea ya está asignada a esa persona")

    nuevo = _validar_es_trabajador_activo(db, nuevo_usuario_id)
    anterior = tarea.usuario_asignado
    tarea.usuario_asignado_id = nuevo.id
    _registrar_historial(
        db,
        tarea.id,
        usuario_actual.id,
        "reasignada",
        f"De {anterior.nombre} a {nuevo.nombre}. Motivo: {motivo.strip()}",
    )
    tarea = tarea_repository.guardar(db, tarea)

    quien_lo_hizo_es_gerente = _es_gerente(usuario_actual)
    crear_notificacion(
        db,
        usuario_destino_id=nuevo.id,
        tipo="tarea_reasignada",
        referencia_id=tarea.id,
        referencia_tipo="tarea",
        mensaje=(
            f'Se te reasignó la tarea "{tarea.titulo}"'
            if quien_lo_hizo_es_gerente
            else f'{usuario_actual.nombre} te pasó la tarea "{tarea.titulo}": {motivo.strip()}'
        ),
    )
    if quien_lo_hizo_es_gerente:
        if anterior.id != usuario_actual.id:
            crear_notificacion(
                db,
                usuario_destino_id=anterior.id,
                tipo="tarea_reasignada",
                referencia_id=tarea.id,
                referencia_tipo="tarea",
                mensaje=f'La tarea "{tarea.titulo}" pasó a {nuevo.nombre}',
            )
    else:
        _notificar_gerentes(
            db,
            tarea,
            "tarea_reasignada",
            f'{usuario_actual.nombre} pasó la tarea "{tarea.titulo}" a {nuevo.nombre}: {motivo.strip()}',
            excluir_id=usuario_actual.id,
        )
    return tarea


def obtener_historial(db: Session, tarea_id: int, usuario_actual: Usuario) -> list[HistorialTarea]:
    tarea = obtener_tarea_o_404(db, tarea_id, usuario_actual)  # valida acceso
    return list(tarea.historial)


def _crear_tarea_de_vencimiento(
    db: Session,
    vencimiento: CalendarioVencimientoSRI,
    cliente: Cliente,
    asignado: Usuario,
    actor_id: int,
    detalle_historial: str,
    confirmar: bool = True,
) -> Tarea:
    """
    La construcción de la tarea en sí, compartida por el camino manual
    (Gerente hace clic en el Calendario) y el automático (el job diario).
    No valida nada — eso ya lo hizo quien llama — solo crea, deja historial
    y notifica a quien le tocó.
    """
    db.query(Cliente.id).filter_by(id=cliente.id).with_for_update().one()
    existente = db.query(Tarea).filter_by(calendario_vencimiento_id=vencimiento.id).first()
    if existente is not None:
        if existente.tipo != "declaracion" or existente.cliente_id != cliente.id:
            raise HTTPException(409, "La tarea vinculada no corresponde a este vencimiento")
        return existente
    titulo = sri_service.describir_periodo(vencimiento.tipo_declaracion, vencimiento.periodo_anio, vencimiento.periodo_mes)

    tarea = Tarea(
        cliente_id=cliente.id,
        usuario_asignado_id=asignado.id,
        asignado_por_id=actor_id,
        calendario_vencimiento_id=vencimiento.id,
        titulo=f"Declaración {titulo}",
        fecha_vencimiento=vencimiento.fecha_vencimiento,
        tipo="declaracion",
        clasificacion="tributario",
    )
    db.add(tarea)
    db.flush()
    _registrar_historial(db, tarea.id, actor_id, "creada", detalle_historial)
    db.add(Notificacion(
        usuario_destino_id=asignado.id, tipo="tarea_asignada",
        referencia_id=tarea.id, referencia_tipo="tarea",
        mensaje=f'Se te asignó la tarea "{tarea.titulo}"',
    ))
    if confirmar:
        db.commit()
        db.refresh(tarea)
    return tarea


def crear_tarea_desde_vencimiento(
    db: Session, vencimiento_id: int, usuario_actual: Usuario, usuario_asignado_id: int | None = None
) -> Tarea:
    """
    Convierte un vencimiento del Calendario SRI en una tarea real, para que
    el trabajador la vea en su lista y tenga dónde dejar evidencia de que la
    hizo (comentarios, documentos, marcar los requisitos). Solo el Gerente
    puede llegar aquí (se valida en el router).

    Es idempotente: si ya existe una tarea para este vencimiento, se
    devuelve esa en vez de crear una duplicada — así el botón "Crear tarea"
    del Calendario SRI se puede volver a presionar sin problema. En la
    práctica, el job diario (generar_tareas_automaticas_de_vencimientos) ya
    las crea solo; esto queda como adelanto manual para cuando el Gerente
    no quiere esperar al colchón de días configurado.
    """
    if usuario_actual.rol.codigo not in ("gerente", "trabajador"):
        raise HTTPException(403, "Tu rol no trabaja con declaraciones")
    vencimiento = db.query(CalendarioVencimientoSRI).filter(CalendarioVencimientoSRI.id == vencimiento_id).first()
    if vencimiento is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vencimiento no encontrado")

    if vencimiento.tarea is not None:
        existente = obtener_tarea_o_404(db, vencimiento.tarea.id, usuario_actual)
        if existente.tipo != "declaracion" or existente.cliente_id != vencimiento.cliente_id:
            raise HTTPException(409, "La tarea vinculada no corresponde a este vencimiento")
        return existente

    cliente = vencimiento.cliente
    if cliente is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="El cliente de este vencimiento ya no existe")
    if not cliente.activo:
        raise HTTPException(400, "El cliente está inactivo")

    if usuario_asignado_id is not None:
        if not _es_gerente(usuario_actual) and usuario_asignado_id != usuario_actual.id:
            raise HTTPException(403, "Solo la gerente puede elegir otra referencia de asignación")
        asignado = _validar_es_trabajador_activo(db, usuario_asignado_id)
    else:
        asignado = resolver_asignado_declaracion(db, cliente, usuario_actual)

    return _crear_tarea_de_vencimiento(
        db,
        vencimiento,
        cliente,
        asignado,
        usuario_actual.id,
        f"Creada desde el Calendario SRI por {usuario_actual.nombre} y asignada a {asignado.nombre}",
    )


def generar_tareas_automaticas_de_vencimientos(db: Session, dias_anticipacion: int) -> list[Tarea]:
    """
    Lo mismo que crear_tarea_desde_vencimiento, pero para TODOS los
    vencimientos próximos de una vez, sin que el Gerente tenga que entrar al
    Calendario — pensado para correr una vez al día desde
    app/jobs/vencimientos_sri_job.py, con el mismo colchón de días que ya
    usa el Gerente para las alertas (Configuración > días de aviso).

    Se asigna al responsable fijo del cliente si sigue siendo un trabajador
    activo; si ya no lo es (de baja, reasignado a Gerente, etc.), se le pasa
    a quien de las trabajadoras activas tenga menos tareas abiertas, para no
    dejar al cliente sin nadie atendiéndolo un día entero.

    Es idempotente por el mismo motivo que la versión manual: un vencimiento
    con tarea ya enganchada (vencimiento.tarea is not None) se salta.
    """
    gerentes = _gerentes_activos(db)
    if not gerentes:
        return []  # no debería pasar nunca, pero sin un actor no hay a nombre de quién crearlas
    actor = gerentes[0]

    hoy = date.today()
    limite = hoy + timedelta(days=dias_anticipacion)
    from app.services import calendario_service
    # Recuperar también un día de atención que ya pasó mientras la obligación
    # siga vigente; puede haberse adelantado después de la ejecución anterior.
    proximos = calendario_service.listar_vencimientos(db, actor, hasta=limite)

    creadas = []
    for vencimiento in proximos:
        if vencimiento.fecha_vencimiento < hoy or vencimiento.tarea is not None:
            continue

        cliente = vencimiento.cliente
        if cliente is None or not cliente.activo:
            continue

        responsable = db.query(Usuario).filter(Usuario.id == cliente.usuario_responsable_id).first()
        responsable_activo = responsable is not None and responsable.rol.codigo == "trabajador" and responsable.activo

        if responsable_activo:
            asignado = responsable
            detalle = f"Creada automáticamente desde el Calendario SRI, asignada a {asignado.nombre} (responsable del cliente)."
        else:
            asignado = resolver_asignado_declaracion(db, cliente, actor)
            detalle = (
                "Creada automáticamente desde el Calendario SRI. El responsable del cliente ya no está activo, "
                f"así que se asignó a {asignado.nombre} (quien menos tareas abiertas tenía)."
            )

        creadas.append(_crear_tarea_de_vencimiento(db, vencimiento, cliente, asignado, actor.id, detalle))

    return creadas


def eliminar_tarea(db: Session, tarea_id: int, usuario_actual: Usuario) -> None:
    """Solo el Gerente puede llegar aquí (se valida en el router)."""
    if not puede(usuario_actual, "eliminar_tareas"):
        raise HTTPException(403, "Solo la gerente puede eliminar tareas")
    # Con el permiso, una trabajadora elimina solo las tareas que ya puede ver.
    if not _es_gerente(usuario_actual):
        obtener_tarea_o_404(db, tarea_id, usuario_actual)
    tarea = tarea_repository.obtener_por_id(db, tarea_id)
    if tarea is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarea no encontrada")

    if tarea.declarado:
        raise HTTPException(409, "Una declaración presentada se conserva en el historial y no se puede eliminar")

    # El dinero que se movió por esta tarea es parte del libro: no puede quedar
    # apuntando a una tarea que ya no existe (ni siquiera si el movimiento se anuló).
    tiene_dinero = (
        db.query(MovimientoDinero.id)
        .outerjoin(Pago, MovimientoDinero.pago_id == Pago.id)
        .filter(or_(MovimientoDinero.tarea_id == tarea_id, Pago.tarea_id == tarea_id))
        .first()
    )
    if tiene_dinero is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Esta tarea tiene movimientos de dinero registrados y no se puede eliminar",
        )

    db.add(Auditoria(
        usuario_id=usuario_actual.id,
        accion="eliminar",
        tabla_afectada="tareas",
        registro_id=tarea.id,
        detalle=f'Se eliminó la tarea "{tarea.titulo}"',
    ))
    tarea_repository.eliminar(db, tarea)
