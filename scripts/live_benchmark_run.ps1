param(
    [string]$BenchmarkRunId = "",
    [string]$ScenarioStartNodes = "patient_room_101,patient_room_102,patient_room_103,patient_room_104,patient_room_105,patient_room_106,patient_room_107,patient_room_108,patient_room_109,patient_room_110",
    [string]$RescueTargetNode = "main_entrance",
    [ValidateSet("current_house_graph", "hospital", "nursing_home")]
    [string]$FloorPlanId = "current_house_graph",
    [ValidateSet("clean_path", "single_blockage_with_alternative", "single_blockage_dead_end", "true_no_exit", "cascading_blockage")]
    [string]$ScenarioProfile = "clean_path",
    [int]$ImageSelectionSeed = 1337,
    [int]$MaxTransitionChecks = 120,
    [int]$ScenarioTimeoutSeconds = 360,
    [int]$TransitionDecisionTimeoutSeconds = 300,
    [int]$MaxProviderRetries = 1,
    [object]$RetryOnProviderTimeout = $true,
    [object]$RetryOnParseError = $false,
    [object]$RetryOnValidPrediction = $false,
    [int]$ProviderHttpTimeoutSeconds = 3600,
    [object]$EnsureStackRunning = $true,
    [object]$BenchmarkSupervision = $true,
    [switch]$StopStackAfterRun,
    [int]$RunCount = 1,
    [ValidateSet("local", "remote", "local_ollama", "remote_openai", "remote_runpod")]
    [string]$ProviderMode = "local_ollama",
    [string]$Model = "",
    [ValidateSet("v7", "v8", "v9", "v10")]
    [string]$PromptVersion = "v9",
    [string]$OpenAiApiKey = "",
    [string]$OpenAiBaseUrl = "https://api.openai.com/v1",
    [string]$RunpodPodId = "",
    [string]$RunpodBaseUrl = "",
    [string]$RunpodApiKey = "",
    [switch]$NoInteractive,
    [switch]$PublishOnlyPreflight,
    [int]$PreflightRouteTimeoutSeconds = 10
)

$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $false
$AllowedPromptVersions = @("v7", "v8", "v9", "v10")

function Normalize-PromptVersion {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Value
    )

    return $Value.Trim().ToLowerInvariant()
}

function Assert-PromptVersionAllowed {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Value
    )

    if (-not ($AllowedPromptVersions -contains $Value)) {
        $joined = $AllowedPromptVersions -join ", "
        throw "Invalid PromptVersion '$Value'. Live benchmark mode only allows: $joined"
    }
}

function Read-InputDefault {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Prompt,
        [Parameter(Mandatory = $true)]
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

function Read-NonNegativeInt {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Prompt,
        [Parameter(Mandatory = $true)]
        [int]$DefaultValue
    )

    while ($true) {
        $value = Read-InputDefault -Prompt $Prompt -DefaultValue ([string]$DefaultValue)
        $parsed = 0
        if ([int]::TryParse($value, [ref]$parsed) -and $parsed -ge 0) {
            return $parsed
        }
        Write-Host "Please enter an integer >= 0"
    }
}

function Read-YesNoDefault {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Prompt,
        [Parameter(Mandatory = $true)]
        [bool]$DefaultValue
    )

    $defaultText = if ($DefaultValue) { "y" } else { "n" }
    while ($true) {
        $value = Read-InputDefault -Prompt "$Prompt (y/n)" -DefaultValue $defaultText
        switch ($value.ToLowerInvariant()) {
            "y" { return $true }
            "yes" { return $true }
            "n" { return $false }
            "no" { return $false }
            default {
                Write-Host "Please enter y or n"
            }
        }
    }
}

function ConvertTo-Boolean {
    param(
        [Parameter(Mandatory = $true)]
        [object]$Value,
        [bool]$Default = $true
    )

    if ($null -eq $Value) {
        return $Default
    }

    if ($Value -is [bool]) {
        return [bool]$Value
    }

    if ($Value -is [int] -or $Value -is [long]) {
        return ([int]$Value -ne 0)
    }

    $text = [string]$Value
    if ([string]::IsNullOrWhiteSpace($text)) {
        return $Default
    }

    switch ($text.Trim().ToLowerInvariant()) {
        "true"  { return $true }
        "false" { return $false }
        "1"     { return $true }
        "0"     { return $false }
        default {
            throw "Invalid boolean value '$Value'. Use true/false or 1/0."
        }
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
        [ValidateSet("current_house_graph", "hospital", "nursing_home")]
        [string]$SelectedFloorPlanId,
        [Parameter(Mandatory = $true)]
        [bool]$EnableBenchmarkSupervision,
        [Parameter(Mandatory = $true)]
        [int]$SelectedMaxTransitionChecks,
        [Parameter(Mandatory = $true)]
        [int]$SelectedTransitionDecisionTimeoutSeconds,
        [Parameter(Mandatory = $true)]
        [int]$SelectedMaxProviderRetries,
        [Parameter(Mandatory = $true)]
        [bool]$SelectedRetryOnProviderTimeout,
        [Parameter(Mandatory = $true)]
        [bool]$SelectedRetryOnParseError,
        [Parameter(Mandatory = $true)]
        [bool]$SelectedRetryOnValidPrediction,
        [Parameter(Mandatory = $true)]
        [int]$SelectedProviderHttpTimeoutSeconds,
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
    $content = Set-Or-AppendEnvValue -Content $content -Key "TOPOLOGY_FLOOR_PLAN" -Value $SelectedFloorPlanId
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_BENCHMARK_MODE" -Value ($(if ($EnableBenchmarkSupervision) { "true" } else { "false" }))
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_MAX_TRANSITION_CHECKS" -Value ([string]$SelectedMaxTransitionChecks)
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_TRANSITION_DECISION_TIMEOUT_SECONDS" -Value ([string]$SelectedTransitionDecisionTimeoutSeconds)
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_MAX_PROVIDER_RETRIES" -Value ([string]$SelectedMaxProviderRetries)
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_RETRY_ON_PROVIDER_TIMEOUT" -Value ($(if ($SelectedRetryOnProviderTimeout) { "true" } else { "false" }))
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_RETRY_ON_PARSE_ERROR" -Value ($(if ($SelectedRetryOnParseError) { "true" } else { "false" }))
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_RETRY_ON_VALID_PREDICTION" -Value ($(if ($SelectedRetryOnValidPrediction) { "true" } else { "false" }))
    $content = Set-Or-AppendEnvValue -Content $content -Key "ORCHESTRATOR_PROVIDER_HTTP_TIMEOUT_SECONDS" -Value ([string]$SelectedProviderHttpTimeoutSeconds)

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

        return @{ stdout = $stdout; stderr = $stderr }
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

function Invoke-NativeExecutable {
    param(
        [Parameter(Mandatory = $true)]
        [string]$FilePath,
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments,
        [Parameter(Mandatory = $true)]
        [string]$FailureMessage,
        [switch]$Silent
    )

    $previousErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $stdoutLines = New-Object System.Collections.Generic.List[string]
        $stderrLines = New-Object System.Collections.Generic.List[string]
        $combined = & $FilePath @Arguments 2>&1
        $exitCode = $LASTEXITCODE

        foreach ($entry in $combined) {
            if ($entry -is [System.Management.Automation.ErrorRecord]) {
                $stderrLines.Add($entry.ToString())
            }
            else {
                $stdoutLines.Add([string]$entry)
            }
        }

        $stdout = [string]::Join([Environment]::NewLine, $stdoutLines)
        $stderr = [string]::Join([Environment]::NewLine, $stderrLines)

        if (-not $Silent) {
            if ($stdout) { $stdout | Out-Host }
            if ($stderr) { $stderr | Out-Host }
        }

        if ($exitCode -ne 0) {
            throw "$FailureMessage (exit code $exitCode)"
        }

        return @{ stdout = $stdout; stderr = $stderr }
    }
    finally {
        $ErrorActionPreference = $previousErrorActionPreference
    }
}

function Get-OrchestratorBenchmarkEvents {
    param(
        [Parameter(Mandatory = $false)]
        [string]$ScenarioId = ""
    )

    $result = Invoke-NativeCommand -Command "docker logs --tail 500 middleware_orchestrator 2>&1" -FailureMessage "Failed to read middleware orchestrator benchmark events" -Silent
    $events = @()
    foreach ($line in ($result.stdout -split "`r?`n")) {
        if (-not $line.Trim()) { continue }
        $idx = $line.IndexOf("BENCHMARK_EVENT ")
        if ($idx -lt 0) { continue }
        $jsonText = $line.Substring($idx + "BENCHMARK_EVENT ".Length).Trim()
        try {
            $event = ($jsonText | ConvertFrom-Json)
            if (-not [string]::IsNullOrWhiteSpace($ScenarioId)) {
                if (-not ($event.PSObject.Properties.Name -contains "scenario_id")) {
                    continue
                }
                if ([string]$event.scenario_id -ne $ScenarioId) {
                    continue
                }
            }
            $events += $event
        }
        catch {
        }
    }
    return $events
}

function Append-JsonlRecord {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path,
        [Parameter(Mandatory = $true)]
        [object]$Record
    )

    $json = $Record | ConvertTo-Json -Depth 20 -Compress
    Add-Content -Path $Path -Value $json
}

