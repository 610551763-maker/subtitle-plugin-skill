param(
    [string]$Destination = (Join-Path $env:USERPROFILE '.codex\skills\subtitle-plugin'),
    [string]$ArchiveUrl = 'https://github.com/610551763-maker/subtitle-plugin-skill/archive/refs/heads/main.zip',
    [string]$LocalArchive
)

$ErrorActionPreference = 'Stop'
$stamp = (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
$parent = Split-Path -Parent $Destination
$backupRoot = Join-Path (Split-Path -Parent $parent) 'subtitle-plugin-backups'
$tempRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("subtitle-plugin-update-" + [guid]::NewGuid().ToString('N'))
$archivePath = Join-Path $tempRoot 'source.zip'
$expandedPath = Join-Path $tempRoot 'expanded'
$stagingPath = Join-Path $backupRoot ("subtitle-plugin.update-" + $stamp)
$backupPath = Join-Path $backupRoot ("subtitle-plugin.backup-" + $stamp)
$destinationMoved = $false

try {
    New-Item -ItemType Directory -Force -Path $tempRoot, $expandedPath, $parent, $backupRoot | Out-Null
    if ($LocalArchive) {
        Copy-Item -LiteralPath $LocalArchive -Destination $archivePath
    } else {
        Invoke-WebRequest -UseBasicParsing -Uri $ArchiveUrl -OutFile $archivePath
    }
    Expand-Archive -LiteralPath $archivePath -DestinationPath $expandedPath -Force

    $sourceRoot = Get-ChildItem -LiteralPath $expandedPath -Directory |
        Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'SKILL.md') } |
        Select-Object -First 1
    if (-not $sourceRoot) {
        throw '下载包中没有找到 SKILL.md。'
    }

    New-Item -ItemType Directory -Force -Path $stagingPath | Out-Null
    Copy-Item -Path (Join-Path $sourceRoot.FullName '*') -Destination $stagingPath -Recurse -Force

    foreach ($required in @('SKILL.md', 'VERSION', 'engine\main.py', 'scripts\import_to_resolve.py')) {
        if (-not (Test-Path -LiteralPath (Join-Path $stagingPath $required))) {
            throw "新版缺少必要文件：$required"
        }
    }

    if (Test-Path -LiteralPath $Destination) {
        Move-Item -LiteralPath $Destination -Destination $backupPath
        $destinationMoved = $true
    }
    if ($destinationMoved) {
        $oldConfig = Join-Path $backupPath 'engine\config'
        $newConfig = Join-Path $stagingPath 'engine\config'
        if (Test-Path -LiteralPath (Join-Path $oldConfig 'terms.yaml')) {
            Copy-Item -LiteralPath (Join-Path $oldConfig 'terms.yaml') -Destination (Join-Path $newConfig 'terms.user-backup.yaml') -Force
        }
        if (Test-Path -LiteralPath (Join-Path $oldConfig 'anchors.yaml')) {
            Copy-Item -LiteralPath (Join-Path $oldConfig 'anchors.yaml') -Destination (Join-Path $newConfig 'anchors.user-backup.yaml') -Force
        }
    }
    Move-Item -LiteralPath $stagingPath -Destination $Destination

    $version = (Get-Content -Raw -LiteralPath (Join-Path $Destination 'VERSION')).Trim()
    Write-Host "字幕插件已更新到 $version"
    if ($destinationMoved) {
        Write-Host "旧版备份：$backupPath"
    }
    Write-Host '请新建一个 Codex 对话后再使用新版技能。'
}
catch {
    if ($destinationMoved -and -not (Test-Path -LiteralPath $Destination) -and (Test-Path -LiteralPath $backupPath)) {
        Move-Item -LiteralPath $backupPath -Destination $Destination
    }
    throw
}
finally {
    if (Test-Path -LiteralPath $tempRoot) {
        $resolvedTemp = [System.IO.Path]::GetFullPath($tempRoot)
        $resolvedSystemTemp = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath())
        if ($resolvedTemp.StartsWith($resolvedSystemTemp, [System.StringComparison]::OrdinalIgnoreCase)) {
            Remove-Item -LiteralPath $resolvedTemp -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}
