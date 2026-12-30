# Tareas diarias de MARJIN: avisos de tareas por vencer y calendario SRI.
# Las lanza el servidor a las 07:00 (tarea "MARJIN tareas diarias"; ver instalar-tareas-servidor.ps1).
# Manual:  powershell -ExecutionPolicy Bypass -File .\tareas-diarias.ps1
$ErrorActionPreference = 'Continue'
Set-Location -LiteralPath $PSScriptRoot
. .\comun.ps1
# La API escribe en UTF-8; sin esto los acentos salen mal en el registro.
[Console]::OutputEncoding = [Text.Encoding]::UTF8
New-Item -ItemType Directory -Force -Path .estado | Out-Null
function Log($m) {
    $linea = '{0} {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m
    Write-Host $linea
    Add-Content -Path .estado\tareas-diarias.log -Value $linea -Encoding UTF8
}

if (-not (EsperarDocker 10)) { Log 'ERROR: Docker no está en marcha.'; exit 1 }
$fallo = 0
# Si la primera falla, la segunda igual se ejecuta; ambas son idempotentes.
foreach ($tarea in 'vencimientos_job', 'vencimientos_sri_job') {
    docker compose exec -T backend python -m "app.jobs.$tarea" | ForEach-Object { Log $_ }
    if ($LASTEXITCODE -ne 0) { Log "ERROR: $tarea falló."; $fallo = 1 }
}
exit $fallo
