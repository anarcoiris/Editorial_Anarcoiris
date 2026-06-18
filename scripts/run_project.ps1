# Ejecuta el lanzador desde el workspace del usuario
param(
    [Parameter(Position = 0)]
    [string]$Slug,
    [string]$Phase = "review",
    [ValidateSet("auto", "openai", "ollama")]
    [string]$Provider = "auto",
    [switch]$List
)

$ErrorActionPreference = "Stop"
$EditorialHome = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$env:EDITORIAL_HOME = $EditorialHome
Set-Location $PWD

$args = @()
if ($List) { $args += "--list" }
elseif ($Slug) {
    $args += $Slug
    $args += @("--phase", $Phase, "--provider", $Provider)
} else {
    Write-Host "Uso: run_project.ps1 <slug> [-Phase review] [-Provider auto]"
    exit 1
}

python "$EditorialHome\scripts\run_project.py" @args
