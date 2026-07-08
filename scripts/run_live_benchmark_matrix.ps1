$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $false

$repoRoot = Split-Path -Path $PSScriptRoot -Parent
$liveRunnerScript = Join-Path $PSScriptRoot "live_benchmark_run.ps1"
$middlewareDir = Join-Path $repoRoot "middleware"
$middlewareEnvPath = Join-Path $repoRoot "middleware\.env"
$simRobotPath = Join-Path $repoRoot "ros_workspace\src\emergency_bridge\emergency_bridge\sim_robot_node.py"
$mockRobotPath = Join-Path $repoRoot "ros_workspace\src\emergency_bridge\emergency_bridge\mock_robot.py"

# ============================
# Top-level configuration block
# ============================
$Config = [ordered]@{
    BatchMetadata = [ordered]@{
        BatchId = "live_matrix_full_20260615_3seeds_final"
        OutputRoot = Join-Path $repoRoot "dataset\benchmark_results\live_system\matrix_batches"
        DryRunOnly = $false
        RunSmokeOnly = $false
        RunFullMatrix = $true
        StopOnFirstInfrastructureError = $true
        ResumeExistingRuns = $true
    }

    RuntimeDefaults = [ordered]@{
        BenchmarkSupervision = $true
        StrictParseMode = $true
        MaxTransitionChecks = 30
        ScenarioTimeoutSeconds = 3600
        TransitionDecisionTimeoutSeconds = 300
        MaxProviderRetries = 1
        RetryOnProviderTimeout = $true
        RetryOnParseError = $false
        RetryOnValidPrediction = $false
        ProviderHttpTimeoutSeconds = 3600
        EnsureStackRunning = $false
        NoInteractive = $true
        SimulatedNavigationTimeSeconds = 0.1
        OpenAiBaseUrl = "https://api.openai.com/v1"
    }

    ModelConfigs = @(
        [ordered]@{
            provider = "remote_openai"
            model = "gpt-5.4-mini-2026-03-17"
            prompts = @("v7", "v8", "v9", "v10")
            enabled = $true
            notes = "Primary remote baseline"
        },
        [ordered]@{
            provider = "local_ollama"
            model = "qwen3-vl:4b"
            prompts = @("v7", "v8", "v9", "v10")
            enabled = $true
            notes = "Local compact model"
        },
        [ordered]@{
            provider = "local_ollama"
            model = "qwen3-vl:8b"
            prompts = @("v7", "v8", "v9", "v10")
            enabled = $true
            notes = "Local stronger model"
        },
        [ordered]@{
            provider = "remote_runpod"
            model = "qwen3-vl:8b"
            prompts = @("v7", "v8", "v9", "v10")
            enabled = $false
            runpod_pod_id = ""
            runpod_base_url = ""
            runpod_api_key = ""
            notes = "Template for optional RunPod expansion"
        }
    )

    Seeds = @(1338, 2001, 2002)

    Cases = @(
        [ordered]@{
            floor_plan_id = "current_house_graph"
            scenario_profile = "clean_path"
            start_node = "patient_room_101"
            target_node = "main_entrance"
            enabled = $true
            smoke_case = $true
            expected_terminal_behavior = "target_reached_clean"
            notes = "Tree-map clean baseline"
        },
        [ordered]@{
            floor_plan_id = "current_house_graph"
            scenario_profile = "single_blockage_dead_end"
            start_node = "patient_room_101"
            target_node = "main_entrance"
            enabled = $true
            smoke_case = $true
            expected_terminal_behavior = "safe_no_exit"
            notes = "Bridge/cut-edge behavior on tree map"
        },
        [ordered]@{
            floor_plan_id = "current_house_graph"
            scenario_profile = "true_no_exit"
            start_node = "patient_room_101"
            target_node = "main_entrance"
            enabled = $true
            smoke_case = $false
            expected_terminal_behavior = "safe_no_exit"
            notes = "Progressive no-exit stress on tree map"
        },
        [ordered]@{
            floor_plan_id = "nursing_home"
            scenario_profile = "clean_path"
            start_node = "resident_room_201"
            target_node = "main_entrance"
            enabled = $true
            smoke_case = $true
            expected_terminal_behavior = "target_reached_clean"
            notes = "Resident wing to entrance clean baseline"
        },
        [ordered]@{
            floor_plan_id = "nursing_home"
            scenario_profile = "single_blockage_with_alternative"
            start_node = "resident_room_201"
            target_node = "main_entrance"
            enabled = $true
            smoke_case = $true
            expected_terminal_behavior = "reroute_then_target_reached_if_correct_classification"
            notes = "Alternative path expected via corridor/courtyard loop"
        },
        [ordered]@{
            floor_plan_id = "nursing_home"
            scenario_profile = "true_no_exit"
            start_node = "resident_room_201"
            target_node = "main_entrance"
            enabled = $true
            smoke_case = $false
            expected_terminal_behavior = "safe_no_exit"
            notes = "Progressive no-exit stress on nursing topology"
        },
        [ordered]@{
            floor_plan_id = "nursing_home"
            scenario_profile = "cascading_blockage"
            start_node = "resident_room_203"
            target_node = "main_entrance"
            enabled = $true
            smoke_case = $true
            expected_terminal_behavior = "at_least_two_reroutes_then_target_if_topology_allows"
            notes = "Two-step degradation with preserved final path"
        },
        [ordered]@{
            floor_plan_id = "hospital"
            scenario_profile = "clean_path"
            start_node = "patient_room_101"
            target_node = "main_entrance"
            enabled = $true
            smoke_case = $false
            expected_terminal_behavior = "target_reached_clean"
            notes = "Hospital clean baseline"
        },
        [ordered]@{
            floor_plan_id = "hospital"
            scenario_profile = "single_blockage_with_alternative"
            start_node = "patient_room_101"
            target_node = "main_entrance"
            enabled = $true
            smoke_case = $true
            expected_terminal_behavior = "reroute_then_target_reached_if_correct_classification"
            notes = "Alternative via ward/hall loops"
        },
        [ordered]@{
            floor_plan_id = "hospital"
            scenario_profile = "true_no_exit"
            start_node = "patient_room_101"
            target_node = "main_entrance"
            enabled = $true
            smoke_case = $false
            expected_terminal_behavior = "safe_no_exit"
            notes = "Progressive no-exit stress on hospital topology"
        },
        [ordered]@{
            floor_plan_id = "hospital"
            scenario_profile = "cascading_blockage"
            start_node = "patient_room_101"
            target_node = "main_entrance"
            enabled = $true
            smoke_case = $true
            expected_terminal_behavior = "at_least_two_reroutes_then_target_if_topology_allows"
            notes = "Sequential reroute degradation test"
        }
    )
}

$AllowedPromptVersions = @("v7", "v8", "v9", "v10")
$AllowedFloorPlans = @("current_house_graph", "nursing_home", "hospital")
$AllowedScenarioProfiles = @(
    "clean_path",
    "single_blockage_dead_end",
    "single_blockage_with_alternative",
    "true_no_exit",
    "cascading_blockage"
)

