$ErrorActionPreference = 'Stop'
$revision = '493ed833b8de28c73817e614958afb216d2657c6'
$work = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
$previousBackupDir = $env:AITO_BACKUP_DIR
try {
    New-Item -ItemType Directory -Path $work | Out-Null
    $archive = Join-Path $work 'project.zip'
    Invoke-WebRequest -UseBasicParsing -Uri "https://github.com/aito-harmonyos-tools/aito-agent/archive/$revision.zip" -OutFile $archive
    Expand-Archive -LiteralPath $archive -DestinationPath $work
    $env:AITO_BACKUP_DIR = Join-Path $env:LOCALAPPDATA 'aito-agent\backups'
    & "$work/aito-agent-$revision/agent/start.ps1" @args
    exit $LASTEXITCODE
} finally {
    $env:AITO_BACKUP_DIR = $previousBackupDir
    Remove-Item -LiteralPath $work -Recurse -Force
}
