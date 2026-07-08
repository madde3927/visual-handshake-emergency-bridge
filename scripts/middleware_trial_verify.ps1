param(
    [string]$ImageRef = "mock_image://lock.unit_a_security_door/manual_trial.jpg",
    [string]$TransitionId = "lock.unit_a_security_door",
    [string]$WaypointContext = "unit_a_common_area->unit_a_entrance",
    [string]$RunId = "",
    [string]$OutputPath = "dataset/evaluation_results/middleware_verify_trials.jsonl"
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Path $PSScriptRoot -Parent
$middlewareDir = Join-Path $repoRoot "middleware"
$envPath = Join-Path $middlewareDir ".env"
$resolvedOutputPath = Join-Path $repoRoot $OutputPath
$outputDir = Split-Path $resolvedOutputPath -Parent

if ([string]::IsNullOrWhiteSpace($RunId)) {
    $RunId = Get-Date -Format "yyyyMMdd_HHmmss"
}

if (-not (Test-Path $envPath)) {
    throw "middleware/.env not found. Run scripts/middleware_set_local_model.ps1 first."
}

$envMap = @{}
foreach ($line in Get-Content $envPath) {
    if ($line -match '^\s*#') { continue }
    if ($line -notmatch '=') { continue }
    $parts = $line.Split('=', 2)
    $key = $parts[0].Trim()
    $value = $parts[1].Trim()
    if ($key) {
        $envMap[$key] = $value
    }
}

$health = Invoke-RestMethod -Method Get -Uri "http://localhost:8080/health" -TimeoutSec 16

$requestPayload = @{
    image_ref = $ImageRef
    transition_id = $TransitionId
    waypoint_context = $WaypointContext
}

$response = Invoke-RestMethod -Method Post -Uri "http://localhost:8080/verify-transition" -TimeoutSec 50 -ContentType "application/json" -Body ($requestPayload | ConvertTo-Json)

$record = [ordered]@{
    timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
    run_id = $RunId
    provider_mode = $health.provider_mode
    provider = $response.provider
    provider_model = $response.provider_model
    prompt_version = $response.prompt_version
    predicted_passable = $response.predicted_passable
    reason = $response.reason
    request = $requestPayload
    response = $response
    config_snapshot = @{
        VLM_PROVIDER = $envMap["VLM_PROVIDER"]
        OLLAMA_MODEL = $envMap["OLLAMA_MODEL"]
        PROMPT_VERSION = $envMap["PROMPT_VERSION"]
        OPENAI_MODEL = $envMap["OPENAI_MODEL"]
    }
}

New-Item -ItemType Directory -Path $outputDir -Force | Out-Null
Add-Content -Path $resolvedOutputPath -Value ($record | ConvertTo-Json -Compress)

Write-Host "Trial recorded: $resolvedOutputPath"
Write-Host "run_id=$RunId"
Write-Host "provider=$($response.provider)"
Write-Host "provider_model=$($response.provider_model)"
Write-Host "prompt_version=$($response.prompt_version)"
Write-Host "predicted_passable=$($response.predicted_passable)"
