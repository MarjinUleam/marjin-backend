# MARJIN — Servidor en Windows con Docker Desktop

Alternativa a la guía de Linux. En Docker corre solo la API. PostgreSQL, las tareas diarias, los respaldos y la actualización automática funcionan en Windows.

## Requisitos de la VM

- Windows 10/11 de 64 bits, 4 GB de RAM (mejor 6–8), 30 GB de disco.
- **Virtualización anidada activada** en el hipervisor (VirtualBox: VT-x/AMD-V anidado; VMware: virtualizar VT-x/EPT; Hyper-V: `Set-VMProcessor -VMName NOMBRE -ExposeVirtualizationExtensions $true`).
- Red en modo Puente, IP fija y el perfil de red en «Privada».
- Internet en la primera instalación.

## 1. Programas

En PowerShell **como administrador**:

```powershell
wsl --install --no-distribution
winget install --id Git.Git -e
winget install --id Docker.DockerDesktop -e
```

Instala también **PostgreSQL 16 o posterior** con el instalador de [postgresql.org](https://www.postgresql.org/download/windows/). Deja el puerto 5432 y anota la contraseña del usuario `postgres`: `iniciar.ps1` la pide una vez para crear la base. No abras el 5432 en el firewall.

Reinicia. Abre Docker Desktop, acepta los términos y espera a «Engine running». En Settings → General deja activadas «Start Docker Desktop when you sign in» y «Use the WSL 2 based engine».

## 2. Red y firewall

```powershell
Get-NetConnectionProfile                       # anota el nombre de la interfaz
Set-NetConnectionProfile -InterfaceAlias "Ethernet" -NetworkCategory Private
New-NetFirewallRule -DisplayName "MARJIN API" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private,Domain
```

## 3. Clonar y levantar

```powershell
cd $HOME
git clone https://github.com/MarjinUleam/marjin-backend.git Marjin
cd Marjin\docker
powershell -ExecutionPolicy Bypass -File .\iniciar.ps1
```

Crea la base `marjin` en PostgreSQL, levanta la API y programa en Windows las tareas diarias (07:00) y el respaldo (02:00). Al terminar muestra `http://IP:8000`. Usuarios iniciales: `gerente@example.com` y `administrador@example.com`, contraseña `12345678` (se obliga a cambiarla al entrar).

Para usar otros correos y otra contraseña temporal desde la primera instalación:

```powershell
powershell -ExecutionPolicy Bypass -File .\iniciar.ps1 -CorreoGerente gerente@miempresa.com -CorreoAdministrador admin@miempresa.com -ClaveInicial CLAVE_TEMPORAL
```

## 4. Despliegue automático

```powershell
powershell -ExecutionPolicy Bypass -File .\instalar-actualizacion-auto.ps1
Get-Content .\.estado\actualizacion.log -Wait
```

Cada minuto compara con `origin/main`. Si hay cambios del servidor: respaldo previo, `git merge --ff-only`, reconstrucción y comprobación; si la API no responde, vuelve al commit anterior.

## 5. Que arranque solo tras reiniciar

PostgreSQL arranca solo, como servicio de Windows. Docker Desktop y las tareas programadas solo funcionan con una **sesión de Windows abierta**. Configura el inicio de sesión automático (`netplwiz` o Sysinternals Autologon) con una cuenta dedicada y bloquea la pantalla en lugar de cerrar sesión. La API usa `restart: unless-stopped`, así que vuelve sola cuando Docker arranca.

Desactiva el reinicio automático por Windows Update en horario laboral (Configuración → Windows Update → Horas activas).

## 6. Respaldos

La tarea «MARJIN respaldo» los guarda cada noche en `Marjin\docker\respaldos`: la base (`_bd.dump`) y los documentos (`_archivos.tar.gz`). Cópialos a otra máquina con una tarea programada, por ejemplo:

```powershell
robocopy "$HOME\Marjin\docker\respaldos" "\\OTRO-PC\respaldos\marjin" /MIR /R:2 /W:5
```

Para restaurar (**reemplaza** los datos actuales), en PowerShell desde `Marjin\docker`. `psql` pide la contraseña de `postgres`:

```powershell
$marca = '2026-12-23_020000'      # la del respaldo elegido
Set-ExecutionPolicy -Scope Process Bypass
. .\comun.ps1; PrepararPostgres; CargarBd
docker compose stop backend
$clave = $env:PGPASSWORD; $env:PGPASSWORD = $null
psql -U postgres -d postgres -c "DROP DATABASE marjin WITH (FORCE)" -c "CREATE DATABASE marjin OWNER marjin"
$env:PGPASSWORD = $clave
pg_restore -d marjin --no-owner "respaldos\marjin_${marca}_bd.dump"
docker run --rm -v marjin_backend_uploads:/datos -v "${PWD}\respaldos:/b:ro" alpine sh -c "rm -rf /datos/* && tar -xzf /b/marjin_${marca}_archivos.tar.gz -C /tmp && cp -a /tmp/uploads/. /datos/ && chown -R 10001:10001 /datos"
docker compose start backend
```

Si la instalación anterior tenía PostgreSQL dentro de Docker, sigue la sección 9b de la [guía de Linux](Guia_instalacion_MARJIN_Docker.md), con los scripts `.ps1` y pausando la tarea «MARJIN actualizacion».

## 7. Comandos útiles (en `Marjin\docker`)

| Acción | Comando |
| --- | --- |
| Estado | `docker compose ps` |
| Registro de la API | `docker compose logs -f backend` |
| Respaldo inmediato | `powershell -ExecutionPolicy Bypass -File .\respaldar.ps1` |
| Ejecutar las tareas ahora | `powershell -ExecutionPolicy Bypass -File .\tareas-diarias.ps1` |
| Registros | `Get-Content .\.estado\respaldo.log -Tail 20` (también `tareas-diarias.log`) |
| Cambiar las horas | `powershell -ExecutionPolicy Bypass -File .\instalar-tareas-servidor.ps1 -HoraTareas 06:30 -HoraRespaldo 01:00` (`iniciar.ps1` vuelve a poner 07:00 y 02:00) |
| Actualizar ya | `powershell -ExecutionPolicy Bypass -File .\actualizar-auto.ps1` |
| Pausar el despliegue | `Disable-ScheduledTask -TaskName "MARJIN actualizacion"` |

Nunca uses `docker compose down -v`: borra los documentos subidos.
