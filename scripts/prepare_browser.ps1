#Requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$InstallMissing,
    [string]$SkillBase,
    [string]$DiscoveryRoot,
    [string]$CliPath
)

$ErrorActionPreference = 'Stop'
$releaseVersion = '0.5.0'
$releaseTag = "cli-v$releaseVersion"
$releaseBase = "https://github.com/Tencent/BrowserSkill/releases/download/$releaseTag"
$archiveName = "bsk-v$releaseVersion-x86_64-pc-windows-msvc.zip"
$archiveHash = '1bba7cd6d771df48485c396b8d5f1e06f9bc93cd648b0552013c30f90aeaaa40'

if ($env:OS -ne 'Windows_NT') {
    throw 'On this platform follow the BrowserSkill upstream installation guide.'
}
if (-not $DiscoveryRoot) {
    $DiscoveryRoot = Join-Path ([Environment]::GetFolderPath('UserProfile')) '.codex\skills'
}
$DiscoveryRoot = [IO.Path]::GetFullPath($DiscoveryRoot)
$discovery = Join-Path $DiscoveryRoot 'browser-skill'
if (-not $SkillBase) {
    $existing = Get-Item -LiteralPath $discovery -Force -ErrorAction SilentlyContinue
    $linkTarget = [string] @($existing.Target)[0]
    $SkillBase = if ($linkTarget -and [IO.Path]::IsPathRooted($linkTarget) -and (Split-Path -Leaf $linkTarget) -eq 'browser-skill') {
        Split-Path -Parent $linkTarget
    } else {
        Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'CodexPortableSkills'
    }
}
$SkillBase = [IO.Path]::GetFullPath($SkillBase)
$sourceSkill = Join-Path $SkillBase 'browser-skill'
$defaultCli = Join-Path $SkillBase '_tools\BrowserSkill\bsk.exe'
$verifiedSourceFiles = @('SKILL.md', 'references/environment.md', 'references/help-and-recovery.md')

if (-not $CliPath) {
    $pathCli = Get-Command bsk -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    $localCli = Join-Path ([Environment]::GetFolderPath('UserProfile')) '.local\bin\bsk.exe'
    $CliPath = if ($pathCli) { $pathCli.Source }
    elseif (Test-Path -LiteralPath $localCli -PathType Leaf) { $localCli }
    else { $defaultCli }
}
$CliPath = [IO.Path]::GetFullPath($CliPath)

function Test-SkillFiles([string]$Root) {
    foreach ($relative in $verifiedSourceFiles) {
        if (-not (Test-Path -LiteralPath (Join-Path $Root $relative) -PathType Leaf)) { return $false }
    }
    return $true
}

function Get-OfficialArchive([string]$Url, [string]$TemporaryRoot, [string]$Name) {
    $download = Join-Path $TemporaryRoot $Name
    Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $download -TimeoutSec 90
    return $download
}

function Install-Cli([string]$TemporaryRoot) {
    $architecture = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    if ($architecture -ne 'AMD64') {
        throw 'This pinned release provides Windows x64. Check the upstream install guide for this architecture.'
    }
    $download = Get-OfficialArchive "$releaseBase/$archiveName" $TemporaryRoot 'cli.zip'
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $download).Hash -ine $archiveHash) {
        throw 'The BrowserSkill CLI archive failed SHA-256 verification.'
    }
    $archive = [IO.Compression.ZipFile]::OpenRead($download)
    try {
        $binary = $archive.GetEntry('bsk.exe')
        if (-not $binary) { throw 'The verified CLI archive does not contain bsk.exe.' }
        $stagedCli = Join-Path $TemporaryRoot 'bsk.exe'
        [IO.Compression.ZipFileExtensions]::ExtractToFile($binary, $stagedCli)
        $version = & $stagedCli --version
        if ($LASTEXITCODE -ne 0 -or "$version" -notmatch ('\b' + [regex]::Escape($releaseVersion) + '\b')) {
            throw 'The verified BrowserSkill CLI did not report the expected version.'
        }
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($CliPath)) | Out-Null
        [IO.File]::Copy($stagedCli, $CliPath, $false)
    } finally { $archive.Dispose() }
}

