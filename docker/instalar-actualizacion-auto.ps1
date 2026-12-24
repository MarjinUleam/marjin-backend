# Crea la tarea programada que ejecuta actualizar-auto.ps1 cada minuto, con tu usuario.
#   powershell -ExecutionPolicy Bypass -File .\instalar-actualizacion-auto.ps1
# Docker Desktop solo funciona con una sesión de Windows abierta: la tarea se ejecuta mientras esa sesión exista.
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot 'actualizar-auto.ps1'
if (-not (Test-Path $script)) { throw "No encuentro $script" }
git -C (Join-Path $PSScriptRoot '..') remote get-url origin | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'El repositorio no tiene remoto origin (clónalo con git clone).' }

# powershell.exe -WindowStyle Hidden crea la consola antes de ocultarla y parpadea cada minuto.
# wscript.exe con estilo de ventana 0 arranca realmente sin ventana.
$estado = Join-Path $PSScriptRoot '.estado'
New-Item -ItemType Directory -Force -Path $estado | Out-Null
$lanzador = Join-Path $estado 'lanzar-oculto.vbs'
$vbs = 'CreateObject("WScript.Shell").Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -File ""' + $script + '""", 0, True'
[System.IO.File]::WriteAllText($lanzador, $vbs, [System.Text.Encoding]::ASCII)
$accion = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "//B //Nologo `"$lanzador`"" -WorkingDirectory $PSScriptRoot
$disparador = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 1) -RepetitionDuration (New-TimeSpan -Days 3650)
$ajustes = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$usuario = "$env:USERDOMAIN\$env:USERNAME"
Register-ScheduledTask -TaskName 'MARJIN actualizacion' -Action $accion -Trigger $disparador -Settings $ajustes `
    -User $usuario -RunLevel Limited -Force | Out-Null
Write-Host "Tarea 'MARJIN actualizacion' creada para $usuario (cada minuto)."
Write-Host "Registro: Get-Content '$estado\actualizacion.log' -Wait"
