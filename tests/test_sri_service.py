"""
Pruebas de app/services/sri_service.py: las fechas límite de declaración del
SRI (Ecuador), calculadas a partir del noveno dígito del RUC.

Es la lógica con más consecuencia si se rompe sin darse cuenta (un cambio
futuro que corra mal el mes, o que deje de manejar el salto de año, generaría
fechas de vencimiento incorrectas para clientes reales) y es pura/sin base de
datos, así que es la candidata ideal para empezar a cubrir con tests.
"""
import pytest

from app.services import sri_service


class TestObtenerNovenoDigito:
    def test_ruc_valido_devuelve_el_noveno_digito(self):
        # índice 8 (0-based) del RUC de 13 dígitos
        assert sri_service.obtener_noveno_digito("1792146739001") == 3

    def test_cedula_de_10_digitos_devuelve_none(self):
        assert sri_service.obtener_noveno_digito("1712345678") is None

    def test_valor_no_numerico_devuelve_none(self):
        assert sri_service.obtener_noveno_digito("179214673900A") is None

    def test_longitud_invalida_devuelve_none(self):
        assert sri_service.obtener_noveno_digito("12345") is None

    def test_vacio_o_none_devuelve_none(self):
        assert sri_service.obtener_noveno_digito("") is None
        assert sri_service.obtener_noveno_digito(None) is None

    def test_espacios_alrededor_se_ignoran(self):
        assert sri_service.obtener_noveno_digito("  1792146739001  ") == 3


class TestFechaIvaMensual:
    def test_mes_normal_se_declara_el_mes_siguiente_mismo_anio(self):
        # noveno dígito 1 -> día 10 (ver DIA_POR_NOVENO_DIGITO)
        fecha = sri_service.fecha_iva_mensual(noveno_digito=1, anio_periodo=2026, mes_periodo=3)
        assert fecha.year == 2026
        assert fecha.month == 4
        assert fecha.day == 10

    def test_diciembre_salta_a_enero_del_anio_siguiente(self):
        fecha = sri_service.fecha_iva_mensual(noveno_digito=5, anio_periodo=2026, mes_periodo=12)
        assert fecha.year == 2027
        assert fecha.month == 1

    @pytest.mark.parametrize(
        "noveno_digito,dia_esperado",
        [(1, 10), (2, 12), (3, 14), (4, 16), (5, 18), (6, 20), (7, 22), (8, 24), (9, 26), (0, 28)],
    )
    def test_dia_segun_noveno_digito(self, noveno_digito, dia_esperado):
        fecha = sri_service.fecha_iva_mensual(noveno_digito, anio_periodo=2026, mes_periodo=1)
        assert fecha.day == dia_esperado


class TestFechaIvaSemestral:
    def test_primer_semestre_se_declara_en_julio_del_mismo_anio(self):
        fecha = sri_service.fecha_iva_semestral(noveno_digito=1, anio_periodo=2026, semestre=1)
        assert fecha == sri_service.date(2026, 7, 10)

    def test_segundo_semestre_se_declara_en_enero_del_anio_siguiente(self):
        fecha = sri_service.fecha_iva_semestral(noveno_digito=1, anio_periodo=2026, semestre=2)
        assert fecha == sri_service.date(2027, 1, 10)


class TestFechaRentaAnual:
    def test_persona_natural_declara_en_marzo_del_anio_siguiente(self):
        fecha = sri_service.fecha_renta_anual(noveno_digito=1, anio_fiscal=2025, tipo_contribuyente="persona_natural")
        assert fecha == sri_service.date(2026, 3, 10)

    def test_sociedad_declara_en_abril_del_anio_siguiente(self):
        fecha = sri_service.fecha_renta_anual(noveno_digito=1, anio_fiscal=2025, tipo_contribuyente="sociedad")
        assert fecha == sri_service.date(2026, 4, 10)


class TestDescribirPeriodo:
    def test_iva_mensual_incluye_nombre_del_mes(self):
        texto = sri_service.describir_periodo("iva_mensual", 2026, 3)
        assert texto == "IVA/Retenciones mensual — Marzo 2026"

    def test_iva_semestral_mes_6_es_primer_semestre(self):
        texto = sri_service.describir_periodo("iva_semestral", 2026, 6)
        assert "1er semestre" in texto

    def test_iva_semestral_mes_12_es_segundo_semestre(self):
        texto = sri_service.describir_periodo("iva_semestral", 2026, 12)
        assert "2do semestre" in texto

    def test_renta_anual_sin_mes_muestra_ejercicio(self):
        texto = sri_service.describir_periodo("renta_anual", 2026, None)
        assert texto == "Impuesto a la Renta anual — Ejercicio 2026"
