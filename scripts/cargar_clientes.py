#!/usr/bin/env python3
"""Valida, simula o aplica un lote preparado de clientes, sin actualizar existentes."""
from __future__ import annotations

import argparse
from datetime import date
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

DATOS_INTEGRADOS = None


class ErrorCarga(RuntimeError):
    """Error que puede mostrarse sin revelar datos ni configuración sensible."""


def bootstrap(backend=None, config=None, *, solo_validar=False) -> Path:
    candidatos = [Path(backend)] if backend else [Path('/opt/marjin/backend')]
    if not backend:
        for base in (Path(__file__).resolve().parent, Path.cwd()):
            for padre in (base, *base.parents):
                candidatos.extend((padre, padre / 'Backend'))
    ubicacion = next((p.resolve() for p in candidatos if (p / 'app/schemas/cliente.py').is_file()), None)
    if ubicacion is None:
        raise ErrorCarga('No se encontró el backend; indica su carpeta con --backend.')
    sys.path.insert(0, str(ubicacion))
    if not solo_validar:
        from dotenv import load_dotenv
        opciones = [Path(config)] if config else [Path('/etc/marjin/marjin.env'), ubicacion / '.env']
        archivo = next((p for p in opciones if p.is_file()), None)
        if config and archivo is None:
            raise ErrorCarga('No se encontró el archivo de configuración indicado.')
        if archivo:
            load_dotenv(archivo, override=config is not None or archivo == Path('/etc/marjin/marjin.env'))
    return ubicacion


def leer_payload(archivo=None, backend=None) -> dict:
    if archivo is None:
        if DATOS_INTEGRADOS is not None:
            return DATOS_INTEGRADOS
        ubicacion = Path(backend) if backend else Path(__file__).resolve().parents[1]
        archivo = ubicacion / 'datos/clientes_preparados.json'
    try:
        return json.loads(Path(archivo).read_text(encoding='utf-8-sig'))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ErrorCarga('No se pudo leer el JSON de clientes. Actualiza el backend o indica --archivo.') from None


def preparar_filas(payload: dict) -> dict:
    from pydantic import EmailStr, TypeAdapter, ValidationError
    from app.schemas.cliente import ClienteCrear
    from app.services.sri_service import DIA_POR_NOVENO_DIGITO, obtener_noveno_digito

    if not isinstance(payload, dict) or not isinstance(payload.get('clientes'), list):
        raise ErrorCarga('El JSON debe contener una lista de clientes.')
    origen = payload.get('origen')
    if not isinstance(origen, dict) or not all(isinstance(origen.get(c), str) and origen[c].strip()
                                             for c in ('archivo', 'sha256', 'hoja')):
        raise ErrorCarga('Faltan los metadatos del archivo de origen.')
    if not re.fullmatch(r'[0-9a-fA-F]{64}', origen['sha256']):
        raise ErrorCarga('La huella del archivo de origen no es válida.')
    pendientes, grupos = [], {}
    campos = set(ClienteCrear.model_fields) - {'usuario_responsable_id'}
    limites = {'nombre_cliente': 150, 'ruc_cedula': 20, 'medio_declaracion': 150,
               'sistema_facturacion': 150, 'telefono': 20, 'email': 150, 'observacion': 5000}
    for indice, entrada in enumerate(payload['clientes'], 1):
        fila = entrada.get('fila', indice) if isinstance(entrada, dict) else indice
        if not isinstance(fila, int) or isinstance(fila, bool) or fila < 1:
            pendientes.append({'fila': indice, 'razones': ['Número de fila inválido.']})
            continue
        if not isinstance(entrada, dict) or not isinstance(entrada.get('datos'), dict):
            pendientes.append({'fila': fila, 'razones': ['La fila no contiene datos válidos.']})
            continue
        incidencias = entrada.get('incidencias', [])
        if not isinstance(incidencias, list) or any(not isinstance(i, str) for i in incidencias):
            pendientes.append({'fila': fila, 'razones': ['La lista de incidencias no es válida.']})
            continue
        if incidencias:
            # Las incidencias externas pueden contener identificadores o nombres: no volcarlas al log.
            pendientes.append({'fila': fila, 'razones': ['Incidencias del archivo de origen; revisar esta fila.']})
            continue
        datos, razones = dict(entrada['datos']), []
        if set(datos) - campos:
            razones.append('La fila contiene campos no admitidos.')
        for campo in campos:
            valor = datos.get(campo)
            if isinstance(valor, str):
                valor = valor.strip()
                datos[campo] = valor or None
            if campo in limites and valor is not None and (not isinstance(valor, str) or len(valor) > limites[campo]):
                razones.append(f'Longitud o tipo no válido en {campo}.')
        documento = datos.get('ruc_cedula')
        if not isinstance(documento, str) or not re.fullmatch(r'(?:[0-9]{10}|[0-9]{13})', documento):
            razones.append('El documento debe contener 10 o 13 dígitos, conservando sus ceros iniciales.')
        if not datos.get('nombre_cliente'):
            razones.append('Falta el nombre del cliente.')
        if datos.get('regimen_tributario') is None:
            datos['regimen_tributario'] = 'por_confirmar' if isinstance(documento, str) and len(documento) == 13 else None
        telefono = datos.get('telefono')
        if telefono is not None and (not isinstance(telefono, str) or not re.fullmatch(r'[0-9]{10}', telefono)):
            razones.append('El teléfono debe contener 10 dígitos o quedar vacío.')
        if datos.get('email') is not None:
            try:
                datos['email'] = str(TypeAdapter(EmailStr).validate_python(datos['email']))
            except ValidationError:
                razones.append('El correo electrónico no es válido.')
        try:
            validado = ClienteCrear.model_validate(datos)
            if validado.regimen_tributario == 'rimpe_negocio_popular' and validado.periodicidad_iva not in (None, 'no_aplica'):
                razones.append('Negocio Popular solo admite periodicidad de IVA No aplica.')
            referencia = DIA_POR_NOVENO_DIGITO.get(obtener_noveno_digito(validado.ruc_cedula))
            if referencia is not None and validado.dia_atencion is not None and validado.dia_atencion > referencia:
                razones.append('El día de atención supera el día de referencia del RUC.')
        except ValidationError as error:
            campos_invalidos = sorted({str(e['loc'][0]) for e in error.errors() if e['loc']})
            razones.append('Validación pendiente en: ' + ', '.join(campos_invalidos) + '.')
        if razones:
            pendientes.append({'fila': fila, 'razones': list(dict.fromkeys(razones))})
            continue
        normalizado = {'fila': fila, 'datos': validado.model_dump(exclude={'usuario_responsable_id'})}
        grupos.setdefault(documento, []).append(normalizado)
    validas = []
    for grupo in grupos.values():
        if any(f['datos'] != grupo[0]['datos'] for f in grupo[1:]):
            pendientes.extend({'fila': f['fila'], 'razones': ['Documento repetido con datos distintos; revisar identidad.']} for f in grupo)
        else:
            validas.append(grupo[0])
            pendientes.extend({'fila': f['fila'], 'razones': ['Documento repetido en el mismo archivo.']} for f in grupo[1:])
    return {'origen': dict(origen), 'total': len(payload['clientes']),
            'validas': sorted(validas, key=lambda f: f['fila']), 'pendientes': sorted(pendientes, key=lambda f: f['fila'])}


