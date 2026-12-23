# MARJIN — Servidor en Windows con Docker Desktop

Alternativa a la guía de Linux. Los contenedores son los mismos; cambian los scripts (PowerShell) y el arranque.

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

Al terminar muestra `http://IP:8000`. Usuarios iniciales: `gerente@example.com` y `administrador@example.com`, contraseña `12345678` (se obliga a cambiarla al entrar).

## 4. Despliegue automático

```powershell
powershell -ExecutionPolicy Bypass -File .\instalar-actualizacion-auto.ps1
Get-Content .\.estado\actualizacion.log -Wait
```

Cada minuto compara con `origin/main`. Si hay cambios del servidor: respaldo previo, `git merge --ff-only`, reconstrucción y comprobación; si la API no responde, vuelve al commit anterior.

## 5. Que arranque solo tras reiniciar

Docker Desktop y la tarea solo funcionan con una **sesión de Windows abierta**. Configura el inicio de sesión automático (`netplwiz` o Sysinternals Autologon) con una cuenta dedicada y bloquea la pantalla en lugar de cerrar sesión. Los contenedores usan `restart: unless-stopped`, así que vuelven solos cuando Docker arranca.

Desactiva el reinicio automático por Windows Update en horario laboral (Configuración → Windows Update → Horas activas).

## 6. Respaldos

Se guardan en `Marjin\docker\respaldos`. Cópialos a otra máquina con una tarea programada, por ejemplo:

```powershell
robocopy "$HOME\Marjin\docker\respaldos" "\\OTRO-PC\respaldos\marjin" /MIR /R:2 /W:5
```

## 7. Comandos útiles (en `Marjin\docker`)

| Acción | Comando |
| --- | --- |
| Estado | `docker compose ps` |
| Registro de la API | `docker compose logs -f backend` |
| Respaldo inmediato | `docker compose exec respaldo bash /respaldar.sh una-vez` |
| Actualizar ya | `powershell -ExecutionPolicy Bypass -File .\actualizar-auto.ps1` |
| Pausar el despliegue | `Disable-ScheduledTask -TaskName "MARJIN actualizacion"` |

Nunca uses `docker compose down -v`: borra la base de datos y los documentos.