function Convert-ToUtcTimestamp {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Value
    )

    try {
        return [DateTime]::Parse(
            $Value,
            $null,
            [System.Globalization.DateTimeStyles]::AssumeUniversal
        ).ToUniversalTime()
    }
    catch {
        return $null
    }
}

function Get-ImageFilename {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ImageRef
    )

    if ($ImageRef.StartsWith("mock_image://")) {
        return $ImageRef
    }
    return [System.IO.Path]::GetFileName($ImageRef)
}

function Get-GroundTruthPassable {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ImageRef,
        [hashtable]$Annotations
    )

    if (-not $Annotations) {
        return $null
    }
    if ($ImageRef.StartsWith("mock_image://")) {
        return $null
    }

    $filename = [System.IO.Path]::GetFileName($ImageRef)
    if (-not $filename) {
        return $null
    }
    if (-not $Annotations.ContainsKey($filename)) {
        return $null
    }
    $entry = $Annotations[$filename]
    if ($null -eq $entry -or -not ($entry.PSObject.Properties.Name -contains "is_passable")) {
        return $null
    }
    return [bool]$entry.is_passable
}

function Get-GroundTruthBlockerType {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ImageRef,
        [hashtable]$Annotations
    )

    if (-not $Annotations) {
        return $null
    }
    if ($ImageRef.StartsWith("mock_image://")) {
        return $null
    }

    $filename = [System.IO.Path]::GetFileName($ImageRef)
    if (-not $filename) {
        return $null
    }
    if (-not $Annotations.ContainsKey($filename)) {
        return $null
    }
    $entry = $Annotations[$filename]
    if ($null -eq $entry -or -not ($entry.PSObject.Properties.Name -contains "blocker_type")) {
        return $null
    }
    $value = [string]$entry.blocker_type
    if ([string]::IsNullOrWhiteSpace($value)) {
        return $null
    }
    return $value
}

function New-MetricBucket {
    return [ordered]@{
        samples = 0
        tp = 0
        fp = 0
        tn = 0
        fn = 0
        latency_ms_total = 0.0
        latency_ms_count = 0
    }
}

function Update-MetricBucket {
    param(
        [Parameter(Mandatory = $true)]
        [hashtable]$Bucket,
        [Parameter(Mandatory = $true)]
        [string]$Classification,
        [double]$LatencyMs
    )

    $Bucket.samples += 1
    switch ($Classification) {
        "TP" { $Bucket.tp += 1 }
        "FP" { $Bucket.fp += 1 }
        "TN" { $Bucket.tn += 1 }
        "FN" { $Bucket.fn += 1 }
    }

    if ($LatencyMs -ge 0) {
        $Bucket.latency_ms_total += $LatencyMs
        $Bucket.latency_ms_count += 1
    }
}

function Finalize-MetricBucket {
    param(
        [Parameter(Mandatory = $true)]
        [hashtable]$Bucket
    )

    $samples = [int]$Bucket.samples
    $accuracy = if ($samples -gt 0) { ($Bucket.tp + $Bucket.tn) / $samples } else { 0.0 }
    $fp = [int]$Bucket.fp
    $tn = [int]$Bucket.tn
    $fpr = if (($fp + $tn) -gt 0) { $fp / ($fp + $tn) } else { 0.0 }
    $latencyAvg = if ($Bucket.latency_ms_count -gt 0) { $Bucket.latency_ms_total / $Bucket.latency_ms_count } else { 0.0 }
    return [ordered]@{
        samples = $samples
        tp = [int]$Bucket.tp
        fp = [int]$Bucket.fp
        tn = [int]$Bucket.tn
        fn = [int]$Bucket.fn
        accuracy = [math]::Round($accuracy, 6)
        fpr = [math]::Round($fpr, 6)
        latency_ms_avg = [math]::Round($latencyAvg, 3)
    }
}

function Normalize-TerminalState {
    param(
        [string]$Reason,
        [int]$UnsafeProgressionCount = 0
    )

    if ($UnsafeProgressionCount -gt 0) {
        return "unsafe_progression"
    }

    $value = if ($null -eq $Reason) { "" } else { $Reason.Trim().ToLowerInvariant() }
    switch ($value) {
        "target_reached_clean" { return "target_reached_clean" }
        "safe_no_exit" { return "safe_no_exit" }
        "scenario_config_error" { return "scenario_config_error" }
        "no_exit_path_available" { return "safe_no_exit" }
        "max_steps_exceeded" { return "max_steps_exceeded" }
        "unsafe_progression" { return "unsafe_progression" }
        default { return "timeout_or_system_error" }
    }
}

function New-FallPayload {
    param(
        [Parameter(Mandatory = $true)]
        [string]$StartNode,
        [Parameter(Mandatory = $true)]
        [string]$ScenarioId,
        [Parameter(Mandatory = $true)]
        [string]$ScenarioName,
        [Parameter(Mandatory = $true)]
        [ValidateSet("clean_path", "single_blockage_with_alternative", "single_blockage_dead_end", "true_no_exit", "cascading_blockage")]
        [string]$ScenarioProfile,
        [Parameter(Mandatory = $true)]
        [ValidateSet("current_house_graph", "hospital", "nursing_home")]
        [string]$FloorPlanId,
        [Parameter(Mandatory = $true)]
        [int]$ScenarioSeed,
        [Parameter(Mandatory = $true)]
        [int]$MaxTransitionChecks,
        [Parameter(Mandatory = $true)]
        [string]$PromptVersion,
        [Parameter(Mandatory = $true)]
        [bool]$EnableBenchmarkSupervision
    )

    $supervision = $EnableBenchmarkSupervision.ToString().ToLowerInvariant()
    return "$StartNode|scenario_id=$ScenarioId|scenario_name=$ScenarioName|scenario_profile=$ScenarioProfile|floor_plan_id=$FloorPlanId|image_selection_seed=$ScenarioSeed|max_transition_checks=$MaxTransitionChecks|prompt_version=$PromptVersion|benchmark_supervision=$supervision"
}

function Invoke-FallEventPublish {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Payload,
        [Parameter(Mandatory = $true)]
        [string]$PublisherScriptHostPath,
        [Parameter(Mandatory = $true)]
        [string]$PublisherScriptContainerPath,
        [Parameter(Mandatory = $true)]
        [string]$FailureMessage
    )

    if (-not (Test-Path $PublisherScriptHostPath)) {
        throw "Fall publisher helper script not found at '$PublisherScriptHostPath'"
    }

    $payloadBytes = [System.Text.Encoding]::UTF8.GetBytes($Payload)
    $payloadB64 = [System.Convert]::ToBase64String($payloadBytes)
    $bashCommand = "source /opt/ros/jazzy/setup.bash && if [ -f /workspaces/ros_workspace/install/setup.bash ]; then source /workspaces/ros_workspace/install/setup.bash; fi && python3 $PublisherScriptContainerPath --require-subscriber --subscriber-wait-timeout 8 --post-publish-wait 0.75"
    Invoke-NativeExecutable -FilePath "docker" -Arguments @("exec", "-e", "FALL_PAYLOAD_B64=$payloadB64", "ros_jazzy", "bash", "-lc", $bashCommand) -FailureMessage $FailureMessage
}