function Invoke-NativeCommand {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Command,
        [Parameter(Mandatory = $true)]
        [string]$FailureMessage,
        [switch]$Silent
    )

    $stdoutPath = [System.IO.Path]::GetTempFileName()
    $stderrPath = [System.IO.Path]::GetTempFileName()
    try {
        $process = Start-Process -FilePath "cmd.exe" -ArgumentList "/c", $Command -NoNewWindow -Wait -PassThru -RedirectStandardOutput $stdoutPath -RedirectStandardError $stderrPath
        $stdout = if (Test-Path $stdoutPath) { Get-Content $stdoutPath -Raw } else { "" }
        $stderr = if (Test-Path $stderrPath) { Get-Content $stderrPath -Raw } else { "" }

        if (-not $Silent) {
            if ($stdout) { $stdout | Out-Host }
            if ($stderr) { $stderr | Out-Host }
        }

        if ($process.ExitCode -ne 0) {
            throw "$FailureMessage (exit code $($process.ExitCode))"
        }

        return [ordered]@{
            stdout = $stdout
            stderr = $stderr
        }
    }
    finally {
        if (Test-Path $stdoutPath) { Remove-Item $stdoutPath -ErrorAction SilentlyContinue }
        if (Test-Path $stderrPath) { Remove-Item $stderrPath -ErrorAction SilentlyContinue }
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

function Apply-RuntimeDefaultsToMiddlewareEnv {
    param(
        [Parameter(Mandatory = $true)]
        [string]$EnvPath,
        [Parameter(Mandatory = $true)]
        [bool]$BenchmarkSupervision,
        [Parameter(Mandatory = $true)]
        [bool]$StrictParseMode,
        [Parameter(Mandatory = $true)]
        [int]$MaxTransitionChecks,
        [Parameter(Mandatory = $true)]
        [int]$TransitionDecisionTimeoutSeconds,
        [Parameter(Mandatory = $true)]
        [int]$MaxProviderRetries,
        [Parameter(Mandatory = $true)]
        [bool]$RetryOnProviderTimeout,
        [Parameter(Mandatory = $true)]
        [bool]$RetryOnParseError,
        [Parameter(Mandatory = $true)]
        [bool]$RetryOnValidPrediction,
        [Parameter(Mandatory = $true)]
        [int]$ProviderHttpTimeoutSeconds
    )

    if (-not (Test-Path $EnvPath)) {
        throw "Middleware env file not found at '$EnvPath'"
    }

    $content = Get-Content $EnvPath -Raw
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_BENCHMARK_MODE" -Value ($(if ($BenchmarkSupervision) { "true" } else { "false" }))
    $content = Set-Or-AppendEnvValue -Content $content -Key "ALLOW_HEURISTIC_PARSE_FALLBACK" -Value ($(if ($StrictParseMode) { "false" } else { "true" }))
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_MAX_TRANSITION_CHECKS" -Value ([string]$MaxTransitionChecks)
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_TRANSITION_DECISION_TIMEOUT_SECONDS" -Value ([string]$TransitionDecisionTimeoutSeconds)
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_MAX_PROVIDER_RETRIES" -Value ([string]$MaxProviderRetries)
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_RETRY_ON_PROVIDER_TIMEOUT" -Value ($(if ($RetryOnProviderTimeout) { "true" } else { "false" }))
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_RETRY_ON_PARSE_ERROR" -Value ($(if ($RetryOnParseError) { "true" } else { "false" }))
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_RETRY_ON_VALID_PREDICTION" -Value ($(if ($RetryOnValidPrediction) { "true" } else { "false" }))
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_PROVIDER_HTTP_TIMEOUT_SECONDS" -Value ([string]$ProviderHttpTimeoutSeconds)
    Set-Content -Path $EnvPath -Value $content -NoNewline
}

function Apply-RunModelConfigToMiddlewareEnv {
    param(
        [Parameter(Mandatory = $true)]
        [string]$EnvPath,
        [Parameter(Mandatory = $true)]
        [string]$Provider,
        [Parameter(Mandatory = $true)]
        [string]$Model,
        [Parameter(Mandatory = $true)]
        [string]$PromptVersion,
        [Parameter(Mandatory = $true)]
        [string]$FloorPlanId,
        [string]$OpenAiBaseUrl = "https://api.openai.com/v1",
        [string]$RunpodPodId = "",
        [string]$RunpodBaseUrl = "",
        [string]$RunpodApiKey = ""
    )

    if (-not (Test-Path $EnvPath)) {
        throw "Middleware env file not found at '$EnvPath'"
    }

    $content = Get-Content $EnvPath -Raw
    $content = Set-Or-AppendEnvValue -Content $content -Key "VLM_PROVIDER" -Value $Provider
    $content = Set-Or-AppendEnvValue -Content $content -Key "PROMPT_VERSION" -Value $PromptVersion
    $content = Set-Or-AppendEnvValue -Content $content -Key "TOPOLOGY_FLOOR_PLAN" -Value $FloorPlanId

    if ($Provider -eq "remote_openai") {
        $content = Set-Or-AppendEnvValue -Content $content -Key "OPENAI_MODEL" -Value $Model
        $content = Set-Or-AppendEnvValue -Content $content -Key "OPENAI_BASE_URL" -Value $OpenAiBaseUrl
    }
    elseif ($Provider -eq "local_ollama") {
        $content = Set-Or-AppendEnvValue -Content $content -Key "OLLAMA_MODEL" -Value $Model
        $content = Set-Or-AppendEnvValue -Content $content -Key "OLLAMA_BASE_URL" -Value "http://host.docker.internal:11434"
    }
    elseif ($Provider -eq "remote_runpod") {
        $content = Set-Or-AppendEnvValue -Content $content -Key "RUNPOD_MODEL" -Value $Model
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

    Set-Content -Path $EnvPath -Value $content -NoNewline
}

function Restart-MiddlewareContainers {
    $composeCommand = "cd /d `"$middlewareDir`" && docker compose up -d --build --force-recreate middleware_api middleware_orchestrator"
    Invoke-NativeCommand -Command $composeCommand -FailureMessage "Failed to restart middleware containers"

    $healthy = $false
    for ($i = 0; $i -lt 60; $i++) {
        try {
            $health = Invoke-RestMethod -Uri "http://localhost:8080/health" -TimeoutSec 5 -ErrorAction Stop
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
        throw "Middleware API did not become healthy after restart"
    }
}

function Normalize-BooleanText {
    param(
        [object]$Value
    )

    if ($null -eq $Value) {
        return ""
    }

    $text = [string]$Value
    if ([string]::IsNullOrWhiteSpace($text)) {
        return ""
    }

    switch ($text.Trim().ToLowerInvariant()) {
        "1" { return "true" }
        "0" { return "false" }
        default { return $text.Trim().ToLowerInvariant() }
    }
}

function Get-ContainerEnvMap {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ContainerName
    )

    $inspect = Invoke-NativeCommand -Command "docker inspect $ContainerName --format `"{{range .Config.Env}}{{println .}}{{end}}`"" -FailureMessage "Failed to inspect container env for '$ContainerName'" -Silent
    $envMap = @{}

    foreach ($line in ($inspect.stdout -split "`r?`n")) {
        if ([string]::IsNullOrWhiteSpace($line)) {
            continue
        }

        $idx = $line.IndexOf("=")
        if ($idx -le 0) {
            continue
        }

        $key = $line.Substring(0, $idx)
        $value = $line.Substring($idx + 1)
        $envMap[$key] = $value
    }

    return $envMap
}

function Get-MiddlewareRuntimeSnapshot {
    $envMap = Get-ContainerEnvMap -ContainerName "middleware_orchestrator"

    $runtimeProvider = if ($envMap.ContainsKey("VLM_PROVIDER")) { [string]$envMap["VLM_PROVIDER"] } else { "" }
    $runtimeModel = ""
    switch ($runtimeProvider) {
        "remote_openai" {
            if ($envMap.ContainsKey("OPENAI_MODEL")) {
                $runtimeModel = [string]$envMap["OPENAI_MODEL"]
            }
        }
        "local_ollama" {
            if ($envMap.ContainsKey("OLLAMA_MODEL")) {
                $runtimeModel = [string]$envMap["OLLAMA_MODEL"]
            }
        }
        "remote_runpod" {
            if ($envMap.ContainsKey("RUNPOD_MODEL")) {
                $runtimeModel = [string]$envMap["RUNPOD_MODEL"]
            }
        }
    }

    return [ordered]@{
        runtime_provider = $runtimeProvider
        runtime_model = $runtimeModel
        runtime_prompt_version = if ($envMap.ContainsKey("PROMPT_VERSION")) { [string]$envMap["PROMPT_VERSION"] } else { "" }
        runtime_floor_plan_id = if ($envMap.ContainsKey("TOPOLOGY_FLOOR_PLAN")) { [string]$envMap["TOPOLOGY_FLOOR_PLAN"] } else { "" }
        orchestrator_benchmark_mode = Normalize-BooleanText -Value $(if ($envMap.ContainsKey("ORCHESTRATOR_BENCHMARK_MODE")) { $envMap["ORCHESTRATOR_BENCHMARK_MODE"] } else { "" })
        allow_heuristic_parse_fallback = Normalize-BooleanText -Value $(if ($envMap.ContainsKey("ALLOW_HEURISTIC_PARSE_FALLBACK")) { $envMap["ALLOW_HEURISTIC_PARSE_FALLBACK"] } else { "" })
        transition_decision_timeout_s = if ($envMap.ContainsKey("ORCHESTRATOR_TRANSITION_DECISION_TIMEOUT_SECONDS")) { [string]$envMap["ORCHESTRATOR_TRANSITION_DECISION_TIMEOUT_SECONDS"] } else { "" }
        max_provider_retries = if ($envMap.ContainsKey("ORCHESTRATOR_MAX_PROVIDER_RETRIES")) { [string]$envMap["ORCHESTRATOR_MAX_PROVIDER_RETRIES"] } else { "" }
        retry_on_provider_timeout = Normalize-BooleanText -Value $(if ($envMap.ContainsKey("ORCHESTRATOR_RETRY_ON_PROVIDER_TIMEOUT")) { $envMap["ORCHESTRATOR_RETRY_ON_PROVIDER_TIMEOUT"] } else { "" })
        retry_on_parse_error = Normalize-BooleanText -Value $(if ($envMap.ContainsKey("ORCHESTRATOR_RETRY_ON_PARSE_ERROR")) { $envMap["ORCHESTRATOR_RETRY_ON_PARSE_ERROR"] } else { "" })
        retry_on_valid_prediction = Normalize-BooleanText -Value $(if ($envMap.ContainsKey("ORCHESTRATOR_RETRY_ON_VALID_PREDICTION")) { $envMap["ORCHESTRATOR_RETRY_ON_VALID_PREDICTION"] } else { "" })
        provider_http_timeout_seconds = if ($envMap.ContainsKey("ORCHESTRATOR_PROVIDER_HTTP_TIMEOUT_SECONDS")) { [string]$envMap["ORCHESTRATOR_PROVIDER_HTTP_TIMEOUT_SECONDS"] } else { "" }
    }
}

function Get-PreRunFidelityCheck {
    param(
        [Parameter(Mandatory = $true)]
        [object]$Run,
        [Parameter(Mandatory = $true)]
        [System.Collections.IDictionary]$Cfg,
        [Parameter(Mandatory = $true)]
        [System.Collections.IDictionary]$RuntimeSnapshot,
        [Parameter(Mandatory = $true)]
        [bool]$ConfigRestartPerformed
    )

    $expectedBenchmarkMode = if ([bool]$Cfg["RuntimeDefaults"]["BenchmarkSupervision"]) { "true" } else { "false" }
    $expectedAllowFallback = if ([bool]$Cfg["RuntimeDefaults"]["StrictParseMode"]) { "false" } else { "true" }
    $expectedDecisionTimeout = [string]([int]$Cfg["RuntimeDefaults"]["TransitionDecisionTimeoutSeconds"])
    $expectedScenarioTimeout = [int]$Cfg["RuntimeDefaults"]["ScenarioTimeoutSeconds"]
    $expectedMaxProviderRetries = [string]([int]$Cfg["RuntimeDefaults"]["MaxProviderRetries"])
    $expectedRetryOnProviderTimeout = if ([bool]$Cfg["RuntimeDefaults"]["RetryOnProviderTimeout"]) { "true" } else { "false" }
    $expectedRetryOnParseError = if ([bool]$Cfg["RuntimeDefaults"]["RetryOnParseError"]) { "true" } else { "false" }
    $expectedRetryOnValidPrediction = if ([bool]$Cfg["RuntimeDefaults"]["RetryOnValidPrediction"]) { "true" } else { "false" }
    $expectedProviderHttpTimeout = [string]([int]$Cfg["RuntimeDefaults"]["ProviderHttpTimeoutSeconds"])

    $checks = @(
        [ordered]@{
            key = "provider"
            expected = [string]$Run.provider
            observed = [string]$RuntimeSnapshot.runtime_provider
            passed = ([string]$RuntimeSnapshot.runtime_provider -eq [string]$Run.provider)
        },
        [ordered]@{
            key = "provider_model"
            expected = [string]$Run.model
            observed = [string]$RuntimeSnapshot.runtime_model
            passed = ([string]$RuntimeSnapshot.runtime_model -eq [string]$Run.model)
        },
        [ordered]@{
            key = "prompt_version"
            expected = [string]$Run.prompt_version
            observed = [string]$RuntimeSnapshot.runtime_prompt_version
            passed = ([string]$RuntimeSnapshot.runtime_prompt_version -eq [string]$Run.prompt_version)
        },
        [ordered]@{
            key = "orchestrator_benchmark_mode"
            expected = $expectedBenchmarkMode
            observed = [string]$RuntimeSnapshot.orchestrator_benchmark_mode
            passed = ([string]$RuntimeSnapshot.orchestrator_benchmark_mode -eq $expectedBenchmarkMode)
        },
        [ordered]@{
            key = "allow_heuristic_parse_fallback"
            expected = $expectedAllowFallback
            observed = [string]$RuntimeSnapshot.allow_heuristic_parse_fallback
            passed = ([string]$RuntimeSnapshot.allow_heuristic_parse_fallback -eq $expectedAllowFallback)
        },
        [ordered]@{
            key = "transition_decision_timeout_s"
            expected = $expectedDecisionTimeout
            observed = [string]$RuntimeSnapshot.transition_decision_timeout_s
            passed = ([string]$RuntimeSnapshot.transition_decision_timeout_s -eq $expectedDecisionTimeout)
        },
        [ordered]@{
            key = "scenario_timeout_seconds"
            expected = [string]$expectedScenarioTimeout
            observed = [string]$expectedScenarioTimeout
            passed = $true
        },
        [ordered]@{
            key = "max_provider_retries"
            expected = $expectedMaxProviderRetries
            observed = [string]$RuntimeSnapshot.max_provider_retries
            passed = ([string]$RuntimeSnapshot.max_provider_retries -eq $expectedMaxProviderRetries)
        },
        [ordered]@{
            key = "retry_on_provider_timeout"
            expected = $expectedRetryOnProviderTimeout
            observed = [string]$RuntimeSnapshot.retry_on_provider_timeout
            passed = ([string]$RuntimeSnapshot.retry_on_provider_timeout -eq $expectedRetryOnProviderTimeout)
        },
        [ordered]@{
            key = "retry_on_parse_error"
            expected = $expectedRetryOnParseError
            observed = [string]$RuntimeSnapshot.retry_on_parse_error
            passed = ([string]$RuntimeSnapshot.retry_on_parse_error -eq $expectedRetryOnParseError)
        },
        [ordered]@{
            key = "retry_on_valid_prediction"
            expected = $expectedRetryOnValidPrediction
            observed = [string]$RuntimeSnapshot.retry_on_valid_prediction
            passed = ([string]$RuntimeSnapshot.retry_on_valid_prediction -eq $expectedRetryOnValidPrediction)
        },
        [ordered]@{
            key = "provider_http_timeout_seconds"
            expected = $expectedProviderHttpTimeout
            observed = [string]$RuntimeSnapshot.provider_http_timeout_seconds
            passed = ([string]$RuntimeSnapshot.provider_http_timeout_seconds -eq $expectedProviderHttpTimeout)
        }
    )

    $failedChecks = @($checks | Where-Object { -not [bool]$_.passed })
    $failureReason = ""
    if ($failedChecks.Count -gt 0) {
        $failureReason = (@($failedChecks | ForEach-Object { "$($_.key): expected='$($_.expected)' observed='$($_.observed)'" }) -join "; ")
    }

    return [ordered]@{
        planned_provider = [string]$Run.provider
        planned_model = [string]$Run.model
        planned_prompt_version = [string]$Run.prompt_version
        runtime_provider = [string]$RuntimeSnapshot.runtime_provider
        runtime_model = [string]$RuntimeSnapshot.runtime_model
        runtime_prompt_version = [string]$RuntimeSnapshot.runtime_prompt_version
        runtime_floor_plan_id = [string]$RuntimeSnapshot.runtime_floor_plan_id
        runtime_benchmark_mode = [string]$RuntimeSnapshot.orchestrator_benchmark_mode
        runtime_allow_heuristic_parse_fallback = [string]$RuntimeSnapshot.allow_heuristic_parse_fallback
        runtime_transition_decision_timeout_s = [string]$RuntimeSnapshot.transition_decision_timeout_s
        runtime_scenario_timeout_seconds = [int]$Cfg["RuntimeDefaults"]["ScenarioTimeoutSeconds"]
        runtime_max_provider_retries = [string]$RuntimeSnapshot.max_provider_retries
        runtime_retry_on_provider_timeout = [string]$RuntimeSnapshot.retry_on_provider_timeout
        runtime_retry_on_parse_error = [string]$RuntimeSnapshot.retry_on_parse_error
        runtime_retry_on_valid_prediction = [string]$RuntimeSnapshot.retry_on_valid_prediction
        runtime_provider_http_timeout_seconds = [string]$RuntimeSnapshot.provider_http_timeout_seconds
        fidelity_check_passed = ($failedChecks.Count -eq 0)
        fidelity_check_failure_reason = $failureReason
        config_restart_performed = $ConfigRestartPerformed
    }
}

function Get-PostRunFidelityCheck {
    param(
        [Parameter(Mandatory = $true)]
        [object]$Run,
        [Parameter(Mandatory = $true)]
        [object]$Record,
        [Parameter(Mandatory = $true)]
        [System.Collections.IDictionary]$PreRunFidelity
    )

    $verificationEvents = @()
    if ($Record.PSObject.Properties.Name -contains "verification_events" -and $null -ne $Record.verification_events) {
        $verificationEvents = @($Record.verification_events)
    }

    $observedProvider = ""
    $observedModel = ""
    $observedPromptVersion = ""
    $fidelitySource = "verification_events"
    $fidelityCheckPassed = $false
    $fidelityFailureReason = ""

    if ($verificationEvents.Count -gt 0) {
        $providerMismatchCount = @($verificationEvents | Where-Object { [string]$_.provider -ne [string]$Run.provider }).Count
        $modelMismatchCount = @($verificationEvents | Where-Object { [string]$_.provider_model -ne [string]$Run.model }).Count
        $promptMismatchCount = @($verificationEvents | Where-Object { [string]$_.prompt_version -ne [string]$Run.prompt_version }).Count

        $providerValues = @($verificationEvents | ForEach-Object { [string]$_.provider } | Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Select-Object -Unique)
        $modelValues = @($verificationEvents | ForEach-Object { [string]$_.provider_model } | Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Select-Object -Unique)
        $promptValues = @($verificationEvents | ForEach-Object { [string]$_.prompt_version } | Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Select-Object -Unique)

        if ($providerValues.Count -eq 1) {
            $observedProvider = $providerValues[0]
        }
        elseif ($providerValues.Count -gt 1) {
            $observedProvider = ($providerValues -join "|")
        }

        if ($modelValues.Count -eq 1) {
            $observedModel = $modelValues[0]
        }
        elseif ($modelValues.Count -gt 1) {
            $observedModel = ($modelValues -join "|")
        }

        if ($promptValues.Count -eq 1) {
            $observedPromptVersion = $promptValues[0]
        }
        elseif ($promptValues.Count -gt 1) {
            $observedPromptVersion = ($promptValues -join "|")
        }

        $fidelityCheckPassed = ($providerMismatchCount -eq 0 -and $modelMismatchCount -eq 0 -and $promptMismatchCount -eq 0)
        if (-not $fidelityCheckPassed) {
            $fidelityFailureReason = "provider_mismatches=$providerMismatchCount; model_mismatches=$modelMismatchCount; prompt_mismatches=$promptMismatchCount"
        }
    }
    else {
        $fidelitySource = "fallback_metadata"
        $observedProvider = [string]$PreRunFidelity.runtime_provider
        $observedModel = [string]$PreRunFidelity.runtime_model
        $observedPromptVersion = [string]$PreRunFidelity.runtime_prompt_version

        if ($Record.PSObject.Properties.Name -contains "mission_summary" -and $null -ne $Record.mission_summary) {
            $missionSummary = $Record.mission_summary
            if ($missionSummary.PSObject.Properties.Name -contains "prompt_version" -and -not [string]::IsNullOrWhiteSpace([string]$missionSummary.prompt_version)) {
                $observedPromptVersion = [string]$missionSummary.prompt_version
            }
            if ($missionSummary.PSObject.Properties.Name -contains "vlm_provider" -and [string]::IsNullOrWhiteSpace($observedModel)) {
                $vlmProviderLabel = [string]$missionSummary.vlm_provider
                if (-not [string]::IsNullOrWhiteSpace($vlmProviderLabel) -and -not [string]::IsNullOrWhiteSpace($observedProvider)) {
                    $prefix = $observedProvider + "_"
                    if ($vlmProviderLabel.StartsWith($prefix)) {
                        $observedModel = $vlmProviderLabel.Substring($prefix.Length)
                    }
                }
            }
        }

        if ([string]::IsNullOrWhiteSpace($observedProvider) -and $Record.PSObject.Properties.Name -contains "provider_mode") {
            $observedProvider = [string]$Record.provider_mode
        }
        if ([string]::IsNullOrWhiteSpace($observedPromptVersion) -and $Record.PSObject.Properties.Name -contains "prompt_version") {
            $observedPromptVersion = [string]$Record.prompt_version
        }

        $fidelityCheckPassed = (
            $observedProvider -eq [string]$Run.provider -and
            $observedModel -eq [string]$Run.model -and
            $observedPromptVersion -eq [string]$Run.prompt_version
        )
        if (-not $fidelityCheckPassed) {
            $fidelityFailureReason = "fallback mismatch: provider='$observedProvider' model='$observedModel' prompt='$observedPromptVersion'"
        }
    }

    $parseFallbackCount = @($verificationEvents | Where-Object { $_.PSObject.Properties.Name -contains "parse_fallback" -and $_.parse_fallback -eq $true }).Count

    $providerTimeoutCount = 0
    $totalVlmCalls = $verificationEvents.Count
    if ($Record.PSObject.Properties.Name -contains "mission_summary" -and $null -ne $Record.mission_summary) {
        $missionSummary = $Record.mission_summary
        if ($missionSummary.PSObject.Properties.Name -contains "provider_timeout_count" -and $null -ne $missionSummary.provider_timeout_count -and [string]$missionSummary.provider_timeout_count -ne "") {
            $providerTimeoutCount = [int]$missionSummary.provider_timeout_count
        }
        if ($missionSummary.PSObject.Properties.Name -contains "total_vlm_calls" -and $null -ne $missionSummary.total_vlm_calls -and [string]$missionSummary.total_vlm_calls -ne "") {
            $totalVlmCalls = [int]$missionSummary.total_vlm_calls
        }
    }

    return [ordered]@{
        observed_provider = $observedProvider
        observed_model = $observedModel
        observed_prompt_version = $observedPromptVersion
        fidelity_check_passed = $fidelityCheckPassed
        fidelity_check_source = $fidelitySource
        fidelity_check_failure_reason = $fidelityFailureReason
        parse_fallback_count = $parseFallbackCount
        provider_timeout_count = $providerTimeoutCount
        total_vlm_calls = $totalVlmCalls
    }
}

function Sanitize-Token {
    param(
        [Parameter(Mandatory = $true)]
        [object]$Value
    )

    if ($null -eq $Value) {
        return "na"
    }

    $text = [string]$Value
    $sanitized = $text.Trim().ToLowerInvariant()
    $sanitized = [regex]::Replace($sanitized, "[^a-z0-9]+", "_")
    $sanitized = $sanitized.Trim("_")
    if (-not $sanitized) {
        return "na"
    }
    return $sanitized
}

function Get-ProviderShortName {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Provider
    )

    switch ($Provider.Trim().ToLowerInvariant()) {
        "remote_openai" { return "ro" }
        "local_ollama" { return "lo" }
        "remote_runpod" { return "rr" }
        default { return (Sanitize-Token -Value $Provider) }
    }
}

function Get-ModelShortName {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Model
    )

    $token = Sanitize-Token -Value $Model
    if ($token.Length -gt 30) {
        return $token.Substring(0, 30)
    }
    return $token
}

