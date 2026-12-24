"""Datos ficticios para pruebas aisladas; la sesión y la carpeta las aporta la prueba."""
from contextlib import ExitStack
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

from sqlalchemy import func

import app.models as modelos
from app.core.security import hash_password
from app.schemas.avance import ColaboradoresActualizar, PasoActualizar
from app.schemas.dinero import CuentaCrear, MovimientoCrear, ReciboCrear
from app.schemas.tarea import TareaCrear
from app.services import avance_service as avances
from app.services import calendario_service, dinero_service, documento_service, pago_service, tarea_service

ZONA = timezone(timedelta(hours=-5))


def momento(dia, hora=9):
    return datetime.combine(dia, datetime.min.time(), tzinfo=ZONA).replace(hour=hora)


def anterior(dia):
    return dia.replace(day=1) - timedelta(days=1)


def cargar_demo(db, hoy, clave, carpeta):
    """Usa los servicios reales; la transacción exterior decide el commit final."""
    carpeta.mkdir(parents=True, exist_ok=True)
    fecha_alta = date(hoy.year, 1, 1) - timedelta(days=20)
    roles = {}
    for codigo, nombre in [('gerente', 'Gerente'), ('administrador', 'Administrador'), ('trabajador', 'Trabajador')]:
        roles[codigo] = modelos.Rol(codigo=codigo, nombre=nombre)
        db.add(roles[codigo])
    db.flush()
    usuarios = {}
    for i, (alias, nombre, rol, genero) in enumerate([
        ('gerente', 'Laura Mendoza', 'gerente', 'femenino'),
        ('admin', 'Soporte Demo', 'administrador', None),
        ('ana', 'Ana Torres', 'trabajador', 'femenino'),
        ('beatriz', 'Beatriz Ruiz', 'trabajador', 'femenino'),
        ('carla', 'Carla Vega', 'trabajador', 'femenino'),
    ], 1):
        u = modelos.Usuario(nombre=nombre, cedula=f'00000000{i:02d}', email=f'{alias}@demo.example.com',
            rol_id=roles[rol].id, genero=genero, password_hash=hash_password(clave), activo=True,
            debe_cambiar_password=False, fecha_creacion=momento(fecha_alta))
        usuarios[alias] = u
        db.add(u)
    db.commit()
    gerente = usuarios['gerente']
    workers = [usuarios[k] for k in ('ana', 'beatriz', 'carla')]
    db.add(modelos.ConfiguracionSistema(id=1, dias_aviso_vencimiento=7))
    # Direcciones de demostración, sin acceder a servicios externos.
    db.add(modelos.SitioPermitido(nombre='Portal de ejemplo', url='https://example.com', activo=True))
    plantillas = {}
    for nombre, precio, tipo, documentos in [
        ('Declaración IVA mensual', '35.00', 'declaracion', True),
        ('Actualización de RUC', '15.00', 'otro', True),
        ('Certificado de cumplimiento', '10.00', 'otro', True),
        ('Retiro bancario', '0.50', 'retiro', False),
        ('Depósito bancario', '0.50', 'deposito', False),
    ]:
        c = modelos.CategoriaTarea(nombre=nombre, precio_sugerido=Decimal(precio), tipo=tipo,
            clasificacion='bancario' if tipo in ('retiro', 'deposito') else 'tributario',
            descripcion_sugerida='Servicio de demostración; documentación y valores ficticios.',
            requiere_documentos=documentos, requiere_comprobante=documentos,
            requiere_confirmar_movimiento=documentos)
        plantillas[tipo if tipo in ('retiro', 'deposito') else nombre] = c
        db.add(c)
    db.commit()

    def accion(dia, funcion, *args, **kwargs):
        instant = momento(dia)
        class Reloj(datetime):
            @classmethod
            def now(cls, tz=None):
                return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)
        campos = [(modelos.HistorialAvance, 'fecha'), (modelos.HistorialTarea, 'fecha'),
            (modelos.Notificacion, 'fecha_creacion'), (modelos.Auditoria, 'fecha'),
            (modelos.MovimientoDinero, 'creado_en'), (modelos.Tarea, 'fecha_asignacion')]
        limites = {m: db.query(func.max(m.id)).scalar() or 0 for m, _ in campos}
        with ExitStack() as stack:
            for modulo in (avances, dinero_service, pago_service):
                stack.enter_context(patch.object(modulo, 'datetime', Reloj))
            stack.enter_context(patch.object(tarea_service, '_ahora', lambda: instant))
            resultado = funcion(*args, **kwargs)
        for m, campo in campos:
            for registro in db.query(m).filter(m.id > limites[m]).all():
                setattr(registro, campo, instant)
        db.commit()
        return resultado

    caja = accion(fecha_alta, dinero_service.crear_cuenta, db,
        CuentaCrear(nombre='Caja oficina', tipo='caja', saldo_inicial=Decimal('450')), gerente)
    banco = accion(fecha_alta, dinero_service.crear_cuenta, db,
        CuentaCrear(nombre='Banco de pruebas', tipo='banco', numero='DEMO-0001', saldo_inicial=Decimal('1200')), gerente)
    otro_banco = accion(fecha_alta, dinero_service.crear_cuenta, db,
        CuentaCrear(nombre='Banco secundario de pruebas', tipo='banco', numero='DEMO-0002', saldo_inicial=Decimal('800')), gerente)
    clientes = []
    nombres = ['Comercial Aurora', 'Ferretería El Roble', 'Panadería La Espiga', 'Transportes Costa Azul',
        'Consultora Horizonte', 'Centro Médico Sol', 'Taller Mecánico Ruta Seis', 'Distribuidora Pacífico',
        'Bazar Detalles', 'Tienda del Barrio', 'Carmen Vera', 'Papelería Los Pinos']
    for i, nombre in enumerate(nombres):
        regimen = 'rimpe_emprendedor' if i == 8 else 'rimpe_negocio_popular' if i == 9 else 'general'
        # Identificadores deliberadamente ficticios, con el noveno dígito
        # controlado para repartir vencimientos de la demostración.
        ruc = f'0099{i:04d}{(i+1)%10}0001' if i != 10 else '0000000099'
        c = modelos.Cliente(nombre_cliente=nombre, ruc_cedula=ruc,
            tipo_contribuyente='sociedad' if i in (0, 3, 7, 11) else 'persona_natural' if i != 10 else None,
            regimen_tributario=regimen if i != 10 else None, medio_declaracion='omega' if i in (3, 7) else 'sri',
            sistema_facturacion=['Facturador SRI', 'Omega', 'Sistema propio'][i % 3],
            email=f'cliente{i+1}@demo.example.com', usuario_responsable_id=workers[i % 3].id,
            creado_por_id=gerente.id, activo=i != 11, fecha_registro=momento(fecha_alta))
        clientes.append(c)
        db.add(c)
    db.commit()
    for c in clientes:
        if c.activo:
            calendario_service.generar_vencimientos_de_cliente(db, c, hoy.year)
    db.commit()
    for v in db.query(modelos.CalendarioVencimientoSRI).all():
        v.fecha_generacion = momento(fecha_alta)
    db.commit()

    mes_previo = anterior(hoy)
    inicio_mes = hoy.replace(day=1)
    def paso(c, periodo, clave_paso, estado='completado', nota='', actor=None, dia=None):
        actor = actor or c.responsable
        f = avances.obtener(db, actor, c.id, periodo.year, periodo.month)
        return accion(dia or hoy, avances.actualizar, db, actor, c.id, periodo.year, periodo.month,
            PasoActualizar(paso=clave_paso, estado=estado, observacion=nota, version=f.version))

    def equipo(c, periodo, personas):
        f = avances.obtener(db, gerente, c.id, periodo.year, periodo.month)
        return accion(inicio_mes, avances.colaboradores, db, c.responsable, c.id, periodo.year, periodo.month,
            ColaboradoresActualizar(usuario_ids=[p.id for p in personas], version=f.version))

    def listo(c, periodo, dia):
        for p in avances.PRINCIPALES:
            paso(c, periodo, p, estado='sin_documentos' if p == 'retenciones' else 'completado',
                nota='Revisado: no se recibieron retenciones en este período.' if p == 'retenciones' else 'Documentos conciliados con el registro del cliente.', dia=dia)

    def tarea_iva(c, periodo, dia):
        tipo = 'iva_semestral' if c.regimen_tributario == 'rimpe_emprendedor' else 'iva_mensual'
        m = (6 if periodo.month <= 6 else 12) if tipo == 'iva_semestral' else periodo.month
        v = db.query(modelos.CalendarioVencimientoSRI).filter_by(cliente_id=c.id, periodo_anio=periodo.year,
            periodo_mes=m, tipo_declaracion=tipo).one()
        return accion(dia, tarea_service.crear_tarea_desde_vencimiento, db, v.id, gerente)

    def revision(c, periodo, dia):
        accion(dia, avances.enviar_revision, db, c.responsable, c.id, periodo.year, periodo.month)
        return db.query(modelos.Tarea).join(modelos.CalendarioVencimientoSRI).filter(modelos.Tarea.cliente_id == c.id,
            modelos.CalendarioVencimientoSRI.periodo_anio == periodo.year,
            modelos.CalendarioVencimientoSRI.periodo_mes == periodo.month).one()

    tareas = {}
    for i in range(8):
        c = clientes[i]
        if i == 5:
            # Listo, aún sin tarea: permite probar la vinculación automática.
            listo(c, mes_previo, hoy-timedelta(days=2))
            continue
        t = tarea_iva(c, mes_previo, inicio_mes)
        tareas[i] = t
        if i in (1, 2, 4):
            listo(c, mes_previo, hoy-timedelta(days=5))
            revision(c, mes_previo, hoy-timedelta(days=4))
            if i == 4:
                accion(hoy-timedelta(days=3), tarea_service.declarar_tarea, db, t.id, gerente, 'sri', 'Presentación ficticia para la demostración.')
        elif i in (0, 3, 7):
            accion(hoy-timedelta(days=7), tarea_service.cambiar_estado, db, t.id, 'en_proceso', c.responsable)
            paso(c, mes_previo, 'facturas', dia=hoy-timedelta(days=6))
            paso(c, mes_previo, 'compras', 'bloqueado' if i in (0, 7) else 'en_proceso',
                ['Faltan XML de tres facturas del proveedor.', 'Conciliando comprobantes recibidos.', 'El cliente debe entregar el estado de cuenta.'][(0, 3, 7).index(i)], dia=hoy-timedelta(days=3))
        db.add(modelos.ComentarioTarea(tarea_id=t.id, usuario_id=c.responsable.id,
            comentario='Seguimiento de demostración: se contactó al cliente y se revisaron los documentos disponibles.',
            fecha=momento(hoy-timedelta(days=3))))
    db.commit()
    # Relevo real: Carla continúa un cliente de Ana, sin cambiar la responsable.
    equipo(clientes[3], mes_previo, [workers[2]])
    paso(clientes[3], mes_previo, 'ventas', nota='Carla registró las ventas mientras Ana revisaba compras.', actor=workers[2], dia=hoy-timedelta(days=1))
    db.add(modelos.ComentarioTarea(tarea_id=tareas[3].id, usuario_id=workers[2].id,
        comentario='Ventas terminadas. Quedan compras y retenciones para que Ana continúe.', fecha=momento(hoy-timedelta(days=1), 11)))
    db.commit()

    # Octubre sigue abierto: no se simula declarar un mes todavía no terminado.
    for i, c in enumerate(clientes[:9]):
        if i % 3 != 2:
            paso(c, hoy, 'facturas', 'en_proceso', 'Descarga parcial hasta la fecha; el mes sigue abierto.', dia=hoy-timedelta(days=2))
        if i in (0, 3, 7):
            paso(c, hoy, 'compras', 'bloqueado' if i == 7 else 'en_proceso',
                'Pendiente el estado de cuenta de octubre.' if i == 7 else 'Registrando documentos recibidos durante el mes.', dia=hoy-timedelta(days=1))
    equipo(clientes[3], hoy, [workers[2]])
    paso(clientes[3], hoy, 'ventas', 'en_proceso', 'Registro compartido de ventas de la primera quincena.', actor=workers[2])
    # Cliente semestral: primer semestre cerrado; segundo semestre en preparación.
    semestral = clientes[8]
    if hoy.month > 6:
        for m in range(1, 7):
            listo(semestral, date(hoy.year, m, 1), date(hoy.year, m, 28))
        t = tarea_iva(semestral, date(hoy.year, 6, 1), date(hoy.year, 7, 1))
        accion(date(hoy.year, 7, 5), avances.enviar_revision, db, semestral.responsable, semestral.id, hoy.year, 6)
        accion(date(hoy.year, 7, 8), tarea_service.declarar_tarea, db, t.id, gerente, 'sri', 'Primer semestre presentado; ejemplo ficticio.')
        for m in range(7, hoy.month):
            paso(semestral, date(hoy.year, m, 1), 'facturas', dia=date(hoy.year, m, 28))
            paso(semestral, date(hoy.year, m, 1), 'compras', 'en_proceso', 'Pendiente conciliar ventas del semestre.', dia=hoy-timedelta(days=2))

    # Soportes descargables reales, con contenido explícitamente ficticio.
    archivo = carpeta / 'facturas_demostracion.csv'
    archivo.write_text('DEMO: documentos ficticios, sin validez tributaria\nfecha;concepto;subtotal;iva\n'
        f'{mes_previo.year}-{mes_previo.month:02d}-15;Insumos de oficina;80.00;12.00\n'
        f'{mes_previo.year}-{mes_previo.month:02d}-22;Servicio de transporte;40.00;6.00\n', encoding='utf-8-sig')
    # La carpeta temporal pertenece a la prueba; nunca se usan los uploads reales.
    archivo_url = '/uploads/demo/facturas_demostracion.csv'
    for i in (1, 3, 4):
        d = documento_service.subir_documento(db, tareas[i].id, archivo_url, 'facturas_demostracion.csv', clientes[i].responsable)
        d.fecha_subida = momento(hoy-timedelta(days=3))
    db.commit()
    # Cobros: completo verificado, abono parcial y cobro pendiente de verificar.
    for i, valor, recibido in [(1, '35.00', '35.00'), (3, '45.00', '20.00'), (4, '60.00', '60.00')]:
        p = pago_service.crear_pago_para_tarea(db, tareas[i].id, Decimal(valor), gerente)
        accion(hoy-timedelta(days=2), pago_service.registrar_recibo, db, p.id,
            ReciboCrear(cuenta_id=caja.id, monto=Decimal(recibido), fecha=hoy-timedelta(days=2), observacion='Cobro ficticio del servicio de oficina.'), clientes[i].responsable)
        if i in (1, 4):
            comprobante = pago_service.subir_comprobante(db, p.id, archivo_url, clientes[i].responsable)
            registro = db.get(modelos.ComprobantePago, comprobante.id)
            registro.fecha_subida = momento(hoy-timedelta(days=2))
        if i == 4:
            accion(hoy-timedelta(days=1), pago_service.marcar_pago, db, p.id, 'pagado', gerente)
    # Un trámite vencido, otro en curso, otro cancelado y uno terminado.
    for titulo, ci, wi, dias, estado in [
        ('Actualizar actividad económica del RUC', 9, 0, -2, 'en_proceso'),
        ('Obtener certificado de cumplimiento', 10, 1, 2, 'pendiente'),
        ('Revisar inconsistencias de comprobantes', 0, 0, 1, 'pendiente'),
        ('Organizar expediente del cliente', 2, 2, -1, 'completada'),
        ('Reimprimir certificado solicitado', 10, 1, -3, 'cancelada'),
    ]:
        # La trabajadora asignada es también responsable del cliente del trámite.
        actor = clientes[ci].responsable
        t = accion(hoy-timedelta(days=6), tarea_service.crear_tarea, db,
            TareaCrear(titulo=titulo, cliente_id=clientes[ci].id, usuario_asignado_id=actor.id,
                clasificacion='tributario', descripcion='Escenario ficticio para probar seguimiento y relevo.'), gerente)
        # Se asigna aparte: el alta no admite fechas pasadas y aquí se simulan atrasos.
        t.fecha_vencimiento = hoy+timedelta(days=dias)
        db.commit()
        if estado in ('en_proceso', 'completada'):
            accion(hoy-timedelta(days=4), tarea_service.cambiar_estado, db, t.id, 'en_proceso', actor)
        if estado == 'completada':
            accion(hoy-timedelta(days=2), tarea_service.completar_tarea, db, t.id, actor, 'Expediente revisado y organizado.')
        if estado == 'cancelada':
            t.estado = 'cancelada'
            db.add(modelos.HistorialTarea(tarea_id=t.id, usuario_id=gerente.id, accion='estado',
                detalle='Cancelada: el cliente ya tenía el certificado vigente.', fecha=momento(hoy-timedelta(days=4))))
            db.commit()
    for tipo, wi, monto in [('retiro', 0, '80.00'), ('deposito', 1, '120.00')]:
        accion(hoy, tarea_service.crear_tarea, db,
            TareaCrear(titulo=f'{tipo.capitalize()} de demostración', categoria_id=plantillas[tipo].id,
                tipo=tipo, cuenta_id=banco.id, monto_operacion=Decimal(monto), monto=0.50), workers[wi])
    accion(hoy-timedelta(days=1), dinero_service.registrar_movimiento, db,
        MovimientoCrear(cuenta_id=caja.id, tipo='egreso', concepto='gasto', monto=Decimal('12.50'),
            fecha=hoy-timedelta(days=1), observacion='Compra ficticia de papel y carpetas.'), gerente)
    error = accion(hoy, dinero_service.registrar_movimiento, db,
        MovimientoCrear(cuenta_id=caja.id, tipo='egreso', concepto='gasto', monto=Decimal('125.00'),
            fecha=hoy, observacion='Importe ingresado por error, ejemplo para auditoría.'), gerente)
    accion(hoy, dinero_service.anular_movimiento, db, error.id, 'Error de digitación: el gasto correcto era $12.50 y ya está registrado.', gerente)
    # Un recurso de equipo con permisos de lectura, sin archivos inexistentes.
    recurso = modelos.RecursoCompartido(nombre='Ejemplo de documentos recibidos (DEMO)', archivo_url=archivo_url,
        subido_por_id=gerente.id, fecha=momento(inicio_mes))
    db.add(recurso)
    db.flush()
    db.add_all([modelos.PermisoRecurso(recurso_id=recurso.id, usuario_id=u.id, tipo_permiso='lectura') for u in workers])
    db.add(modelos.Auditoria(usuario_id=gerente.id, accion='simulacion', tabla_afectada='usuarios', registro_id=gerente.id,
        detalle='Base reconstruida con datos ficticios para demostración; no son operaciones reales.', fecha=momento(hoy)))
    # Algunos avisos ya fueron atendidos; se dejan los recientes sin leer.
    for n in db.query(modelos.Notificacion).all():
        n.leida = n.fecha_creacion.date() < hoy-timedelta(days=3)
    db.commit()
    return {'usuarios': {k: u.email for k, u in usuarios.items()}, 'clientes': len(clientes),
        'periodo_trabajado': f'{mes_previo.year}-{mes_previo.month:02d}', 'periodo_actual': f'{hoy.year}-{hoy.month:02d}',
        'colaboracion_cliente': clientes[3].nombre_cliente, 'listo_sin_tarea': clientes[5].nombre_cliente}


def verificar_demo(db):
    assert db.query(modelos.Usuario).count() == 5
    assert db.query(modelos.Cliente).count() == 12
    assert db.query(modelos.Tarea).filter_by(estado='requisitos_listos').count() == 2
    assert db.query(modelos.Tarea).filter(modelos.Tarea.declarado_en.isnot(None)).count() == 2
    assert db.query(modelos.MovimientoDinero).filter_by(anulado=True).count() == 1
    for t in db.query(modelos.Tarea).filter(modelos.Tarea.declarado_en.isnot(None)):
        assert t.requisitos_completos_en <= t.declarado_en
        assert t.fecha_asignacion <= t.requisitos_completos_en
    saldos = dinero_service.listar_cuentas(db, db.query(modelos.Usuario).filter_by(email='gerente@demo.example.com').one())
    assert sum(c.saldo for c in saldos) == Decimal('2553.50')
    return {t: db.query(m).count() for t, m in [('usuarios', modelos.Usuario), ('clientes', modelos.Cliente),
        ('tareas', modelos.Tarea), ('avances', modelos.AvanceMensual), ('pagos', modelos.Pago),
        ('movimientos', modelos.MovimientoDinero), ('notificaciones', modelos.Notificacion)]}
