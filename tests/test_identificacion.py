import pytest

from app.core.identificacion import es_cedula_valida, es_documento_valido, es_ruc_valido


@pytest.mark.parametrize("cedula", ["1710034065", "0926687856", "3050000003"])
def test_cedulas_validas(cedula):
    assert es_cedula_valida(cedula)


@pytest.mark.parametrize("cedula", [
    "1710034064",  # verificador incorrecto
    "2510034063",  # provincia inexistente
    "0010034065",  # provincia 00
    "1760034060",  # tercer dígito mayor que 5
    "171003406", "17100340655", "17100A4065", "", None,
])
def test_cedulas_invalidas(cedula):
    assert not es_cedula_valida(cedula)


def test_ruc():
    assert es_ruc_valido("1710034065001")
    assert es_ruc_valido("1790012345001")  # sociedad
    assert es_ruc_valido("1760001550001")  # entidad pública
    assert not es_ruc_valido("1710034064001")  # cédula base incorrecta
    assert not es_ruc_valido("1710034065000")  # sin establecimiento
    assert not es_ruc_valido("1770012345001")  # tercer dígito no asignado
    assert es_documento_valido("1710034065")
    assert es_documento_valido("1710034065001")
    assert not es_documento_valido("1234567890")
