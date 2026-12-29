<#
.SYNOPSIS
    Runs end-to-end verification checks for Business Decision Intelligence (BDI).
.DESCRIPTION
    Optionally regenerates and reloads seeded PostgreSQL scenarios, then runs:
    1. 12-scenario benchmark and adversarial ablation harness (with cache write)
    2. Full pytest verification suite
    3. Nuxt 3 frontend production build
    4. Enterprise product terminology hygiene check across repository source files
    5. Docker Compose configuration validation (when Docker CLI is available)
#>
[CmdletBinding()]
param(
    [switch]$ReloadData,
    [switch]$SkipFrontendBuild,
    [int]$Seed = 42
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$FrontendDir = Join-Path $RepoRoot "frontend"

if (-not (Test-Path $PythonExe)) {
    throw "Python virtual environment not found at '$PythonExe'."
}

function Invoke-CheckStep {
    param(
        [string]$Title,
        [scriptblock]$Action
    )
    Write-Host ""
    Write-Host "==> $Title" -ForegroundColor Cyan
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    & $Action
    $sw.Stop()
    Write-Host ("[PASS] {0} ({1:N1}s)" -f $Title, $sw.Elapsed.TotalSeconds) -ForegroundColor Green
}

Push-Location $RepoRoot
try {
    if ($ReloadData) {
        Invoke-CheckStep -Title "Generate deterministic scenario fixtures (seed=$Seed)" -Action {
            & $PythonExe -m data_gen.generator --seed $Seed
            if ($LASTEXITCODE -ne 0) { throw "data_gen.generator failed with exit code $LASTEXITCODE" }
        }

        Invoke-CheckStep -Title "Load BASELINE and S1-S12 into PostgreSQL (--all --replace)" -Action {
            & $PythonExe -m data_gen.load_scenario --all --replace
            if ($LASTEXITCODE -ne 0) { throw "data_gen.load_scenario failed with exit code $LASTEXITCODE" }
        }
    }

    Invoke-CheckStep -Title "Run 12-scenario benchmark & adversarial ablation (--write-cache)" -Action {
        & $PythonExe -m eval.run_benchmark --modes with_challenge without_challenge --write-cache
        if ($LASTEXITCODE -ne 0) { throw "eval.run_benchmark failed with exit code $LASTEXITCODE" }
    }

    Invoke-CheckStep -Title "Run pytest verification suite (pytest -v)" -Action {
        & $PythonExe -m pytest -v
        if ($LASTEXITCODE -ne 0) { throw "pytest failed with exit code $LASTEXITCODE" }
    }

    if (-not $SkipFrontendBuild) {
        Invoke-CheckStep -Title "Build Nuxt 3 frontend (npm run build)" -Action {
            $npmCmd = (Get-Command npm.cmd -ErrorAction Stop).Source
            Push-Location $FrontendDir
            try {
                & $npmCmd run build
                if ($LASTEXITCODE -ne 0) { throw "Frontend npm run build failed with exit code $LASTEXITCODE" }
            }
            finally {
                Pop-Location
            }
        }
    }

    Invoke-CheckStep -Title "Run enterprise product terminology hygiene check" -Action {
        # Encoded patterns ensure the checker validates source files without self-matching.
        $encodedPatterns = @(
            "XGJDVlxi",
            "cG9ydGZvbGlv",
            "aGlyaW5nXHMrbWFuYWdlcg==",
            "aW50ZXJ2aWV3",
            "ZGVtb1xzK2NlbnRlcnBpZWNl"
        )
        $patterns = $encodedPatterns | ForEach-Object {
            [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($_))
        }

        $excludedDirs = @(
            "\.git\",
            "\.venv\",
            "\node_modules\",
            "\.nuxt\",
            "\.output\",
            "\data\generated\",
            "\__pycache__\",
            "\.pytest_cache\"
        )
        $binaryExts = @(
            ".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".svg",
            ".woff", ".woff2", ".ttf", ".eot", ".pdf", ".zip", ".gz",
            ".pyc", ".pyo", ".exe", ".dll", ".so", ".dylib"
        )

        $files = @(Get-ChildItem -Path $RepoRoot -Recurse -File -Force | Where-Object {
            $fullPath = $_.FullName
            $isExcluded = $false
            foreach ($dirToken in $excludedDirs) {
                if ($fullPath.IndexOf($dirToken, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
                    $isExcluded = $true
                    break
                }
            }
            if ($isExcluded) { return $false }
            if ($_.Name -eq "package-lock.json") { return $false }
            if ($binaryExts -contains $_.Extension.ToLowerInvariant()) { return $false }
            return $true
        })

        $violations = @()
        foreach ($file in $files) {
            $content = Get-Content -Path $file.FullName -Raw -ErrorAction SilentlyContinue
            if ([string]::IsNullOrEmpty($content)) { continue }
            $lines = @($content -split "`r?`n")
            for ($i = 0; $i -lt $lines.Count; $i++) {
                $line = $lines[$i]
                foreach ($pat in $patterns) {
                    if ([System.Text.RegularExpressions.Regex]::IsMatch($line, $pat, [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)) {
                        $relPath = $file.FullName.Substring($RepoRoot.Length + 1)
                        $violations += ("{0}:{1}" -f $relPath, ($i + 1))
                    }
                }
            }
        }

        if ($violations.Count -gt 0) {
            $summary = $violations -join "`n  - "
            throw "Terminology hygiene check failed with $($violations.Count) match(es):`n  - $summary"
        }
        Write-Host ("Scanned {0} files: 0 restricted framing matches found." -f $files.Count)
    }

    if (Get-Command docker -ErrorAction SilentlyContinue) {
        Invoke-CheckStep -Title "Validate docker-compose.yml (default and --profile full)" -Action {
            & docker compose config --quiet
            if ($LASTEXITCODE -ne 0) { throw "docker compose config --quiet failed" }
            & docker compose --profile full config --quiet
            if ($LASTEXITCODE -ne 0) { throw "docker compose --profile full config --quiet failed" }
        }
    }

    Write-Host ""
    Write-Host "All BDI verification checks passed." -ForegroundColor Green
}
finally {
    Pop-Location
}