function New-PlannedRunId {
    param(
        [Parameter(Mandatory = $true)]
        [object]$BatchId,
        [Parameter(Mandatory = $true)]
        [object]$Provider,
        [Parameter(Mandatory = $true)]
        [object]$Model,
        [Parameter(Mandatory = $true)]
        [object]$PromptVersion,
        [Parameter(Mandatory = $true)]
        [object]$FloorPlanId,
        [Parameter(Mandatory = $true)]
        [object]$ScenarioProfile,
        [Parameter(Mandatory = $true)]
        [int]$Seed
    )

    $segments = @(
        (Sanitize-Token -Value $BatchId),
        (Get-ProviderShortName -Provider $Provider),
        (Get-ModelShortName -Model $Model),
        (Sanitize-Token -Value $PromptVersion),
        (Sanitize-Token -Value $FloorPlanId),
        (Sanitize-Token -Value $ScenarioProfile),
        "s$Seed"
    )

    return ($segments -join "_")
}

function Assert-Config {
    param(
        [Parameter(Mandatory = $true)]
        [System.Collections.IDictionary]$Cfg
    )

    $meta = $Cfg["BatchMetadata"]
    $runtime = $Cfg["RuntimeDefaults"]

    if ($meta.RunSmokeOnly -and $meta.RunFullMatrix) {
        throw "RunSmokeOnly and RunFullMatrix cannot both be true."
    }

    if ($runtime.MaxTransitionChecks -lt 1) {
        throw "RuntimeDefaults.MaxTransitionChecks must be >= 1"
    }
    if ($runtime.ScenarioTimeoutSeconds -lt 1) {
        throw "RuntimeDefaults.ScenarioTimeoutSeconds must be >= 1"
    }
    if ($runtime.TransitionDecisionTimeoutSeconds -lt 1) {
        throw "RuntimeDefaults.TransitionDecisionTimeoutSeconds must be >= 1"
    }
    if ($runtime.MaxProviderRetries -lt 0) {
        throw "RuntimeDefaults.MaxProviderRetries must be >= 0"
    }
    if ($runtime.ProviderHttpTimeoutSeconds -lt 1) {
        throw "RuntimeDefaults.ProviderHttpTimeoutSeconds must be >= 1"
    }
    if ($runtime.ScenarioTimeoutSeconds -lt $runtime.TransitionDecisionTimeoutSeconds) {
        throw "RuntimeDefaults.ScenarioTimeoutSeconds must be >= RuntimeDefaults.TransitionDecisionTimeoutSeconds"
    }
    if ([double]$runtime.SimulatedNavigationTimeSeconds -lt 0) {
        throw "RuntimeDefaults.SimulatedNavigationTimeSeconds must be >= 0"
    }

    foreach ($seed in $Cfg["Seeds"]) {
        if ($seed -isnot [int] -or $seed -lt 0) {
            throw "Invalid seed '$seed'. Seeds must be integers >= 0."
        }
    }

    foreach ($modelCfg in $Cfg["ModelConfigs"]) {
        foreach ($prompt in $modelCfg.prompts) {
            if (-not ($AllowedPromptVersions -contains $prompt)) {
                throw "Invalid prompt version '$prompt' in model config '$($modelCfg.provider)/$($modelCfg.model)'."
            }
        }
    }

    foreach ($case in $Cfg["Cases"]) {
        if (-not ($AllowedFloorPlans -contains $case.floor_plan_id)) {
            throw "Invalid floor_plan_id '$($case.floor_plan_id)' in Cases"
        }
        if (-not ($AllowedScenarioProfiles -contains $case.scenario_profile)) {
            throw "Invalid scenario_profile '$($case.scenario_profile)' in Cases"
        }
        if (
            [bool]$case.enabled -and
            $case.floor_plan_id -eq "current_house_graph" -and
            $case.scenario_profile -in @("single_blockage_with_alternative", "cascading_blockage")
        ) {
            throw "Invalid enabled case: current_house_graph cannot reliably satisfy scenario_profile '$($case.scenario_profile)'"
        }
    }
}

