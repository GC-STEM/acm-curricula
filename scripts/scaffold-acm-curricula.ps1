#Requires -Version 5.1
<#
.SYNOPSIS
Scaffolds GC-STEM/acm-curricula in the current directory.

.DESCRIPTION
Creates the proposed repository structure without overwriting existing files.
JSON files contain empty objects; other files are empty placeholders.
.gitkeep files allow otherwise-empty directories to be tracked by Git.
No Git operations are performed.
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$root = (Get-Location).ProviderPath
if ((Get-Location).Provider.Name -ne 'FileSystem') {
    throw 'Run this script from a filesystem directory.'
}

$directories = @(
    '.github/ci'
    '.github/prompts'
    '.github/rulesets'
    '.github/workflows'
    'catalog'
    'curricula/cs2023/knowledge-areas/ai'
    'curricula/todo'
    'schemas'
    'scripts/collectors'
    'scripts/parsers'
    'tests/fixtures'
    'docs'
)

$files = @(
    '.github/ci/.gitkeep'
    '.github/prompts/.gitkeep'
    '.github/rulesets/.gitkeep'
    '.github/workflows/.gitkeep'
    '.github/CODEOWNERS'
    '.github/copilot-instructions.md'
    '.github/dependabot.yml'
    'catalog/catalog.json'
    'catalog/schema.json'
    'curricula/cs2023/metadata.json'
    'curricula/cs2023/sources.json'
    'curricula/cs2023/cs2023.bib'
    'curricula/cs2023/knowledge-areas/ai/ai.json'
    'curricula/cs2023/knowledge-areas/ai/collection-notes.md'
    'curricula/todo/.gitkeep'
    'schemas/common.schema.json'
    'schemas/provenance.schema.json'
    'schemas/resource-reference.schema.json'
    'schemas/cs2023.schema.json'
    'scripts/collectors/.gitkeep'
    'scripts/parsers/cs2023.py'
    'scripts/collect_curricula.py'
    'scripts/validate_curricula.py'
    'scripts/export_curricula.py'
    'scripts/compare_releases.py'
    'tests/fixtures/.gitkeep'
    'docs/collection-guide.md'
    'docs/data-architecture.md'
    'docs/metadata-scheme.md'
    'docs/mapping-methodology.md'
    'docs/version-management.md'
    '.gitignore'
    '.gitattributes'
    '.markdownlint.yml'
    'AGENTS.md'
    'NOTICE.md'
    'README.md'
    'pyproject.toml'
    'ruff.toml'
)

foreach ($directory in $directories) {
    $path = Join-Path $root $directory

    if (Test-Path -LiteralPath $path -PathType Container) {
        continue
    }
    if (Test-Path -LiteralPath $path) {
        throw "Expected a directory, but another item exists: $path"
    }

    New-Item -ItemType Directory -Path $path | Out-Null
    Write-Host "Created directory: $directory"
}

foreach ($file in $files) {
    $path = Join-Path $root $file

    if (Test-Path -LiteralPath $path -PathType Leaf) {
        Write-Host "Skipped existing file: $file"
        continue
    }
    if (Test-Path -LiteralPath $path) {
        throw "Expected a file, but another item exists: $path"
    }

    if ([System.IO.Path]::GetExtension($file) -eq '.json') {
        New-Item -ItemType File -Path $path -Value "{}`n" | Out-Null
    }
    else {
        New-Item -ItemType File -Path $path | Out-Null
    }

    Write-Host "Created file: $file"
}

Write-Host "`nRepository scaffold ready: $root"

