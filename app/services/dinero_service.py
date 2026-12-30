import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import case, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.fechas import hoy_ecuador, validar_fecha_dinero, validar_rango
from app.core.permisos import puede
from app.models.auditoria import Auditoria
from app.models.cliente import Cliente
from app.models.cuenta_dinero import CuentaDinero
from app.models.movimiento_dinero import MovimientoDinero
from app.models.pago import Pago
from app.models.tarea import Tarea
from app.models.usuario import Usuario
from app.schemas.dinero import (
    CuentaCrear,
    CuentaEditar,
    CuentaRespuesta,
    MovimientoCrear,
    TransferenciaCrear,
)
from app.services.tarea_service import obtener_tarea_financiera_o_404

# Qué conceptos tiene sentido para un movimiento suelto. Un depósito o un retiro
# nunca es suelto: siempre mueve dinero entre la Caja y un banco, así que se anota
# como transferencia y el sistema le pone el nombre según el sentido.
CONCEPTOS_POR_TIPO = {
    "ingreso": {"cobro", "otro"},
    "egreso": {"gasto", "otro"},
}

LIMITE_MAXIMO_MOVIMIENTOS = 2000


def _es_gerente(usuario: Usuario) -> bool:
    return usuario.rol.codigo == "gerente"


def _ve_saldos(usuario: Usuario) -> bool:
    return puede(usuario, "cuadre") or puede(usuario, "cuentas")


def exigir_maneja_dinero(usuario: Usuario) -> None:
    """El dinero lo manejan el Gerente y las trabajadoras; el Administrador no."""
    if usuario.rol.codigo not in ("gerente", "trabajador"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tu rol no maneja dinero")


# --- Cuentas ---------------------------------------------------------------


def _saldos_por_cuenta(db: Session) -> dict[int, Decimal]:
    """Ingresos menos egresos NO anulados de cada cuenta (sin el saldo inicial)."""
    neto = func.sum(case((MovimientoDinero.tipo == "ingreso", MovimientoDinero.monto), else_=-MovimientoDinero.monto))
    filas = (
        db.query(MovimientoDinero.cuenta_id, neto)
        .filter(MovimientoDinero.anulado == False)  # noqa: E712
        .group_by(MovimientoDinero.cuenta_id)
        .all()
    )
    return {cuenta_id: Decimal(str(total)) for cuenta_id, total in filas}


def _cuenta_respuesta(cuenta: CuentaDinero, movido: Decimal, ver_saldos: bool) -> CuentaRespuesta:
    respuesta = CuentaRespuesta.model_validate(cuenta)
    if ver_saldos:
        inicial = Decimal(str(cuenta.saldo_inicial or 0))
        respuesta.saldo_inicial = inicial
        respuesta.saldo = inicial + movido
    else:
        # model_validate ya copió el saldo inicial del ORM: quien no es Gerente no lo ve.
        respuesta.saldo_inicial = None
        respuesta.saldo = None
    return respuesta


def listar_cuentas(db: Session, usuario_actual: Usuario, solo_activas: bool = False) -> list[CuentaRespuesta]:
    exigir_maneja_dinero(usuario_actual)
    query = db.query(CuentaDinero)
    if solo_activas:
        query = query.filter(CuentaDinero.activa == True)  # noqa: E712
    # La Caja primero, luego los bancos por nombre.
    cuentas = query.order_by(case((CuentaDinero.tipo == "caja", 0), else_=1), CuentaDinero.nombre).all()
    ver_saldos = _ve_saldos(usuario_actual)
    saldos = _saldos_por_cuenta(db) if ver_saldos else {}
    return [_cuenta_respuesta(c, saldos.get(c.id, Decimal("0")), ver_saldos) for c in cuentas]


def _cuenta_o_404(db: Session, cuenta_id: int) -> CuentaDinero:
    cuenta = db.query(CuentaDinero).filter(CuentaDinero.id == cuenta_id).first()
    if cuenta is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cuenta no encontrada")
    return cuenta


def _cuenta_activa_o_400(db: Session, cuenta_id: int) -> CuentaDinero:
    cuenta = _cuenta_o_404(db, cuenta_id)
    if not cuenta.activa:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f'La cuenta "{cuenta.nombre}" está desactivada')
    return cuenta