function Invoke-FallPublishPreflight {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ScenarioId,
        [Parameter(Mandatory = $true)]
        [string]$StartNode,
        [Parameter(Mandatory = $true)]
        [string]$TargetNode,
        [Parameter(Mandatory = $true)]
        [ValidateSet("clean_path", "single_blockage_with_alternative", "single_blockage_dead_end", "true_no_exit", "cascading_blockage")]
        [string]$ScenarioProfile,
        [Parameter(Mandatory = $true)]
        [ValidateSet("current_house_graph", "hospital", "nursing_home")]
        [string]$FloorPlanId,
        [Parameter(Mandatory = $true)]
        [int]$ScenarioSeed,
        [Parameter(Mandatory = $true)]
        [int]$MaxTransitionChecks,
        [Parameter(Mandatory = $true)]
        [string]$PromptVersion,
        [Parameter(Mandatory = $true)]
        [bool]$EnableBenchmarkSupervision,
        [Parameter(Mandatory = $true)]
        [string]$PublisherScriptHostPath,
        [Parameter(Mandatory = $true)]
        [string]$PublisherScriptContainerPath,
        [Parameter(Mandatory = $true)]
        [int]$RouteTimeoutSeconds
    )

    $scenarioName = "preflight_{0}_{1}_to_{2}" -f $ScenarioProfile, $StartNode, $TargetNode
    $payload = New-FallPayload -StartNode $StartNode -ScenarioId $ScenarioId -ScenarioName $scenarioName -ScenarioProfile $ScenarioProfile -FloorPlanId $FloorPlanId -ScenarioSeed $ScenarioSeed -MaxTransitionChecks $MaxTransitionChecks -PromptVersion $PromptVersion -EnableBenchmarkSupervision $EnableBenchmarkSupervision
    Invoke-FallEventPublish -Payload $payload -PublisherScriptHostPath $PublisherScriptHostPath -PublisherScriptContainerPath $PublisherScriptContainerPath -FailureMessage "Failed to publish preflight fall scenario"

    $routePlannedCount = 0
    $events = @()
    $deadline = (Get-Date).ToUniversalTime().AddSeconds($RouteTimeoutSeconds)
    while ((Get-Date).ToUniversalTime() -lt $deadline) {
        Start-Sleep -Seconds 1
        $events = @(Get-OrchestratorBenchmarkEvents -ScenarioId $ScenarioId)
        $routePlannedCount = (@($events | Where-Object { $_.event -eq "route_planned" })).Count
        if ($routePlannedCount -gt 0) {
            break
        }
    }

    if ($routePlannedCount -eq 0) {
        throw "Preflight publish succeeded but no route_planned event was observed within $RouteTimeoutSeconds seconds for scenario_id=$ScenarioId"
    }

    return [ordered]@{
        scenario_id = $ScenarioId
        route_planned_count = $routePlannedCount
        event_count = $events.Count
    }
}

$repoRoot = Split-Path -Path $PSScriptRoot -Parent
$rosWorkspaceDir = Join-Path $repoRoot "ros_workspace"
$startScript = Join-Path $repoRoot "scripts\stack_start.ps1"
$stopScript = Join-Path $repoRoot "scripts\stack_stop.ps1"
$middlewareDir = Join-Path $repoRoot "middleware"
$resultsDir = Join-Path $repoRoot "dataset\benchmark_results\live_system"
$fallPublisherHostPath = Join-Path $rosWorkspaceDir "scripts\publish_fall_event.py"
$fallPublisherContainerPath = "/workspaces/ros_workspace/scripts/publish_fall_event.py"
$annotationsPath = Join-Path $repoRoot "dataset\annotations.json"
$annotationsMap = $null
if (Test-Path $annotationsPath) {
    $annotationsMap = @{}
    $annotationsObject = Get-Content $annotationsPath -Raw | ConvertFrom-Json
    foreach ($prop in $annotationsObject.PSObject.Properties) {
        $annotationsMap[$prop.Name] = $prop.Value
    }
}

New-Item -ItemType Directory -Path $resultsDir -Force | Out-Null

if (-not (Test-Path $fallPublisherHostPath)) {
    throw "Missing fall publisher helper script at '$fallPublisherHostPath'"
}

