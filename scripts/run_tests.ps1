$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Find-Python {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        try {
            & py -3.11 -c "import sys; assert sys.version_info[:2] == (3, 11)" 2>$null
            if ($LASTEXITCODE -eq 0) { return @("py", "-3.11") }
        } catch {}
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        return @("python")
    }
    throw "Python was not found. Install Python 3.11 first."
}

function Invoke-Checked([string]$Label, [scriptblock]$Command) {
    Write-Host "`n== $Label ==" -ForegroundColor Cyan
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$Label failed with exit code $LASTEXITCODE" }
}

$Python = Find-Python
$PythonExe = $Python[0]
$PythonPrefix = @()
if ($Python.Count -gt 1) { $PythonPrefix = $Python[1..($Python.Count - 1)] }

Invoke-Checked "Python syntax" { & $PythonExe @PythonPrefix -m compileall -q web_app.py training/qwen3_full/scripts tests }
Invoke-Checked "Python unit and integration tests" { & $PythonExe @PythonPrefix -m unittest discover -s tests -v }

Write-Host "`n== PowerShell syntax ==" -ForegroundColor Cyan
$SyntaxErrors = @()
Get-ChildItem (Join-Path $Root "scripts") -Filter "*.ps1" | ForEach-Object {
    $Tokens = $null
    $Errors = $null
    [void][System.Management.Automation.Language.Parser]::ParseFile($_.FullName, [ref]$Tokens, [ref]$Errors)
    if ($Errors) { $SyntaxErrors += $Errors }
}
if ($SyntaxErrors) {
    $SyntaxErrors | Format-List
    throw "PowerShell syntax check failed."
}

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw "Node.js was not found. Install Node.js 20 or newer to run browser tests."
}
Invoke-Checked "JavaScript syntax" { & node --check public/app.js }
Invoke-Checked "Browser function tests" { & node --test tests_js/app.test.js }

Write-Host "`nAll tests passed." -ForegroundColor Green
