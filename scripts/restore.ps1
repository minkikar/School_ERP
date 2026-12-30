# Goes back to a backup. The current database is kept under another name, so this can be undone.
#   scripts\restore.ps1 satrika-20261223-150000
#   scripts\restore.ps1 satrika-20261223-150000 -Yes   don't ask first
param([Parameter(Mandatory = $true)][string]$Name, [switch]$Yes)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if ($Name -notmatch '^[A-Za-z0-9-]+$') { throw 'Give the backup name without a path or an ending.' }
if (-not (Test-Path "backups/$Name.dump")) { throw "backups/$Name.dump does not exist." }
if (-not $Yes) {
    $answer = Read-Host "Go back to $Name? Work done since then will no longer be visible. Type yes to continue"
    if ($answer -ne 'yes') { Write-Output 'Nothing was changed.'; exit 0 }
}
docker compose stop api worker scheduler
docker compose --profile backup run --rm -T backup-db restore $Name
$failed = $LASTEXITCODE -ne 0
if (-not $failed -and (Test-Path "backups/$Name.files.tar")) {
    docker compose --profile backup run --rm -T backup-files python -m app.cli files-restore "/srv/backups/$Name.files.tar"
}
# Cached permissions and queued jobs belong to the database that was just replaced.
if (-not $failed) { docker compose exec -T redis sh -c 'REDISCLI_AUTH=$REDIS_PASSWORD redis-cli FLUSHDB' | Out-Null }
docker compose up -d api worker scheduler
if ($failed) { throw 'The restore failed. The database was not changed.' }
Write-Output 'Satrika is running on the restored data. Everyone may need to sign in again.'
