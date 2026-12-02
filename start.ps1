param([switch]$Daily)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Create the virtual environment and install requirements.txt first. See README.md.' }
if (!$env:DATABASE_URL) {
    $pg = Get-Command initdb.exe -ErrorAction SilentlyContinue
    $bin = if ($pg) { Split-Path $pg.Source } else { 'C:\Program Files\PostgreSQL\17\bin' }
    $cache = Join-Path $PSScriptRoot '.cache'
    $pgdata = Join-Path $cache 'pgdata'
    $secret = Join-Path $cache 'pg-password'
    New-Item -ItemType Directory -Force -Path $cache | Out-Null
    if (!(Test-Path -LiteralPath (Join-Path $pgdata 'PG_VERSION'))) {
        $pw = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
        [IO.File]::WriteAllText($secret, $pw)
        & "$bin/initdb.exe" -D $pgdata -U pulse --pwfile=$secret --auth=scram-sha-256 --encoding=UTF8 --locale=C
        if ($LASTEXITCODE) { throw 'PostgreSQL initialization failed.' }
    }
    & "$bin/pg_ctl.exe" -D $pgdata status | Out-Null
    if ($LASTEXITCODE) {
        & "$bin/pg_ctl.exe" -D $pgdata -l (Join-Path $cache 'postgres.log') -o '-h 127.0.0.1 -p 55432' -w start
        if ($LASTEXITCODE) { throw 'PostgreSQL startup failed. See .cache/postgres.log.' }
    }
    $env:DATABASE_URL = 'postgresql+psycopg2://pulse:' + [IO.File]::ReadAllText($secret).Trim() + '@127.0.0.1:55432/postgres'
}
if ($Daily) {
    & $python -m pulse.jobs
} else {
    & $python -m uvicorn pulse.app:app --host 127.0.0.1 --port 8000
}

