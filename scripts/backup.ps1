param(
    [string]$Project = 'wm-test-task18-local',
    [string]$EnvFile = '.env.task18',
    [string]$BackupPath = "$PSScriptRoot/../.task18/backups/local"
)
. "$PSScriptRoot/backup-common.ps1"
if (Test-Path -LiteralPath $BackupPath) { throw 'Backup target must not exist' }
Assert-Volume "${Project}_test-db-data"
Assert-Volume "${Project}_test-uploads"
$containers = @(Docker ps -aq --filter "label=com.docker.compose.project=$Project")
$running = @(C ps --services --status running)
$writers = @($running | Where-Object { $_ -in @('api', 'worker') })
# Refuse one-off writers: stopping only the resident API is not sufficient.
foreach ($id in $containers) {
    $container = (Docker inspect $id | ConvertFrom-Json)[0]
    if ($container.State.Running -and $container.Config.Labels.'com.docker.compose.oneoff' -eq 'True') {
        throw 'Stop project one-off writers before backup'
    }
    if ($container.State.Running -and $container.Config.Labels.'com.docker.compose.service' -notin @('db', 'api', 'worker', 'frontend')) {
        throw 'Unknown project writer refused'
    }
}
New-Item -ItemType Directory -Path $BackupPath | Out-Null
try {
    if ($writers.Count) { C stop @writers | Out-Null }
    C run --rm --no-deps api uv run --frozen python -m app.domain.recovery snapshot |
        Set-Content -LiteralPath (Join-Path $BackupPath 'state.json') -Encoding utf8
    # Binary dump never traverses a PowerShell text pipeline.
    C exec -T db pg_dump -U postgres -d app -Fc -f /tmp/task18.dump | Out-Null
    C cp db:/tmp/task18.dump (Join-Path $BackupPath 'database.dump') | Out-Null
    Docker run --rm --network none --mount "type=volume,source=${Project}_test-uploads,target=/uploads,readonly" --mount "type=bind,source=$BackupPath,target=/backup" postgres:18 tar -cf /backup/uploads.tar -C /uploads . | Out-Null
    $files = @{}
    foreach ($name in @('database.dump', 'uploads.tar', 'state.json')) {
        $files[$name] = (Get-FileHash -LiteralPath (Join-Path $BackupPath $name) -Algorithm SHA256).Hash.ToLowerInvariant()
    }
    @{ version=1; project=$Project; commit=(git -C $Repo rev-parse HEAD); created_utc=[DateTime]::UtcNow.ToString('o'); consistency='api-worker-stopped; no one-offs; local maintenance window'; files=$files } |
        ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $BackupPath 'manifest.json') -Encoding utf8
    Write-Output 'Backup complete; treat the entire directory as sensitive'
} finally {
    # start, not up: preserve stopped/nonexistent services and original configuration.
    if ($writers.Count) { C start @writers | Out-Null }
}