def _comprobar_esquema(db, modelos):
    from sqlalchemy import inspect
    inspector = inspect(db.connection())
    tablas = set(inspector.get_table_names())
    for modelo in modelos:
        tabla = modelo.__tablename__
        if tabla not in tablas:
            raise ErrorCarga('El backend necesita sus migraciones antes de importar clientes.')
        columnas = {c['name']: c for c in inspector.get_columns(tabla)}
        if set(modelo.__table__.columns.keys()) - columnas.keys():
            raise ErrorCarga('El esquema instalado no es compatible con esta importación.')
        if tabla == 'clientes':
            longitud = getattr(columnas['medio_declaracion']['type'], 'length', None)
            if longitud is not None and longitud < 150:
                raise ErrorCarga('Falta ampliar el medio de declaración a 150 caracteres mediante las migraciones.')


def _elegir_usuarios(db, Usuario, gerente_email, responsable_email):
    from sqlalchemy import func
    consulta = db.query(Usuario).filter(Usuario.activo.is_(True), Usuario.rol.has(codigo='gerente'))
    if gerente_email:
        consulta = consulta.filter(func.lower(Usuario.email) == gerente_email.strip().lower())
    gerentes = consulta.all()
    if len(gerentes) != 1:
        raise ErrorCarga('Indica --gerente-email para identificar una única gerente activa.')
    gerente = gerentes[0]
    if not responsable_email or responsable_email.strip().lower() == gerente.email.lower():
        return gerente, gerente
    candidatas = db.query(Usuario).filter(Usuario.activo.is_(True),
        Usuario.rol.has(codigo='trabajador'), func.lower(Usuario.email) == responsable_email.strip().lower()).all()
    if len(candidatas) != 1:
        raise ErrorCarga('La responsable indicada debe ser una única trabajadora activa.')
    return gerente, candidatas[0]


