# Programa en este servidor Windows las tareas diarias (07:00) y el respaldo (02:00).
#   powershell -ExecutionPolicy Bypass -File .\instalar-tareas-servidor.ps1
# Otras horas:  ... -File .\instalar-tareas-servidor.ps1 -HoraTareas 06:30 -HoraRespaldo 01:00
# Docker Desktop solo funciona con una sesión de Windows abierta: las tareas usan tu usuario y esa sesión.
param([string]$HoraTareas = '07:00', [string]$HoraRespaldo = '02:00')
$ErrorActionPreference = 'Stop'
$estado = Join-Path $PSScriptRoot '.estado'
New-Item -ItemType Directory -Force -Path $estado | Out-Null

function Programar($nombre, $archivo, $hora) {
    $script = Join-Path $PSScriptRoot $archivo
    if (-not (Test-Path $script)) { throw "No encuentro $script" }
    # wscript.exe arranca PowerShell sin ventana y devuelve su código de salida.
    $lanzador = Join-Path $estado "$([IO.Path]::GetFileNameWithoutExtension($archivo)).vbs"
    $vbs = 'WScript.Quit CreateObject("WScript.Shell").Run("powershell.exe -NoProfile -ExecutionPolicy Bypass -File ""' + $script + '""", 0, True)'
    [IO.File]::WriteAllText($lanzador, $vbs, [Text.Encoding]::Unicode)
    $accion = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "//B //Nologo `"$lanzador`"" -WorkingDirectory $PSScriptRoot
    # StartWhenAvailable: si el equipo estaba apagado a esa hora, se ejecuta al volver.
    $ajustes = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
        -ExecutionTimeLimit (New-TimeSpan -Hours 2) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName $nombre -Action $accion -Trigger (New-ScheduledTaskTrigger -Daily -At $hora) `
        -Settings $ajustes -User "$env:USERDOMAIN\$env:USERNAME" -RunLevel Limited -Force | Out-Null
    Write-Host "Tarea '$nombre' programada a las $hora."
}

Programar 'MARJIN tareas diarias' 'tareas-diarias.ps1' $HoraTareas
Programar 'MARJIN respaldo' 'respaldar.ps1' $HoraRespaldo
Write-Host "Registros en $estado"
