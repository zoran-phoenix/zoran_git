$ErrorActionPreference = 'Stop'
$Repo = Split-Path $PSScriptRoot -Parent
if ($Project -notmatch '^wm-test-task18-[a-z0-9][a-z0-9-]{0,35}$') {
    throw 'Use an isolated Task18 project (wm-test-task18-<suffix>)'
}
$BackupRoot = [IO.Path]::GetFullPath((Join-Path $Repo '.task18/backups'))
$BackupPath = [IO.Path]::GetFullPath($BackupPath)
if (-not $BackupPath.StartsWith($BackupRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'BackupPath must be inside .task18/backups/<new-directory>'
}
$ancestor = $BackupPath
while ($ancestor -and $ancestor -ne $Repo) {
    if ((Test-Path -LiteralPath $ancestor) -and ((Get-Item -LiteralPath $ancestor).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Backup path links refused'
    }
    $ancestor = Split-Path $ancestor -Parent
}
if (-not (Test-Path -LiteralPath $EnvFile -PathType Leaf)) { throw 'Missing ignored environment file' }
git -C $Repo check-ignore --quiet -- $EnvFile
if ($LASTEXITCODE -ne 0) { throw 'Environment file must be ignored' }
$Compose = @('compose', '--env-file', $EnvFile, '-p', $Project, '-f', (Join-Path $Repo 'compose.test.yml'))
function Docker {
    $result = & docker.exe @args
    if ($LASTEXITCODE -ne 0) { throw 'Docker operation failed; no automatic retry' }
    return $result
}
function C { Docker @Compose @args }
function Assert-Volume($Name) {
    $volume = (Docker volume inspect $Name | ConvertFrom-Json)[0]
    if ($volume.Labels.'com.docker.compose.project' -ne $Project) { throw 'Foreign volume refused' }
}
function Assert-Config {
    $config = C config --format json | ConvertFrom-Json
    foreach ($entry in @(@('db','test-db-data'), @('api','test-uploads'), @('worker','test-uploads'))) {
        $service, $key = $entry
        $mount = @($config.services.$service.volumes | Where-Object type -eq volume)[0]
        if ($mount.source -ne $key -or $config.volumes.$key.name -ne "${Project}_$key") { throw 'Unexpected volume configuration' }
    }
    if ($config.services.api.environment.MODEL_CALLS_AUTHORIZED -eq 'true') { throw 'Paid model authorization refused' }
}
Assert-Config