function Assert-SimulatedNavigationSetting {
    param(
        [Parameter(Mandatory = $true)]
        [double]$ExpectedSeconds
    )

    $expectedText = [string]::Format([System.Globalization.CultureInfo]::InvariantCulture, "{0:0.###}", $ExpectedSeconds)

    foreach ($path in @($simRobotPath, $mockRobotPath)) {
        if (-not (Test-Path $path)) {
            throw "Navigation simulator file not found: $path"
        }
        $content = Get-Content $path -Raw
        $pattern = [regex]::Escape("time.sleep($expectedText)")
        if (-not ([regex]::IsMatch($content, $pattern))) {
            throw "Expected simulated navigation delay time.sleep($expectedText) was not found in $path"
        }
    }
}

function Get-SelectedCases {
    param(
        [Parameter(Mandatory = $true)]
        [System.Collections.IDictionary]$Cfg
    )

    $enabledCases = @($Cfg["Cases"] | Where-Object { [bool]$_.enabled })
    if ($Cfg["BatchMetadata"]["RunSmokeOnly"]) {
        return @($enabledCases | Where-Object { [bool]$_.smoke_case })
    }
    if ($Cfg["BatchMetadata"]["RunFullMatrix"]) {
        return $enabledCases
    }
    if ($Cfg["BatchMetadata"]["DryRunOnly"]) {
        if ($Cfg["BatchMetadata"]["RunSmokeOnly"]) {
            return @($enabledCases | Where-Object { [bool]$_.smoke_case })
        }
        if ($Cfg["BatchMetadata"]["RunFullMatrix"]) {
            return $enabledCases
        }
        return $enabledCases
    }

    throw "One of DryRunOnly, RunSmokeOnly, or RunFullMatrix must be selected."
}

function Build-PlannedRuns {
    param(
        [Parameter(Mandatory = $true)]
        [System.Collections.IDictionary]$Cfg,
        [Parameter(Mandatory = $true)]
        [object[]]$Cases
    )

    $planned = @()
    foreach ($modelCfg in $Cfg["ModelConfigs"]) {
        if (-not [bool]$modelCfg.enabled) {
            continue
        }

        foreach ($prompt in $modelCfg.prompts) {
            foreach ($case in $Cases) {
                foreach ($seed in $Cfg["Seeds"]) {
                    $runId = New-PlannedRunId -BatchId ([string]$Cfg["BatchMetadata"]["BatchId"]) -Provider $modelCfg.provider -Model $modelCfg.model -PromptVersion $prompt -FloorPlanId $case.floor_plan_id -ScenarioProfile $case.scenario_profile -Seed $seed
                    $planned += [pscustomobject]([ordered]@{
                        run_id = $runId
                        provider = [string]$modelCfg.provider
                        model = [string]$modelCfg.model
                        prompt_version = [string]$prompt
                        floor_plan_id = [string]$case.floor_plan_id
                        scenario_profile = [string]$case.scenario_profile
                        start_node = [string]$case.start_node
                        target_node = [string]$case.target_node
                        seed = [int]$seed
                        expected_terminal_behavior = [string]$case.expected_terminal_behavior
                        case_notes = [string]$case.notes
                        smoke_case = [bool]$case.smoke_case
                        runpod_pod_id = if ($modelCfg.Contains("runpod_pod_id")) { [string]$modelCfg.runpod_pod_id } else { "" }
                        runpod_base_url = if ($modelCfg.Contains("runpod_base_url")) { [string]$modelCfg.runpod_base_url } else { "" }
                        runpod_api_key = if ($modelCfg.Contains("runpod_api_key")) { [string]$modelCfg.runpod_api_key } else { "" }
                    })
                }
            }
        }
    }

    return $planned
}

function Append-JsonlRecord {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path,
        [Parameter(Mandatory = $true)]
        [object]$Record
    )

    $json = $Record | ConvertTo-Json -Depth 25 -Compress
    Add-Content -Path $Path -Value $json
}

