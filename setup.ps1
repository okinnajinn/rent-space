param([switch]$Portable, [int]$Port=0)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = '.\.venv\Scripts\python.exe'
if (!(Test-Path $python)) {
    py -3 -m venv .venv
    if ($LASTEXITCODE) {throw 'Install Windows Python 3.14 with py launcher'}
}
& $python -m pip install -r requirements.txt
if ($LASTEXITCODE) {throw 'pip failed'}
if ($Portable) {
    if (!(Test-Path '.local\pgsql\bin\pg_ctl.exe')) {
        New-Item -ItemType Directory -Force .local | Out-Null
        if (!(Test-Path '.local\pg.zip')) {
            curl.exe -fLsS --retry 2 -o .local/pg.zip https://get.enterprisedb.com/postgresql/postgresql-17.7-1-windows-x64-binaries.zip
            if ($LASTEXITCODE) {throw 'PostgreSQL download failed'}
        }
        if ((Get-FileHash .local/pg.zip).Hash -ne '2AACC055D9BAC49763AC0164759C13866BC0235123D7FFDBB6A6AAA20DC25D9A') {throw 'Check .local/pg.zip SHA256'}
        tar.exe -xf .local/pg.zip -C .local pgsql/bin pgsql/share pgsql/lib
        if ($LASTEXITCODE) {throw 'PostgreSQL extraction failed'}
    }
    if ($Port -eq 0) { $Port = 55432 }
    & $python manage.py start $Port
    if ($LASTEXITCODE) {throw 'Check .local\pgsql\bin'}
}
if ($Port -eq 0) { $Port = 5432 }
& $python manage.py setup $Port
if ($LASTEXITCODE) {throw 'Check PostgreSQL'}
& $python -m alembic upgrade head
if ($LASTEXITCODE) {throw 'Migration failed'}