def _validar_saldo_inicial(tipo: str, saldo_inicial: Decimal | None) -> None:
    # Un banco puede estar sobregirado; en la caja solo hay efectivo.
    if tipo == "caja" and saldo_inicial is not None and saldo_inicial < 0:
        raise HTTPException(400, "El saldo inicial de la caja no puede ser negativo")


def crear_cuenta(db: Session, datos: CuentaCrear, usuario_actual: Usuario) -> CuentaRespuesta:
    """Solo el Gerente (se valida en el router)."""
    _validar_saldo_inicial(datos.tipo, datos.saldo_inicial)
    cuenta = CuentaDinero(**datos.model_dump())
    db.add(cuenta)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Ya existe una cuenta con ese nombre")
    db.refresh(cuenta)

    db.add(Auditoria(
        usuario_id=usuario_actual.id, accion="crear", tabla_afectada="cuentas_dinero",
        registro_id=cuenta.id, detalle=f'Se creó la cuenta "{cuenta.nombre}" ({cuenta.tipo})',
    ))
    db.commit()
    return _cuenta_respuesta(cuenta, Decimal("0"), True)


def editar_cuenta(db: Session, cuenta_id: int, datos: CuentaEditar, usuario_actual: Usuario) -> CuentaRespuesta:
    """
    Solo el Gerente (se valida en el router). No se borran cuentas: los
    movimientos apuntan a ellas, así que se desactivan.
    """
    cuenta = _cuenta_o_404(db, cuenta_id)
    cambios = datos.model_dump(exclude_unset=True)
    if cambios.get("saldo_inicial") != cuenta.saldo_inicial:  # una cuenta antigua debe poder editarse
        _validar_saldo_inicial(cuenta.tipo, cambios.get("saldo_inicial"))
    for campo, valor in cambios.items():
        if valor is None and campo in ("nombre", "saldo_inicial", "activa"):
            continue  # no se pueden dejar en blanco
        setattr(cuenta, campo, valor)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Ya existe una cuenta con ese nombre")
    db.refresh(cuenta)

    db.add(Auditoria(
        usuario_id=usuario_actual.id, accion="editar", tabla_afectada="cuentas_dinero",
        registro_id=cuenta.id,
        detalle=f'Se editó la cuenta "{cuenta.nombre}" ({", ".join(cambios) or "sin cambios"})',
    ))
    db.commit()
    return _cuenta_respuesta(cuenta, _saldos_por_cuenta(db).get(cuenta.id, Decimal("0")), True)


# --- Movimientos -----------------------------------------------------------


