from datetime import date
from decimal import Decimal

from sqlalchemy import func

from app.models.avance import HistorialAvance
from app.models.documento_adjunto import DocumentoAdjunto
from app.models.pago import Pago
from app.models.tarea import Tarea
from app.models.usuario import Usuario
from app.services import avance_service, tarea_service
from tests.datos_empresa import cargar_demo, verificar_demo


def test_simulacion_conecta_equipo_revision_cobros_y_caja(db, tmp_path):
    resumen = cargar_demo(db, date(2026, 10, 13), 'Clave-solo-para-prueba-2026!', tmp_path / 'demo')
    conteos = verificar_demo(db)
    assert conteos['clientes'] == 12 and conteos['tareas'] == 15
    assert conteos['avances'] >= 20
    assert (tmp_path / 'demo' / 'facturas_demostracion.csv').is_file()
    ana = db.query(Usuario).filter_by(email='ana@demo.example.com').one()
    carla = db.query(Usuario).filter_by(email='carla@demo.example.com').one()
    filas = avance_service.listar(db, carla, 2026, 9)
    transporte = next(f for f in filas if f.cliente_nombre == resumen['colaboracion_cliente'])
    assert transporte.pasos['ventas'].usuario_id == carla.id
    tarea = next(t for t in tarea_service.listar_tareas_visibles(db, carla) if t.cliente_id == transporte.cliente_id)
    assert tarea.usuario_asignado_id == ana.id
    assert db.query(DocumentoAdjunto).filter_by(tarea_id=tarea.id).count() == 1
    pago = db.query(Pago).filter_by(tarea_id=tarea.id).one()
    assert pago.monto == Decimal('45.00') and pago.total_recibido == Decimal('20.00')
    assert pago.estado == 'pendiente'
    assert db.query(HistorialAvance).filter(HistorialAvance.fecha > date(2026, 10, 14)).count() == 0
    assert db.query(func.count(Tarea.id)).filter(Tarea.estado == 'cancelada').scalar() == 1
