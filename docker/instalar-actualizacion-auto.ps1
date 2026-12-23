# Crea la tarea programada que ejecuta actualizar-auto.ps1 cada minuto, con tu usuario.
#   powershell -ExecutionPolicy Bypass -File .\instalar-actualizacion-auto.ps1
# Docker Desktop solo funciona con una sesión de Windows abierta: la tarea se ejecuta mientras esa sesión exista.
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot 'actualizar-auto.ps1'
if (-not (Test-Path $script)) { throw "No encuentro $script" }
git -C (Join-Path $PSScriptRoot '..') remote get-url origin | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'El repositorio no tiene remoto origin (clónalo con git clone).' }

$accion = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`"" -WorkingDirectory $PSScriptRoot
$disparador = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 1) -RepetitionDuration (New-TimeSpan -Days 3650)
$ajustes = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$usuario = "$env:USERDOMAIN\$env:USERNAME"
Register-ScheduledTask -TaskName 'MARJIN actualizacion' -Action $accion -Trigger $disparador -Settings $ajustes `
    -User $usuario -RunLevel Limited -Force | Out-Null
Write-Host "Tarea 'MARJIN actualizacion' creada para $usuario (cada minuto)."
Write-Host "Registro: Get-Content '$PSScriptRoot\.estado\actualizacion.log' -Wait"