def _resolver_responsable(db: Session, responsable_id: int | None, usuario_actual: Usuario) -> Usuario:
    """Quién maneja el dinero: la trabajadora siempre es ella; el Gerente puede anotar a nombre de otra persona."""
    if not _es_gerente(usuario_actual):
        if responsable_id not in (None, usuario_actual.id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Solo puedes registrar movimientos a tu nombre"
            )
        return usuario_actual

    if responsable_id is None or responsable_id == usuario_actual.id:
        return usuario_actual
    responsable = db.query(Usuario).filter(Usuario.id == responsable_id).first()
    if responsable is None or not responsable.activo or responsable.rol.codigo not in ("gerente", "trabajador"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El responsable debe ser un usuario activo que maneje dinero")
    return responsable


def _resolver_vinculos(
    db: Session, usuario_actual: Usuario, cliente_id: int | None, tarea_id: int | None, pago_id: int | None
) -> tuple[int | None, int | None, int | None]:
    """
    Un movimiento puede colgar de un pago, una tarea o solo un cliente; lo más
    específico manda y completa lo demás (un pago pertenece a una tarea, una
    tarea a un cliente), y se valida que quien lo anota tenga acceso.
    """
    if pago_id is not None:
        pago = db.query(Pago).filter(Pago.id == pago_id).first()
        if pago is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pago no encontrado")
        if tarea_id not in (None, pago.tarea_id):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El pago no pertenece a esa tarea")
        tarea_id = pago.tarea_id

    if tarea_id is not None:
        tarea: Tarea = obtener_tarea_financiera_o_404(db, tarea_id, usuario_actual)
        if cliente_id not in (None, tarea.cliente_id):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La tarea no es de ese cliente")
        return tarea.cliente_id, tarea.id, pago_id

    if cliente_id is not None:
        cliente = db.query(Cliente).filter(Cliente.id == cliente_id).first()
        if cliente is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado")
        if not cliente.permite_acceso(usuario_actual):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Ese cliente no es tuyo")
    return cliente_id, None, None


def registrar_movimiento(db: Session, datos: MovimientoCrear, usuario_actual: Usuario) -> MovimientoDinero:
    exigir_maneja_dinero(usuario_actual)
    validar_fecha_dinero(datos.fecha)
    if datos.concepto not in CONCEPTOS_POR_TIPO[datos.tipo]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f'Un {datos.tipo} no puede tener el concepto "{datos.concepto}"',
        )
    cuenta = _cuenta_activa_o_400(db, datos.cuenta_id)
    responsable = _resolver_responsable(db, datos.responsable_id, usuario_actual)
    cliente_id, tarea_id, pago_id = _resolver_vinculos(db, usuario_actual, datos.cliente_id, datos.tarea_id, datos.pago_id)

    if pago_id is not None and datos.concepto == "cobro":
        # Serializa los cobros del mismo pago antes de consultar el saldo.
        # Dos peticiones simultáneas no pueden consumir el mismo pendiente.
        pago = db.query(Pago).filter(Pago.id == pago_id).with_for_update().populate_existing().one()
        recibido = db.query(func.coalesce(func.sum(MovimientoDinero.monto), 0)).filter(
            MovimientoDinero.pago_id == pago_id,
            MovimientoDinero.concepto == "cobro",
            MovimientoDinero.anulado.is_(False),
        ).scalar()
        pendiente = pago.monto - Decimal(str(recibido))
        if pendiente <= 0:
            raise HTTPException(409, "Este pago ya tiene todo el dinero recibido registrado")
        if datos.monto > pendiente:
            raise HTTPException(409, f"El importe supera el saldo pendiente de ${pendiente:.2f}")

    movimiento = MovimientoDinero(
        cuenta_id=cuenta.id,
        tipo=datos.tipo,
        concepto=datos.concepto,
        monto=datos.monto,
        fecha=datos.fecha or hoy_ecuador(),
        responsable_id=responsable.id,
        registrado_por_id=usuario_actual.id,
        cliente_id=cliente_id,
        tarea_id=tarea_id,
        pago_id=pago_id,
        observacion=(datos.observacion or "").strip() or None,
    )
    db.add(movimiento)
    db.commit()
    db.refresh(movimiento)
    return movimiento


def _concepto_de_transferencia(origen: CuentaDinero, destino: CuentaDinero) -> str:
    """
    La gestoría hace de ventanilla de sus bancos. Cuando un cliente DEPOSITA, el
    efectivo queda en la Caja y el saldo del banco baja (banco -> Caja); cuando
    RETIRA, sale efectivo de la Caja y el saldo del banco sube (Caja -> banco).
    Entre dos bancos es una simple transferencia.
    """
    if origen.tipo == "banco" and destino.tipo == "caja":
        return "deposito"
    if origen.tipo == "caja" and destino.tipo == "banco":
        return "retiro"
    return "transferencia"


