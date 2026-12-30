# Saves the database and every uploaded file to the backups folder, then proves the database copy can be restored.
#   scripts\backup.ps1            back up
#   scripts\backup.ps1 -NoCheck   skip the test restore
param([switch]$NoCheck)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$name = "satrika-$(Get-Date -Format 'yyyyMMdd-HHmmss')"

docker compose --profile backup run --rm -T backup-db dump $name
if ($LASTEXITCODE -ne 0) { throw 'The database backup failed. Nothing was changed.' }
docker compose --profile backup run --rm -T backup-files python -m app.cli files-backup "/srv/backups/$name.files.tar"
if ($LASTEXITCODE -ne 0) { throw 'The file backup failed. The database backup is complete.' }
if (-not $NoCheck) {
    docker compose --profile backup run --rm -T backup-db check $name
    if ($LASTEXITCODE -ne 0) { throw 'The test restore failed, so do not rely on this backup.' }
}
Write-Output "Backup $name is complete. Copy both files in the backups folder somewhere else as well."