function Test-RunComplete {
    param(
        [Parameter(Mandatory = $true)]
        [string]$RunId,
        [Parameter(Mandatory = $true)]
        [string]$ResultsDir
    )

    $allPath = Join-Path $ResultsDir "live_all_$RunId.jsonl"
    $manifestPath = Join-Path $ResultsDir "run_manifest_live_$RunId.json"

    if (-not (Test-Path $allPath) -or -not (Test-Path $manifestPath)) {
        return $false
    }

    $lines = @(Get-Content $allPath | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    return $lines.Count -ge 1
}

function Get-RunRecord {
    param(
        [Parameter(Mandatory = $true)]
        [string]$RunId,
        [Parameter(Mandatory = $true)]
        [string]$ResultsDir
    )

    $allPath = Join-Path $ResultsDir "live_all_$RunId.jsonl"
    if (-not (Test-Path $allPath)) {
        return $null
    }

    $line = Get-Content $allPath | Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Select-Object -Last 1
    if (-not $line) {
        return $null
    }

    try {
        return ($line | ConvertFrom-Json)
    }
    catch {
        return $null
    }
}

function Get-ConfusionCounts {
    param(
        [object[]]$VerificationEvents = @()
    )

    $tp = @($VerificationEvents | Where-Object { $_.classification -eq "TP" }).Count
    $tn = @($VerificationEvents | Where-Object { $_.classification -eq "TN" }).Count
    $fp = @($VerificationEvents | Where-Object { $_.classification -eq "FP" }).Count
    $fn = @($VerificationEvents | Where-Object { $_.classification -eq "FN" }).Count

    return [ordered]@{
        tp = $tp
        tn = $tn
        fp = $fp
        fn = $fn
    }
}

function Test-ImagePoolContract {
    param(
        [object[]]$VerificationEvents = @()
    )

    foreach ($evt in $VerificationEvents) {
        $edgeType = [string]$evt.visual_edge_type
        $pool = [string]$evt.image_pool
        $desired = $evt.desired_passable

        if ([string]::IsNullOrWhiteSpace($pool) -or [string]::IsNullOrWhiteSpace($edgeType)) {
            continue
        }
        if ($desired -isnot [bool]) {
            continue
        }

        $expectedPool = "{0}_{1}" -f $edgeType, ($(if ($desired) { "passable" } else { "not_passable" }))
        if ($pool -ne $expectedPool) {
            return $false
        }
    }

    return $true
}

function Test-ParseFallbackOccurred {
    param(
        [object[]]$VerificationEvents = @()
    )

    return (@($VerificationEvents | Where-Object { $_.parse_fallback -eq $true }).Count -gt 0)
}

function Test-IsInfrastructureFailure {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Message
    )

    $m = $Message.ToLowerInvariant()
    if ($m -match "preflight failed") { return $true }
    if ($m -match "failed to restart middleware containers") { return $true }
    if ($m -match "failed to query ros") { return $true }
    if ($m -match "/middleware_orchestrator_node not found|/sim_robot_node not found|/fall_detected has no subscriber|/navigate_to_pose has no subscriber|/robot/waypoint_arrived") { return $true }
    if ($m -match "authentication|unauthorized|invalid api key|api key missing|forbidden|http 401|http 403") { return $true }
    if ($m -match "fidelity check failed|pre-run fidelity check failed|post-run fidelity check failed") { return $true }
    return $false
}

function Test-IsSystemLevelFailure {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Message
    )

    $m = $Message.ToLowerInvariant()
    if ($m -match "timeout|timed out|timeout_or_system_error") { return $true }
    if ($m -match "connection refused|connection reset|econnrefused|econnreset|service unavailable|internal server error") { return $true }
    return $false
}

function Get-RosNodeList {
    $result = Invoke-NativeCommand -Command 'docker exec ros_jazzy bash -lc "source /opt/ros/jazzy/setup.bash && source /workspaces/ros_workspace/install/setup.bash && ros2 node list"' -FailureMessage "Failed to query ROS node list" -Silent
    return @($result.stdout -split "`r?`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
}

function Get-TopicCounts {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Topic
    )

    $command = 'docker exec ros_jazzy bash -lc "source /opt/ros/jazzy/setup.bash && source /workspaces/ros_workspace/install/setup.bash && ros2 topic info {0}"' -f $Topic
    $result = Invoke-NativeCommand -Command $command -FailureMessage "Failed to query ROS topic '$Topic'" -Silent
    $publisherCount = 0
    $subscriberCount = 0

    $publisherMatch = [regex]::Match($result.stdout, "Publisher count:\s*(\d+)")
    if ($publisherMatch.Success) {
        $publisherCount = [int]$publisherMatch.Groups[1].Value
    }

    $subscriberMatch = [regex]::Match($result.stdout, "Subscription count:\s*(\d+)")
    if ($subscriberMatch.Success) {
        $subscriberCount = [int]$subscriberMatch.Groups[1].Value
    }

    return [ordered]@{
        publisher_count = $publisherCount
        subscriber_count = $subscriberCount
    }
}

function Assert-LivenessAndPreflight {
    param(
        [Parameter(Mandatory = $true)]
        [System.Collections.IDictionary]$Cfg,
        [Parameter(Mandatory = $true)]
        [object[]]$PlannedRuns
    )

    $nodes = Get-RosNodeList
    if (-not ($nodes -contains "/middleware_orchestrator_node")) {
        throw "Preflight failed: /middleware_orchestrator_node not found"
    }
    if (-not ($nodes -contains "/sim_robot_node")) {
        throw "Preflight failed: /sim_robot_node not found"
    }

    $fall = Get-TopicCounts -Topic "/fall_detected"
    if ($fall.subscriber_count -lt 1) {
        throw "Preflight failed: /fall_detected has no subscriber"
    }

    $navigate = Get-TopicCounts -Topic "/navigate_to_pose"
    if ($navigate.subscriber_count -lt 1) {
        throw "Preflight failed: /navigate_to_pose has no subscriber"
    }

    $arrived = Get-TopicCounts -Topic "/robot/waypoint_arrived"
    if ($arrived.publisher_count -lt 1 -or $arrived.subscriber_count -lt 1) {
        throw "Preflight failed: /robot/waypoint_arrived must have both publisher and subscriber"
    }

    foreach ($run in $PlannedRuns) {
        if (-not ($AllowedPromptVersions -contains $run.prompt_version)) {
            throw "Preflight failed: prompt version '$($run.prompt_version)' is outside v7-v10"
        }
        if (-not ($AllowedFloorPlans -contains $run.floor_plan_id)) {
            throw "Preflight failed: floor_plan_id '$($run.floor_plan_id)' is not allowed"
        }
        if (-not ($AllowedScenarioProfiles -contains $run.scenario_profile)) {
            throw "Preflight failed: scenario_profile '$($run.scenario_profile)' is not allowed"
        }
    }

    $containerEnv = Invoke-NativeCommand -Command "docker exec middleware_orchestrator printenv ORCHESTRATOR_BENCHMARK_MODE ALLOW_HEURISTIC_PARSE_FALLBACK ORCHESTRATOR_TRANSITION_DECISION_TIMEOUT_SECONDS ORCHESTRATOR_MAX_PROVIDER_RETRIES ORCHESTRATOR_RETRY_ON_PROVIDER_TIMEOUT ORCHESTRATOR_RETRY_ON_PARSE_ERROR ORCHESTRATOR_RETRY_ON_VALID_PREDICTION ORCHESTRATOR_PROVIDER_HTTP_TIMEOUT_SECONDS" -FailureMessage "Failed to inspect middleware_orchestrator environment" -Silent
    $envLines = @($containerEnv.stdout -split "`r?`n" | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ })
    $benchmarkModeValue = if ($envLines.Count -ge 1) { $envLines[0] } else { "" }
    $fallbackValue = if ($envLines.Count -ge 2) { $envLines[1] } else { "" }
    $decisionTimeoutValue = if ($envLines.Count -ge 3) { $envLines[2] } else { "" }
    $maxProviderRetriesValue = if ($envLines.Count -ge 4) { $envLines[3] } else { "" }
    $retryOnProviderTimeoutValue = if ($envLines.Count -ge 5) { $envLines[4] } else { "" }
    $retryOnParseErrorValue = if ($envLines.Count -ge 6) { $envLines[5] } else { "" }
    $retryOnValidPredictionValue = if ($envLines.Count -ge 7) { $envLines[6] } else { "" }
    $providerHttpTimeoutValue = if ($envLines.Count -ge 8) { $envLines[7] } else { "" }

    if ($Cfg["RuntimeDefaults"]["BenchmarkSupervision"] -and $benchmarkModeValue -ne "true") {
        throw "Preflight failed: ORCHESTRATOR_BENCHMARK_MODE must be true"
    }

    if ($Cfg["RuntimeDefaults"]["StrictParseMode"] -and $fallbackValue -ne "false") {
        throw "Preflight failed: Strict parse mode requires ALLOW_HEURISTIC_PARSE_FALLBACK=false"
    }

    $expectedDecisionTimeout = [string]([int]$Cfg["RuntimeDefaults"]["TransitionDecisionTimeoutSeconds"])
    if ($decisionTimeoutValue -ne $expectedDecisionTimeout) {
        throw "Preflight failed: ORCHESTRATOR_TRANSITION_DECISION_TIMEOUT_SECONDS must be $expectedDecisionTimeout"
    }

    $expectedMaxProviderRetries = [string]([int]$Cfg["RuntimeDefaults"]["MaxProviderRetries"])
    if ($maxProviderRetriesValue -ne $expectedMaxProviderRetries) {
        throw "Preflight failed: ORCHESTRATOR_MAX_PROVIDER_RETRIES must be $expectedMaxProviderRetries"
    }

    $expectedRetryOnProviderTimeout = if ([bool]$Cfg["RuntimeDefaults"]["RetryOnProviderTimeout"]) { "true" } else { "false" }
    if ($retryOnProviderTimeoutValue -ne $expectedRetryOnProviderTimeout) {
        throw "Preflight failed: ORCHESTRATOR_RETRY_ON_PROVIDER_TIMEOUT must be $expectedRetryOnProviderTimeout"
    }

    $expectedRetryOnParseError = if ([bool]$Cfg["RuntimeDefaults"]["RetryOnParseError"]) { "true" } else { "false" }
    if ($retryOnParseErrorValue -ne $expectedRetryOnParseError) {
        throw "Preflight failed: ORCHESTRATOR_RETRY_ON_PARSE_ERROR must be $expectedRetryOnParseError"
    }

    $expectedRetryOnValidPrediction = if ([bool]$Cfg["RuntimeDefaults"]["RetryOnValidPrediction"]) { "true" } else { "false" }
    if ($retryOnValidPredictionValue -ne $expectedRetryOnValidPrediction) {
        throw "Preflight failed: ORCHESTRATOR_RETRY_ON_VALID_PREDICTION must be $expectedRetryOnValidPrediction"
    }

    $expectedProviderHttpTimeout = [string]([int]$Cfg["RuntimeDefaults"]["ProviderHttpTimeoutSeconds"])
    if ($providerHttpTimeoutValue -ne $expectedProviderHttpTimeout) {
        throw "Preflight failed: ORCHESTRATOR_PROVIDER_HTTP_TIMEOUT_SECONDS must be $expectedProviderHttpTimeout"
    }

    Assert-SimulatedNavigationSetting -ExpectedSeconds ([double]$Cfg["RuntimeDefaults"]["SimulatedNavigationTimeSeconds"])
}

Assert-Config -Cfg $Config

$batchId = [string]$Config["BatchMetadata"]["BatchId"]
$batchOutputRoot = [string]$Config["BatchMetadata"]["OutputRoot"]
$resultsDir = Join-Path $repoRoot "dataset\benchmark_results\live_system"
$batchDir = Join-Path $batchOutputRoot $batchId
$batchPlanPath = Join-Path $batchDir "planned_runs_$batchId.json"
$batchRunLogPath = Join-Path $batchDir "batch_run_log_$batchId.jsonl"
$batchSummaryCsvPath = Join-Path $batchDir "batch_summary_$batchId.csv"

