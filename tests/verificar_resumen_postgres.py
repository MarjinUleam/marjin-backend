"""QA opcional: PostgreSQL temporal local; nunca usa la base configurada de MARJIN."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from threading import Barrier
from types import SimpleNamespace


def main():
    backend = Path(__file__).resolve().parents[1]
    binarios = Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'PostgreSQL/18/bin'
    if not (binarios / 'initdb.exe').is_file():
        raise RuntimeError('Esta QA requiere los binarios locales de PostgreSQL 18')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); puerto = sock.getsockname()[1]
    anterior = Path.cwd()
    with tempfile.TemporaryDirectory(prefix='marjin-qa-resumen-pg-') as temporal:
        raiz = Path(temporal).resolve()
        assert raiz.parent == Path(tempfile.gettempdir()).resolve() and raiz.name.startswith('marjin-qa-resumen-pg-')
        datos = raiz / 'data'
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        def ejecutar(comando):
            # pg_ctl en Windows puede conservar pipes heredados en el servidor.
            # Un archivo de salida permite esperar al lanzador sin bloquearse.
            with (raiz / 'comandos.log').open('ab') as log:
                r = subprocess.run(comando, stdout=log, stderr=subprocess.STDOUT, timeout=45, creationflags=flags)
            if r.returncode:
                raise RuntimeError('Fallo al gestionar el PostgreSQL exclusivo de QA')
        activo = False
        engine = None
        try:
            ejecutar([str(binarios / 'initdb.exe'), '-D', str(datos), '-U', 'qa_resumen', '--auth=trust', '--encoding=UTF8', '--locale=C'])
            activo = True
            ejecutar([str(binarios / 'pg_ctl.exe'), '-D', str(datos), '-l', str(raiz / 'postgres.log'), '-o', f'-h 127.0.0.1 -p {puerto}', '-w', 'start'])
            os.chdir(raiz)
            os.environ['DATABASE_URL'] = f'postgresql://qa_resumen@127.0.0.1:{puerto}/postgres'
            os.environ['SECRET_KEY'] = 'exclusivo-qa-sin-cuentas-reales'
            sys.path.insert(0, str(backend))
            import app.models
            from app.core.database import Base
            from app.models.rol import Rol
            from app.models.usuario import Usuario
            from app.models.cliente import Cliente
            from app.models.gestion_cliente import CargoMensual, ReciboMensual
            from app.models.movimiento_dinero import MovimientoDinero
            from app.models.tarea import Tarea
            from app.models.pago import Pago
            from app.models.cuenta_dinero import CuentaDinero
            from app.models.auditoria import Auditoria
            from app.services import resumen_gerente_service as servicio
            from sqlalchemy import create_engine
            from sqlalchemy.orm import sessionmaker
            from fastapi import HTTPException
            class Fecha(date):
                @classmethod
                def today(cls): return cls(2026, 11, 20)
            servicio.date = Fecha
            engine = create_engine(os.environ['DATABASE_URL'])
            Base.metadata.create_all(engine)
            factory = sessionmaker(bind=engine, autoflush=False)
            with factory.begin() as db:
                rol = Rol(codigo='gerente', nombre='Gerente'); db.add(rol); db.flush()
                gerente = Usuario(rol_id=rol.id, nombre='Gerente ficticia', cedula='0000000001', email='gerente@qa.example', password_hash='sin-acceso-real', activo=True)
                db.add(gerente); db.flush(); gerente_id = gerente.id
                clientes = [Cliente(nombre_cliente='Cliente QA '+str(i), ruc_cedula=f'{i:010}', usuario_responsable_id=gerente.id, creado_por_id=gerente.id, inicio_servicio=date(2026, 1, 1), tarifa_mensual=Decimal(str(monto))) for i,monto in ((1,30),(2,40))]
                db.add_all(clientes); db.flush(); segundo_id = clientes[1].id
                cargos = [CargoMensual(cliente_id=clientes[0].id, anio=2026, mes=m, monto=Decimal(str(importe))) for m,importe in ((10,20),(11,30))]
                db.add_all(cargos)
                caja = CuentaDinero(nombre='Caja QA', tipo='caja'); db.add(caja)
                tarea = Tarea(titulo='Servicio QA', cliente_id=clientes[0].id, usuario_asignado_id=gerente.id, asignado_por_id=gerente.id, fecha_asignacion=datetime(2026,11,1), fecha_vencimiento=date(2026,11,15))
                db.add(tarea); db.flush()
                pago = Pago(tarea_id=tarea.id, monto=Decimal('50')); db.add(pago); db.flush()
                for monto,cargo_id,pago_id in ((10,cargos[0].id,None),(20,None,pago.id)):
                    mov = MovimientoDinero(cuenta_id=caja.id, cliente_id=clientes[0].id, tipo='ingreso', concepto='cobro', monto=Decimal(str(monto)), fecha=date(2026,11,10), responsable_id=gerente.id, registrado_por_id=gerente.id, pago_id=pago_id, tarea_id=tarea.id if pago_id else None)
                    db.add(mov); db.flush()
                    if cargo_id:
                        db.add(ReciboMensual(cargo_id=cargo_id, movimiento_id=mov.id, solicitud_id='00000000-0000-4000-a000-000000000001'))
            with factory() as db:
                resumen = servicio.resumen(db, db.get(Usuario, gerente_id), 2026,11)
                assert resumen['previsto']['total'] == Decimal('70')
                assert resumen['cobrado']['total'] == Decimal('10')
                assert resumen['pendiente']['total'] == Decimal('40')
                extras = servicio.resumen(db, db.get(Usuario, gerente_id), 2026,11,origen='extras')
                assert extras['previsto']['total'] == Decimal('50')
                assert extras['cobrado']['total'] == Decimal('20')
                assert extras['pendiente']['total'] == Decimal('30')
            barrera = Barrier(2)
            def preparar(_):
                with factory() as db:
                    usuario = db.get(Usuario, gerente_id)
                    barrera.wait(timeout=10)
                    try:
                        return servicio.preparar_mensualidades(db, usuario, 2026,11,[SimpleNamespace(cliente_id=segundo_id,monto=Decimal('40'))])['creados']
                    except HTTPException as error:
                        db.rollback(); return error.status_code
            with ThreadPoolExecutor(max_workers=2) as pool:
                resultados = list(pool.map(preparar, range(2)))
            assert sorted(resultados) == [1,409]
            with factory() as db:
                assert db.query(CargoMensual).count() == 3
                assert db.query(Auditoria).count() == 1
            print(json.dumps({'PostgreSQL_temporal': True, 'totales_separados': True, 'preparaciones_simultaneas_sin_duplicados': True, 'base_real_utilizada': False}))
        finally:
            if engine: engine.dispose()
            if activo:
                ejecutar([str(binarios / 'pg_ctl.exe'), '-D', str(datos), '-m', 'fast', '-w', 'stop'])
            os.chdir(anterior)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('QA no completada: '+type(error).__name__)
        raise SystemExit(1)
