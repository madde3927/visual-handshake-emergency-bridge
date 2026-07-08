param(
    [string]$BenchmarkRunId = "",
    [string]$EvaluationContext = "eval_runner",
    [string]$EvaluationTransitionId = "eval_transition",
    [int]$RunCount = 1,
    [ValidateSet("local", "remote", "local_ollama", "remote_openai", "remote_runpod")]
    [string]$ProviderMode = "local_ollama",
    [string]$Model1 = "",
    [string]$Model2 = "",
    [string]$PromptVersion = "v1",
    [string]$OpenAiApiKey1 = "",
    [string]$OpenAiBaseUrl1 = "https://api.openai.com/v1",
    [string]$OpenAiApiKey2 = "",
    [string]$OpenAiBaseUrl2 = "https://api.openai.com/v1",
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
        [Parameter(Mandatory = $true)]
        [string]$EnvFileSuffix,
        [string]$ApiKey = "",
        [string]$BaseUrl = "",
        [string]$RunpodPodId = "",
        [string]$RunpodBaseUrl = "",
        [string]$RunpodApiKey = ""
    )

    $envPath = Join-Path $MiddlewareDirectory ".env.$EnvFileSuffix"
    $envExamplePath = Join-Path $MiddlewareDirectory ".env.example"
    
    if (-not (Test-Path $envPath)) {
        if (Test-Path $envExamplePath) {
            Copy-Item $envExamplePath $envPath
        } else {
            Set-Content -Path $envPath -Value ""
        }
    }

    $content = Get-Content $envPath -Raw -ErrorAction SilentlyContinue
    if ($null -eq $content) { $content = "" }
    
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
    Write-Host "=== Dataset Benchmark Setup (Concurrent) ==="
    $ProviderMode = Read-Choice -Prompt "Provider mode" -AllowedValues @("local_ollama", "remote_openai", "remote_runpod", "local", "remote") -DefaultValue $ProviderMode
    $ProviderMode = Normalize-ProviderMode -Value $ProviderMode

    if ([string]::IsNullOrWhiteSpace($Model1)) {
        if ($ProviderMode -eq "local_ollama" -or $ProviderMode -eq "remote_runpod") { $Model1 = "qwen3-vl:8b" } else { $Model1 = "gpt-4.1-mini" }
    }
    if ([string]::IsNullOrWhiteSpace($Model2)) {
        if ($ProviderMode -eq "local_ollama" -or $ProviderMode -eq "remote_runpod") { $Model2 = "qwen3-vl:4b" } else { $Model2 = "gpt-4.1-mini" }
    }

    $modelPrompt1 = if ($ProviderMode -eq "local_ollama" -or $ProviderMode -eq "remote_runpod") { "Model 1 (e.g., qwen3-vl:8b)" } else { "Model 1" }
    $modelPrompt2 = if ($ProviderMode -eq "local_ollama" -or $ProviderMode -eq "remote_runpod") { "Model 2 (e.g., qwen3-vl:4b)" } else { "Model 2" }
    
    $Model1 = Read-InputDefault -Prompt $modelPrompt1 -DefaultValue $Model1
    $Model2 = Read-InputDefault -Prompt $modelPrompt2 -DefaultValue $Model2
    
    $PromptVersion = Read-InputDefault -Prompt "Prompt version" -DefaultValue $PromptVersion
    $RunCount = Read-PositiveInt -Prompt "How many runs" -DefaultValue $RunCount

    if ([string]::IsNullOrWhiteSpace($BenchmarkRunId)) {
        $BenchmarkRunId = "dataset_" + (Get-Date -Format "yyyyMMdd_HHmmss")
    }

    $BenchmarkRunId = Read-InputDefault -Prompt "Run id prefix" -DefaultValue $BenchmarkRunId
    $EvaluationContext = Read-InputDefault -Prompt "Evaluation waypoint context" -DefaultValue $EvaluationContext
    $EvaluationTransitionId = Read-InputDefault -Prompt "Evaluation transition id" -DefaultValue $EvaluationTransitionId

    if ($ProviderMode -eq "remote_openai") {
        $OpenAiApiKey1 = Read-InputDefault -Prompt "Model 1 OpenAI API Key" -DefaultValue $OpenAiApiKey1
        $OpenAiBaseUrl1 = Read-InputDefault -Prompt "Model 1 OpenAI Base URL" -DefaultValue $OpenAiBaseUrl1
        $OpenAiApiKey2 = Read-InputDefault -Prompt "Model 2 OpenAI API Key" -DefaultValue $OpenAiApiKey2
        $OpenAiBaseUrl2 = Read-InputDefault -Prompt "Model 2 OpenAI Base URL" -DefaultValue $OpenAiBaseUrl2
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

Configure-MiddlewareEnv -MiddlewareDirectory $middlewareDir -Mode $ProviderMode -SelectedModel $Model1 -SelectedPromptVersion $PromptVersion -EnvFileSuffix "m1" -ApiKey $OpenAiApiKey1 -BaseUrl $OpenAiBaseUrl1 -RunpodPodId $RunpodPodId -RunpodBaseUrl $RunpodBaseUrl -RunpodApiKey $RunpodApiKey
Configure-MiddlewareEnv -MiddlewareDirectory $middlewareDir -Mode $ProviderMode -SelectedModel $Model2 -SelectedPromptVersion $PromptVersion -EnvFileSuffix "m2" -ApiKey $OpenAiApiKey2 -BaseUrl $OpenAiBaseUrl2 -RunpodPodId $RunpodPodId -RunpodBaseUrl $RunpodBaseUrl -RunpodApiKey $RunpodApiKey

# Generate Docker Compose Overrides
$overrideM1 = @"
services:
  middleware_api:
    container_name: middleware_api_m1
    env_file:
      - .env.m1
  middleware_orchestrator:
    container_name: middleware_orchestrator_m1
    env_file:
      - .env.m1
"@
Set-Content -Path (Join-Path $middlewareDir "docker-compose.override.m1.yml") -Value $overrideM1

$overrideM2 = @"
services:
  middleware_api:
    container_name: middleware_api_m2
    env_file:
      - .env.m2
  middleware_orchestrator:
    container_name: middleware_orchestrator_m2
    env_file:
      - .env.m2
"@
Set-Content -Path (Join-Path $middlewareDir "docker-compose.override.m2.yml") -Value $overrideM2

Write-Host ""
Write-Host "=== Dataset Benchmark Plan ==="
Write-Host "ProviderMode=$ProviderMode"
Write-Host "Model1=$Model1 (Port 8081)"
Write-Host "Model2=$Model2 (Port 8082)"
Write-Host "PromptVersion=$PromptVersion"
Write-Host "RunCount=$RunCount"
Write-Host "RunIdPrefix=$BenchmarkRunId"

Set-Location $middlewareDir

Write-Host ""
Write-Host "Starting middleware containers..."
$env:MIDDLEWARE_API_PORT = "8081"
Invoke-NativeCommand -Command "docker compose -p unit_care_bus_m1 -f docker-compose.yml -f docker-compose.override.m1.yml up -d --build middleware_api" -FailureMessage "Failed to start m1"
$env:MIDDLEWARE_API_PORT = "8082"
Invoke-NativeCommand -Command "docker compose -p unit_care_bus_m2 -f docker-compose.yml -f docker-compose.override.m2.yml up -d --build middleware_api" -FailureMessage "Failed to start m2"
Remove-Item Env:MIDDLEWARE_API_PORT -ErrorAction SilentlyContinue

# Combined Health Check
$m1Healthy = $false
$m2Healthy = $false

for ($i = 0; $i -lt 60; $i++) {
    if (($i % 5) -eq 0) {
        Write-Host "[wait] middleware health check attempt $($i + 1)/60..."
    }
    
    if (-not $m1Healthy) {
        try {
            $h1 = Invoke-RestMethod -Uri "http://localhost:8081/health" -TimeoutSec 3 -ErrorAction Stop
            if ($h1.status -eq "ok") { $m1Healthy = $true }
        } catch { }
    }
    
    if (-not $m2Healthy) {
        try {
            $h2 = Invoke-RestMethod -Uri "http://localhost:8082/health" -TimeoutSec 3 -ErrorAction Stop
            if ($h2.status -eq "ok") { $m2Healthy = $true }
        } catch { }
    }

    if ($m1Healthy -and $m2Healthy) { break }
    Start-Sleep -Seconds 2
}

if (-not ($m1Healthy -and $m2Healthy)) {
    Write-Host "[error] Containers did not become healthy."
    throw "Middleware APIs are not healthy!"
}

for ($runIndex = 1; $runIndex -le $RunCount; $runIndex++) {
    $runIdBase = if ($RunCount -eq 1) { $BenchmarkRunId } else { "{0}_{1:d3}" -f $BenchmarkRunId, $runIndex }
    
    $runId1 = "${runIdBase}_m1"
    $runId2 = "${runIdBase}_m2"

    Write-Host ""
    Write-Host "[run $runIndex/$RunCount] Starting parallel evaluation jobs..."
    
    $job1 = Start-Job -ScriptBlock {
        param($RunId, $Context, $TransitionId)
        $pauseFile = $using:PauseFile
        $pausePollSeconds = $using:PausePollSeconds
        $command = "docker exec middleware_api_m1 python /app/dataset_benchmark_runner.py --api-url http://localhost:8080 --dataset-dir /dataset --annotations /dataset/annotations.json --images-dir /dataset/images --output-dir /dataset/evaluation_results --waypoint-context `"$Context`" --transition-id `"$TransitionId`" --run-id `"$RunId`" --pause-file `"$pauseFile`" --pause-poll-seconds $pausePollSeconds"
        $process = Start-Process -FilePath "cmd.exe" -ArgumentList "/c", $command -NoNewWindow -Wait -PassThru
        if ($process.ExitCode -ne 0) { throw "m1 evaluation job failed" }
        return "m1 job finished successfully"
    } -ArgumentList $runId1, $EvaluationContext, $EvaluationTransitionId

    $job2 = Start-Job -ScriptBlock {
        param($RunId, $Context, $TransitionId)
        $pauseFile = $using:PauseFile
        $pausePollSeconds = $using:PausePollSeconds
        $command = "docker exec middleware_api_m2 python /app/dataset_benchmark_runner.py --api-url http://localhost:8080 --dataset-dir /dataset --annotations /dataset/annotations.json --images-dir /dataset/images --output-dir /dataset/evaluation_results --waypoint-context `"$Context`" --transition-id `"$TransitionId`" --run-id `"$RunId`" --pause-file `"$pauseFile`" --pause-poll-seconds $pausePollSeconds"
        $process = Start-Process -FilePath "cmd.exe" -ArgumentList "/c", $command -NoNewWindow -Wait -PassThru
        if ($process.ExitCode -ne 0) { throw "m2 evaluation job failed" }
        return "m2 job finished successfully"
    } -ArgumentList $runId2, $EvaluationContext, $EvaluationTransitionId

    Write-Host "Waiting for jobs to finish..."
    Wait-Job -Job $job1, $job2 | Out-Null
    
    Receive-Job -Job $job1 | Write-Host
    Receive-Job -Job $job2 | Write-Host
    
    Remove-Job -Job $job1, $job2
}

Write-Host ""
Write-Host "Dataset benchmark run(s) complete. Outputs are in dataset/evaluation_results"
Write-Host "Cleaning up containers..."

Invoke-NativeCommand -Command "docker compose -p unit_care_bus_m1 down" -FailureMessage "Failed to stop m1"
Invoke-NativeCommand -Command "docker compose -p unit_care_bus_m2 down" -FailureMessage "Failed to stop m2"

Remove-Item (Join-Path $middlewareDir "docker-compose.override.m1.yml") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $middlewareDir "docker-compose.override.m2.yml") -ErrorAction SilentlyContinue
Write-Host "Cleanup complete."

Invoke-NativeCommand -Command "docker compose -p unit_care_bus_m1 down" -FailureMessage "Failed to stop m1"
Invoke-NativeCommand -Command "docker compose -p unit_care_bus_m2 down" -FailureMessage "Failed to stop m2"
