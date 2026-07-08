param(
    [string]$BenchmarkRunId = "",
    [string]$EvaluationContext = "eval_runner",
    [string]$EvaluationTransitionId = "eval_transition",
    [int]$RunCount = 1,
    [ValidateSet("local", "remote", "local_ollama", "remote_openai", "remote_runpod")]
    [string]$ProviderMode = "local_ollama",
    [string]$Model = "",
    [string]$PromptVersion = "v1",
    [string]$OpenAiApiKey = "",
    [string]$OpenAiBaseUrl = "https://api.openai.com/v1",
    [string]$RunpodPodId = "",
    [string]$RunpodBaseUrl = "",
    [string]$RunpodApiKey = "",
    [string]$PauseFile = "/dataset/evaluation_results/.pause",
    [int]$PausePollSeconds = 2,
    [switch]$NoInteractive
)

$ErrorActionPreference = "Stop"

function Read-InputDefault {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Prompt,
        [Parameter(Mandatory = $true)]
        [AllowEmptyString()]
        [string]$DefaultValue
    )

    $inputValue = Read-Host "$Prompt [$DefaultValue]"
    if ([string]::IsNullOrWhiteSpace($inputValue)) {
        return $DefaultValue
    }
    return $inputValue.Trim()
}

function Read-Choice {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Prompt,
        [Parameter(Mandatory = $true)]
        [string[]]$AllowedValues,
        [Parameter(Mandatory = $true)]
        [string]$DefaultValue
    )

    while ($true) {
        $joined = $AllowedValues -join "/"
        $value = Read-InputDefault -Prompt "$Prompt ($joined)" -DefaultValue $DefaultValue
        if ($AllowedValues -contains $value) {
            return $value
        }
        Write-Host "Invalid choice '$value'. Allowed: $joined"
    }
}

function Normalize-ProviderMode {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Value
    )

    $lowered = $Value.Trim().ToLowerInvariant()
    switch ($lowered) {
        "local" { return "local_ollama" }
        "remote" { return "remote_openai" }
        default { return $lowered }
    }
}

function Read-PositiveInt {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Prompt,
        [Parameter(Mandatory = $true)]
        [int]$DefaultValue
    )

    while ($true) {
        $value = Read-InputDefault -Prompt $Prompt -DefaultValue ([string]$DefaultValue)
        $parsed = 0
        if ([int]::TryParse($value, [ref]$parsed) -and $parsed -ge 1) {
            return $parsed
        }
        Write-Host "Please enter an integer >= 1"
    }
}

