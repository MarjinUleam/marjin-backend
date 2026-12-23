import pytest
from fastapi import HTTPException
from sqlalchemy import event

from app.core.deps import get_current_user
from app.core.security import create_access_token, generar_token_archivo


@pytest.mark.parametrize("sub", [None, "abc", "1.0", "-1", "0", "", "2147483648", "9" * 5000, "١"])
def test_subject_invalido_responde_401(db, sub):
    token = create_access_token({} if sub is None else {"sub": sub})
    with pytest.raises(HTTPException) as error:
        get_current_user(token=token, db=db)
    assert error.value.status_code == 401
    assert error.value.headers == {"WWW-Authenticate": "Bearer"}


def test_token_de_descarga_no_es_sesion(db):
    with pytest.raises(HTTPException) as error:
        get_current_user(token=generar_token_archivo("/uploads/documentos/prueba.pdf"), db=db)
    assert error.value.status_code == 401


def test_sesion_carga_usuario_y_rol_en_una_consulta(db, mundo):
    usuario_id = mundo.ana.id
    db.expunge_all()
    consultas = []
    def contar(*args):
        consultas.append(args[2])
    event.listen(db.bind, "before_cursor_execute", contar)
    try:
        usuario = get_current_user(token=create_access_token({"sub": str(usuario_id)}), db=db)
        assert usuario.id == usuario_id
        assert usuario.rol.codigo == "trabajador"
        assert len(consultas) == 1
    finally:
        event.remove(db.bind, "before_cursor_execute", contar)


def test_usuario_desactivado_no_puede_usar_token_anterior(db, mundo):
    mundo.ana.activo = False
    db.commit()
    with pytest.raises(HTTPException) as error:
        get_current_user(token=create_access_token({"sub": str(mundo.ana.id)}), db=db)
    assert error.value.status_code == 401
