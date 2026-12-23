"""Flujo real de Git con servicios simulados: no toca un servidor instalado."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASH = Path(r'C:\Program Files\Git\bin\bash.exe') if os.name == 'nt' else Path(shutil.which('bash') or '/bin/bash')


def posix(path):
    path = Path(path).resolve()
    if os.name == 'nt':
        return '/' + path.drive[0].lower() + path.as_posix()[2:]
    return str(path)


@pytest.fixture
def escenario():
    if not BASH.is_file() or not shutil.which('git'):
        pytest.skip('Requiere Bash y Git para las pruebas de despliegue')
    with tempfile.TemporaryDirectory(prefix='marjin-update-', dir=ROOT / 'Backend/tests') as folder:
        base = Path(folder)
        fuente, remoto, checkout = base/'fuente', base/'remoto.git', base/'checkout'
        bin_dir, estado = base/'bin', base/'estado'
        bin_dir.mkdir(); estado.mkdir(); fuente.mkdir()
        def git(*args, cwd=fuente):
            r = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, check=True)
            return r.stdout.strip()
        git('init', '-b', 'main')
        git('config', 'user.name', 'Prueba')
        git('config', 'user.email', 'prueba@example.com')
        (fuente/'deploy').mkdir(); (fuente/'Backend').mkdir(); (fuente/'Frontend').mkdir()
        shutil.copyfile(ROOT/'deploy/actualizar.sh', fuente/'deploy/actualizar.sh')
        (fuente/'deploy/instalar.sh').write_text('#!/bin/bash\necho instalar >> "$TEST_LOG"\nexit "${INSTALL_RESULT:-0}"\n', encoding='utf-8', newline='\n')
        (fuente/'.gitattributes').write_text('*.sh text eol=lf\n', encoding='utf-8', newline='\n')
        (fuente/'Backend/version.txt').write_text('uno\n')
        (fuente/'Frontend/version.txt').write_text('uno\n')
        git('add', '.'); git('commit', '-m', 'Inicial')
        inicial = git('rev-parse', 'HEAD')
        git('clone', '--bare', str(fuente), str(remoto))
        git('clone', str(remoto), str(checkout))
        git('remote', 'add', 'origin', str(remoto))
        real_git = shutil.which('git')
        for nombre, contenido in {
            'id': 'echo 0',
            'flock': 'exit "${LOCK_RESULT:-0}"',
            'sudo': 'while [ "$#" -gt 0 ]; do case "$1" in -H) shift ;; -u) shift 2 ;; *) break ;; esac; done\nexec "$@"',
            'git': '''if [ "${3:-}" = remote ] && [ "${4:-}" = get-url ]; then
echo "${TEST_ORIGIN:-https://github.com/NAVAS2002/MARJIN-SISTEMA.git}"
exit 0
fi
exec "$REAL_GIT" "$@"''',
            'systemctl': '''echo respaldo >> "$TEST_LOG"
if [ "${BACKUP_MODE:-ok}" = fail ]; then exit 1; fi
if [ "${BACKUP_MODE:-ok}" != stale ]; then touch "$MARJIN_UPDATE_STATE_DIR/ultimo_respaldo_ok"; fi
if [ "${BACKUP_MODE:-ok}" = remote-fail ]; then exit 1; fi''',
        }.items():
            p=bin_dir/nombre
            p.write_text('#!/bin/bash\n'+contenido+'\n', encoding='utf-8', newline='\n')
            p.chmod(0o755)
        (estado/'commit_backend').write_text(inicial+'\n')
        log=base/'eventos.log'
        env={**os.environ, 'TEST_BIN':posix(bin_dir), 'TEST_SCRIPT':posix(checkout/'deploy/actualizar.sh'),
            'REAL_GIT':posix(real_git), 'UPDATE_USER':'prueba', 'UPDATE_BRANCH':'main',
            'MARJIN_UPDATE_STATE_DIR':posix(estado), 'TEST_LOG':posix(log)}
        def publicar(ruta='Backend/version.txt'):
            (fuente/ruta).write_text('dos\n')
            git('add', '.'); git('commit', '-m', 'Cambio')
            git('push', 'origin', 'main')
            return git('rev-parse', 'HEAD')
        def ejecutar(**extra):
            return subprocess.run([str(BASH), '-c', 'export PATH="$TEST_BIN:$PATH"; exec bash "$TEST_SCRIPT" --git --automatico'],
                cwd=checkout, env={**env, **extra}, capture_output=True, text=True, timeout=30)
        yield dict(base=base, checkout=checkout, estado=estado, log=log, git=git,
            inicial=inicial, publicar=publicar, ejecutar=ejecutar)


def eventos(e):
    return e['log'].read_text().splitlines() if e['log'].exists() else []


def test_servidor_al_dia_no_respalda_ni_reinicia(escenario):
    e=escenario; r=e['ejecutar']()
    assert r.returncode==0, r.stderr
    assert eventos(e)==[]


@pytest.mark.parametrize('ruta', ['Backend/version.txt', 'README.md'])
def test_actualizacion_respalda_antes_de_instalar_y_registra_commit(escenario, ruta):
    e=escenario; objetivo=e['publicar'](ruta); r=e['ejecutar']()
    assert r.returncode==0, r.stderr
    assert eventos(e)==['respaldo','instalar']
    assert (e['estado']/'commit_backend').read_text().strip()==objetivo
    assert e['git']('rev-parse','HEAD',cwd=e['checkout'])==objetivo


@pytest.mark.parametrize('modo', ['fail','stale'])
def test_sin_respaldo_nuevo_no_cambia_checkout_ni_version(escenario, modo):
    e=escenario; e['publicar']()
    (e['estado']/'ultimo_respaldo_ok').write_text('copia anterior')
    os.utime(e['estado']/'ultimo_respaldo_ok', (1,1))
    r=e['ejecutar'](BACKUP_MODE=modo)
    assert r.returncode!=0
    assert eventos(e)==['respaldo']
    assert e['git']('rev-parse','HEAD',cwd=e['checkout'])==e['inicial']
    assert (e['estado']/'commit_backend').read_text().strip()==e['inicial']


def test_cambios_del_escritorio_no_instalan_servidor(escenario):
    e=escenario; objetivo=e['publicar']('Frontend/version.txt'); r=e['ejecutar']()
    assert r.returncode==0, r.stderr
    assert eventos(e)==[]
    assert (e['estado']/'commit_backend').read_text().strip()==objetivo


def test_fallo_de_instalacion_se_reintenta_sin_marcar_version_aplicada(escenario):
    e=escenario; objetivo=e['publicar'](); r=e['ejecutar'](INSTALL_RESULT='1')
    assert r.returncode!=0
    assert (e['estado']/'commit_backend').read_text().strip()==e['inicial']
    r=e['ejecutar']()
    assert r.returncode==0, r.stderr
    assert eventos(e)==['respaldo','instalar','respaldo','instalar']
    assert (e['estado']/'commit_backend').read_text().strip()==objetivo


def test_checkout_modificado_o_repositorio_distinto_se_rechazan(escenario):
    e=escenario; e['publicar']()
    r=e['ejecutar'](TEST_ORIGIN='https://github.com/otra/empresa.git')
    assert r.returncode!=0 and eventos(e)==[]
    (e['checkout']/'Backend/version.txt').write_text('cambio local')
    r=e['ejecutar']()
    assert r.returncode!=0 and eventos(e)==[]


def test_copia_local_valida_permite_continuar_si_falla_envio_remoto(escenario):
    e=escenario; e['publicar'](); r=e['ejecutar'](BACKUP_MODE='remote-fail')
    assert r.returncode==0, r.stderr
    assert eventos(e)==['respaldo','instalar']


def test_no_se_solapan_dos_actualizaciones(escenario):
    e=escenario; e['publicar'](); r=e['ejecutar'](LOCK_RESULT='1')
    assert r.returncode==0
    assert eventos(e)==[]


@pytest.mark.parametrize('divergente', [False, True])
def test_no_actualiza_otra_rama_ni_historia_divergente(escenario, divergente):
    e=escenario; e['publicar']()
    if divergente:
        e['git']('config','user.name','Prueba',cwd=e['checkout'])
        e['git']('config','user.email','prueba@example.com',cwd=e['checkout'])
        (e['checkout']/'Backend/version.txt').write_text('cambio distinto')
        e['git']('add','.',cwd=e['checkout'])
        e['git']('commit','-m','Cambio local',cwd=e['checkout'])
    else:
        e['git']('switch','-c','pruebas',cwd=e['checkout'])
    r=e['ejecutar']()
    assert r.returncode!=0 and eventos(e)==[]