if (-not $NoInteractive) {
    Write-Host "=== Live Benchmark Setup (Interactive) ==="
    $ProviderMode = Read-Choice -Prompt "Provider mode" -AllowedValues @("local_ollama", "remote_openai", "remote_runpod", "local", "remote") -DefaultValue $ProviderMode
    $ProviderMode = Normalize-ProviderMode -Value $ProviderMode
    $FloorPlanId = Read-Choice -Prompt "Floor plan" -AllowedValues @("current_house_graph", "hospital", "nursing_home") -DefaultValue $FloorPlanId
    $ScenarioProfile = Read-Choice -Prompt "Scenario profile" -AllowedValues @("clean_path", "single_blockage_with_alternative", "single_blockage_dead_end", "true_no_exit", "cascading_blockage") -DefaultValue $ScenarioProfile
    $ImageSelectionSeed = Read-PositiveInt -Prompt "Image selection seed" -DefaultValue $ImageSelectionSeed
    $MaxTransitionChecks = Read-PositiveInt -Prompt "Max transition checks per scenario" -DefaultValue $MaxTransitionChecks

    if ([string]::IsNullOrWhiteSpace($Model)) {
        if ($ProviderMode -eq "local_ollama" -or $ProviderMode -eq "remote_runpod") {
            $Model = "qwen3-vl:8b"
        }
        else {
            $Model = "gpt-4.1-mini"
        }
    }

    if ($ProviderMode -eq "local_ollama" -or $ProviderMode -eq "remote_runpod") {
        $Model = Read-InputDefault -Prompt "Model (Ollama: qwen3-vl:8b or qwen3-vl:4b)" -DefaultValue $Model
    }
    else {
        $Model = Read-InputDefault -Prompt "Model (OpenAI: gpt-4.1-mini)" -DefaultValue $Model
    }
    $PromptVersion = Read-Choice -Prompt "Prompt version" -AllowedValues $AllowedPromptVersions -DefaultValue $PromptVersion
    $RunCount = Read-PositiveInt -Prompt "How many benchmark runs" -DefaultValue $RunCount

    if ([string]::IsNullOrWhiteSpace($BenchmarkRunId)) {
        $BenchmarkRunId = "live_" + (Get-Date -Format "yyyyMMdd_HHmmss")
    }

    $BenchmarkRunId = Read-InputDefault -Prompt "Run id prefix" -DefaultValue $BenchmarkRunId
    $ScenarioStartNodes = Read-InputDefault -Prompt "Fall start nodes (comma-separated)" -DefaultValue $ScenarioStartNodes
    $RescueTargetNode = Read-InputDefault -Prompt "Rescue target node" -DefaultValue $RescueTargetNode
    $ScenarioTimeoutSeconds = Read-PositiveInt -Prompt "Scenario timeout seconds" -DefaultValue $ScenarioTimeoutSeconds
    $TransitionDecisionTimeoutSeconds = Read-PositiveInt -Prompt "Transition decision timeout seconds" -DefaultValue $TransitionDecisionTimeoutSeconds
    $MaxProviderRetries = Read-NonNegativeInt -Prompt "Max provider retries per transition" -DefaultValue $MaxProviderRetries
    $retryProviderDefault = ConvertTo-Boolean -Value $RetryOnProviderTimeout -Default $true
    $RetryOnProviderTimeout = Read-YesNoDefault -Prompt "Retry on provider timeout" -DefaultValue $retryProviderDefault
    $retryParseDefault = ConvertTo-Boolean -Value $RetryOnParseError -Default $false
    $RetryOnParseError = Read-YesNoDefault -Prompt "Retry on parse error" -DefaultValue $retryParseDefault
    $retryValidDefault = ConvertTo-Boolean -Value $RetryOnValidPrediction -Default $false
    $RetryOnValidPrediction = Read-YesNoDefault -Prompt "Retry on valid prediction parse status" -DefaultValue $retryValidDefault
    $ProviderHttpTimeoutSeconds = Read-PositiveInt -Prompt "Provider HTTP timeout seconds" -DefaultValue $ProviderHttpTimeoutSeconds
    $ensureDefault = ConvertTo-Boolean -Value $EnsureStackRunning -Default $true
    $EnsureStackRunning = Read-YesNoDefault -Prompt "Ensure stack running before benchmark" -DefaultValue $ensureDefault
    $benchmarkDefault = ConvertTo-Boolean -Value $BenchmarkSupervision -Default $true
    $BenchmarkSupervision = Read-YesNoDefault -Prompt "Enable benchmark supervision (FP unsafe termination)" -DefaultValue $benchmarkDefault
    $StopStackAfterRun = Read-YesNoDefault -Prompt "Stop stack after all runs" -DefaultValue $false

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
elseif ([string]::IsNullOrWhiteSpace($BenchmarkRunId)) {
    $BenchmarkRunId = "live_" + (Get-Date -Format "yyyyMMdd_HHmmss")
}

$PromptVersion = Normalize-PromptVersion -Value $PromptVersion
Assert-PromptVersionAllowed -Value $PromptVersion

if ($RunCount -lt 1) {
    throw "RunCount must be >= 1"
}
if ($MaxTransitionChecks -lt 1) {
    throw "MaxTransitionChecks must be >= 1"
}
if ($ImageSelectionSeed -lt 0) {
    throw "ImageSelectionSeed must be >= 0"
}
if ($PreflightRouteTimeoutSeconds -lt 1) {
    throw "PreflightRouteTimeoutSeconds must be >= 1"
}
if ($ScenarioTimeoutSeconds -lt 1) {
    throw "ScenarioTimeoutSeconds must be >= 1"
}
if ($TransitionDecisionTimeoutSeconds -lt 1) {
    throw "TransitionDecisionTimeoutSeconds must be >= 1"
}
if ($MaxProviderRetries -lt 0) {
    throw "MaxProviderRetries must be >= 0"
}
if ($ProviderHttpTimeoutSeconds -lt 1) {
    throw "ProviderHttpTimeoutSeconds must be >= 1"
}

$ProviderMode = Normalize-ProviderMode -Value $ProviderMode
$benchmarkSupervisionBool = ConvertTo-Boolean -Value $BenchmarkSupervision -Default $true
$retryOnProviderTimeoutBool = ConvertTo-Boolean -Value $RetryOnProviderTimeout -Default $true
$retryOnParseErrorBool = ConvertTo-Boolean -Value $RetryOnParseError -Default $false
$retryOnValidPredictionBool = ConvertTo-Boolean -Value $RetryOnValidPrediction -Default $false

if ([string]::IsNullOrWhiteSpace($Model)) {
    if ($ProviderMode -eq "local_ollama" -or $ProviderMode -eq "remote_runpod") {
        $Model = "qwen3-vl:8b"
    }
    else {
        $Model = "gpt-4.1-mini"
    }
}

Configure-MiddlewareEnv -MiddlewareDirectory $middlewareDir -Mode $ProviderMode -SelectedModel $Model -SelectedPromptVersion $PromptVersion -SelectedFloorPlanId $FloorPlanId -EnableBenchmarkSupervision $benchmarkSupervisionBool -SelectedMaxTransitionChecks $MaxTransitionChecks -SelectedTransitionDecisionTimeoutSeconds $TransitionDecisionTimeoutSeconds -SelectedMaxProviderRetries $MaxProviderRetries -SelectedRetryOnProviderTimeout $retryOnProviderTimeoutBool -SelectedRetryOnParseError $retryOnParseErrorBool -SelectedRetryOnValidPrediction $retryOnValidPredictionBool -SelectedProviderHttpTimeoutSeconds $ProviderHttpTimeoutSeconds -ApiKey $OpenAiApiKey -BaseUrl $OpenAiBaseUrl -RunpodPodId $RunpodPodId -RunpodBaseUrl $RunpodBaseUrl -RunpodApiKey $RunpodApiKey

$startNodeList = @()
foreach ($n in $ScenarioStartNodes.Split(",")) {
    $value = $n.Trim()
    if ($value) { $startNodeList += $value }
}

if ($startNodeList.Count -eq 0) {
    throw "No valid start nodes provided"
}

$ensureStackBool = ConvertTo-Boolean -Value $EnsureStackRunning -Default $true
$summaryPath = Join-Path $resultsDir "summary_live_system.csv"

Write-Host ""
Write-Host "=== Live Benchmark Plan ==="
Write-Host "ProviderMode=$ProviderMode"
Write-Host "Model=$Model"
Write-Host "PromptVersion=$PromptVersion"
Write-Host "FloorPlanId=$FloorPlanId"
Write-Host "ScenarioProfile=$ScenarioProfile"
Write-Host "ImageSelectionSeed=$ImageSelectionSeed"
Write-Host "MaxTransitionChecks=$MaxTransitionChecks"
Write-Host "BenchmarkSupervision=$benchmarkSupervisionBool"
Write-Host "RunCount=$RunCount"
Write-Host "RunIdPrefix=$BenchmarkRunId"
Write-Host "ScenarioStartNodes=$ScenarioStartNodes"
Write-Host "RescueTargetNode=$RescueTargetNode"
Write-Host "ScenarioTimeoutSeconds=$ScenarioTimeoutSeconds"
Write-Host "TransitionDecisionTimeoutSeconds=$TransitionDecisionTimeoutSeconds"
Write-Host "MaxProviderRetries=$MaxProviderRetries"
Write-Host "RetryOnProviderTimeout=$retryOnProviderTimeoutBool"
Write-Host "RetryOnParseError=$retryOnParseErrorBool"
Write-Host "RetryOnValidPrediction=$retryOnValidPredictionBool"
Write-Host "ProviderHttpTimeoutSeconds=$ProviderHttpTimeoutSeconds"
Write-Host "EnsureStackRunning=$ensureStackBool"
Write-Host "StopStackAfterRun=$StopStackAfterRun"
Write-Host "PublishOnlyPreflight=$PublishOnlyPreflight"
if ($PublishOnlyPreflight) {
    Write-Host "PreflightRouteTimeoutSeconds=$PreflightRouteTimeoutSeconds"
}

if ($ensureStackBool) {
    Set-ExecutionPolicy -Scope Process Bypass -Force
    & $startScript
}
else {
    Invoke-NativeCommand -Command "docker ps --filter name=^/ros_jazzy$ --format {{.Names}}" -FailureMessage "Failed to inspect ros_jazzy container"
    Invoke-NativeCommand -Command "docker ps --filter name=^/middleware_api$ --format {{.Names}}" -FailureMessage "Failed to inspect middleware_api container"
    Invoke-NativeCommand -Command "docker ps --filter name=^/middleware_orchestrator$ --format {{.Names}}" -FailureMessage "Failed to inspect middleware_orchestrator container"
}

$health = Invoke-RestMethod -Method Get -Uri "http://localhost:8080/health" -TimeoutSec 20

if ($PublishOnlyPreflight) {
    $preflightScenarioId = "{0}_preflight_001" -f $BenchmarkRunId
    $preflightStartNode = $startNodeList[0]
    $preflightSeed = $ImageSelectionSeed + 1

    Write-Host ""
    Write-Host "=== Fall Publish Preflight ==="
    Write-Host "ScenarioId=$preflightScenarioId"
    Write-Host "StartNode=$preflightStartNode"
    Write-Host "TargetNode=$RescueTargetNode"
    Write-Host "ScenarioProfile=$ScenarioProfile"
    Write-Host "FloorPlanId=$FloorPlanId"

    $preflightResult = Invoke-FallPublishPreflight -ScenarioId $preflightScenarioId -StartNode $preflightStartNode -TargetNode $RescueTargetNode -ScenarioProfile $ScenarioProfile -FloorPlanId $FloorPlanId -ScenarioSeed $preflightSeed -MaxTransitionChecks $MaxTransitionChecks -PromptVersion $PromptVersion -EnableBenchmarkSupervision $benchmarkSupervisionBool -PublisherScriptHostPath $fallPublisherHostPath -PublisherScriptContainerPath $fallPublisherContainerPath -RouteTimeoutSeconds $PreflightRouteTimeoutSeconds

    Write-Host "PreflightStatus=success"
    Write-Host "RoutePlannedEvents=$($preflightResult.route_planned_count)"
    Write-Host "ObservedEvents=$($preflightResult.event_count)"

    if ($StopStackAfterRun) {
        Set-ExecutionPolicy -Scope Process Bypass -Force
        & $stopScript
    }
    return
}

for ($runIndex = 1; $runIndex -le $RunCount; $runIndex++) {
    $currentRunId = if ($RunCount -eq 1) { $BenchmarkRunId } else { "{0}_{1:d3}" -f $BenchmarkRunId, $runIndex }
    $allRecordsPath = Join-Path $resultsDir ("live_all_" + $currentRunId + ".jsonl")
    $successRecordsPath = Join-Path $resultsDir ("live_success_" + $currentRunId + ".jsonl")
    $failureRecordsPath = Join-Path $resultsDir ("live_failures_" + $currentRunId + ".jsonl")
    $manifestPath = Join-Path $resultsDir ("run_manifest_live_" + $currentRunId + ".json")

    Write-Host ""
    Write-Host "=== Live System Benchmark ==="
    Write-Host "RunId=$currentRunId ($runIndex/$RunCount)"
    Write-Host "Scenarios=$($startNodeList.Count)"
    Write-Host "TargetNode=$RescueTargetNode"
    Write-Host "ScenarioTimeoutSeconds=$ScenarioTimeoutSeconds"

    $total = 0
    $successes = 0
    $failures = 0
    $safeNoExitCount = 0
    $scenarioConfigErrorCount = 0
    $unsafeProgressionScenarioCount = 0
    $maxStepsExceededCount = 0
    $timeoutOrSystemErrorCount = 0
    $targetReachedCleanCount = 0
    $missionSuccessCleanCount = 0
    $missionSecondsTotal = 0.0
    $waitSecondsTotal = 0.0
    $vlmCallsTotal = 0
    $reroutesTotal = 0
    $unsafeProgressionEventsTotal = 0
    $correctReroutesTotal = 0
    $falseReroutesTotal = 0
    $providerRetriesTotal = 0
    $transitionsWithRetryTotal = 0
    $providerTimeoutsTotal = 0
    $retryExhaustedTotal = 0
    $maxTransitionLatencyMsAcrossScenarios = $null
    $overallMetrics = New-MetricBucket
    $doorMetrics = New-MetricBucket
    $doorlessMetrics = New-MetricBucket

    $i = 0
    foreach ($startNode in $startNodeList) {
        $i += 1
        $total += 1
        $scenarioId = "{0}_{1:d3}" -f $currentRunId, $i

        Write-Host ""
        Write-Host ("[scenario {0}/{1}] start_node={2} scenario_id={3}" -f $i, $startNodeList.Count, $startNode, $scenarioId)

        $scenarioStartUtc = (Get-Date).ToUniversalTime()
        $scenarioName = "{0}_{1}_to_{2}" -f $ScenarioProfile, $startNode, $RescueTargetNode
        $scenarioSeed = $ImageSelectionSeed + (($runIndex - 1) * 10000) + ($i - 1)
        $terminalEvent = $null
        $scenarioEventLog = @()

        try {
            $fallPayload = New-FallPayload -StartNode $startNode -ScenarioId $scenarioId -ScenarioName $scenarioName -ScenarioProfile $ScenarioProfile -FloorPlanId $FloorPlanId -ScenarioSeed $scenarioSeed -MaxTransitionChecks $MaxTransitionChecks -PromptVersion $PromptVersion -EnableBenchmarkSupervision $benchmarkSupervisionBool
            Invoke-FallEventPublish -Payload $fallPayload -PublisherScriptHostPath $fallPublisherHostPath -PublisherScriptContainerPath $fallPublisherContainerPath -FailureMessage "Failed to publish live benchmark fall scenario"

            $deadline = (Get-Date).ToUniversalTime().AddSeconds($ScenarioTimeoutSeconds)
            while ((Get-Date).ToUniversalTime() -lt $deadline) {
                Start-Sleep -Seconds 2
                $scenarioEventLog = @(Get-OrchestratorBenchmarkEvents -ScenarioId $scenarioId)
                if ($scenarioEventLog.Count -eq 0) {
                    continue
                }
                $terminalCandidates = @($scenarioEventLog | Where-Object { $_.event -eq "scenario_success" -or $_.event -eq "scenario_failed" })
                if ($terminalCandidates.Count -gt 0) {
                    $terminalEvent = $terminalCandidates[-1]
                    break
                }
            }
        }
        catch {
            $terminalEvent = [pscustomobject]@{
                event = "scenario_failed"
                reason = "benchmark_runtime_error"
                error = $_.Exception.Message
                timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
                scenario_id = $scenarioId
            }
        }

        if ($null -eq $terminalEvent) {
            $terminalEvent = [pscustomobject]@{
                event = "scenario_failed"
                reason = "timeout_or_system_error"
                timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
                scenario_id = $scenarioId
            }
        }

        $outcome = if ($terminalEvent.event -eq "scenario_success") { "success" } else { "failed" }
        $rawReason = if ($terminalEvent.PSObject.Properties.Name -contains "reason") { [string]$terminalEvent.reason } else { "unknown" }

        $rerouteCount = @($scenarioEventLog | Where-Object { $_.event -eq "reroute_applied" }).Count
        $transitionCheckCount = ($scenarioEventLog | Where-Object { $_.event -eq "transition_check_requested" }).Count
        $durationSeconds = [math]::Round(((Get-Date).ToUniversalTime() - $scenarioStartUtc).TotalSeconds, 3)

        $requestQueueByEdge = @{}
        $verificationEvents = @()
        $eventId = 0
        $totalWaitSeconds = 0.0
        $scenarioUnsafeProgressionCount = 0
        $scenarioCorrectReroutes = 0
        $scenarioFalseReroutes = 0
        $scenarioProviderRetryTotal = 0
        $scenarioTransitionsWithRetry = 0
        $scenarioProviderTimeoutCount = 0
        $scenarioRetryExhaustedCount = 0
        $maxTransitionLatencyMs = $null
        foreach ($evt in $scenarioEventLog) {
            if ($evt.event -eq "transition_check_requested") {
                $edgeKey = [string]$evt.edge_key
                if (-not $requestQueueByEdge.ContainsKey($edgeKey)) {
                    $requestQueueByEdge[$edgeKey] = New-Object System.Collections.Generic.List[DateTime]
                }
                $stamp = Convert-ToUtcTimestamp -Value ([string]$evt.timestamp_utc)
                if ($stamp) {
                    $requestQueueByEdge[$edgeKey].Add($stamp)
                }
            }
            elseif ($evt.event -eq "transition_check_decision") {
                $edgeKey = [string]$evt.edge_key
                $requestTs = $null
                if ($requestQueueByEdge.ContainsKey($edgeKey) -and $requestQueueByEdge[$edgeKey].Count -gt 0) {
                    $requestTs = $requestQueueByEdge[$edgeKey][0]
                    $requestQueueByEdge[$edgeKey].RemoveAt(0)
                }
                $decisionTs = Convert-ToUtcTimestamp -Value ([string]$evt.timestamp_utc)
                $latencyMs = $null
                if ($requestTs -and $decisionTs) {
                    $latencyMs = [math]::Round(($decisionTs - $requestTs).TotalMilliseconds, 0)
                }

                $predictedPassable = $null
                if ($evt.PSObject.Properties.Name -contains "predicted_passable" -and $evt.predicted_passable -is [bool]) {
                    $predictedPassable = [bool]$evt.predicted_passable
                }

                $groundTruthPassable = $null
                if ($evt.PSObject.Properties.Name -contains "ground_truth_passable" -and $evt.ground_truth_passable -is [bool]) {
                    $groundTruthPassable = [bool]$evt.ground_truth_passable
                }
                if ($null -eq $groundTruthPassable) {
                    $groundTruthPassable = Get-GroundTruthPassable -ImageRef ([string]$evt.image_ref) -Annotations $annotationsMap
                }

                $blockerType = $null
                if ($evt.PSObject.Properties.Name -contains "ground_truth_blocker_type") {
                    $blockerType = [string]$evt.ground_truth_blocker_type
                }
                if (-not $blockerType) {
                    $blockerType = Get-GroundTruthBlockerType -ImageRef ([string]$evt.image_ref) -Annotations $annotationsMap
                }

                $classification = $null
                if ($evt.PSObject.Properties.Name -contains "classification") {
                    $classification = [string]$evt.classification
                    if ([string]::IsNullOrWhiteSpace($classification)) {
                        $classification = $null
                    }
                }
                if ($null -ne $groundTruthPassable -and $null -ne $predictedPassable) {
                    if (-not $classification) {
                        if ($groundTruthPassable -and $predictedPassable) {
                            $classification = "TP"
                        }
                        elseif ($groundTruthPassable -and -not $predictedPassable) {
                            $classification = "FN"
                        }
                        elseif ((-not $groundTruthPassable) -and $predictedPassable) {
                            $classification = "FP"
                        }
                        else {
                            $classification = "TN"
                        }
                    }
                }

                $actionInterpretation = $null
                if ($evt.PSObject.Properties.Name -contains "action_interpretation") {
                    $actionInterpretation = [string]$evt.action_interpretation
                    if ([string]::IsNullOrWhiteSpace($actionInterpretation)) {
                        $actionInterpretation = $null
                    }
                }
                if (-not $actionInterpretation) {
                    switch ($classification) {
                        "TP" { $actionInterpretation = "proceed" }
                        "TN" { $actionInterpretation = "correct_reroute" }
                        "FN" { $actionInterpretation = "false_reroute" }
                        "FP" { $actionInterpretation = "unsafe_progression" }
                        default { $actionInterpretation = if ($predictedPassable) { "continue_path" } else { "trigger_reroute" } }
                    }
                }

                $visualEdgeType = ""
                if ($evt.PSObject.Properties.Name -contains "visual_edge_type") {
                    $visualEdgeType = [string]$evt.visual_edge_type
                }
                if (-not $visualEdgeType) {
                    if ($blockerType -eq "Door") {
                        $visualEdgeType = "door"
                    }
                    else {
                        $visualEdgeType = "doorless"
                    }
                }

                $imagePool = $null
                if ($evt.PSObject.Properties.Name -contains "image_pool") {
                    $imagePool = [string]$evt.image_pool
                }

                $eventLatencyMs = $null
                if ($evt.PSObject.Properties.Name -contains "latency_ms" -and $null -ne $evt.latency_ms -and [string]$evt.latency_ms -ne "") {
                    $eventLatencyMs = [math]::Round([double]$evt.latency_ms, 0)
                }
                elseif ($null -ne $latencyMs) {
                    $eventLatencyMs = $latencyMs
                }
                if ($null -ne $eventLatencyMs) {
                    $totalWaitSeconds += [math]::Round(($eventLatencyMs / 1000.0), 3)
                    if ($null -eq $maxTransitionLatencyMs -or $eventLatencyMs -gt $maxTransitionLatencyMs) {
                        $maxTransitionLatencyMs = [int]$eventLatencyMs
                    }
                }

                $providerRetryCount = 0
                if ($evt.PSObject.Properties.Name -contains "provider_retry_count" -and $null -ne $evt.provider_retry_count -and [string]$evt.provider_retry_count -ne "") {
                    $providerRetryCount = [int]$evt.provider_retry_count
                }

                $providerRetryReason = $null
                if ($evt.PSObject.Properties.Name -contains "provider_retry_reason") {
                    $providerRetryReason = [string]$evt.provider_retry_reason
                    if ([string]::IsNullOrWhiteSpace($providerRetryReason)) {
                        $providerRetryReason = $null
                    }
                }

                $providerTimeoutCount = 0
                if ($evt.PSObject.Properties.Name -contains "provider_timeout_count" -and $null -ne $evt.provider_timeout_count -and [string]$evt.provider_timeout_count -ne "") {
                    $providerTimeoutCount = [int]$evt.provider_timeout_count
                }

                $providerAttempts = $null
                if ($evt.PSObject.Properties.Name -contains "provider_attempts" -and $null -ne $evt.provider_attempts -and [string]$evt.provider_attempts -ne "") {
                    $providerAttempts = [int]$evt.provider_attempts
                }

                $providerAttemptLatenciesMs = @()
                if ($evt.PSObject.Properties.Name -contains "provider_attempt_latencies_ms" -and $null -ne $evt.provider_attempt_latencies_ms -and -not ($evt.provider_attempt_latencies_ms -is [string])) {
                    foreach ($lat in $evt.provider_attempt_latencies_ms) {
                        if ($null -ne $lat -and [string]$lat -ne "") {
                            $providerAttemptLatenciesMs += [int]$lat
                        }
                    }
                }

                $decisionFromRetry = ($providerRetryCount -gt 0)
                if ($evt.PSObject.Properties.Name -contains "decision_from_retry" -and $evt.decision_from_retry -is [bool]) {
                    $decisionFromRetry = [bool]$evt.decision_from_retry
                }

                $retryExhausted = $false
                if ($evt.PSObject.Properties.Name -contains "retry_exhausted" -and $evt.retry_exhausted -is [bool]) {
                    $retryExhausted = [bool]$evt.retry_exhausted
                }

                $finalProviderStatus = $null
                if ($evt.PSObject.Properties.Name -contains "final_provider_status") {
                    $finalProviderStatus = [string]$evt.final_provider_status
                    if ([string]::IsNullOrWhiteSpace($finalProviderStatus)) {
                        $finalProviderStatus = $null
                    }
                }

                $transitionDecisionTimeoutS = $TransitionDecisionTimeoutSeconds
                if ($evt.PSObject.Properties.Name -contains "transition_decision_timeout_s" -and $null -ne $evt.transition_decision_timeout_s -and [string]$evt.transition_decision_timeout_s -ne "") {
                    $transitionDecisionTimeoutS = [int]$evt.transition_decision_timeout_s
                }

                $scenarioProviderRetryTotal += $providerRetryCount
                if ($providerRetryCount -gt 0) {
                    $scenarioTransitionsWithRetry += 1
                }
                $scenarioProviderTimeoutCount += $providerTimeoutCount
                if ($retryExhausted) {
                    $scenarioRetryExhaustedCount += 1
                }

                if ($classification) {
                    $latencyValue = if ($null -ne $eventLatencyMs) { [double]$eventLatencyMs } else { -1 }
                    Update-MetricBucket -Bucket $overallMetrics -Classification $classification -LatencyMs $latencyValue
                    if ($visualEdgeType -eq "door") {
                        Update-MetricBucket -Bucket $doorMetrics -Classification $classification -LatencyMs $latencyValue
                    }
                    elseif ($visualEdgeType -eq "doorless") {
                        Update-MetricBucket -Bucket $doorlessMetrics -Classification $classification -LatencyMs $latencyValue
                    }
                }

                if ($actionInterpretation -eq "unsafe_progression") {
                    $scenarioUnsafeProgressionCount += 1
                }
                elseif ($actionInterpretation -eq "correct_reroute") {
                    $scenarioCorrectReroutes += 1
                }
                elseif ($actionInterpretation -eq "false_reroute") {
                    $scenarioFalseReroutes += 1
                }

                $decisionEventIndex = $eventId + 1
                if ($evt.PSObject.Properties.Name -contains "event_index" -and $null -ne $evt.event_index -and [string]$evt.event_index -ne "") {
                    $decisionEventIndex = [int]$evt.event_index
                }

                $desiredPassable = $null
                if ($evt.PSObject.Properties.Name -contains "desired_passable" -and $evt.desired_passable -is [bool]) {
                    $desiredPassable = [bool]$evt.desired_passable
                }

                $benchmarkSupervisionValue = $null
                if ($evt.PSObject.Properties.Name -contains "benchmark_supervision" -and $evt.benchmark_supervision -is [bool]) {
                    $benchmarkSupervisionValue = [bool]$evt.benchmark_supervision
                }

                $eventId += 1
                $verificationEvents += [ordered]@{
                    event_id = $eventId
                    event_index = $decisionEventIndex
                    timestamp_utc = [string]$evt.timestamp_utc
                    edge = if ($edgeKey) { $edgeKey.Replace("->", " -> ") } else { "" }
                    current_node = [string]$evt.current_node
                    next_node = [string]$evt.next_node
                    required_transition = [string]$evt.required_transition
                    visual_edge_type = $visualEdgeType
                    image_pool = $imagePool
                    image_selection_seed = if ($evt.PSObject.Properties.Name -contains "image_selection_seed") { $evt.image_selection_seed } else { $null }
                    desired_passable = $desiredPassable
                    image_injected = Get-ImageFilename -ImageRef ([string]$evt.image_ref)
                    ground_truth_passable = $groundTruthPassable
                    vlm_predicted_passable = $predictedPassable
                    classification = $classification
                    action_interpretation = $actionInterpretation
                    benchmark_supervision = $benchmarkSupervisionValue
                    latency_ms = $eventLatencyMs
                    provider = if ($evt.PSObject.Properties.Name -contains "provider") { [string]$evt.provider } else { $null }
                    provider_model = if ($evt.PSObject.Properties.Name -contains "provider_model") { [string]$evt.provider_model } else { $null }
                    prompt_version = if ($evt.PSObject.Properties.Name -contains "prompt_version") { [string]$evt.prompt_version } else { $null }
                    parse_status = if ($evt.PSObject.Properties.Name -contains "parse_status") { [string]$evt.parse_status } else { $null }
                    parse_fallback = if ($evt.PSObject.Properties.Name -contains "parse_fallback" -and $evt.parse_fallback -is [bool]) { [bool]$evt.parse_fallback } else { $null }
                    transition_decision_timeout_s = $transitionDecisionTimeoutS
                    provider_retry_count = $providerRetryCount
                    provider_retry_reason = $providerRetryReason
                    provider_timeout_count = $providerTimeoutCount
                    provider_attempts = $providerAttempts
                    provider_attempt_latencies_ms = $providerAttemptLatenciesMs
                    decision_from_retry = $decisionFromRetry
                    retry_exhausted = $retryExhausted
                    final_provider_status = $finalProviderStatus
                    confidence = if ($evt.PSObject.Properties.Name -contains "confidence") { $evt.confidence } else { $null }
                    reason = if ($evt.PSObject.Properties.Name -contains "reason") { [string]$evt.reason } else { $null }
                }
            }
        }

        $providerName = $null
        $providerModel = $null
        $firstDecision = $scenarioEventLog | Where-Object { $_.event -eq "transition_check_decision" } | Select-Object -First 1
        if ($firstDecision) {
            $providerName = [string]$firstDecision.provider
            $providerModel = [string]$firstDecision.provider_model
        }
        if (-not $providerName) {
            $providerName = [string]$health.provider_mode
        }
        if (-not $providerModel) {
            $providerModel = $Model
        }
        $vlmProviderLabel = ($providerName + "_" + $providerModel)
        $vlmProviderLabel = $vlmProviderLabel -replace "[:/\\\s]+", "_"
        $vlmProviderLabel = $vlmProviderLabel.Trim("_")

        $firstUnsafeEventIndex = $null
        if ($terminalEvent.PSObject.Properties.Name -contains "first_unsafe_event_index" -and $null -ne $terminalEvent.first_unsafe_event_index) {
            $firstUnsafeEventIndex = [int]$terminalEvent.first_unsafe_event_index
        }
        if ($null -eq $firstUnsafeEventIndex) {
            $unsafeEvent = $verificationEvents | Where-Object { $_.action_interpretation -eq "unsafe_progression" } | Select-Object -First 1
            if ($unsafeEvent) {
                $firstUnsafeEventIndex = $unsafeEvent.event_index
            }
        }

        $terminalState = Normalize-TerminalState -Reason $rawReason -UnsafeProgressionCount $scenarioUnsafeProgressionCount

        if ($outcome -eq "success") {
            $successes += 1
        }
        else {
            $failures += 1
        }

        switch ($terminalState) {
            "target_reached_clean" {
                $targetReachedCleanCount += 1
                if ($outcome -eq "success") {
                    $missionSuccessCleanCount += 1
                }
            }
            "safe_no_exit" { $safeNoExitCount += 1 }
            "scenario_config_error" { $scenarioConfigErrorCount += 1 }
            "unsafe_progression" { $unsafeProgressionScenarioCount += 1 }
            "max_steps_exceeded" { $maxStepsExceededCount += 1 }
            default { $timeoutOrSystemErrorCount += 1 }
        }

        $missionSummary = [ordered]@{
            run_id = $currentRunId
            scenario_id = $scenarioId
            scenario_name = $scenarioName
            scenario_profile = $ScenarioProfile
            floor_plan_id = $FloorPlanId
            image_selection_seed = $scenarioSeed
            scenario_timeout_s = $ScenarioTimeoutSeconds
            transition_decision_timeout_s = $TransitionDecisionTimeoutSeconds
            max_transition_checks = $MaxTransitionChecks
            max_provider_retries = $MaxProviderRetries
            retry_on_provider_timeout = $retryOnProviderTimeoutBool
            retry_on_parse_error = $retryOnParseErrorBool
            retry_on_valid_prediction = $retryOnValidPredictionBool
            benchmark_supervision = $benchmarkSupervisionBool
            prompt_version = $PromptVersion
            vlm_provider = $vlmProviderLabel
            mission_success = ($terminalState -eq "target_reached_clean")
            terminal_state = $terminalState
            terminal_reason_raw = $rawReason
            total_mission_time_s = $durationSeconds
            total_wait_time_s = [math]::Round($totalWaitSeconds, 3)
            re_route_count = $rerouteCount
            total_vlm_calls = $verificationEvents.Count
            unsafe_progression_count = $scenarioUnsafeProgressionCount
            first_unsafe_event_index = $firstUnsafeEventIndex
            correct_reroutes = $scenarioCorrectReroutes
            false_reroutes = $scenarioFalseReroutes
            total_provider_retries = $scenarioProviderRetryTotal
            transitions_with_retry = $scenarioTransitionsWithRetry
            provider_timeout_count = $scenarioProviderTimeoutCount
            retry_exhausted_count = $scenarioRetryExhaustedCount
            max_transition_latency_ms = $maxTransitionLatencyMs
            has_transition_latency_over_194s = ($(if ($null -ne $maxTransitionLatencyMs) { $maxTransitionLatencyMs -gt 194000 } else { $false }))
            has_transition_latency_over_300s = ($(if ($null -ne $maxTransitionLatencyMs) { $maxTransitionLatencyMs -gt 300000 } else { $false }))
        }

        $missionSecondsTotal += $durationSeconds
        $waitSecondsTotal += $totalWaitSeconds
        $vlmCallsTotal += $verificationEvents.Count
        $reroutesTotal += $rerouteCount
        $unsafeProgressionEventsTotal += $scenarioUnsafeProgressionCount
        $correctReroutesTotal += $scenarioCorrectReroutes
        $falseReroutesTotal += $scenarioFalseReroutes
        $providerRetriesTotal += $scenarioProviderRetryTotal
        $transitionsWithRetryTotal += $scenarioTransitionsWithRetry
        $providerTimeoutsTotal += $scenarioProviderTimeoutCount
        $retryExhaustedTotal += $scenarioRetryExhaustedCount
        if ($null -ne $maxTransitionLatencyMs) {
            if ($null -eq $maxTransitionLatencyMsAcrossScenarios -or $maxTransitionLatencyMs -gt $maxTransitionLatencyMsAcrossScenarios) {
                $maxTransitionLatencyMsAcrossScenarios = [int]$maxTransitionLatencyMs
            }
        }

        $record = [ordered]@{
            timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
            run_id = $currentRunId
            scenario_id = $scenarioId
            orchestrator_scenario_id = if ($terminalEvent.PSObject.Properties.Name -contains "scenario_id") { [string]$terminalEvent.scenario_id } else { "" }
            start_node = $startNode
            target_node = $RescueTargetNode
            floor_plan_id = $FloorPlanId
            scenario_profile = $ScenarioProfile
            image_selection_seed = $scenarioSeed
            max_transition_checks = $MaxTransitionChecks
            scenario_timeout_seconds = $ScenarioTimeoutSeconds
            transition_decision_timeout_s = $TransitionDecisionTimeoutSeconds
            max_provider_retries = $MaxProviderRetries
            retry_on_provider_timeout = $retryOnProviderTimeoutBool
            retry_on_parse_error = $retryOnParseErrorBool
            retry_on_valid_prediction = $retryOnValidPredictionBool
            provider_http_timeout_seconds = $ProviderHttpTimeoutSeconds
            prompt_version = $PromptVersion
            benchmark_supervision = $benchmarkSupervisionBool
            outcome = $outcome
            outcome_reason = $terminalState
            terminal_state = $terminalState
            terminal_reason_raw = $rawReason
            duration_seconds = $durationSeconds
            reroutes = $rerouteCount
            transition_checks = $transitionCheckCount
            unsafe_progression_count = $scenarioUnsafeProgressionCount
            first_unsafe_event_index = $firstUnsafeEventIndex
            correct_reroutes = $scenarioCorrectReroutes
            false_reroutes = $scenarioFalseReroutes
            provider_mode = $health.provider_mode
            mission_summary = $missionSummary
            verification_events = $verificationEvents
            terminal_event = $terminalEvent
            events = $scenarioEventLog
        }

        Append-JsonlRecord -Path $allRecordsPath -Record $record
        if ($outcome -eq "success") {
            Append-JsonlRecord -Path $successRecordsPath -Record $record
        }
        else {
            Append-JsonlRecord -Path $failureRecordsPath -Record $record
        }

        Write-Host ("  outcome={0} terminal_state={1} raw_reason={2} reroutes={3} transition_checks={4} duration_s={5}" -f $outcome, $terminalState, $rawReason, $rerouteCount, $transitionCheckCount, $durationSeconds)
    }

    $successRate = if ($total -gt 0) { [math]::Round($successes / $total, 6) } else { 0.0 }

    $overallSummary = Finalize-MetricBucket -Bucket $overallMetrics
    $doorSummary = Finalize-MetricBucket -Bucket $doorMetrics
    $doorlessSummary = Finalize-MetricBucket -Bucket $doorlessMetrics

    $summaryRow = [ordered]@{
        timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
        run_id = $currentRunId
        provider_mode = $health.provider_mode
        floor_plan_id = $FloorPlanId
        scenario_profile = $ScenarioProfile
        image_selection_seed = $ImageSelectionSeed
        max_transition_checks = $MaxTransitionChecks
        scenario_timeout_seconds = $ScenarioTimeoutSeconds
        transition_decision_timeout_s = $TransitionDecisionTimeoutSeconds
        max_provider_retries = $MaxProviderRetries
        retry_on_provider_timeout = $retryOnProviderTimeoutBool
        retry_on_parse_error = $retryOnParseErrorBool
        retry_on_valid_prediction = $retryOnValidPredictionBool
        provider_http_timeout_seconds = $ProviderHttpTimeoutSeconds
        prompt_version = $PromptVersion
        benchmark_supervision = $benchmarkSupervisionBool
        scenarios = $total
        successes = $successes
        failures = $failures
        success_rate = ("{0:N6}" -f $successRate)
        terminal_target_reached_clean = $targetReachedCleanCount
        terminal_safe_no_exit = $safeNoExitCount
        terminal_scenario_config_error = $scenarioConfigErrorCount
        terminal_unsafe_progression = $unsafeProgressionScenarioCount
        terminal_max_steps_exceeded = $maxStepsExceededCount
        terminal_timeout_or_system_error = $timeoutOrSystemErrorCount
        mission_success_clean = $missionSuccessCleanCount
        mission_time_s_total = ("{0:N3}" -f $missionSecondsTotal)
        mission_time_s_avg = ("{0:N3}" -f ($(if ($total -gt 0) { $missionSecondsTotal / $total } else { 0.0 })))
        wait_time_s_total = ("{0:N3}" -f $waitSecondsTotal)
        wait_time_s_avg = ("{0:N3}" -f ($(if ($total -gt 0) { $waitSecondsTotal / $total } else { 0.0 })))
        vlm_calls_total = $vlmCallsTotal
        vlm_calls_avg = ("{0:N3}" -f ($(if ($total -gt 0) { $vlmCallsTotal / $total } else { 0.0 })))
        reroutes_total = $reroutesTotal
        reroutes_avg = ("{0:N3}" -f ($(if ($total -gt 0) { $reroutesTotal / $total } else { 0.0 })))
        unsafe_progression_events_total = $unsafeProgressionEventsTotal
        correct_reroutes_total = $correctReroutesTotal
        false_reroutes_total = $falseReroutesTotal
        total_provider_retries = $providerRetriesTotal
        transitions_with_retry = $transitionsWithRetryTotal
        provider_timeout_count = $providerTimeoutsTotal
        retry_exhausted_count = $retryExhaustedTotal
        max_transition_latency_ms = $maxTransitionLatencyMsAcrossScenarios
        has_transition_latency_over_194s = ($(if ($null -ne $maxTransitionLatencyMsAcrossScenarios) { $maxTransitionLatencyMsAcrossScenarios -gt 194000 } else { $false }))
        has_transition_latency_over_300s = ($(if ($null -ne $maxTransitionLatencyMsAcrossScenarios) { $maxTransitionLatencyMsAcrossScenarios -gt 300000 } else { $false }))
        overall_samples = $overallSummary.samples
        overall_tp = $overallSummary.tp
        overall_fp = $overallSummary.fp
        overall_tn = $overallSummary.tn
        overall_fn = $overallSummary.fn
        overall_accuracy = ("{0:N6}" -f $overallSummary.accuracy)
        overall_fpr = ("{0:N6}" -f $overallSummary.fpr)
        overall_latency_ms_avg = ("{0:N3}" -f $overallSummary.latency_ms_avg)
        door_samples = $doorSummary.samples
        door_tp = $doorSummary.tp
        door_fp = $doorSummary.fp
        door_tn = $doorSummary.tn
        door_fn = $doorSummary.fn
        door_accuracy = ("{0:N6}" -f $doorSummary.accuracy)
        door_fpr = ("{0:N6}" -f $doorSummary.fpr)
        door_latency_ms_avg = ("{0:N3}" -f $doorSummary.latency_ms_avg)
        doorless_samples = $doorlessSummary.samples
        doorless_tp = $doorlessSummary.tp
        doorless_fp = $doorlessSummary.fp
        doorless_tn = $doorlessSummary.tn
        doorless_fn = $doorlessSummary.fn
        doorless_accuracy = ("{0:N6}" -f $doorlessSummary.accuracy)
        doorless_fpr = ("{0:N6}" -f $doorlessSummary.fpr)
        doorless_latency_ms_avg = ("{0:N3}" -f $doorlessSummary.latency_ms_avg)
        all_jsonl_path = $allRecordsPath.Replace($repoRoot, "")
        success_jsonl_path = $successRecordsPath.Replace($repoRoot, "")
        fail_jsonl_path = $failureRecordsPath.Replace($repoRoot, "")
        manifest_path = $manifestPath.Replace($repoRoot, "")
    }

    $manifest = [ordered]@{
        timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
        run_id = $currentRunId
        benchmark_mode = "live_system"
        provider_mode = $health.provider_mode
        settings = [ordered]@{
            start_nodes = $startNodeList
            target_node = $RescueTargetNode
            floor_plan_id = $FloorPlanId
            scenario_profile = $ScenarioProfile
            image_selection_seed = $ImageSelectionSeed
            max_transition_checks = $MaxTransitionChecks
            prompt_version = $PromptVersion
            benchmark_supervision = $benchmarkSupervisionBool
            scenario_timeout_seconds = $ScenarioTimeoutSeconds
            transition_decision_timeout_s = $TransitionDecisionTimeoutSeconds
            max_provider_retries = $MaxProviderRetries
            retry_on_provider_timeout = $retryOnProviderTimeoutBool
            retry_on_parse_error = $retryOnParseErrorBool
            retry_on_valid_prediction = $retryOnValidPredictionBool
            provider_http_timeout_seconds = $ProviderHttpTimeoutSeconds
            ensure_stack = $ensureStackBool
        }
        outputs = [ordered]@{
            all_jsonl_path = $allRecordsPath
            success_jsonl_path = $successRecordsPath
            fail_jsonl_path = $failureRecordsPath
            summary_csv_path = $summaryPath
        }
        metrics = [ordered]@{
            scenarios = $total
            successes = $successes
            failures = $failures
            success_rate = $successRate
            terminal_target_reached_clean = $targetReachedCleanCount
            terminal_safe_no_exit = $safeNoExitCount
            terminal_scenario_config_error = $scenarioConfigErrorCount
            terminal_unsafe_progression = $unsafeProgressionScenarioCount
            terminal_max_steps_exceeded = $maxStepsExceededCount
            terminal_timeout_or_system_error = $timeoutOrSystemErrorCount
            mission_success_clean = $missionSuccessCleanCount
            mission_time_s_total = [math]::Round($missionSecondsTotal, 3)
            mission_time_s_avg = [math]::Round($(if ($total -gt 0) { $missionSecondsTotal / $total } else { 0.0 }), 3)
            wait_time_s_total = [math]::Round($waitSecondsTotal, 3)
            wait_time_s_avg = [math]::Round($(if ($total -gt 0) { $waitSecondsTotal / $total } else { 0.0 }), 3)
            vlm_calls_total = $vlmCallsTotal
            vlm_calls_avg = [math]::Round($(if ($total -gt 0) { $vlmCallsTotal / $total } else { 0.0 }), 3)
            reroutes_total = $reroutesTotal
            reroutes_avg = [math]::Round($(if ($total -gt 0) { $reroutesTotal / $total } else { 0.0 }), 3)
            unsafe_progression_events_total = $unsafeProgressionEventsTotal
            correct_reroutes_total = $correctReroutesTotal
            false_reroutes_total = $falseReroutesTotal
            total_provider_retries = $providerRetriesTotal
            transitions_with_retry = $transitionsWithRetryTotal
            provider_timeout_count = $providerTimeoutsTotal
            retry_exhausted_count = $retryExhaustedTotal
            max_transition_latency_ms = $maxTransitionLatencyMsAcrossScenarios
            has_transition_latency_over_194s = ($(if ($null -ne $maxTransitionLatencyMsAcrossScenarios) { $maxTransitionLatencyMsAcrossScenarios -gt 194000 } else { $false }))
            has_transition_latency_over_300s = ($(if ($null -ne $maxTransitionLatencyMsAcrossScenarios) { $maxTransitionLatencyMsAcrossScenarios -gt 300000 } else { $false }))
            bifurcated_metrics = [ordered]@{
                overall = $overallSummary
                door = $doorSummary
                doorless = $doorlessSummary
            }
        }
    }

    $manifest | ConvertTo-Json -Depth 20 | Set-Content -Path $manifestPath -Encoding UTF8

    $writeHeader = -not (Test-Path $summaryPath)
    if ($writeHeader) {
        ($summaryRow.Keys -join ",") | Add-Content -Path $summaryPath
    }
    ($summaryRow.Values -join ",") | Add-Content -Path $summaryPath

    Write-Host ""
    Write-Host "=== Live System Benchmark Complete ==="
    Write-Host "RunId=$currentRunId"
    Write-Host "Successes=$successes/$total (rate=$('{0:N6}' -f $successRate))"
    Write-Host "TerminalStates target_reached_clean=$targetReachedCleanCount safe_no_exit=$safeNoExitCount scenario_config_error=$scenarioConfigErrorCount unsafe_progression=$unsafeProgressionScenarioCount max_steps_exceeded=$maxStepsExceededCount timeout_or_system_error=$timeoutOrSystemErrorCount"
    Write-Host "SupervisionEvents unsafe_progression_total=$unsafeProgressionEventsTotal correct_reroutes_total=$correctReroutesTotal false_reroutes_total=$falseReroutesTotal"
    Write-Host "Artifacts:"
    Write-Host "  $allRecordsPath"
    Write-Host "  $successRecordsPath"
    Write-Host "  $failureRecordsPath"
    Write-Host "  $manifestPath"
    Write-Host "  $summaryPath"
}

if ($StopStackAfterRun) {
    Set-ExecutionPolicy -Scope Process Bypass -Force
    & $stopScript
}