function Install-AgentSkill([string]$TemporaryRoot, [string]$CliVersion) {
    if ((Get-Item -LiteralPath $discovery -Force -ErrorAction SilentlyContinue)) {
        throw "The existing BrowserSkill discovery entry is incomplete. Inspect it without overwriting: $discovery"
    }
    if (-not (Test-SkillFiles $sourceSkill)) {
        if ((Get-Item -LiteralPath $sourceSkill -Force -ErrorAction SilentlyContinue)) {
            throw "The existing BrowserSkill source is incomplete. Inspect it without overwriting: $sourceSkill"
        }
        if ($CliVersion -notmatch '^bsk\s+(\d+\.\d+\.\d+)$') {
            throw 'Unable to match the existing CLI version to an official BrowserSkill skill release.'
        }
        $sourceTag = "cli-v$($Matches[1])"
        $download = Get-OfficialArchive "https://codeload.github.com/Tencent/BrowserSkill/zip/refs/tags/$sourceTag" $TemporaryRoot 'skill.zip'
        $archive = [IO.Compression.ZipFile]::OpenRead($download)
        $staged = Join-Path $TemporaryRoot 'browser-skill'
        [IO.Directory]::CreateDirectory($staged) | Out-Null
        try {
            foreach ($item in $archive.Entries) {
                if ($item.FullName -notmatch '^[^/]+/crates/bsk-cli/skill/(.+)$' -or -not $item.Name) { continue }
                $target = [IO.Path]::GetFullPath((Join-Path $staged $Matches[1]))
                if (-not $target.StartsWith("$staged\", [StringComparison]::OrdinalIgnoreCase)) { throw 'Unexpected path in BrowserSkill source archive.' }
                [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target)) | Out-Null
                [IO.Compression.ZipFileExtensions]::ExtractToFile($item, $target)
            }
        } finally { $archive.Dispose() }
        if (-not (Test-SkillFiles $staged) -or (Get-Content -LiteralPath (Join-Path $staged 'SKILL.md') -Raw) -notmatch '(?m)^name:\s*browser-skill\s*$') {
            throw 'The official archive does not contain a complete BrowserSkill agent skill.'
        }
        [IO.Directory]::CreateDirectory($SkillBase) | Out-Null
        if (Test-Path -LiteralPath $sourceSkill) { throw "BrowserSkill was installed by another process: $sourceSkill" }
        Copy-Item -LiteralPath $staged -Destination $sourceSkill -Recurse
    }
    if ($discovery -ine $sourceSkill) {
        [IO.Directory]::CreateDirectory($DiscoveryRoot) | Out-Null
        New-Item -ItemType Junction -Path $discovery -Target $sourceSkill | Out-Null
    }
    if (-not (Test-SkillFiles $discovery)) { throw "BrowserSkill resources are unreadable through $discovery" }
}

if ($InstallMissing -and ((-not (Test-Path -LiteralPath $CliPath -PathType Leaf)) -or (-not (Test-SkillFiles $discovery)))) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $temporary = Join-Path ([IO.Path]::GetFullPath([IO.Path]::GetTempPath())) ("campus-bsk-" + [guid]::NewGuid().ToString('N'))
    [IO.Directory]::CreateDirectory($temporary) | Out-Null
    try {
        if (-not (Test-Path -LiteralPath $CliPath -PathType Leaf)) { Install-Cli $temporary }
        if (-not (Test-SkillFiles $discovery)) {
            $version = & $CliPath --version
            if ($LASTEXITCODE -ne 0) { throw 'The BrowserSkill CLI is installed but could not run.' }
            Install-AgentSkill $temporary "$version"
        }
    } finally {
        if ((Resolve-Path -LiteralPath $temporary).Path -eq $temporary -and (Split-Path $temporary -Leaf) -match '^campus-bsk-[a-f0-9]{32}$') {
            Remove-Item -LiteralPath $temporary -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

$version = $null
if (Test-Path -LiteralPath $CliPath -PathType Leaf) {
    $version = & $CliPath --version
    if ($LASTEXITCODE -ne 0) { throw 'The BrowserSkill CLI could not run.' }
}
[ordered]@{
    cli_path = $CliPath
    cli_version = $version
    agent_skill_source = $sourceSkill
    agent_skill_entry = $discovery
    agent_skill_ready = Test-SkillFiles $discovery
} | ConvertTo-Json
