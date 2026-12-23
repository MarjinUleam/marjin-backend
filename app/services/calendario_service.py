from datetime import date

from sqlalchemy.orm import Session, contains_eager, joinedload

from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.cliente import Cliente
from app.models.usuario import Usuario
from app.services import sri_service


def _crear_si_no_existe(
    db: Session, cliente_id: int, tipo: str, anio: int, mes: int | None, noveno: int, fecha: date
) -> bool:
    """
    No hace commit: quien orquesta un lote de llamadas (generar_vencimientos_de_cliente
    -> generar_vencimientos, o _generar_calendario_sri) hace UN solo commit al
    final. Antes cada llamada individual hacía su propio commit — hasta 26
    round-trips separados a la base de datos por cada cliente creado/editado.
    """
    existe = (
        db.query(CalendarioVencimientoSRI)
        .filter(
            CalendarioVencimientoSRI.cliente_id == cliente_id,
            CalendarioVencimientoSRI.tipo_declaracion == tipo,
            CalendarioVencimientoSRI.periodo_anio == anio,
            CalendarioVencimientoSRI.periodo_mes == mes,
        )
        .first()
    )
    if existe:
        return False
    db.add(CalendarioVencimientoSRI(
        cliente_id=cliente_id,
        tipo_declaracion=tipo,
        periodo_anio=anio,
        periodo_mes=mes,
        noveno_digito=noveno,
        fecha_vencimiento=fecha,
    ))
    return True


def generar_vencimientos_de_cliente(db: Session, cliente: Cliente, anio: int) -> int:
    """
    Genera (si no existen ya) las fechas de IVA/Retenciones del año `anio`
    según el régimen tributario del cliente:
      - "general" (o sin definir): 12 fechas mensuales.
      - "rimpe_emprendedor": 2 fechas semestrales.
      - "rimpe_negocio_popular": ninguna — no declara el 104, paga cuota fija.
    Además, la fecha de Impuesto a la Renta anual si el cliente tiene
    `tipo_contribuyente` definido (esto no depende del régimen de IVA). No
    hace nada si el cliente no tiene RUC (solo cédula) — esos clientes no
    declaran nada de esto.
    Es idempotente: se puede llamar tantas veces como se quiera, para el
    mismo cliente/año, sin duplicar filas.
    """
    db.query(Cliente.id).filter_by(id=cliente.id).with_for_update().one()
    noveno = sri_service.obtener_noveno_digito(cliente.ruc_cedula)
    if noveno is None:
        return 0
    if cliente.regimen_tributario == "por_confirmar":
        return 0

    frecuencia = cliente.frecuencia_iva
    generados = 0

    if frecuencia == "mensual":
        for mes in range(1, 13):
            fecha = sri_service.fecha_iva_mensual(noveno, anio, mes)
            if _crear_si_no_existe(db, cliente.id, "iva_mensual", anio, mes, noveno, fecha):
                generados += 1
    elif frecuencia == "semestral":
        for semestre, periodo_mes in ((1, 6), (2, 12)):
            fecha = sri_service.fecha_iva_semestral(noveno, anio, semestre)
            if _crear_si_no_existe(db, cliente.id, "iva_semestral", anio, periodo_mes, noveno, fecha):
                generados += 1
    # "rimpe_negocio_popular": no genera nada de IVA — paga cuota fija, no declara el 104.

    if cliente.tipo_contribuyente:
        fecha = sri_service.fecha_renta_anual(noveno, anio, cliente.tipo_contribuyente)
        if _crear_si_no_existe(db, cliente.id, "renta_anual", anio, None, noveno, fecha):
            generados += 1

    return generados


def resincronizar_iva_futuro(db: Session, cliente: Cliente, anio: int) -> int:
    """
    Borra las fechas de IVA (mensual o semestral) auto-generadas para este
    cliente/año que todavía NO vencieron y que nadie convirtió en tarea
    todavía — para poder regenerarlas correctamente cuando cambia el RUC o
    el régimen tributario (ej. un cliente que pasa a RIMPE Emprendedor:  las
    fechas mensuales que ya se le habían generado quedarían mal).

    A propósito NO toca fechas ya vencidas ni las que ya tienen una tarea
    enganchada (`vencimiento.tarea is not None`) — esas son historial real,
    no se reescriben solas.
    """
    candidatos = (
        db.query(CalendarioVencimientoSRI)
        .options(joinedload(CalendarioVencimientoSRI.tarea))
        .filter(
            CalendarioVencimientoSRI.cliente_id == cliente.id,
            CalendarioVencimientoSRI.periodo_anio == anio,
            CalendarioVencimientoSRI.tipo_declaracion.in_(["iva_mensual", "iva_semestral"]),
            CalendarioVencimientoSRI.fecha_vencimiento >= date.today(),
        )
        .all()
    )

    borrados = 0
    for vencimiento in candidatos:
        if vencimiento.tarea is not None:
            continue
        db.delete(vencimiento)
        borrados += 1

    if borrados:
        # flush (no commit): la sesión usa autoflush=False, así que sin esto
        # el/los SELECT de existencia en _crear_si_no_existe (llamado justo
        # después, en el mismo request) seguirían viendo las filas borradas
        # como "todavía existentes" hasta el commit final del caller.
        db.flush()
    return borrados


def generar_vencimientos(db: Session, anio: int, cliente_id: int | None = None) -> int:
    """
    Genera vencimientos de `anio` para un cliente puntual o para todos los
    clientes activos. Un solo commit al final del lote (antes era uno por
    cada fecha creada): con ~300 clientes activos, el job diario pasaba de
    cientos de commits individuales a uno solo.
    """
    query = db.query(Cliente).filter(Cliente.activo == True)  # noqa: E712
    if cliente_id is not None:
        query = query.filter(Cliente.id == cliente_id)

    total = 0
    for cliente in query.order_by(Cliente.id).all():
        total += generar_vencimientos_de_cliente(db, cliente, anio)
    if total:
        db.commit()
    return total


def listar_vencimientos(
    db: Session,
    usuario_actual: Usuario,
    cliente_id: int | None = None,
    anio: int | None = None,
    tipo_declaracion: str | None = None,
    desde: date | None = None,
    hasta: date | None = None,
) -> list[CalendarioVencimientoSRI]:
    """
    Gerente y trabajadoras consultan todos los vencimientos para continuar
    declaraciones. La ficha y los cobros del cliente mantienen sus permisos.
    """
    # Reutiliza el JOIN de permisos y carga la tarea en la misma consulta:
    # VencimientoRespuesta accede a cliente_nombre y tarea_id por cada fila.
    query = (
        db.query(CalendarioVencimientoSRI).join(Cliente)
        .options(contains_eager(CalendarioVencimientoSRI.cliente), joinedload(CalendarioVencimientoSRI.tarea))
    )

    if usuario_actual.rol.codigo not in ("gerente", "trabajador"):
        query = query.filter(False)

    if cliente_id is not None:
        query = query.filter(CalendarioVencimientoSRI.cliente_id == cliente_id)
    if anio is not None:
        query = query.filter(CalendarioVencimientoSRI.periodo_anio == anio)
    if tipo_declaracion:
        query = query.filter(CalendarioVencimientoSRI.tipo_declaracion == tipo_declaracion)
    filas = query.order_by(CalendarioVencimientoSRI.fecha_vencimiento.asc()).all()
    return sorted((v for v in filas if (desde is None or v.fecha_atencion >= desde)
                   and (hasta is None or v.fecha_atencion <= hasta)), key=lambda v: v.fecha_atencion)