function Set-Or-AppendEnvValue {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Content,
        [Parameter(Mandatory = $true)]
        [string]$Key,
        [Parameter(Mandatory = $true)]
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

function Configure-MiddlewareEnv {
    param(
        [Parameter(Mandatory = $true)]
        [string]$MiddlewareDirectory,
        [Parameter(Mandatory = $true)]
        [ValidateSet("local", "remote", "local_ollama", "remote_openai", "remote_runpod")]
        [string]$Mode,
        [Parameter(Mandatory = $true)]
        [string]$SelectedModel,
        [Parameter(Mandatory = $true)]
        [string]$SelectedPromptVersion,
        [string]$ApiKey = "",
        [string]$BaseUrl = "",
        [string]$RunpodPodId = "",
        [string]$RunpodBaseUrl = "",
        [string]$RunpodApiKey = ""
    )

    $envPath = Join-Path $MiddlewareDirectory ".env"
    $envExamplePath = Join-Path $MiddlewareDirectory ".env.example"
    if (-not (Test-Path $envPath)) {
        Copy-Item $envExamplePath $envPath
        Write-Host "Created middleware/.env from .env.example"
    }

    $content = Get-Content $envPath -Raw
    $content = Set-Or-AppendEnvValue -Content $content -Key "VLM_PROVIDER" -Value $Mode
    $content = Set-Or-AppendEnvValue -Content $content -Key "PROMPT_VERSION" -Value $SelectedPromptVersion

    if ($Mode -eq "local_ollama") {
        $content = Set-Or-AppendEnvValue -Content $content -Key "OLLAMA_BASE_URL" -Value "http://host.docker.internal:11434"
        $content = Set-Or-AppendEnvValue -Content $content -Key "OLLAMA_MODEL" -Value $SelectedModel
    }
    elseif ($Mode -eq "remote_openai") {
        $content = Set-Or-AppendEnvValue -Content $content -Key "OPENAI_MODEL" -Value $SelectedModel
        if (-not [string]::IsNullOrWhiteSpace($ApiKey)) {
            $content = Set-Or-AppendEnvValue -Content $content -Key "OPENAI_API_KEY" -Value $ApiKey
        }
        if (-not [string]::IsNullOrWhiteSpace($BaseUrl)) {
            $content = Set-Or-AppendEnvValue -Content $content -Key "OPENAI_BASE_URL" -Value $BaseUrl
        }
    }
    elseif ($Mode -eq "remote_runpod") {
        $content = Set-Or-AppendEnvValue -Content $content -Key "RUNPOD_MODEL" -Value $SelectedModel
        if (-not [string]::IsNullOrWhiteSpace($RunpodPodId)) {
            $content = Set-Or-AppendEnvValue -Content $content -Key "RUNPOD_POD_ID" -Value $RunpodPodId
        }
        if (-not [string]::IsNullOrWhiteSpace($RunpodBaseUrl)) {
            $content = Set-Or-AppendEnvValue -Content $content -Key "RUNPOD_BASE_URL" -Value $RunpodBaseUrl
        }
        if (-not [string]::IsNullOrWhiteSpace($RunpodApiKey)) {
            $content = Set-Or-AppendEnvValue -Content $content -Key "RUNPOD_API_KEY" -Value $RunpodApiKey
        }
    }

    Set-Content -Path $envPath -Value $content -NoNewline
}

function Invoke-NativeCommand {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Command,
        [Parameter(Mandatory = $true)]
        [string]$FailureMessage
    )

    $stdoutPath = [System.IO.Path]::GetTempFileName()
    $stderrPath = [System.IO.Path]::GetTempFileName()
    try {
        $process = Start-Process -FilePath "cmd.exe" -ArgumentList "/c", $Command -NoNewWindow -Wait -PassThru -RedirectStandardOutput $stdoutPath -RedirectStandardError $stderrPath
        if (Test-Path $stdoutPath) {
            Get-Content $stdoutPath | Out-Host
        }
        if (Test-Path $stderrPath) {
            Get-Content $stderrPath | Out-Host
        }

        if ($process.ExitCode -ne 0) {
            throw "$FailureMessage (exit code $($process.ExitCode))"
        }
    }
    finally {
        if (Test-Path $stdoutPath) {
            Remove-Item $stdoutPath -ErrorAction SilentlyContinue
        }
        if (Test-Path $stderrPath) {
            Remove-Item $stderrPath -ErrorAction SilentlyContinue
        }
    }
}

$repoRoot = Split-Path -Path $PSScriptRoot -Parent
$middlewareDir = Join-Path $repoRoot "middleware"

if (-not $NoInteractive) {
    Write-Host "=== Dataset Benchmark Setup (Interactive) ==="
    $ProviderMode = Read-Choice -Prompt "Provider mode" -AllowedValues @("local_ollama", "remote_openai", "remote_runpod", "local", "remote") -DefaultValue $ProviderMode
    $ProviderMode = Normalize-ProviderMode -Value $ProviderMode

    if ([string]::IsNullOrWhiteSpace($Model)) {
        if ($ProviderMode -eq "local_ollama" -or $ProviderMode -eq "remote_runpod") {
            $Model = "qwen3-vl:8b"
        }
        else {
            $Model = "gpt-4.1-mini"
        }
    }

    $modelPrompt = if ($ProviderMode -eq "local_ollama" -or $ProviderMode -eq "remote_runpod") {
        "Model (Ollama: qwen3-vl:8b or qwen3-vl:4b)"
    }
    else {
        "Model (OpenAI: gpt-4.1-mini)"
    }
    $Model = Read-InputDefault -Prompt $modelPrompt -DefaultValue $Model
    $PromptVersion = Read-InputDefault -Prompt "Prompt version" -DefaultValue $PromptVersion
    $RunCount = Read-PositiveInt -Prompt "How many runs" -DefaultValue $RunCount

    if ([string]::IsNullOrWhiteSpace($BenchmarkRunId)) {
        $BenchmarkRunId = "dataset_" + (Get-Date -Format "yyyyMMdd_HHmmss")
    }

    $BenchmarkRunId = Read-InputDefault -Prompt "Run id prefix" -DefaultValue $BenchmarkRunId
    $EvaluationContext = Read-InputDefault -Prompt "Evaluation waypoint context" -DefaultValue $EvaluationContext
    $EvaluationTransitionId = Read-InputDefault -Prompt "Evaluation transition id" -DefaultValue $EvaluationTransitionId

    if ($ProviderMode -eq "remote_openai") {
        $OpenAiApiKey = Read-InputDefault -Prompt "OpenAI API Key" -DefaultValue $OpenAiApiKey
        $OpenAiBaseUrl = Read-InputDefault -Prompt "OpenAI Base URL" -DefaultValue $OpenAiBaseUrl
    }
    elseif ($ProviderMode -eq "remote_runpod") {
        $RunpodPodId = Read-InputDefault -Prompt "RunPod Pod ID" -DefaultValue $RunpodPodId
        $defaultRunpodUrl = $RunpodBaseUrl
        if ([string]::IsNullOrWhiteSpace($defaultRunpodUrl) -and -not [string]::IsNullOrWhiteSpace($RunpodPodId)) {
            $defaultRunpodUrl = "https://$RunpodPodId-11434.proxy.runpod.net"
        }
        $RunpodBaseUrl = Read-InputDefault -Prompt "RunPod Base URL" -DefaultValue $defaultRunpodUrl
        $RunpodApiKey = Read-InputDefault -Prompt "RunPod API Key" -DefaultValue $RunpodApiKey
    }
}
else {
    if ([string]::IsNullOrWhiteSpace($BenchmarkRunId)) {
        $BenchmarkRunId = "dataset_" + (Get-Date -Format "yyyyMMdd_HHmmss")
    }
    $ProviderMode = Normalize-ProviderMode -Value $ProviderMode
}

