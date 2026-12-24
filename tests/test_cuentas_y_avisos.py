from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.security import decode_access_token, verify_password
from app.main import app
from app.models.usuario import Usuario
from app.schemas.auth import UsuarioActual
from app.schemas.usuario import UsuarioRespuesta
from app.services.notificacion_service import crear_notificacion, listar_notificaciones, marcar_como_leida


def test_alta_entrega_clave_temporal_y_conserva_login_con_correo(db, mundo):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: mundo.admin
    try:
        with TestClient(app) as client:
            response = client.post('/api/v1/usuarios', json={
                'nombre': 'Persona Nueva', 'cedula': '0911111110',
                'email': 'persona.nueva@empresa.com', 'numero_telefonico': '0991234567',
                'rol_id': mundo.ana.rol_id,
            })
            assert response.status_code == 201, response.text
            data = response.json()
            password = data['password_temporal']
            assert len(password) >= 12
            user = db.get(Usuario, data['id'])
            assert verify_password(password, user.password_hash)
            assert user.debe_cambiar_password
            assert 'password_temporal' not in UsuarioRespuesta.model_validate(user).model_dump()
            assert 'password_hash' not in data

            login = client.post('/api/v1/auth/login', data={'username': user.email, 'password': password})
            assert login.status_code == 200
            assert decode_access_token(login.json()['access_token'])['sub'] == str(user.id)
            app.dependency_overrides[get_current_user] = lambda: user
            profile = client.get('/api/v1/auth/me')
            assert profile.status_code == 200
            assert profile.json()['email'] == user.email
            assert set(profile.json()) == set(UsuarioActual.model_fields)
    finally:
        app.dependency_overrides.clear()


def test_solo_administrador_recibe_claves_de_cuentas_nuevas(db, mundo):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: mundo.ana
    try:
        with TestClient(app) as client:
            response = client.post('/api/v1/usuarios', json={
                'nombre': 'Otra Persona', 'cedula': '0912222221', 'email': 'otra@empresa.com',
                'numero_telefonico': '0991234567', 'rol_id': mundo.ana.rol_id,
            })
            assert response.status_code == 403
            assert db.query(Usuario).filter_by(email='otra@empresa.com').first() is None
    finally:
        app.dependency_overrides.clear()


def test_avisos_siguen_disponibles_en_la_aplicacion(db, mundo):
    notice = crear_notificacion(db, mundo.ana.id, 'requisitos_listos', 1, 'tarea', 'Preparación lista')
    assert [n.id for n in listar_notificaciones(db, mundo.ana.id, True)] == [notice.id]
    assert listar_notificaciones(db, mundo.beto.id, True) == []
    assert marcar_como_leida(db, notice.id, mundo.beto.id) is None
    assert marcar_como_leida(db, notice.id, mundo.ana.id).leida
    assert listar_notificaciones(db, mundo.ana.id, True) == []