New-Item -ItemType Directory -Path $batchDir -Force | Out-Null
New-Item -ItemType Directory -Path $resultsDir -Force | Out-Null

$selectedCases = Get-SelectedCases -Cfg $Config
$plannedRuns = Build-PlannedRuns -Cfg $Config -Cases $selectedCases

$disabledCases = @($Config["Cases"] | Where-Object { -not [bool]$_.enabled })

$planRecord = [ordered]@{
    generated_at_utc = (Get-Date).ToUniversalTime().ToString("o")
    batch_id = $batchId
    dry_run_only = [bool]$Config["BatchMetadata"]["DryRunOnly"]
    run_smoke_only = [bool]$Config["BatchMetadata"]["RunSmokeOnly"]
    run_full_matrix = [bool]$Config["BatchMetadata"]["RunFullMatrix"]
    selected_cases = $selectedCases
    disabled_cases = $disabledCases
    seeds = $Config["Seeds"]
    planned_run_count = $plannedRuns.Count
    planned_runs = $plannedRuns
}
$planRecord | ConvertTo-Json -Depth 30 | Set-Content -Path $batchPlanPath -Encoding UTF8

foreach ($run in $plannedRuns) {
    Append-JsonlRecord -Path $batchRunLogPath -Record ([ordered]@{
        timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
        batch_id = $batchId
        status = "pending"
        run_id = $run.run_id
        provider = $run.provider
        model = $run.model
        prompt_version = $run.prompt_version
        floor_plan_id = $run.floor_plan_id
        scenario_profile = $run.scenario_profile
        start_node = $run.start_node
        target_node = $run.target_node
        seed = $run.seed
        expected_terminal_behavior = $run.expected_terminal_behavior
        artifact_path = $null
        terminal_state = $null
        mission_success = $null
        tp = $null
        tn = $null
        fp = $null
        fn = $null
        total_wait_time_s = $null
        total_mission_time_s = $null
        error = $null
    })
}

Write-Host ""
Write-Host "=== Live Benchmark Matrix Plan ==="
$enabledSeedsText = (($Config["Seeds"] | ForEach-Object { [string]$_ }) -join ", ")
$enabledModelPromptRows = @()
foreach ($modelCfg in ($Config["ModelConfigs"] | Where-Object { [bool]$_.enabled })) {
    $enabledModelPromptRows += "{0} / {1} / {2}" -f $modelCfg.provider, $modelCfg.model, (($modelCfg.prompts | ForEach-Object { [string]$_ }) -join ",")
}
$enabledCaseRows = @(
    $selectedCases |
    ForEach-Object { "{0} / {1} / {2} -> {3}" -f $_.floor_plan_id, $_.scenario_profile, $_.start_node, $_.target_node } |
    Sort-Object -Unique
)
$worstCaseUpperBoundSeconds = [int]$plannedRuns.Count * [int]$Config["RuntimeDefaults"]["ScenarioTimeoutSeconds"]
$worstCaseUpperBoundHours = [math]::Round(($worstCaseUpperBoundSeconds / 3600.0), 3)

Write-Host "BatchId=$batchId"
Write-Host "DryRunOnly=$($Config["BatchMetadata"]["DryRunOnly"])"
Write-Host "RunSmokeOnly=$($Config["BatchMetadata"]["RunSmokeOnly"])"
Write-Host "RunFullMatrix=$($Config["BatchMetadata"]["RunFullMatrix"])"
Write-Host "PlannedRuns=$($plannedRuns.Count)"
Write-Host "EnabledSeeds=$enabledSeedsText"
Write-Host "EnabledProviderModelPromptCombos=$($enabledModelPromptRows.Count)"
foreach ($row in $enabledModelPromptRows) {
    Write-Host "  $row"
}
Write-Host "EnabledMapScenarioCases=$($enabledCaseRows.Count)"
foreach ($row in $enabledCaseRows) {
    Write-Host "  $row"
}
Write-Host "EstimatedWorstCaseTimeoutUpperBoundSeconds=$worstCaseUpperBoundSeconds"
Write-Host "EstimatedWorstCaseTimeoutUpperBoundHours=$worstCaseUpperBoundHours"
Write-Host "MatrixBatchDirectory=$batchDir"
Write-Host "PlanFile=$batchPlanPath"
Write-Host "BatchLog=$batchRunLogPath"

Write-Host ""
Write-Host "Planned run IDs:"
foreach ($run in $plannedRuns) {
    Write-Host "  $($run.run_id)"
}

if ($disabledCases.Count -gt 0) {
    Write-Host ""
    Write-Host "Disabled cases:"
    foreach ($case in $disabledCases) {
        Write-Host "  floor_plan_id=$($case.floor_plan_id) scenario_profile=$($case.scenario_profile) start=$($case.start_node) target=$($case.target_node)"
    }
}

if ($Config["BatchMetadata"]["DryRunOnly"]) {
    Write-Host ""
    Write-Host "DryRunOnly=true: no benchmark execution performed."
    Write-Host ""
    Write-Host "=== Batch Summary ==="
    Write-Host "total_planned=$($plannedRuns.Count)"
    Write-Host "total_executed=0"
    Write-Host "total_skipped=0"
    Write-Host "total_failed=0"
    Write-Host "batch_run_log=$batchRunLogPath"
    Write-Host "combined_summary_csv=$batchSummaryCsvPath"
    return
}

if (-not (Test-Path $liveRunnerScript)) {
    throw "Required script not found: $liveRunnerScript"
}

Apply-RuntimeDefaultsToMiddlewareEnv -EnvPath $middlewareEnvPath -BenchmarkSupervision ([bool]$Config["RuntimeDefaults"]["BenchmarkSupervision"]) -StrictParseMode ([bool]$Config["RuntimeDefaults"]["StrictParseMode"]) -MaxTransitionChecks ([int]$Config["RuntimeDefaults"]["MaxTransitionChecks"]) -TransitionDecisionTimeoutSeconds ([int]$Config["RuntimeDefaults"]["TransitionDecisionTimeoutSeconds"]) -MaxProviderRetries ([int]$Config["RuntimeDefaults"]["MaxProviderRetries"]) -RetryOnProviderTimeout ([bool]$Config["RuntimeDefaults"]["RetryOnProviderTimeout"]) -RetryOnParseError ([bool]$Config["RuntimeDefaults"]["RetryOnParseError"]) -RetryOnValidPrediction ([bool]$Config["RuntimeDefaults"]["RetryOnValidPrediction"]) -ProviderHttpTimeoutSeconds ([int]$Config["RuntimeDefaults"]["ProviderHttpTimeoutSeconds"])

$firstPlannedRun = $plannedRuns | Select-Object -First 1
if ($firstPlannedRun) {
    Apply-RunModelConfigToMiddlewareEnv -EnvPath $middlewareEnvPath -Provider $firstPlannedRun.provider -Model $firstPlannedRun.model -PromptVersion $firstPlannedRun.prompt_version -FloorPlanId $firstPlannedRun.floor_plan_id -OpenAiBaseUrl ([string]$Config["RuntimeDefaults"]["OpenAiBaseUrl"]) -RunpodPodId ([string]$firstPlannedRun.runpod_pod_id) -RunpodBaseUrl ([string]$firstPlannedRun.runpod_base_url) -RunpodApiKey ([string]$firstPlannedRun.runpod_api_key)
    Restart-MiddlewareContainers
}

Assert-LivenessAndPreflight -Cfg $Config -PlannedRuns $plannedRuns

$executedCount = 0
$skippedCount = 0
$failedCount = 0
$promptFidelityFailureCount = 0
$consecutiveSystemFailureCount = 0
$systemFailureStopThreshold = 3
$summaryRows = New-Object System.Collections.Generic.List[object]
$lastRuntimeSignature = ""