if ($RunCount -lt 1) {
    throw "RunCount must be >= 1"
}

if ([string]::IsNullOrWhiteSpace($Model)) {
    if ($ProviderMode -eq "local_ollama" -or $ProviderMode -eq "remote_runpod") {
        $Model = "qwen3-vl:8b"
    }
    else {
        $Model = "gpt-4.1-mini"
    }
}

Configure-MiddlewareEnv -MiddlewareDirectory $middlewareDir -Mode $ProviderMode -SelectedModel $Model -SelectedPromptVersion $PromptVersion -ApiKey $OpenAiApiKey -BaseUrl $OpenAiBaseUrl -RunpodPodId $RunpodPodId -RunpodBaseUrl $RunpodBaseUrl -RunpodApiKey $RunpodApiKey

Write-Host ""
Write-Host "=== Dataset Benchmark Plan ==="
Write-Host "ProviderMode=$ProviderMode"
Write-Host "Model=$Model"
Write-Host "PromptVersion=$PromptVersion"
Write-Host "RunCount=$RunCount"
Write-Host "RunIdPrefix=$BenchmarkRunId"
Write-Host "WaypointContext=$EvaluationContext"
Write-Host "TransitionId=$EvaluationTransitionId"

Set-Location $middlewareDir

Invoke-NativeCommand -Command "docker compose up -d --build middleware_api" -FailureMessage "Failed to start middleware_api"

$healthy = $false
for ($i = 0; $i -lt 60; $i++) {
    if (($i % 5) -eq 0) {
        Write-Host "[wait] middleware health check attempt $($i + 1)/60"
    }
    try {
        $health = Invoke-RestMethod -Uri "http://localhost:8080/health" -TimeoutSec 6
        if ($health.status -eq "ok") {
            $healthy = $true
            break
        }
    }
    catch {
    }
    Start-Sleep -Seconds 2
}

if (-not $healthy) {
    Write-Host ""
    Write-Host "[error] middleware_api did not become healthy. Recent container logs:"
    Invoke-NativeCommand -Command "docker logs --tail 120 middleware_api" -FailureMessage "Failed to read middleware_api logs"
    throw "middleware API is not healthy on http://localhost:8080/health"
}

for ($runIndex = 1; $runIndex -le $RunCount; $runIndex++) {
    $runId = if ($RunCount -eq 1) { $BenchmarkRunId } else { "{0}_{1:d3}" -f $BenchmarkRunId, $runIndex }

    Write-Host ""
    Write-Host "[run $runIndex/$RunCount] run_id=$runId"

    $benchmarkCommand = "docker exec middleware_api python /app/dataset_benchmark_runner.py --api-url http://localhost:8080 --dataset-dir /dataset --annotations /dataset/annotations.json --images-dir /dataset/images --output-dir /dataset/evaluation_results --waypoint-context `"$EvaluationContext`" --transition-id `"$EvaluationTransitionId`" --run-id `"$runId`" --pause-file `"$PauseFile`" --pause-poll-seconds $PausePollSeconds"
    Invoke-NativeCommand -Command $benchmarkCommand -FailureMessage "Failed to run middleware evaluator"
}

Write-Host ""
Write-Host "Dataset benchmark run(s) complete. Outputs are in dataset/evaluation_results"