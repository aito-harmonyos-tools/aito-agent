$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$work = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
try {
    New-Item -ItemType Directory -Path $work | Out-Null
    Write-Host 'Downloading temporary installer runtime...'
    $archive = Join-Path $work 'python.tar.gz'
    $url = 'https://github.com/astral-sh/python-build-standalone/releases/download/20251014/cpython-3.13.9%2B20251014-x86_64-pc-windows-msvc-install_only_stripped.tar.gz'
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $archive
    if ((Get-FileHash $archive -Algorithm SHA256).Hash -ne '76e0a9749c4deeb975a4b6b36d54be4e43f0c2a4c654bedab5d2e4d62dbc3006') { throw 'Python archive checksum mismatch' }
    tar.exe -xzf $archive -C $work
    if ($LASTEXITCODE -ne 0) { throw 'Could not extract Python runtime' }
    & (Join-Path $work 'python/python.exe') (Join-Path $root 'setup_agent.py') @args
    exit $LASTEXITCODE
} finally {
    Remove-Item -LiteralPath $work -Recurse -Force
}
