#Requires -Version 5.1
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter(Mandatory)]
    [string] $RepositoryRoot
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$sourceRoot = $PSScriptRoot
$destinationRoot = (Resolve-Path -LiteralPath $RepositoryRoot).ProviderPath
if (-not (Test-Path -LiteralPath (Join-Path $destinationRoot '.git'))) {
    throw 'Destination is not a Git working tree.'
}
$origin = & git -C $destinationRoot remote get-url origin
if ($LASTEXITCODE -ne 0 -or $origin -notmatch 'GC-STEM/acm-curricula(?:\.git)?$') {
    throw "Unexpected repository origin: $origin"
}
$manifest = Get-Content -Raw -LiteralPath (Join-Path $sourceRoot 'install-manifest.json') | ConvertFrom-Json
$pending = @()
foreach ($item in $manifest.files) {
    $source = [System.IO.Path]::GetFullPath((Join-Path $sourceRoot $item.path))
    $destination = [System.IO.Path]::GetFullPath((Join-Path $destinationRoot $item.path))
    $sourcePrefix = $sourceRoot.TrimEnd('\') + '\'
    $destinationPrefix = $destinationRoot.TrimEnd('\') + '\'
    if (-not $source.StartsWith($sourcePrefix, [System.StringComparison]::OrdinalIgnoreCase) -or
        -not $destination.StartsWith($destinationPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Path escapes intended directory: $($item.path)"
    }
    if ((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash.ToLowerInvariant() -ne $item.package_sha256) {
        throw "Package integrity check failed: $($item.path)"
    }
    if (Test-Path -LiteralPath $destination -PathType Leaf) {
        $current = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($current -eq $item.package_sha256) { continue }
        if ($null -eq $item.baseline_sha256 -or $current -ne $item.baseline_sha256) {
            throw "Destination changed or unexpected existing file: $($item.path). No files copied."
        }
    } elseif ($null -ne $item.baseline_sha256 -or (Test-Path -LiteralPath $destination)) {
        throw "Destination missing or not a regular file: $($item.path). No files copied."
    }
    $pending += [PSCustomObject]@{Source = $source; Destination = $destination; Relative = $item.path}
}
Write-Host "Preflight passed for $($manifest.files.Count) files; $($pending.Count) require installation."
foreach ($item in $pending) {
    if ($PSCmdlet.ShouldProcess($item.Destination, 'Install M3–M6 file')) {
        $parent = Split-Path -Parent $item.Destination
        if (-not (Test-Path -LiteralPath $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
        Copy-Item -LiteralPath $item.Source -Destination $item.Destination
    }
}
Write-Host 'No Git staging, commits, pushes, or remote changes were performed.'

