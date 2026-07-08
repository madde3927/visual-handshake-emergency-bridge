$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $false

$repoRoot = Split-Path -Path $PSScriptRoot -Parent
$haDir = Join-Path $repoRoot "home_assistant"
$rosDir = Join-Path $repoRoot "ros_workspace"
$middlewareDir = Join-Path $repoRoot "middleware"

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

Write-Host "[1/6] Starting Home Assistant container..."
Set-Location $haDir
Invoke-NativeCommand -Command "docker compose up -d" -FailureMessage "Failed to start Home Assistant stack"
Invoke-NativeCommand -Command "docker compose restart homeassistant" -FailureMessage "Failed to restart homeassistant service"

Write-Host "[2/6] Ensuring ROS .env exists..."
$rosEnv = Join-Path $rosDir ".env"
$rosEnvExample = Join-Path $rosDir ".env.example"
if (-not (Test-Path $rosEnv)) {
    Copy-Item $rosEnvExample $rosEnv
    Write-Host "Created ros_workspace/.env from .env.example"
}

Write-Host "[3/6] Starting ROS container..."
Set-Location $rosDir
Invoke-NativeCommand -Command "docker compose up -d" -FailureMessage "Failed to start ROS stack"

Write-Host "[4/6] Building ROS workspace..."
Invoke-NativeCommand -Command 'docker exec ros_jazzy bash -lc "source /opt/ros/jazzy/setup.bash && cd /workspaces/ros_workspace && colcon build"' -FailureMessage "Failed to build ROS workspace"

Write-Host "[5/6] Starting middleware stack..."
Set-Location $middlewareDir
Invoke-NativeCommand -Command "docker compose up -d --build middleware_api middleware_orchestrator" -FailureMessage "Failed to start middleware services"

Write-Host "[5.1/6] Waiting for middleware API health..."
$healthy = $false
for ($i = 0; $i -lt 30; $i++) {
    if (($i % 5) -eq 0) {
        Write-Host "[wait] middleware health check attempt $($i + 1)/30"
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
    throw "middleware API did not become healthy on http://localhost:8080/health"
}

Write-Host "[run] Launching demo node (detached): sim_robot_node..."
try {
    Invoke-NativeCommand -Command 'docker exec ros_jazzy bash -lc "pkill -f ''ros2 run emergency_bridge sim_robot_node|sim_robot_node'' || true"' -FailureMessage "Failed to stop existing ROS demo nodes"
}
catch {
    Write-Host "Warning: non-fatal cleanup failure while stopping existing ROS demo nodes. Continuing..."
}
Invoke-NativeCommand -Command 'docker exec ros_jazzy bash -lc "source /opt/ros/jazzy/setup.bash && source /workspaces/ros_workspace/install/setup.bash && nohup ros2 run emergency_bridge sim_robot_node >/tmp/sim_robot_node.log 2>&1 &"' -FailureMessage "Failed to launch sim_robot_node"

Write-Host ""
Write-Host "Stack is up (Home Assistant + ROS + middleware)."
Write-Host "Run batch benchmark: .\scripts\dataset_benchmark_run.ps1"
Write-Host "Run live benchmark: .\scripts\live_benchmark_run.ps1"
Write-Host "Optional status: .\scripts\stack_status.ps1"
Write-Host "Watch ROS robot logs: docker exec ros_jazzy bash -lc 'tail -f /tmp/sim_robot_node.log'"
Write-Host "Watch middleware orchestrator logs: docker logs -f middleware_orchestrator"