def importar_clientes(plan: dict, *, aplicar=False, gerente_email=None, responsable_email=None,
                      session_factory=None, anio=None) -> dict:
    # Importar aquí, después del bootstrap: --validar nunca inicializa la configuración ni el motor de BD.
    from sqlalchemy.exc import IntegrityError, SQLAlchemyError
    from app.models.auditoria import Auditoria
    from app.models.calendario_vencimiento import CalendarioVencimientoSRI
    from app.models.cliente import Cliente
    from app.models.gestion_cliente import NotaCliente
    from app.models.rol import Rol
    from app.models.usuario import Usuario
    from app.services.calendario_service import generar_vencimientos_de_cliente
    from app.services.cliente_service import _validar_dia_atencion
    if session_factory is None:
        from app.core.database import SessionLocal
        session_factory = SessionLocal
    ejercicio = date.today().year if anio is None else anio
    if not isinstance(ejercicio, int) or isinstance(ejercicio, bool) or not 2000 <= ejercicio <= 2100:
        raise ErrorCarga('El año de planificación no es válido.')
    resultado = {'total': plan['total'], 'validos': len(plan['validas']), 'nuevos': 0,
                 'omitidos': 0, 'creados': 0, 'vencimientos': 0,
                 'pendientes': list(plan['pendientes']), 'aplicado': bool(aplicar)}
    try:
        with session_factory() as db, db.begin():
            _comprobar_esquema(db, (Usuario, Rol, Cliente, NotaCliente, Auditoria, CalendarioVencimientoSRI))
            gerente, responsable = _elegir_usuarios(db, Usuario, gerente_email, responsable_email)
            documentos = [f['datos']['ruc_cedula'] for f in plan['validas']]
            existentes = {r[0] for r in db.query(Cliente.ruc_cedula).filter(Cliente.ruc_cedula.in_(documentos)).all()}
            for fila in plan['validas']:
                if fila['datos']['ruc_cedula'] in existentes:
                    resultado['omitidos'] += 1
                    continue
                resultado['nuevos'] += 1
                if not aplicar:
                    continue
                datos = dict(fila['datos'])
                observacion = datos.pop('observacion', None)
                _validar_dia_atencion(datos['ruc_cedula'], datos.get('dia_atencion'))
                cliente = Cliente(**datos, usuario_responsable_id=responsable.id, creado_por_id=gerente.id)
                db.add(cliente)
                db.flush()
                if observacion:
                    db.add(NotaCliente(cliente_id=cliente.id, autor_id=gerente.id, contenido=observacion))
                db.add(Auditoria(usuario_id=gerente.id, accion='crear', tabla_afectada='clientes',
                    registro_id=cliente.id, detalle=f"Importación CLI de clientes desde Excel; fila {fila['fila']} de la hoja de origen."))
                for periodo in (ejercicio, ejercicio + 1):
                    resultado['vencimientos'] += generar_vencimientos_de_cliente(db, cliente, periodo)
                resultado['creados'] += 1
            if aplicar:
                db.flush()
    except IntegrityError:
        raise ErrorCarga('No se importó ninguna fila: se detectó un conflicto de datos o un alta concurrente. Repite primero la simulación.') from None
    except SQLAlchemyError:
        raise ErrorCarga('No se pudo completar la operación de base de datos; las altas del lote se revirtieron.') from None
    return resultado


def mostrar_resumen(resultado):
    print(f"Filas: {resultado['total']} | Válidas: {resultado.get('validos', len(resultado.get('validas', [])))} | Pendientes: {len(resultado['pendientes'])}")
    if 'aplicado' in resultado:
        print(f"Modo: {'aplicar' if resultado['aplicado'] else 'simular'} | Nuevos: {resultado['nuevos']} | Existentes omitidos: {resultado['omitidos']} | Creados: {resultado['creados']} | Vencimientos: {resultado['vencimientos']}")
    for pendiente in resultado['pendientes']:
        print(f"Fila {pendiente['fila']}: {'; '.join(pendiente['razones'])}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archivo', help='Otro JSON; por defecto usa los datos integrados o datos/clientes_preparados.json del backend.')
    parser.add_argument('--backend', help='Carpeta del backend instalado.')
    parser.add_argument('--config', help='Archivo de entorno del backend; no se carga con --validar.')
    parser.add_argument('--gerente-email', help='Gerente activa que realiza la importación.')
    parser.add_argument('--responsable-email', help='Trabajadora activa responsable; por defecto, la gerente.')
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument('--validar', dest='modo', action='store_const', const='validar', help='Validación sin configuración ni base de datos.')
    modo.add_argument('--simular', dest='modo', action='store_const', const='simular', help='Consulta coincidencias sin escribir (predeterminado).')
    modo.add_argument('--aplicar', dest='modo', action='store_const', const='aplicar', help='Confirma las altas en una sola transacción.')
    parser.set_defaults(modo='simular')
    argumentos = parser.parse_args(argv)
    try:
        backend = bootstrap(argumentos.backend, argumentos.config, solo_validar=argumentos.modo == 'validar')
        plan = preparar_filas(leer_payload(argumentos.archivo, backend))
        if argumentos.modo == 'validar':
            resultado = plan
        else:
            # Settings busca .env en CWD: un archivo ajeno puede interferir aunque ya
            # se haya cargado la configuración correcta. No importar DB antes de aquí.
            anterior = Path.cwd()
            with TemporaryDirectory(prefix='marjin-carga-') as temporal:
                try:
                    os.chdir(temporal)
                    resultado = importar_clientes(plan,
                        aplicar=argumentos.modo == 'aplicar', gerente_email=argumentos.gerente_email,
                        responsable_email=argumentos.responsable_email)
                finally:
                    os.chdir(anterior)
        mostrar_resumen(resultado)
        return 0
    except ErrorCarga as error:
        print(f'ERROR: {error}', file=sys.stderr)
    except ImportError:
        print('ERROR: Usa el backend actualizado, su entorno Python y su archivo de configuración.', file=sys.stderr)
    except Exception:
        print('ERROR: No se pudo completar la carga. Revisa el formato y la configuración del backend sin compartir secretos.', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