def registrar_transferencia(db: Session, datos: TransferenciaCrear, usuario_actual: Usuario) -> list[MovimientoDinero]:
    """Mueve dinero entre dos cuentas: un egreso en la de origen y un ingreso en la de destino, enlazados."""
    exigir_maneja_dinero(usuario_actual)
    validar_fecha_dinero(datos.fecha)
    if datos.cuenta_origen_id == datos.cuenta_destino_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La cuenta de origen y la de destino deben ser distintas")
    origen = _cuenta_activa_o_400(db, datos.cuenta_origen_id)
    destino = _cuenta_activa_o_400(db, datos.cuenta_destino_id)
    if datos.operacion == "deposito_caja" and (
        origen.tipo != "caja" or destino.tipo != "banco" or datos.cliente_id is not None or datos.tarea_id is not None
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Caja a banco requiere una Caja de origen y un banco de destino, sin cliente ni tarea")
    responsable = _resolver_responsable(db, datos.responsable_id, usuario_actual)
    cliente_id, tarea_id, _ = _resolver_vinculos(db, usuario_actual, datos.cliente_id, datos.tarea_id, None)

    concepto = "deposito_caja" if datos.operacion == "deposito_caja" else _concepto_de_transferencia(origen, destino)
    grupo = str(uuid.uuid4())
    observacion = (datos.observacion or "").strip() or None
    comunes = dict(
        concepto=concepto,
        monto=datos.monto,
        fecha=datos.fecha or hoy_ecuador(),
        responsable_id=responsable.id,
        registrado_por_id=usuario_actual.id,
        cliente_id=cliente_id,
        tarea_id=tarea_id,
        grupo_transferencia=grupo,
        observacion=observacion,
    )
    salida = MovimientoDinero(cuenta_id=origen.id, tipo="egreso", **comunes)
    entrada = MovimientoDinero(cuenta_id=destino.id, tipo="ingreso", **comunes)
    db.add_all([salida, entrada])
    db.commit()
    db.refresh(salida)
    db.refresh(entrada)
    return [salida, entrada]


def listar_movimientos(
    db: Session,
    usuario_actual: Usuario,
    *,
    cuenta_id: int | None = None,
    tipo: str | None = None,
    concepto: str | None = None,
    responsable_id: int | None = None,
    cliente_id: int | None = None,
    tarea_id: int | None = None,
    pago_id: int | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    incluir_anulados: bool = True,
    limite: int = 500,
) -> list[MovimientoDinero]:
    """
    El Gerente ve todo el libro; una trabajadora, lo que ella manejó o anotó y
    lo que cuelga de sus tareas (así ve en la tarea el dinero que el Gerente
    anotó por ella).
    """
    exigir_maneja_dinero(usuario_actual)
    validar_rango(desde, hasta)
    query = db.query(MovimientoDinero)
    # Cuadrar o anular exige ver el libro completo.
    if not (puede(usuario_actual, "cuadre") or puede(usuario_actual, "confirmar_pagos")):
        de_mis_tareas = db.query(Tarea.id).filter(Tarea.usuario_asignado_id == usuario_actual.id)
        query = query.filter(
            or_(
                MovimientoDinero.responsable_id == usuario_actual.id,
                MovimientoDinero.registrado_por_id == usuario_actual.id,
                MovimientoDinero.tarea_id.in_(de_mis_tareas),
            )
        )

    filtros = (
        (MovimientoDinero.cuenta_id, cuenta_id),
        (MovimientoDinero.tipo, tipo),
        (MovimientoDinero.concepto, concepto),
        (MovimientoDinero.responsable_id, responsable_id),
        (MovimientoDinero.cliente_id, cliente_id),
        (MovimientoDinero.tarea_id, tarea_id),
        (MovimientoDinero.pago_id, pago_id),
    )
    for columna, valor in filtros:
        if valor is not None:
            query = query.filter(columna == valor)
    if desde is not None:
        query = query.filter(MovimientoDinero.fecha >= desde)
    if hasta is not None:
        query = query.filter(MovimientoDinero.fecha <= hasta)
    if not incluir_anulados:
        query = query.filter(MovimientoDinero.anulado == False)  # noqa: E712

    limite = max(1, min(limite, LIMITE_MAXIMO_MOVIMIENTOS))
    return query.order_by(MovimientoDinero.fecha.desc(), MovimientoDinero.id.desc()).limit(limite).all()


def anular_movimiento(db: Session, movimiento_id: int, motivo: str, usuario_actual: Usuario) -> MovimientoDinero:
    """
    Solo el Gerente (se valida en el router). Anular una transferencia anula
    sus dos movimientos a la vez: no puede quedar media transferencia contando
    en los saldos.
    """
    movimiento = db.query(MovimientoDinero).filter(MovimientoDinero.id == movimiento_id).first()
    if movimiento is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Movimiento no encontrado")
    if movimiento.anulado:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Este movimiento ya está anulado")

    if movimiento.grupo_transferencia:
        afectados = (
            db.query(MovimientoDinero).filter(MovimientoDinero.grupo_transferencia == movimiento.grupo_transferencia).all()
        )
    else:
        afectados = [movimiento]

    ahora = datetime.now(timezone.utc)
    for m in afectados:
        m.anulado = True
        m.anulado_motivo = motivo.strip()
        m.anulado_por_id = usuario_actual.id
        m.anulado_en = ahora

    db.add(Auditoria(
        usuario_id=usuario_actual.id, accion="anular", tabla_afectada="movimientos_dinero",
        registro_id=movimiento.id,
        detalle=f'Se anuló {"la transferencia" if len(afectados) > 1 else "el movimiento"} de ${movimiento.monto} ({movimiento.concepto}): {motivo.strip()}',
    ))
    db.commit()
    db.refresh(movimiento)
    return movimiento
