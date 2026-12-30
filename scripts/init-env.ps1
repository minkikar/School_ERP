# Creates .env with random local secrets. Refuses to overwrite an existing file,
# because the database volume was created with the passwords already in it.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$target = Join-Path $root '.env'
if (Test-Path $target) { Write-Output '.env already exists. Nothing changed.'; exit 0 }

function New-Secret([int]$bytes) {
    $buffer = New-Object byte[] $bytes
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($buffer)
    $rng.Dispose()
    -join ($buffer | ForEach-Object { $_.ToString('x2') })
}

$lines = Get-Content (Join-Path $root '.env.example') | ForEach-Object {
    if ($_ -match '^(POSTGRES_PASSWORD|OWNER_DB_PASSWORD|APP_DB_PASSWORD|PLATFORM_DB_PASSWORD|REDIS_PASSWORD|S3_SECRET_KEY)=$') { "$($Matches[1])=$(New-Secret 20)" }
    elseif ($_ -eq 'S3_ACCESS_KEY=') { "S3_ACCESS_KEY=$(New-Secret 10)" }
    elseif ($_ -eq 'SECRET_KEY=') { "SECRET_KEY=$(New-Secret 48)" }
    elseif ($_ -eq 'DEMO_PASSWORD=') { "DEMO_PASSWORD=Satrika-$(New-Secret 3)" }
    else { $_ }
}
[System.IO.File]::WriteAllText($target, ($lines -join "`n") + "`n", (New-Object System.Text.UTF8Encoding $false))
Write-Output 'Created .env with new local secrets. The demo password is DEMO_PASSWORD in that file.'
