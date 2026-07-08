param(
    [ValidateSet("qwen3-vl:4b", "qwen3-vl:8b", "llama3.2-vision:11b")]
    [string]$Model = "qwen3-vl:8b",
    [string]$PromptVersion = "v1",
    [switch]$RestartMiddleware
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Path $PSScriptRoot -Parent
$middlewareDir = Join-Path $repoRoot "middleware"
$envPath = Join-Path $middlewareDir ".env"
$envExamplePath = Join-Path $middlewareDir ".env.example"

if (-not (Test-Path $envPath)) {
    Copy-Item $envExamplePath $envPath
    Write-Host "Created middleware/.env from .env.example"
}

$envContent = Get-Content $envPath -Raw

function Set-Or-AppendEnvValue {
    param(
        [string]$Content,
        [string]$Key,
        [string]$Value
    )

    $line = "$Key=$Value"
    $pattern = "(?m)^$([regex]::Escape($Key))=.*$"
    if ($Content -match $pattern) {
        return [regex]::Replace($Content, $pattern, $line)
    }

    if (-not $Content.EndsWith("`n")) {
        $Content += "`n"
    }
    return $Content + $line + "`n"
}

$envContent = Set-Or-AppendEnvValue -Content $envContent -Key "VLM_PROVIDER" -Value "local"
$envContent = Set-Or-AppendEnvValue -Content $envContent -Key "OLLAMA_BASE_URL" -Value "http://host.docker.internal:11434"
$envContent = Set-Or-AppendEnvValue -Content $envContent -Key "OLLAMA_MODEL" -Value $Model
$envContent = Set-Or-AppendEnvValue -Content $envContent -Key "PROMPT_VERSION" -Value $PromptVersion

Set-Content -Path $envPath -Value $envContent -NoNewline

Write-Host "Updated middleware model configuration:"
Write-Host "  VLM_PROVIDER=local"
Write-Host "  OLLAMA_BASE_URL=http://host.docker.internal:11434"
Write-Host "  OLLAMA_MODEL=$Model"
Write-Host "  PROMPT_VERSION=$PromptVersion"

if ($RestartMiddleware) {
    Set-Location $middlewareDir
    docker compose up -d middleware_api | Out-Host
    Write-Host "Middleware stack refreshed."
}
