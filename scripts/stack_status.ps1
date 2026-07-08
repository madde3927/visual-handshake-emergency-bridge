$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Path $PSScriptRoot -Parent
$middlewareDir = Join-Path $repoRoot "middleware"

Write-Host "=== Stack Status ==="
Write-Host "Repository: $repoRoot"
Write-Host "Mode: Home Assistant + ROS + middleware (middleware-first default, image-based deps)"
Write-Host ""

Write-Host "[1/4] Container status"
docker ps --filter "name=homeassistant" --filter "name=ros_jazzy" --filter "name=middleware_api" --filter "name=middleware_orchestrator" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}" | Out-Host

Write-Host ""
Write-Host "[2/4] ROS process status"
docker exec ros_jazzy bash -lc "ps -ef | grep -E 'ros2 run emergency_bridge (sim_robot_node)' | grep -v grep || true" | Out-Host

Write-Host ""
Write-Host "[3/4] Middleware health"
if (Test-Path (Join-Path $middlewareDir "docker-compose.yml")) {
    docker exec middleware_api python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8080/health', timeout=6).read().decode())" 2>$null | Out-Host
    if ($LASTEXITCODE -ne 0) {
        Write-Host "middleware_api not running or health endpoint unavailable."
    }
}

Write-Host ""
Write-Host "[4/4] Last 20 log lines"
Write-Host "--- /tmp/sim_robot_node.log ---"
docker exec ros_jazzy bash -lc "tail -n 20 /tmp/sim_robot_node.log 2>/dev/null || echo 'No sim_robot_node log yet.'" | Out-Host
Write-Host "--- middleware_orchestrator logs ---"
docker logs --tail 20 middleware_orchestrator 2>$null | Out-Host