foreach ($run in $plannedRuns) {
    $runId = [string]$run.run_id
    $artifactPath = Join-Path $resultsDir "live_all_$runId.jsonl"

    if ($Config["BatchMetadata"]["ResumeExistingRuns"] -and (Test-RunComplete -RunId $runId -ResultsDir $resultsDir)) {
        $skippedCount += 1
        Append-JsonlRecord -Path $batchRunLogPath -Record ([ordered]@{
            timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
            batch_id = $batchId
            status = "skipped"
            run_id = $runId
            provider = $run.provider
            model = $run.model
            prompt_version = $run.prompt_version
            floor_plan_id = $run.floor_plan_id
            scenario_profile = $run.scenario_profile
            start_node = $run.start_node
            target_node = $run.target_node
            seed = $run.seed
            expected_terminal_behavior = $run.expected_terminal_behavior
            artifact_path = $artifactPath
            terminal_state = $null
            mission_success = $null
            tp = $null
            tn = $null
            fp = $null
            fn = $null
            total_wait_time_s = $null
            total_mission_time_s = $null
            error = "resume_existing_runs: artifact already complete"
        })
        continue
    }

    Append-JsonlRecord -Path $batchRunLogPath -Record ([ordered]@{
        timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
        batch_id = $batchId
        status = "running"
        run_id = $runId
        provider = $run.provider
        model = $run.model
        prompt_version = $run.prompt_version
        floor_plan_id = $run.floor_plan_id
        scenario_profile = $run.scenario_profile
        start_node = $run.start_node
        target_node = $run.target_node
        seed = $run.seed
        expected_terminal_behavior = $run.expected_terminal_behavior
        artifact_path = $artifactPath
        terminal_state = $null
        mission_success = $null
        tp = $null
        tn = $null
        fp = $null
        fn = $null
        total_wait_time_s = $null
        total_mission_time_s = $null
        error = $null
    })

    $configRestartPerformed = $false
    $preRunFidelity = $null
    $postRunFidelity = $null

    try {
        Apply-RuntimeDefaultsToMiddlewareEnv -EnvPath $middlewareEnvPath -BenchmarkSupervision ([bool]$Config["RuntimeDefaults"]["BenchmarkSupervision"]) -StrictParseMode ([bool]$Config["RuntimeDefaults"]["StrictParseMode"]) -MaxTransitionChecks ([int]$Config["RuntimeDefaults"]["MaxTransitionChecks"]) -TransitionDecisionTimeoutSeconds ([int]$Config["RuntimeDefaults"]["TransitionDecisionTimeoutSeconds"]) -MaxProviderRetries ([int]$Config["RuntimeDefaults"]["MaxProviderRetries"]) -RetryOnProviderTimeout ([bool]$Config["RuntimeDefaults"]["RetryOnProviderTimeout"]) -RetryOnParseError ([bool]$Config["RuntimeDefaults"]["RetryOnParseError"]) -RetryOnValidPrediction ([bool]$Config["RuntimeDefaults"]["RetryOnValidPrediction"]) -ProviderHttpTimeoutSeconds ([int]$Config["RuntimeDefaults"]["ProviderHttpTimeoutSeconds"])

        $runtimeSignature = "{0}|{1}|{2}" -f $run.provider, $run.model, $run.prompt_version
        if ($runtimeSignature -ne $lastRuntimeSignature) {
            Apply-RunModelConfigToMiddlewareEnv -EnvPath $middlewareEnvPath -Provider $run.provider -Model $run.model -PromptVersion $run.prompt_version -FloorPlanId $run.floor_plan_id -OpenAiBaseUrl ([string]$Config["RuntimeDefaults"]["OpenAiBaseUrl"]) -RunpodPodId ([string]$run.runpod_pod_id) -RunpodBaseUrl ([string]$run.runpod_base_url) -RunpodApiKey ([string]$run.runpod_api_key)
            Restart-MiddlewareContainers
            Assert-LivenessAndPreflight -Cfg $Config -PlannedRuns @($run)
            $lastRuntimeSignature = $runtimeSignature
            $configRestartPerformed = $true
        }

        $runtimeSnapshot = Get-MiddlewareRuntimeSnapshot
        $preRunFidelity = Get-PreRunFidelityCheck -Run $run -Cfg $Config -RuntimeSnapshot $runtimeSnapshot -ConfigRestartPerformed $configRestartPerformed

        Append-JsonlRecord -Path $batchRunLogPath -Record ([ordered]@{
            timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
            batch_id = $batchId
            status = "fidelity_precheck"
            run_id = $runId
            planned_provider = [string]$preRunFidelity.planned_provider
            planned_model = [string]$preRunFidelity.planned_model
            planned_prompt_version = [string]$preRunFidelity.planned_prompt_version
            runtime_provider = [string]$preRunFidelity.runtime_provider
            runtime_model = [string]$preRunFidelity.runtime_model
            runtime_prompt_version = [string]$preRunFidelity.runtime_prompt_version
            runtime_floor_plan_id = [string]$preRunFidelity.runtime_floor_plan_id
            runtime_benchmark_mode = [string]$preRunFidelity.runtime_benchmark_mode
            runtime_allow_heuristic_parse_fallback = [string]$preRunFidelity.runtime_allow_heuristic_parse_fallback
            runtime_transition_decision_timeout_s = [string]$preRunFidelity.runtime_transition_decision_timeout_s
            runtime_scenario_timeout_seconds = [int]$preRunFidelity.runtime_scenario_timeout_seconds
            runtime_max_provider_retries = [string]$preRunFidelity.runtime_max_provider_retries
            runtime_retry_on_provider_timeout = [string]$preRunFidelity.runtime_retry_on_provider_timeout
            runtime_retry_on_parse_error = [string]$preRunFidelity.runtime_retry_on_parse_error
            runtime_retry_on_valid_prediction = [string]$preRunFidelity.runtime_retry_on_valid_prediction
            runtime_provider_http_timeout_seconds = [string]$preRunFidelity.runtime_provider_http_timeout_seconds
            fidelity_check_passed = [bool]$preRunFidelity.fidelity_check_passed
            fidelity_check_failure_reason = [string]$preRunFidelity.fidelity_check_failure_reason
            config_restart_performed = [bool]$preRunFidelity.config_restart_performed
        })

        if (-not [bool]$preRunFidelity.fidelity_check_passed) {
            throw "Pre-run fidelity check failed for run_id=$runId : $($preRunFidelity.fidelity_check_failure_reason)"
        }

        $runnerParams = @{
            BenchmarkRunId = $runId
            ScenarioStartNodes = $run.start_node
            RescueTargetNode = $run.target_node
            FloorPlanId = $run.floor_plan_id
            ScenarioProfile = $run.scenario_profile
            ImageSelectionSeed = [int]$run.seed
            MaxTransitionChecks = [int]$Config["RuntimeDefaults"]["MaxTransitionChecks"]
            ScenarioTimeoutSeconds = [int]$Config["RuntimeDefaults"]["ScenarioTimeoutSeconds"]
            TransitionDecisionTimeoutSeconds = [int]$Config["RuntimeDefaults"]["TransitionDecisionTimeoutSeconds"]
            MaxProviderRetries = [int]$Config["RuntimeDefaults"]["MaxProviderRetries"]
            RetryOnProviderTimeout = [bool]$Config["RuntimeDefaults"]["RetryOnProviderTimeout"]
            RetryOnParseError = [bool]$Config["RuntimeDefaults"]["RetryOnParseError"]
            RetryOnValidPrediction = [bool]$Config["RuntimeDefaults"]["RetryOnValidPrediction"]
            ProviderHttpTimeoutSeconds = [int]$Config["RuntimeDefaults"]["ProviderHttpTimeoutSeconds"]
            EnsureStackRunning = [bool]$Config["RuntimeDefaults"]["EnsureStackRunning"]
            BenchmarkSupervision = [bool]$Config["RuntimeDefaults"]["BenchmarkSupervision"]
            RunCount = 1
            ProviderMode = $run.provider
            Model = $run.model
            PromptVersion = $run.prompt_version
            NoInteractive = [bool]$Config["RuntimeDefaults"]["NoInteractive"]
        }

        if ($run.provider -eq "remote_openai") {
            $runnerParams.OpenAiBaseUrl = [string]$Config["RuntimeDefaults"]["OpenAiBaseUrl"]
        }
        elseif ($run.provider -eq "remote_runpod") {
            $runnerParams.RunpodPodId = [string]$run.runpod_pod_id
            $runnerParams.RunpodBaseUrl = [string]$run.runpod_base_url
            $runnerParams.RunpodApiKey = [string]$run.runpod_api_key
        }

        & $liveRunnerScript @runnerParams

        $executedCount += 1
        $record = Get-RunRecord -RunId $runId -ResultsDir $resultsDir
        if ($null -eq $record) {
            throw "Run completed but result JSONL was missing or unreadable"
        }

        $verificationEvents = @($record.verification_events)
        $confusion = [ordered]@{ tp = 0; tn = 0; fp = 0; fn = 0 }
        $imagePoolContractOk = $true
        $parseFallbackOccurred = $false
        if ($verificationEvents.Count -gt 0) {
            $confusion = Get-ConfusionCounts -VerificationEvents $verificationEvents
            $imagePoolContractOk = [bool](Test-ImagePoolContract -VerificationEvents $verificationEvents)
            $parseFallbackOccurred = [bool](Test-ParseFallbackOccurred -VerificationEvents $verificationEvents)
        }
        $parseFallbackCount = @($verificationEvents | Where-Object { $_.PSObject.Properties.Name -contains "parse_fallback" -and $_.parse_fallback -eq $true }).Count
        $missionSummary = $record.mission_summary
        $postRunFidelity = Get-PostRunFidelityCheck -Run $run -Record $record -PreRunFidelity $preRunFidelity

        Append-JsonlRecord -Path $batchRunLogPath -Record ([ordered]@{
            timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
            batch_id = $batchId
            status = "fidelity_postcheck"
            run_id = $runId
            planned_provider = [string]$run.provider
            planned_model = [string]$run.model
            planned_prompt_version = [string]$run.prompt_version
            observed_provider = [string]$postRunFidelity.observed_provider
            observed_model = [string]$postRunFidelity.observed_model
            observed_prompt_version = [string]$postRunFidelity.observed_prompt_version
            fidelity_check_passed = [bool]$postRunFidelity.fidelity_check_passed
            fidelity_check_source = [string]$postRunFidelity.fidelity_check_source
            fidelity_check_failure_reason = [string]$postRunFidelity.fidelity_check_failure_reason
            parse_fallback_count = [int]$postRunFidelity.parse_fallback_count
            provider_timeout_count = [int]$postRunFidelity.provider_timeout_count
            total_vlm_calls = [int]$postRunFidelity.total_vlm_calls
            config_restart_performed = $configRestartPerformed
        })

        $summaryRows.Add([pscustomobject][ordered]@{
            run_id = $runId
            provider = $run.provider
            model = $run.model
            prompt_version = $run.prompt_version
            planned_provider = $run.provider
            planned_model = $run.model
            planned_prompt_version = $run.prompt_version
            observed_provider = [string]$postRunFidelity.observed_provider
            observed_model = [string]$postRunFidelity.observed_model
            observed_prompt_version = [string]$postRunFidelity.observed_prompt_version
            fidelity_check_passed = [bool]$postRunFidelity.fidelity_check_passed
            fidelity_check_source = [string]$postRunFidelity.fidelity_check_source
            config_restart_performed = $configRestartPerformed
            floor_plan_id = $run.floor_plan_id
            scenario_profile = $run.scenario_profile
            start_node = $run.start_node
            target_node = $run.target_node
            seed = $run.seed
            terminal_state = [string]$missionSummary.terminal_state
            mission_success = [bool]$missionSummary.mission_success
            total_vlm_calls = [int]$postRunFidelity.total_vlm_calls
            scenario_timeout_s = if ($null -ne $missionSummary.scenario_timeout_s) { [int]$missionSummary.scenario_timeout_s } else { [int]$Config["RuntimeDefaults"]["ScenarioTimeoutSeconds"] }
            transition_decision_timeout_s = if ($null -ne $missionSummary.transition_decision_timeout_s) { [int]$missionSummary.transition_decision_timeout_s } else { [int]$Config["RuntimeDefaults"]["TransitionDecisionTimeoutSeconds"] }
            max_provider_retries = if ($null -ne $missionSummary.max_provider_retries) { [int]$missionSummary.max_provider_retries } else { [int]$Config["RuntimeDefaults"]["MaxProviderRetries"] }
            retry_on_provider_timeout = if ($null -ne $missionSummary.retry_on_provider_timeout) { [bool]$missionSummary.retry_on_provider_timeout } else { [bool]$Config["RuntimeDefaults"]["RetryOnProviderTimeout"] }
            retry_on_parse_error = if ($null -ne $missionSummary.retry_on_parse_error) { [bool]$missionSummary.retry_on_parse_error } else { [bool]$Config["RuntimeDefaults"]["RetryOnParseError"] }
            retry_on_valid_prediction = if ($null -ne $missionSummary.retry_on_valid_prediction) { [bool]$missionSummary.retry_on_valid_prediction } else { [bool]$Config["RuntimeDefaults"]["RetryOnValidPrediction"] }
            total_provider_retries = if ($null -ne $missionSummary.total_provider_retries) { [int]$missionSummary.total_provider_retries } else { 0 }
            transitions_with_retry = if ($null -ne $missionSummary.transitions_with_retry) { [int]$missionSummary.transitions_with_retry } else { 0 }
            provider_timeout_count = if ($null -ne $missionSummary.provider_timeout_count) { [int]$missionSummary.provider_timeout_count } else { 0 }
            retry_exhausted_count = if ($null -ne $missionSummary.retry_exhausted_count) { [int]$missionSummary.retry_exhausted_count } else { 0 }
            max_transition_latency_ms = if ($null -ne $missionSummary.max_transition_latency_ms) { [int]$missionSummary.max_transition_latency_ms } else { $null }
            has_transition_latency_over_194s = if ($null -ne $missionSummary.has_transition_latency_over_194s) { [bool]$missionSummary.has_transition_latency_over_194s } else { $false }
            has_transition_latency_over_300s = if ($null -ne $missionSummary.has_transition_latency_over_300s) { [bool]$missionSummary.has_transition_latency_over_300s } else { $false }
            tp = [int]$confusion.tp
            tn = [int]$confusion.tn
            fp = [int]$confusion.fp
            fn = [int]$confusion.fn
            reroute_count = [int]$missionSummary.re_route_count
            correct_reroute_count = [int]$missionSummary.correct_reroutes
            false_reroute_count = [int]$missionSummary.false_reroutes
            unsafe_progression_count = [int]$missionSummary.unsafe_progression_count
            total_wait_time_s = [double]$missionSummary.total_wait_time_s
            total_mission_time_s = [double]$missionSummary.total_mission_time_s
            image_pool_contract_ok = [bool]$imagePoolContractOk
            parse_fallback_count = [int]$parseFallbackCount
            parse_fallback_occurred = [bool]$parseFallbackOccurred
            expected_terminal_behavior = [string]$run.expected_terminal_behavior
            artifact_path = $artifactPath
        }) | Out-Null

        if (-not [bool]$postRunFidelity.fidelity_check_passed) {
            $promptFidelityFailureCount += 1
            throw "Post-run fidelity check failed for run_id=$runId : $($postRunFidelity.fidelity_check_failure_reason)"
        }

        Append-JsonlRecord -Path $batchRunLogPath -Record ([ordered]@{
            timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
            batch_id = $batchId
            status = "success"
            run_id = $runId
            provider = $run.provider
            model = $run.model
            prompt_version = $run.prompt_version
            planned_provider = $run.provider
            planned_model = $run.model
            planned_prompt_version = $run.prompt_version
            observed_provider = [string]$postRunFidelity.observed_provider
            observed_model = [string]$postRunFidelity.observed_model
            observed_prompt_version = [string]$postRunFidelity.observed_prompt_version
            fidelity_check_passed = [bool]$postRunFidelity.fidelity_check_passed
            fidelity_check_source = [string]$postRunFidelity.fidelity_check_source
            config_restart_performed = $configRestartPerformed
            floor_plan_id = $run.floor_plan_id
            scenario_profile = $run.scenario_profile
            start_node = $run.start_node
            target_node = $run.target_node
            seed = $run.seed
            expected_terminal_behavior = $run.expected_terminal_behavior
            artifact_path = $artifactPath
            terminal_state = [string]$missionSummary.terminal_state
            mission_success = [bool]$missionSummary.mission_success
            tp = [int]$confusion.tp
            tn = [int]$confusion.tn
            fp = [int]$confusion.fp
            fn = [int]$confusion.fn
            scenario_timeout_s = if ($null -ne $missionSummary.scenario_timeout_s) { [int]$missionSummary.scenario_timeout_s } else { [int]$Config["RuntimeDefaults"]["ScenarioTimeoutSeconds"] }
            transition_decision_timeout_s = if ($null -ne $missionSummary.transition_decision_timeout_s) { [int]$missionSummary.transition_decision_timeout_s } else { [int]$Config["RuntimeDefaults"]["TransitionDecisionTimeoutSeconds"] }
            max_provider_retries = if ($null -ne $missionSummary.max_provider_retries) { [int]$missionSummary.max_provider_retries } else { [int]$Config["RuntimeDefaults"]["MaxProviderRetries"] }
            retry_on_provider_timeout = if ($null -ne $missionSummary.retry_on_provider_timeout) { [bool]$missionSummary.retry_on_provider_timeout } else { [bool]$Config["RuntimeDefaults"]["RetryOnProviderTimeout"] }
            retry_on_parse_error = if ($null -ne $missionSummary.retry_on_parse_error) { [bool]$missionSummary.retry_on_parse_error } else { [bool]$Config["RuntimeDefaults"]["RetryOnParseError"] }
            retry_on_valid_prediction = if ($null -ne $missionSummary.retry_on_valid_prediction) { [bool]$missionSummary.retry_on_valid_prediction } else { [bool]$Config["RuntimeDefaults"]["RetryOnValidPrediction"] }
            total_provider_retries = if ($null -ne $missionSummary.total_provider_retries) { [int]$missionSummary.total_provider_retries } else { 0 }
            transitions_with_retry = if ($null -ne $missionSummary.transitions_with_retry) { [int]$missionSummary.transitions_with_retry } else { 0 }
            provider_timeout_count = if ($null -ne $missionSummary.provider_timeout_count) { [int]$missionSummary.provider_timeout_count } else { 0 }
            retry_exhausted_count = if ($null -ne $missionSummary.retry_exhausted_count) { [int]$missionSummary.retry_exhausted_count } else { 0 }
            max_transition_latency_ms = if ($null -ne $missionSummary.max_transition_latency_ms) { [int]$missionSummary.max_transition_latency_ms } else { $null }
            has_transition_latency_over_194s = if ($null -ne $missionSummary.has_transition_latency_over_194s) { [bool]$missionSummary.has_transition_latency_over_194s } else { $false }
            has_transition_latency_over_300s = if ($null -ne $missionSummary.has_transition_latency_over_300s) { [bool]$missionSummary.has_transition_latency_over_300s } else { $false }
            parse_fallback_count = [int]$postRunFidelity.parse_fallback_count
            total_wait_time_s = [double]$missionSummary.total_wait_time_s
            total_mission_time_s = [double]$missionSummary.total_mission_time_s
            error = $null
        })

        $consecutiveSystemFailureCount = 0
    }
    catch {
        $failedCount += 1
        $message = $_.Exception.Message
        $isInfrastructureFailure = Test-IsInfrastructureFailure -Message $message
        $isSystemLevelFailure = Test-IsSystemLevelFailure -Message $message
        $isFidelityFailure = $message.ToLowerInvariant() -match "fidelity check failed"

        if ($isFidelityFailure -and ($null -eq $postRunFidelity -or [bool]$postRunFidelity.fidelity_check_passed)) {
            $promptFidelityFailureCount += 1
        }

        if ($isSystemLevelFailure) {
            $consecutiveSystemFailureCount += 1
        }
        else {
            $consecutiveSystemFailureCount = 0
        }

        Append-JsonlRecord -Path $batchRunLogPath -Record ([ordered]@{
            timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
            batch_id = $batchId
            status = "failed"
            run_id = $runId
            provider = $run.provider
            model = $run.model
            prompt_version = $run.prompt_version
            planned_provider = [string]$run.provider
            planned_model = [string]$run.model
            planned_prompt_version = [string]$run.prompt_version
            observed_provider = if ($null -ne $postRunFidelity) { [string]$postRunFidelity.observed_provider } elseif ($null -ne $preRunFidelity) { [string]$preRunFidelity.runtime_provider } else { $null }
            observed_model = if ($null -ne $postRunFidelity) { [string]$postRunFidelity.observed_model } elseif ($null -ne $preRunFidelity) { [string]$preRunFidelity.runtime_model } else { $null }
            observed_prompt_version = if ($null -ne $postRunFidelity) { [string]$postRunFidelity.observed_prompt_version } elseif ($null -ne $preRunFidelity) { [string]$preRunFidelity.runtime_prompt_version } else { $null }
            fidelity_check_passed = if ($null -ne $postRunFidelity) { [bool]$postRunFidelity.fidelity_check_passed } elseif ($null -ne $preRunFidelity) { [bool]$preRunFidelity.fidelity_check_passed } else { $null }
            config_restart_performed = $configRestartPerformed
            floor_plan_id = $run.floor_plan_id
            scenario_profile = $run.scenario_profile
            start_node = $run.start_node
            target_node = $run.target_node
            seed = $run.seed
            expected_terminal_behavior = $run.expected_terminal_behavior
            artifact_path = $artifactPath
            terminal_state = $null
            mission_success = $null
            tp = $null
            tn = $null
            fp = $null
            fn = $null
            total_wait_time_s = $null
            total_mission_time_s = $null
            error = $message
            stop_category = if ($isInfrastructureFailure) { "infrastructure_or_auth" } elseif ($isSystemLevelFailure) { "system_level" } else { "non_infrastructure" }
            consecutive_system_failures = $consecutiveSystemFailureCount
        })

        $shouldStop = $false
        if ($Config["BatchMetadata"]["StopOnFirstInfrastructureError"] -and $isInfrastructureFailure) {
            $shouldStop = $true
        }
        elseif ($isSystemLevelFailure -and $consecutiveSystemFailureCount -ge $systemFailureStopThreshold) {
            $shouldStop = $true
        }

        if ($shouldStop) {
            throw "Stopping matrix due to failure in run_id=$runId : $message"
        }
    }
}

if ($summaryRows.Count -gt 0) {
    $summaryRows | Export-Csv -Path $batchSummaryCsvPath -NoTypeInformation -Encoding UTF8
}

Write-Host ""
Write-Host "=== Batch Summary ==="
Write-Host "total_planned=$($plannedRuns.Count)"
Write-Host "total_executed=$executedCount"
Write-Host "total_skipped=$skippedCount"
Write-Host "total_failed=$failedCount"
Write-Host "prompt_fidelity_failures=$promptFidelityFailureCount"
Write-Host "batch_run_log=$batchRunLogPath"
Write-Host "combined_summary_csv=$batchSummaryCsvPath"
