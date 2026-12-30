# Funciones compartidas por los scripts de docker\. No se ejecuta solo: se carga con ". .\comun.ps1".

function LeerEnv($nombre, $defecto = '') {
    $linea = Get-Content (Join-Path $PSScriptRoot '.env') -ErrorAction SilentlyContinue |
        Where-Object { $_ -match "^$nombre=" } | Select-Object -First 1
    $valor = "$linea" -replace "^$nombre=", ''
    if ($valor.Trim()) { $valor.Trim() } else { $defecto }
}

# Pone psql, pg_dump y pg_restore en el PATH de este proceso. Devuelve $false si no están instalados.
function PrepararPostgres {
    if (Get-Command pg_dump -ErrorAction SilentlyContinue) { return $true }
    $bin = Get-ChildItem "$env:ProgramFiles\PostgreSQL\*\bin\pg_dump.exe" -ErrorAction SilentlyContinue |
        Sort-Object { [double]($_.Directory.Parent.Name -replace '[^\d.]', '') } -Descending | Select-Object -First 1
    if (-not $bin) { return $false }
    $env:PATH = "$($bin.DirectoryName);$env:PATH"
    return $true
}

# Variables que leen psql, pg_dump y pg_restore.
function CargarBd {
    $env:PGHOST = LeerEnv 'DB_HOST' 'host.docker.internal'
    # Desde el servidor, "host.docker.internal" es él mismo.
    if ($env:PGHOST -eq 'host.docker.internal') { $env:PGHOST = '127.0.0.1' }
    $env:PGPORT = LeerEnv 'DB_PORT' '5432'
    $env:PGDATABASE = LeerEnv 'DB_NAME' 'marjin'
    $env:PGUSER = LeerEnv 'DB_USER' 'marjin'
    $env:PGPASSWORD = LeerEnv 'DB_PASSWORD'
    $env:PGCONNECT_TIMEOUT = '10'
}

# Tras encender el equipo, Docker Desktop tarda en arrancar.
function EsperarDocker($minutos) {
    $limite = (Get-Date).AddMinutes($minutos)
    while ($true) {
        docker info *> $null
        if ($LASTEXITCODE -eq 0) { return $true }
        if ((Get-Date) -ge $limite) { return $false }
        Start-Sleep -Seconds 15
    }
}
