# Task shortcuts for Windows PowerShell 5.1. Same task names as the Makefile.
# Usage: ./jh.ps1 <task> [options]   (run ./jh.ps1 help to see the list)
# Options after the task go on to the command, for example: ./jh.ps1 run-pipeline --dry-run --only acme
param(
    [string]$Task = 'help',
    [Parameter(ValueFromRemainingArguments = $true)]
    [object[]]$TaskArgs = @()
)

$ErrorActionPreference = 'Continue'
$env:UV_LINK_MODE = 'copy'
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = Join-Path $PSScriptRoot 'backend'
Set-Location -LiteralPath $PSScriptRoot

# Read one port setting. Order: the shell, then .env (only lines "NAME=digits"), then the default.
# No other line of .env is read, printed or stored.
function Get-PortSetting {
    param([string]$Name, [string]$Default)
    $fromShell = [Environment]::GetEnvironmentVariable($Name)
    if ($fromShell) { return $fromShell }
    $envFile = Join-Path $PSScriptRoot '.env'
    if (Test-Path -LiteralPath $envFile) {
        $pattern = '^' + $Name + '=(\d+)\s*$'
        foreach ($line in (Get-Content -LiteralPath $envFile)) {
            if ($line -match $pattern) { return $Matches[1] }
        }
    }
    return $Default
}

# Host ports (see ADR-010). Override with JH_BACKEND_PORT and JH_FRONTEND_PORT (shell or .env).
$BackendPort = Get-PortSetting -Name 'JH_BACKEND_PORT' -Default '8100'
$FrontendPort = Get-PortSetting -Name 'JH_FRONTEND_PORT' -Default '8180'

function Show-Help {
    Write-Host 'Tasks:'
    Write-Host '  ./jh.ps1 up            Start everything in Docker (web app on http://localhost:8180)'
    Write-Host '  ./jh.ps1 down          Stop the Docker containers'
    Write-Host '  ./jh.ps1 dev           Run without Docker: API on 8100, web app on http://localhost:5173'
    Write-Host '  ./jh.ps1 test          Run backend tests, then frontend tests'
    Write-Host '  ./jh.ps1 lint          ruff check and ruff format --check'
    Write-Host '  ./jh.ps1 typecheck     mypy, then the frontend type check'
    Write-Host '  ./jh.ps1 migrate       Update the database to the latest version'
    Write-Host '  ./jh.ps1 run-pipeline  Fetch jobs now (options: --dry-run, --only slug1,slug2)'
    Write-Host '  ./jh.ps1 backup        Back up the data folder (Phase 5)'
    Write-Host '  ./jh.ps1 help          Show this list'
}

# Run the frontend npm command in the frontend folder. Returns the exit code.
function Invoke-Frontend {
    param([string[]]$NpmArgs)
    Push-Location -LiteralPath (Join-Path $PSScriptRoot 'frontend')
    try {
        & npm @NpmArgs | Out-Host
        return $LASTEXITCODE
    }
    finally {
        Pop-Location
    }
}

# Run a CLI command; say clearly when it does not exist yet. Returns the exit code.
function Invoke-Cli {
    param([string]$Command, [int]$Phase)
    $output = (& cmd.exe /c "uv run --no-sync python -m jobhunter.cli $Command 2>&1" | Out-String)
    $code = $LASTEXITCODE
    $notBuilt = 'No module named .jobhunter.cli|invalid choice|No such command|unknown command|Unrecognized|unrecognized'
    if (($code -ne 0) -and ($output -match $notBuilt)) {
        Write-Host "'$Command' is not built yet (Phase $Phase)."
        return 0
    }
    Write-Host $output
    return $code
}

# The extra options of a task as plain words. "--only a,b" unquoted arrives as an array, so
# nested arrays are flattened; the CLI accepts comma or space separated slugs. Only simple
# option characters are allowed, so nothing can be read as a shell command.
function Get-TaskArgs {
    param([object[]]$Values)
    $words = @()
    foreach ($value in $Values) {
        foreach ($word in @($value)) {
            $text = [string]$word
            if ($text -notmatch '^[A-Za-z0-9_.,=-]+$') {
                throw "Unsupported option: $text"
            }
            $words += $text
        }
    }
    return ,$words
}

# Start the API and the web app side by side; stop the API when this script ends.
function Start-Dev {
    & uv run --no-sync python -m jobhunter.cli migrate | Out-Host
    if ($LASTEXITCODE -ne 0) { return $LASTEXITCODE }
    $apiArgs = @(
        'run', '--no-sync', 'uvicorn', 'jobhunter.main:create_app', '--factory',
        '--reload', '--reload-dir', 'backend', '--app-dir', 'backend', '--port', $BackendPort
    )
    $api = Start-Process -FilePath 'uv' -ArgumentList $apiArgs -NoNewWindow -PassThru
    try {
        Write-Host "API: http://localhost:$BackendPort/api/health"
        Write-Host 'Web app: http://localhost:5173  (press Ctrl+C to stop)'
        $env:VITE_API_TARGET = "http://localhost:$BackendPort"
        return (Invoke-Frontend -NpmArgs @('run', 'dev'))
    }
    finally {
        if ($null -ne $api) {
            & taskkill /PID $api.Id /T /F | Out-Null
        }
    }
}

$code = 0
switch ($Task) {
    'help' { Show-Help }
    'up' {
        & docker compose up --build -d
        $code = $LASTEXITCODE
        if ($code -eq 0) {
            Write-Host "Web app: http://localhost:$FrontendPort"
            Write-Host "API:     http://localhost:$BackendPort/api/health"
        }
    }
    'down' {
        & docker compose down
        $code = $LASTEXITCODE
    }
    'dev' { $code = Start-Dev }
    'test' {
        & uv run --no-sync pytest
        $code = $LASTEXITCODE
        if ($code -eq 0) { $code = Invoke-Frontend -NpmArgs @('test') }
    }
    'lint' {
        & uv run --no-sync ruff check backend
        $code = $LASTEXITCODE
        if ($code -eq 0) {
            & uv run --no-sync ruff format --check backend
            $code = $LASTEXITCODE
        }
    }
    'typecheck' {
        & uv run --no-sync mypy
        $code = $LASTEXITCODE
        if ($code -eq 0) { $code = Invoke-Frontend -NpmArgs @('run', 'typecheck') }
    }
    'migrate' {
        & uv run --no-sync python -m jobhunter.cli migrate
        $code = $LASTEXITCODE
    }
    'run-pipeline' {
        $cliArgs = Get-TaskArgs -Values $TaskArgs
        & uv run --no-sync python -m jobhunter.cli run-pipeline @cliArgs
        $code = $LASTEXITCODE
    }
    'backup' { $code = Invoke-Cli -Command 'backup' -Phase 5 }
    default {
        Write-Host "Unknown task: $Task"
        Show-Help
        $code = 1
    }
}
exit $code
