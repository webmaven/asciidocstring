Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot
try {
    $Candidates = @(
        '.venv\Scripts\python.exe',
        '.venv/bin/python3',
        'venv\Scripts\python.exe',
        'venv/bin/python3',
        '..\asciidoctrine\venv\Scripts\python.exe',
        '../asciidoctrine/venv/bin/python3'
    )
    $Python = $Candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $Python) {
        throw 'No virtual environment found (.venv, venv, or ../asciidoctrine/venv).'
    }

    function Invoke-Step {
        param([string]$Label, [string[]]$Arguments)
        Write-Host "==> $Label" -ForegroundColor Cyan
        & $Python @Arguments
        if ($LASTEXITCODE -ne 0) {
            throw "$Label failed (exit $LASTEXITCODE)."
        }
    }

    Write-Host '==> LF line-ending check' -ForegroundColor Cyan
    $crlf = @(git ls-files --eol | Where-Object { $_ -match '\b[iw]/crlf\b' })
    if ($crlf.Count -gt 0) {
        $crlf | Select-Object -First 20 | ForEach-Object { Write-Host "  $_" -ForegroundColor Red }
        throw "CRLF detected in $($crlf.Count) tracked file(s). Normalize to Unix LF before committing."
    }

    $prevPythonPath = $env:PYTHONPATH
    if (Test-Path (Join-Path $RepoRoot 'src')) {
        $srcDir = Join-Path $RepoRoot 'src'
        $env:PYTHONPATH = if ($prevPythonPath) { "$srcDir;$prevPythonPath" } else { $srcDir }
    }
    try {
        Invoke-Step 'ruff format --check' @('-m', 'ruff', 'format', '--check', '.')
        Invoke-Step 'ruff check' @('-m', 'ruff', 'check', '.')
        Invoke-Step 'mypy' @('-m', 'mypy', 'src')
        Invoke-Step 'pytest' @('-m', 'pytest', '-q', '--tb=short')
    } finally {
        if ($null -eq $prevPythonPath) {
            Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
        } else {
            $env:PYTHONPATH = $prevPythonPath
        }
    }

    Write-Host 'All verification checks passed.' -ForegroundColor Green
} finally {
    Pop-Location
}
