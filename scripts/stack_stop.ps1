$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $false

$repoRoot = Split-Path -Path $PSScriptRoot -Parent
$haDir = Join-Path $repoRoot "home_assistant"
$rosDir = Join-Path $repoRoot "ros_workspace"
$middlewareDir = Join-Path $repoRoot "middleware"

if (Test-Path (Join-Path $middlewareDir "docker-compose.yml")) {
    Write-Host "Stopping middleware container(s)..."
    Set-Location $middlewareDir
    docker compose down | Out-Host
}

Write-Host "Stopping ROS demo processes..."
$rosExists = docker ps -a --filter "name=^/ros_jazzy$" --format "{{.Names}}"
if ($rosExists -eq "ros_jazzy") {
    docker exec ros_jazzy bash -lc "pkill -f 'ros2 run emergency_bridge sim_robot_node|sim_robot_node' || true" | Out-Host
}
else {
    Write-Host "ros_jazzy container not present; skipping process stop."
}

Write-Host "Stopping ROS container..."
Set-Location $rosDir
docker compose down | Out-Host

Write-Host "Stopping Home Assistant container..."
Set-Location $haDir
docker compose down | Out-Host

Write-Host "Stack stopped (Home Assistant + ROS + middleware)."