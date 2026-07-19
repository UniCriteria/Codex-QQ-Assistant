[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter(Mandatory = $true)]
    [string]$ConfigPath,
    [switch]$SkipDependencyInstall,
    [switch]$SkipTaskRegistration
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Require-Text([object]$Object, [string]$Name) {
    $property = $Object.PSObject.Properties[$Name]
    $value = if ($null -ne $property) { [string]$property.Value } else { '' }
    if ([string]::IsNullOrWhiteSpace($value)) {
        throw "Configuration item $Name is missing."
    }
    return $value.Trim()
}

function Require-NumericId([object]$Object, [string]$Name) {
    $value = Require-Text $Object $Name
    if ($value -notmatch '^\d{5,20}$') { throw "Configuration item $Name must be a 5-20 digit ID." }
    return $value
}

function Get-IdList([object]$Object, [string]$Name, [bool]$Required) {
    $property = $Object.PSObject.Properties[$Name]
    $items = @()
    if ($null -ne $property -and $null -ne $property.Value) {
        $items = @($property.Value) | ForEach-Object { ([string]$_).Trim() } | Where-Object { $_ }
    }
    if ($Required -and $items.Count -eq 0) { throw "Configuration item $Name needs at least one numeric ID." }
    foreach ($item in $items) {
        if ($item -notmatch '^\d{5,20}$') { throw "Configuration item $Name contains an invalid numeric ID." }
    }
    return @($items | Select-Object -Unique)
}

function Set-JsonProperty([object]$Object, [string]$Name, [object]$Value) {
    $Object | Add-Member -NotePropertyName $Name -NotePropertyValue $Value -Force
}

