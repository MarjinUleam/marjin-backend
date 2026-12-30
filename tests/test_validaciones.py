"""Datos incorrectos enviados a la API real: deben rechazarse con un mensaje legible, nunca con un error 500."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.fechas import hoy_ecuador
from app.core.security import hash_password
from app.main import app
from app.models.categoria_tarea import CategoriaTarea
from app.models.notificacion import Notificacion
from app.models.pago import Pago
from app.models.tarea import Tarea
from app.services.auth_service import autenticar_usuario

CEDULAS = ("1710034065", "0912345675", "1712345678")


@pytest.fixture()
def api(db, mundo):
    """api(usuario).post(...): peticiones con la sesión de ese usuario."""
    app.dependency_overrides[get_db] = lambda: db
    cliente = TestClient(app, raise_server_exceptions=False)

    def como(usuario):
        app.dependency_overrides[get_current_user] = lambda: usuario
        return cliente

    yield como
    app.dependency_overrides.clear()


def rechaza(respuesta, texto):
    assert 400 <= respuesta.status_code < 500, (respuesta.status_code, respuesta.text)
    detalle = respuesta.json()["detail"]
    assert isinstance(detalle, str) and texto.lower() in detalle.lower(), detalle


def nuevo_usuario(mundo, **cambios):
    return {"nombre": "María D'Angelo Agüero", "cedula": CEDULAS[0], "email": "Maria@Empresa.com",
            "numero_telefonico": "0991234567", "fecha_nacimiento": "1995-05-10",
            "rol_id": mundo.ana.rol_id, **cambios}


@pytest.mark.parametrize("cambios, texto", [
    ({"nombre": "   "}, "Nombre: es obligatorio"),
    ({"nombre": "Ana 123"}, "solo puede contener letras"),
    ({"nombre": "A" * 101}, "máximo 100"),
    ({"cedula": "1234567890"}, "cédula"),
    ({"email": "sin-arroba"}, "Correo electrónico"),
    ({"numero_telefonico": "12345"}, "09"),
    ({"numero_telefonico": "0221234567"}, "09"),
    ({"fecha_nacimiento": "2090-01-01"}, "nacimiento"),
    ({"fecha_nacimiento": "ayer"}, "no es una fecha válida"),
    ({"rol_id": 999}, "rol"),
])
def test_usuario_con_datos_incorrectos(api, mundo, cambios, texto):
    rechaza(api(mundo.admin).post("/api/v1/usuarios", json=nuevo_usuario(mundo, **cambios)), texto)


def test_usuario_no_repite_correo_ni_cedula(api, mundo, db):
    http = api(mundo.admin)
    creado = http.post("/api/v1/usuarios", json=nuevo_usuario(mundo))
    assert creado.status_code == 201, creado.text
    assert creado.json()["email"] == "maria@empresa.com"
    rechaza(http.post("/api/v1/usuarios", json=nuevo_usuario(mundo, email="otra@empresa.com")), "cédula ya está registrada")
    rechaza(http.post("/api/v1/usuarios", json=nuevo_usuario(mundo, cedula="0912345675", email="MARIA@empresa.com")), "correo ya está")

    ruta = f"/api/v1/usuarios/{mundo.beto.id}"
    rechaza(http.put(ruta, json={"email": "maria@EMPRESA.com"}), "correo ya está")
    rechaza(http.put(ruta, json={"cedula": CEDULAS[0]}), "cédula ya está")
    rechaza(http.put(ruta, json={"nombre": None}), "Nombre: es obligatorio")
    rechaza(http.put(ruta, json={"rol_id": 999}), "rol")
    # Los datos antiguos que no cumplen las reglas no impiden editar lo demás.
    assert http.put(ruta, json={"cedula": mundo.beto.cedula, "genero": "masculino"}).status_code == 200


def test_correo_de_acceso_no_distingue_mayusculas(db, mundo):
    mundo.ana.password_hash = hash_password("secreta1")
    db.commit()
    assert autenticar_usuario(db, " ANA.Trabajadora@empresa.test ", "secreta1").id == mundo.ana.id


def test_contrasena_nueva_distinta_de_la_temporal(api, db, mundo):
    mundo.ana.password_hash = hash_password("12345678")
    mundo.ana.debe_cambiar_password = True
    db.commit()
    http = api(mundo.ana)
    rechaza(http.put("/api/v1/auth/me", json={"password": "12345678"}), "distinta de la actual")
    rechaza(http.put("/api/v1/auth/me", json={"password": "        "}), "espacios")
    rechaza(http.put("/api/v1/auth/me", json={"password": "a" * 73}), "larga")
    rechaza(http.put("/api/v1/auth/me", json={"numero_telefonico": "abc"}), "09")
    assert mundo.ana.debe_cambiar_password
    assert http.put("/api/v1/auth/me", json={"password": "otra-clave"}).json()["debe_cambiar_password"] is False


def test_no_se_pasan_clientes_a_un_administrador(api, mundo):
    ruta = f"/api/v1/usuarios/{mundo.beto.id}/reasignar"
    rechaza(api(mundo.admin).patch(ruta, json={"nuevo_responsable_id": mundo.admin.id}), "administrador")


@pytest.mark.parametrize("cambios, texto", [
    ({"nombre_cliente": " "}, "Nombre del cliente: es obligatorio"),
    ({"nombre_cliente": "12345"}, "debe contener letras"),
    ({"nombre_cliente": "x" * 151}, "máximo 150"),
    ({"ruc_cedula": "1790012345"}, "RUC o la cédula"),
    ({"telefono": "llamar luego"}, "teléfono"),
    ({"email": "correo@"}, "correo"),
    ({"sistema_facturacion": "x" * 151}, "máximo 150"),
    ({"tipo_contribuyente": "sociedad"}, "RUC"),
    ({"inicio_servicio": "0026-01-01"}, "inicio del servicio"),
    ({"inicio_servicio": "2099-01-01"}, "inicio del servicio"),
    ({"tarifa_mensual": -5}, "Honorarios mensuales"),
    ({"tarifa_mensual": "10.555"}, "2 decimales"),
    ({"dia_atencion": 31}, "Día acordado"),
])
def test_cliente_con_datos_incorrectos(api, mundo, cambios, texto):
    datos = {"nombre_cliente": "Comercial Ñandú 2000", "ruc_cedula": CEDULAS[0], **cambios}
    rechaza(api(mundo.gerente).post("/api/v1/clientes", json=datos), texto)


def test_editar_cliente(api, mundo):
    http, ruta = api(mundo.gerente), f"/api/v1/clientes/{mundo.cliente_ana.id}"
    assert http.post("/api/v1/clientes", json={"nombre_cliente": "Otro", "ruc_cedula": CEDULAS[0]}).status_code == 201
    rechaza(http.put(ruta, json={"ruc_cedula": CEDULAS[0]}), "Ya existe un cliente")
    rechaza(http.put(ruta, json={"nombre_cliente": None}), "obligatorio")
    rechaza(http.put(ruta, json={"telefono": "abc"}), "teléfono")
    bien = http.put(ruta, json={"nombre_cliente": "  Ana S.A. ", "telefono": "", "email": " "})
    assert bien.status_code == 200, bien.text
    assert (bien.json()["nombre_cliente"], bien.json()["telefono"], bien.json()["email"]) == ("Ana S.A.", None, None)


def test_dato_antiguo_invalido_no_impide_editar_el_cliente(api, db, mundo):
    mundo.cliente_ana.telefono, mundo.cliente_ana.email = "ext. 5", "sin correo"
    db.commit()
    datos = {"nombre_cliente": "Nombre Nuevo", "telefono": "ext. 5", "email": "sin correo"}
    assert api(mundo.gerente).put(f"/api/v1/clientes/{mundo.cliente_ana.id}", json=datos).status_code == 200


@pytest.mark.parametrize("cambios, texto", [
    ({"titulo": "   "}, "Título: es obligatorio"),
    ({"titulo": "x" * 201}, "máximo 200"),
    ({"fecha_vencimiento": "2020-01-01"}, "anterior a hoy"),
    ({"fecha_vencimiento": "9999-12-31"}, "Revisa el año"),
    ({"categoria_id": 999}, "tarea frecuente"),
    ({"monto": -1}, "Monto: debe ser mayor que 0"),
    ({"monto": "abc"}, "no es un número válido"),
])
def test_tarea_con_datos_incorrectos(api, mundo, cambios, texto):
    datos = {"titulo": "Revisar", "usuario_asignado_id": mundo.ana.id, **cambios}
    rechaza(api(mundo.gerente).post("/api/v1/tareas", json=datos), texto)


@pytest.fixture()
def tarea(db, mundo):
    fila = Tarea(titulo="T" * 200, usuario_asignado_id=mundo.ana.id, asignado_por_id=mundo.gerente.id,
                 cliente_id=mundo.cliente_ana.id, tipo="declaracion")
    db.add(fila)
    db.commit()
    return fila


def test_detalle_de_tarea(api, db, mundo, tarea):
    http, ruta = api(mundo.gerente), f"/api/v1/tareas/{tarea.id}"
    rechaza(http.put(ruta, json={"titulo": None}), "Título: es obligatorio")
    rechaza(http.put(ruta, json={"clasificacion": None}), "Clasificación: es obligatorio")
    rechaza(http.post(f"{ruta}/comentarios", json={"comentario": "  "}), "Comentario: es obligatorio")
    rechaza(http.patch(f"{ruta}/checklist", json={"paso_compras_subidas": "x" * 151}), "máximo 150")
    rechaza(http.patch(f"{ruta}/reasignar", json={"nuevo_usuario_id": mundo.beto.id, "motivo": "     "}), "Motivo")
    # Un título y un motivo largos no caben juntos en la notificación: se recorta.
    assert http.patch(f"{ruta}/reasignar", json={"nuevo_usuario_id": mundo.beto.id, "motivo": "m" * 500}).status_code == 200
    assert api(mundo.beto).patch(f"{ruta}/reasignar", json={"nuevo_usuario_id": mundo.ana.id, "motivo": "m" * 500}).status_code == 200
    assert max(len(n.mensaje) for n in db.query(Notificacion)) == 300


def test_dinero_no_admite_fechas_futuras(api, mundo, cuentas):
    http = api(mundo.gerente)
    manana = (hoy_ecuador() + timedelta(days=1)).isoformat()
    movimiento = {"cuenta_id": cuentas.caja.id, "tipo": "ingreso", "concepto": "otro", "monto": 5}
    transferencia = {"cuenta_origen_id": cuentas.caja.id, "cuenta_destino_id": cuentas.pichincha.id, "monto": 5}
    for ruta, datos in (("movimientos", movimiento), ("transferencias", transferencia)):
        rechaza(http.post(f"/api/v1/dinero/{ruta}", json={**datos, "fecha": manana}), "futuro")
        rechaza(http.post(f"/api/v1/dinero/{ruta}", json={**datos, "fecha": "0026-01-01"}), "año")
        assert http.post(f"/api/v1/dinero/{ruta}", json={**datos, "fecha": hoy_ecuador().isoformat()}).status_code == 201
    rechaza(http.get("/api/v1/dinero/movimientos?desde=2026-02-01&hasta=2026-01-01"), "posterior")
    rechaza(http.get("/api/v1/exportar/pagos?fecha_desde=2026-02-01&fecha_hasta=2026-01-01"), "posterior")


def test_la_caja_no_puede_ser_negativa_pero_un_banco_si(api, mundo, cuentas):
    http, hoy = api(mundo.gerente), hoy_ecuador().isoformat()
    rechaza(http.post("/api/v1/dinero/cuentas", json={"nombre": " ", "tipo": "banco"}), "Nombre: es obligatorio")
    rechaza(http.post("/api/v1/dinero/cuentas", json={"nombre": "Caja 2", "tipo": "caja", "saldo_inicial": -1}), "negativo")
    rechaza(http.put(f"/api/v1/dinero/cuentas/{cuentas.caja.id}", json={"saldo_inicial": -1}), "negativo")
    assert http.put(f"/api/v1/dinero/cuentas/{cuentas.pichincha.id}", json={"saldo_inicial": -1}).status_code == 200
    contado = {"saldo_contado": -3, "observacion": "Sobregiro"}
    rechaza(http.put(f"/api/v1/dinero/cuadre/{hoy}/{cuentas.caja.id}", json=contado), "negativo")
    assert http.put(f"/api/v1/dinero/cuadre/{hoy}/{cuentas.guayaquil.id}", json=contado).status_code == 200


def test_estado_del_pago(api, db, mundo, tarea):
    pago = Pago(tarea_id=tarea.id, monto=10, estado="pendiente")
    db.add(pago)
    db.commit()
    ruta = f"/api/v1/pagos/{pago.id}/marcar"
    rechaza(api(mundo.ana).patch(ruta, json={"estado": "regalado"}), "Estado: no es una opción válida")
    assert api(mundo.gerente).patch(ruta, json={"estado": "pagado"}).status_code == 200
    avisos = db.query(Notificacion).count()
    assert api(mundo.gerente).patch(ruta, json={"estado": "pagado"}).status_code == 200
    assert db.query(Notificacion).count() == avisos  # el doble clic no repite el aviso
    rechaza(api(mundo.ana).patch(ruta, json={"estado": "pendiente"}), "Solo el Gerente")
    assert api(mundo.gerente).patch(ruta, json={"estado": "pendiente"}).json()["fecha_pago"] is None


def test_plantillas_archivos_y_calendario(api, db, mundo, tarea):
    http = api(mundo.gerente)
    rechaza(http.post("/api/v1/categorias-tarea", json={"nombre": "  "}), "Nombre: es obligatorio")
    rechaza(http.post("/api/v1/categorias-tarea", json={"nombre": "X", "precio_sugerido": "123456789.00"}), "demasiado grande")
    inactiva = CategoriaTarea(nombre="Vieja", activo=False)
    db.add(inactiva)
    db.commit()
    rechaza(http.post("/api/v1/tareas", json={"titulo": "T", "usuario_asignado_id": mundo.ana.id, "categoria_id": inactiva.id}), "desactivada")
    vacio = {"archivo": ("vacio.pdf", b"")}
    rechaza(http.post(f"/api/v1/tareas/{tarea.id}/documentos", files=vacio), "vacío")
    rechaza(http.post("/api/v1/recursos-compartidos?nombre=%20", files=vacio), "Nombre: es obligatorio")
    rechaza(http.post("/api/v1/vencimientos/generar", json={"anio": 0}), "Año")
    rechaza(http.get("/api/v1/vencimientos?proximos_dias=99999999999"), "730")
