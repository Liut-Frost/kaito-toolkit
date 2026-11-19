param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("Create", "Verify")]
    [string]$Mode
)

$ErrorActionPreference = "Stop"

# Resolve the project evidence directory from the script location.
$projectRoot = Split-Path -Parent $PSScriptRoot
$evidenceRoot = Join-Path $projectRoot "validation\evidence"

if (-not (Test-Path -LiteralPath $evidenceRoot -PathType Container)) {
    throw "Evidence directory does not exist: $evidenceRoot"
}

function Test-JsonEvidence {
    param([string]$Path)
    try {
        $json = Get-Content -LiteralPath $Path -Raw

        if ([string]::IsNullOrWhiteSpace($json)) {
            return $false
        }

        $null = $json | ConvertFrom-Json -ErrorAction Stop
        return $true
    }
    catch {
        return $false
    }
}
# Only JSON evidence files are processed.
$evidenceFiles = @(
    Get-ChildItem -LiteralPath $evidenceRoot -Filter "*.json" -File -Recurse |
        Sort-Object FullName
)

if ($evidenceFiles.Count -eq 0) {
    throw "No JSON evidence files found. Nothing to process."
}

if ($Mode -eq "Create") {
    foreach ($file in $evidenceFiles) {
        if (-not (Test-JsonEvidence -Path $file.FullName)) {
            throw "Invalid JSON evidence. Refusing to create checksums: $($file.FullName)"
        }
    }

    # Preflight: do not partially create checksums if any already exist.
    $existingSidecars = @(
        foreach ($file in $evidenceFiles) {
            $sidecar = "$($file.FullName).sha256"
            if (Test-Path -LiteralPath $sidecar) {
                $sidecar
            }
        }
    )

    if ($existingSidecars.Count -gt 0) {
        throw "Checksum sidecar already exists. Refusing to overwrite: $($existingSidecars -join '; ')"
    }

    foreach ($file in $evidenceFiles) {
        $hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
        $sidecar = "$($file.FullName).sha256"
        $record = "$hash  $($file.Name)"

        Set-Content -LiteralPath $sidecar -Value $record -Encoding ASCII -NoNewline

        Write-Host "CREATED: $($file.Name).sha256"
        Write-Host "SHA256:  $hash"
    }

    Write-Host "`nCreated $($evidenceFiles.Count) checksum sidecar(s)."
    exit 0
}

if ($Mode -eq "Verify") {
    $failureCount = 0

    foreach ($file in $evidenceFiles) {
        if (-not (Test-JsonEvidence -Path $file.FullName)) {
            Write-Host "INVALID JSON: $($file.Name)" -ForegroundColor Red
            $failureCount++
            continue
        }
        $sidecar = "$($file.FullName).sha256"

        if (-not (Test-Path -LiteralPath $sidecar -PathType Leaf)) {
            Write-Host "MISSING CHECKSUM: $($file.Name)" -ForegroundColor Red
            $failureCount++
            continue
        }

        $record = (Get-Content -LiteralPath $sidecar -Raw).Trim()

        if ($record -notmatch '^([A-Fa-f0-9]{64})\s{2}(.+)$') {
            Write-Host "INVALID CHECKSUM FORMAT: $($file.Name)" -ForegroundColor Red
            $failureCount++
            continue
        }

        $expectedHash = $Matches[1].ToUpperInvariant()
        $recordedName = $Matches[2]
        $actualHash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash

        if ($recordedName -ne $file.Name) {
            Write-Host "FILENAME MISMATCH: $($file.Name)" -ForegroundColor Red
            $failureCount++
        }
        elseif ($expectedHash -ne $actualHash) {
            Write-Host "HASH MISMATCH: $($file.Name)" -ForegroundColor Red
            $failureCount++
        }
        else {
            Write-Host "PASS: $($file.Name)" -ForegroundColor Green
        }
    }

    # Also detect orphaned sidecars without a corresponding JSON file.
    $jsonPaths = @{}
    foreach ($file in $evidenceFiles) {
        $jsonPaths[$file.FullName.ToLowerInvariant()] = $true
    }

    $sidecars = @(
        Get-ChildItem -LiteralPath $evidenceRoot -Filter "*.json.sha256" -File -Recurse
    )

    foreach ($sidecar in $sidecars) {
        $jsonPath = $sidecar.FullName.Substring(
            0,
            $sidecar.FullName.Length - ".sha256".Length
        )

        if (-not $jsonPaths.ContainsKey($jsonPath.ToLowerInvariant())) {
            Write-Host "ORPHANED CHECKSUM: $($sidecar.FullName)" -ForegroundColor Red
            $failureCount++
        }
    }

    if ($failureCount -gt 0) {
        Write-Host "`nVerification FAILED: $failureCount issue(s)." -ForegroundColor Red
        exit 1
    }

    Write-Host "`nVerification PASSED: $($evidenceFiles.Count) evidence file(s)." -ForegroundColor Green
    exit 0
}
