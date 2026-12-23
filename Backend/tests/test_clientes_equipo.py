import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.auditoria import Auditoria
from app.models.gestion_cliente import NotaCliente
from app.models.tarea import Tarea
from app.schemas.cliente import ClienteCrear
from app.schemas.tarea import TareaCrear
from app.services import cliente_service, tarea_service


@pytest.fixture
def cliente_http(db, mundo):
    actor = [mundo.gerente]
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: actor[0]
    try:
        yield TestClient(app), actor
    finally:
        app.dependency_overrides.clear()


def test_compartir_permite_ficha_notas_y_edicion_de_otra_trabajadora(db, mundo, cliente_http):
    http, actor = cliente_http
    c = mundo.cliente_ana
    respuesta = http.patch(f'/api/v1/clientes/{c.id}/reasignar', json={'equipo_responsable': True})
    assert respuesta.status_code == 200
    assert respuesta.json()['responsable_nombre'] == 'Todo el equipo'
    actor[0] = mundo.beto
    assert c.id in {r['id'] for r in http.get('/api/v1/clientes').json()}
    assert http.get(f'/api/v1/clientes/{c.id}').status_code == 200
    assert http.put(f'/api/v1/clientes/{c.id}', json={'telefono': '0991111111'}).status_code == 200
    nota = http.post(f'/api/v1/clientes/{c.id}/notas', json={'contenido': 'Continué la revisión de Ana.'})
    assert nota.status_code == 201
    assert db.query(NotaCliente).one().autor_id == mundo.beto.id
    auditoria = db.query(Auditoria).filter_by(accion='editar').one()
    assert auditoria.usuario_id == mundo.beto.id
    # Compartir nunca cambia autoría ni la referencia de los registros anteriores.
    assert c.usuario_responsable_id == mundo.ana.id
    assert c.creado_por_id == mundo.gerente.id


def test_volver_a_individual_revoca_acceso_del_resto(db, mundo, cliente_http):
    http, actor = cliente_http
    c = mundo.cliente_ana
    http.patch(f'/api/v1/clientes/{c.id}/reasignar', json={'equipo_responsable': True})
    r = http.patch(f'/api/v1/clientes/{c.id}/reasignar', json={'nuevo_responsable_id': mundo.beto.id})
    assert r.status_code == 200 and r.json()['equipo_responsable'] is False
    actor[0] = mundo.ana
    assert c.id not in {r['id'] for r in http.get('/api/v1/clientes').json()}
    assert http.get(f'/api/v1/clientes/{c.id}').status_code == 403
    assert http.post(f'/api/v1/clientes/{c.id}/notas', json={'contenido': 'Sin acceso'}).status_code == 403


def test_compartir_lote_solo_activos_es_idempotente_y_conserva_datos(db, mundo, cliente_http):
    http, _ = cliente_http
    inactivo = mundo.cliente('Inactivo', '0991111111001', mundo.ana, activo=False)
    mundo.cliente_ana.tarifa_mensual = 50
    mundo.cliente_ana.dia_atencion = 7
    db.commit()
    assert http.patch('/api/v1/clientes/compartir-equipo').json() == {'actualizados': 2}
    assert http.patch('/api/v1/clientes/compartir-equipo').json() == {'actualizados': 0}
    assert inactivo.equipo_responsable is False
    assert mundo.cliente_ana.tarifa_mensual == 50
    assert mundo.cliente_ana.dia_atencion == 7
    assert db.query(Auditoria).filter_by(accion='reasignar').count() == 2
    # La acción se aplica al lote actual; las nuevas altas permiten elegir.
    nuevo = cliente_service.crear_cliente(db, ClienteCrear(nombre_cliente='Nuevo', ruc_cedula='0992222222'), mundo.gerente)
    assert nuevo.equipo_responsable is False


@pytest.mark.parametrize('rol', ['ana', 'admin'])
def test_solo_gerente_puede_compartir_en_alta_reasignacion_y_lote(db, mundo, cliente_http, rol):
    http, actor = cliente_http
    actor[0] = getattr(mundo, rol)
    assert http.patch('/api/v1/clientes/compartir-equipo').status_code == 403
    assert http.patch(f'/api/v1/clientes/{mundo.cliente_ana.id}/reasignar', json={'equipo_responsable': True}).status_code == 403
    r = http.post('/api/v1/clientes', json={'nombre_cliente': 'Prueba', 'ruc_cedula': '0993333333', 'equipo_responsable': True})
    assert r.status_code == 403
    assert mundo.cliente_ana.equipo_responsable is False


def test_admin_sigue_sin_acceso_a_clientes_compartidos(db, mundo, cliente_http):
    http, actor = cliente_http
    http.patch('/api/v1/clientes/compartir-equipo')
    actor[0] = mundo.admin
    assert http.get('/api/v1/clientes').json() == []
    assert http.get(f'/api/v1/clientes/{mundo.cliente_ana.id}').status_code == 403


@pytest.mark.parametrize('cuerpo', [{}, {'nuevo_responsable_id': None}, {'nuevo_responsable_id': 0},
                                  {'nuevo_responsable_id': 3, 'equipo_responsable': True}])
def test_reasignar_rechaza_destino_ambiguo(db, mundo, cliente_http, cuerpo):
    http, _ = cliente_http
    assert http.patch(f'/api/v1/clientes/{mundo.cliente_ana.id}/reasignar', json=cuerpo).status_code == 422
    assert mundo.cliente_ana.equipo_responsable is False


def test_alta_compartida_disponible_para_el_equipo(db, mundo, cliente_http):
    http, actor = cliente_http
    r = http.post('/api/v1/clientes', json={'nombre_cliente': 'Equipo', 'ruc_cedula': '0994444444',
                                         'equipo_responsable': True, 'observacion': 'Revisión compartida'})
    assert r.status_code == 201
    actor[0] = mundo.beto
    assert http.get(f"/api/v1/clientes/{r.json()['id']}").status_code == 200
    assert db.query(NotaCliente).one().autor_id == mundo.gerente.id


def test_equipo_puede_crear_tareas_propias_y_el_historial_identifica_autor(db, mundo, cliente_http):
    http, _ = cliente_http
    c = mundo.cliente_ana
    http.patch('/api/v1/clientes/compartir-equipo')
    tarea = tarea_service.crear_tarea(db, TareaCrear(titulo='Gestionar certificado', tipo='otro', cliente_id=c.id), mundo.beto)
    assert tarea.usuario_asignado_id == mundo.beto.id
    assert tarea.cliente_equipo_responsable is True
    declaracion = tarea_service.crear_tarea(db, TareaCrear(titulo='IVA', tipo='declaracion', cliente_id=c.id), mundo.beto)
    # La presentación sigue requiriendo a la gerente incluso en un cliente compartido.
    actor = cliente_http[1]
    actor[0] = mundo.beto
    assert http.patch(f'/api/v1/tareas/{declaracion.id}/declarar', json={}).status_code == 403
    assert db.query(Tarea).count() == 2


def test_compartir_no_da_permiso_para_modificar_honorarios(db, mundo, cliente_http):
    http, actor = cliente_http
    http.patch('/api/v1/clientes/compartir-equipo')
    actor[0] = mundo.beto
    c = mundo.cliente_ana
    assert http.put(f'/api/v1/clientes/{c.id}', json={'tarifa_mensual': '30'}).status_code == 403
    assert http.post(f'/api/v1/clientes/{c.id}/mensualidades/2026/11/recibos', json={}).status_code == 403