function New-OneBotToken {
    $bytes = New-Object byte[] 32
    $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $generator.GetBytes($bytes) } finally { $generator.Dispose() }
    return [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

$resolvedConfig = (Resolve-Path -LiteralPath $ConfigPath).Path
$config = Get-Content -Raw -Encoding utf8 -LiteralPath $resolvedConfig | ConvertFrom-Json
$botQq = Require-NumericId $config 'botQq'
$notificationGroup = Require-NumericId $config 'notificationGroupId'
$conversationGroups = @(Get-IdList $config 'conversationGroupIds' $true)
$taskUsers = @(Get-IdList $config 'taskUserIds' $false)
$assistantName = Require-Text $config 'assistantName'
$assistantPersona = Require-Text $config 'assistantPersona'
$napcatConfigDir = [IO.Path]::GetFullPath((Require-Text $config 'napcatConfigDir'))
$workdir = [IO.Path]::GetFullPath((Require-Text $config 'codexWorkdir'))
if (-not (Test-Path -LiteralPath $napcatConfigDir -PathType Container)) { throw "NapCat config directory does not exist: $napcatConfigDir" }
if (-not (Test-Path -LiteralPath $workdir -PathType Container)) { throw "Codex work directory does not exist: $workdir" }

$hostValue = if ($config.PSObject.Properties['onebotHost']) { [string]$config.onebotHost } else { '127.0.0.1' }
if ($hostValue -notin @('127.0.0.1', 'localhost', '::1')) { throw 'Security restriction: onebotHost must be a loopback address.' }
$port = if ($config.PSObject.Properties['onebotPort']) { [int]$config.onebotPort } else { 3000 }
if ($port -lt 1024 -or $port -gt 65535) { throw 'onebotPort must be between 1024 and 65535.' }
$model = if ($config.PSObject.Properties['codexModel']) { [string]$config.codexModel } else { 'gpt-5.6-sol' }
$effort = if ($config.PSObject.Properties['reasoningEffort']) { [string]$config.reasoningEffort } else { 'low' }
if ($effort -notin @('low', 'medium', 'high', 'xhigh', 'max', 'ultra')) { throw 'reasoningEffort is invalid.' }

$attachmentRoots = @()
if ($config.PSObject.Properties['attachmentRoots']) {
    foreach ($root in @($config.attachmentRoots)) {
        $full = [IO.Path]::GetFullPath([string]$root)
        if (-not (Test-Path -LiteralPath $full -PathType Container)) { throw "Attachment root does not exist: $full" }
        $attachmentRoots += $full
    }
}
if ($attachmentRoots.Count -eq 0) { $attachmentRoots = @($workdir) }

$pythonCommand = Get-Command python -ErrorAction SilentlyContinue | Select-Object -First 1
if ($null -eq $pythonCommand) { throw 'Python was not found. Install Python 3.11+ and add it to PATH.' }
$pythonExe = $pythonCommand.Source
$codexCommand = Get-Command codex -ErrorAction SilentlyContinue | Select-Object -First 1
if ($null -eq $codexCommand) { throw 'Codex CLI was not found. Install and sign in to Codex first.' }

$packageRoot = Split-Path -Parent $PSScriptRoot
$sourceSkill = Join-Path $packageRoot 'skill\qq-codex-assistant'
if (-not (Test-Path -LiteralPath (Join-Path $sourceSkill 'SKILL.md'))) { throw 'The bundled skill is incomplete.' }
$codexHome = if ($env:CODEX_HOME) { [IO.Path]::GetFullPath($env:CODEX_HOME) } else { Join-Path $HOME '.codex' }
$skillsRoot = Join-Path $codexHome 'skills'
$installedSkill = Join-Path $skillsRoot 'qq-codex-assistant'

$token = [Environment]::GetEnvironmentVariable('QQ_ONEBOT_ACCESS_TOKEN', 'User')
if ([string]::IsNullOrWhiteSpace($token)) { $token = New-OneBotToken }

$napcatFile = Join-Path $napcatConfigDir ("onebot11_{0}.json" -f $botQq)
$templateFile = Join-Path $sourceSkill 'references\napcat-onebot11.template.json'
$napcatConfig = if (Test-Path -LiteralPath $napcatFile) {
    Get-Content -Raw -Encoding utf8 -LiteralPath $napcatFile | ConvertFrom-Json
} else {
    Get-Content -Raw -Encoding utf8 -LiteralPath $templateFile | ConvertFrom-Json
}
if (-not $napcatConfig.PSObject.Properties['network']) { Set-JsonProperty $napcatConfig 'network' ([pscustomobject]@{}) }
if (-not $napcatConfig.network.PSObject.Properties['httpServers']) { Set-JsonProperty $napcatConfig.network 'httpServers' @() }
$servers = @($napcatConfig.network.httpServers)
$endpoint = $servers | Where-Object { [string]$_.name -eq 'Codex QQ Assistant' } | Select-Object -First 1
if ($null -eq $endpoint) {
    $endpoint = [pscustomobject]@{}
    $servers += $endpoint
}
Set-JsonProperty $endpoint 'enable' $true
Set-JsonProperty $endpoint 'name' 'Codex QQ Assistant'
Set-JsonProperty $endpoint 'host' $hostValue
Set-JsonProperty $endpoint 'port' $port
Set-JsonProperty $endpoint 'enableCors' $false
Set-JsonProperty $endpoint 'enableWebsocket' $true
Set-JsonProperty $endpoint 'messagePostFormat' 'array'
Set-JsonProperty $endpoint 'token' $token
Set-JsonProperty $endpoint 'debug' $false
Set-JsonProperty $napcatConfig.network 'httpServers' $servers

if ($PSCmdlet.ShouldProcess($napcatFile, 'Back up and write NapCat OneBot 11 configuration')) {
    if (Test-Path -LiteralPath $napcatFile) {
        $backup = "$napcatFile.bak-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
        Copy-Item -LiteralPath $napcatFile -Destination $backup
    }
    $json = $napcatConfig | ConvertTo-Json -Depth 20
    [IO.File]::WriteAllText($napcatFile, $json, (New-Object Text.UTF8Encoding($false)))
}

$userValues = [ordered]@{
    QQ_NOTIFY_PROVIDER = 'onebot11'
    QQ_ONEBOT_BASE_URL = "http://$hostValue`:$port"
    QQ_ONEBOT_ACCESS_TOKEN = $token
    QQ_GROUP_ID = $notificationGroup
    QQ_CODEX_GROUP_IDS = ($conversationGroups -join ',')
    QQ_CODEX_TASK_USER_IDS = ($taskUsers -join ',')
    QQ_ASSISTANT_NAME = $assistantName
    QQ_ASSISTANT_PERSONA = $assistantPersona
    QQ_CODEX_MODEL = $model
    QQ_CODEX_REASONING_EFFORT = $effort
    QQ_CODEX_WORKDIR = $workdir
    QQ_ATTACHMENT_ROOTS = ($attachmentRoots -join [IO.Path]::PathSeparator)
    QQ_NAPCAT_CONFIG_FILE = $napcatFile
}
if ($PSCmdlet.ShouldProcess('Current Windows user environment', 'Write QQ assistant variables without displaying the token')) {
    foreach ($entry in $userValues.GetEnumerator()) {
        [Environment]::SetEnvironmentVariable($entry.Key, [string]$entry.Value, 'User')
        Set-Item -Path ("Env:{0}" -f $entry.Key) -Value ([string]$entry.Value)
    }
}

if (-not $SkipDependencyInstall) {
    & $pythonExe -c 'import websocket' 2>$null
    if ($LASTEXITCODE -ne 0 -and $PSCmdlet.ShouldProcess('Python user site', 'Install websocket-client')) {
        & $pythonExe -m pip install --user websocket-client
        if ($LASTEXITCODE -ne 0) { throw 'websocket-client installation failed.' }
    }
}

if ($PSCmdlet.ShouldProcess($installedSkill, 'Install Codex skill')) {
    New-Item -ItemType Directory -Force -Path $skillsRoot | Out-Null
    if (Test-Path -LiteralPath $installedSkill) {
        $backupSkill = "$installedSkill.bak-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
        Move-Item -LiteralPath $installedSkill -Destination $backupSkill
    }
    Copy-Item -LiteralPath $sourceSkill -Destination $installedSkill -Recurse
}

if (-not $SkipTaskRegistration) {
    $responder = Join-Path $installedSkill 'scripts\qq_codex_responder.py'
    if ($PSCmdlet.ShouldProcess('Codex-QQ-Responder', 'Register user logon task')) {
        $action = New-ScheduledTaskAction -Execute $pythonExe -Argument ('"{0}"' -f $responder) -WorkingDirectory $installedSkill
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
        $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Days 3650)
        Register-ScheduledTask -TaskName 'Codex-QQ-Responder' -Action $action -Trigger $trigger -Settings $settings -Description 'NapCat OneBot 11 QQ Codex assistant' -Force | Out-Null
    }
}

[pscustomobject]@{
    ok = $true
    napcatConfig = $napcatFile
    onebotUrl = "http://$hostValue`:$port"
    notificationGroupConfigured = $true
    conversationGroupCount = $conversationGroups.Count
    taskUserCount = $taskUsers.Count
    assistantName = $assistantName
    assistantPersonaConfigured = $true
    installedSkill = $installedSkill
    scheduledTask = if ($SkipTaskRegistration) { 'skipped' } else { 'registered' }
    token = '<stored securely; not displayed>'
    next = 'Restart NapCat/QQ, then run Verify-QQCodexAssistant.ps1.'
} | ConvertTo-Json
