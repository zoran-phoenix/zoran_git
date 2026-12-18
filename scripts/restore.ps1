param(
    [string]$Project = 'wm-test-task18-restored',
    [string]$EnvFile = '.env.task18',
    [string]$BackupPath = "$PSScriptRoot/../.task18/backups/local",
    [switch]$ConfirmIsolatedEmptyTarget
)
. "$PSScriptRoot/backup-common.ps1"
if (-not $ConfirmIsolatedEmptyTarget) { throw 'Explicit -ConfirmIsolatedEmptyTarget required' }
if (-not (Test-Path -LiteralPath (Join-Path $BackupPath 'manifest.json'))) { throw 'Missing backup manifest' }
$manifest = Get-Content -Raw -LiteralPath (Join-Path $BackupPath 'manifest.json') | ConvertFrom-Json
if ($manifest.version -ne 1 -or $manifest.project -eq $Project) { throw 'Invalid manifest or source equals target' }
foreach ($name in @('database.dump', 'uploads.tar', 'state.json')) {
    $actual = (Get-FileHash -LiteralPath (Join-Path $BackupPath $name) -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $manifest.files.$name) { throw 'Backup hash mismatch' }
}
# Any existing resource is refused, including stopped containers and empty volumes.
if (@(Docker ps -aq --filter "label=com.docker.compose.project=$Project").Count -or
    @(Docker volume ls -q --filter "label=com.docker.compose.project=$Project").Count) { throw 'Target project already exists; refusing overwrite' }
foreach ($suffix in @('test-db-data', 'test-uploads', 'test-models')) {
    if (@(Docker volume ls -q --filter "name=^${Project}_${suffix}$").Count) { throw 'Target volume already exists; refusing overwrite' }
}
# Check archive members before provisioning anything. No absolute/parent paths or links.
$members = @(Docker run --rm --network none --mount "type=bind,source=$BackupPath,target=/backup,readonly" postgres:18 tar -tf /backup/uploads.tar)
if ($members | Where-Object { $_ -match '(^/|(^|/)\.\.(/|$)|\\)' }) { throw 'Unsafe archive path' }
$listing = @(Docker run --rm --network none --mount "type=bind,source=$BackupPath,target=/backup,readonly" postgres:18 tar -tvf /backup/uploads.tar)
if ($listing | Where-Object { $_ -notmatch '^[d-]' }) { throw 'Archive links or special files refused' }
C up -d --wait db | Out-Null
C cp (Join-Path $BackupPath 'database.dump') db:/tmp/task18.dump | Out-Null
C exec -T db pg_restore -U postgres -d app --no-owner --no-acl --exit-on-error --single-transaction /tmp/task18.dump | Out-Null
C create --no-build api | Out-Null
Assert-Volume "${Project}_test-uploads"
Docker run --rm --network none --mount "type=volume,source=${Project}_test-uploads,target=/uploads" --mount "type=bind,source=$BackupPath,target=/backup,readonly" postgres:18 tar -xf /backup/uploads.tar -C /uploads --no-same-owner | Out-Null
$state = (C run --rm --no-deps api uv run --frozen python -m app.domain.recovery snapshot) -join "`n"
$original = (Get-Content -Raw -LiteralPath (Join-Path $BackupPath 'state.json')).Trim()
if ($state.Trim() -ne $original) { throw 'Restored database/upload state differs; services remain stopped' }
# A restored lease cannot belong to a live executor. Keep stages/usage unchanged.
C run --rm --no-deps api uv run --frozen python -m app.domain.recovery interrupt | Out-Null
Write-Output 'Restored to isolated target; services remain stopped. Verify hashes/history before starting.'
