[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$required = @('QQ_NOTIFY_PROVIDER','QQ_ONEBOT_BASE_URL','QQ_ONEBOT_ACCESS_TOKEN','QQ_GROUP_ID','QQ_CODEX_GROUP_IDS','QQ_ASSISTANT_NAME','QQ_ASSISTANT_PERSONA','QQ_NAPCAT_CONFIG_FILE')
$values = @{}
foreach ($name in $required + @('QQ_CODEX_TASK_USER_IDS','QQ_CODEX_MODEL','QQ_CODEX_REASONING_EFFORT','QQ_CODEX_WORKDIR','QQ_ATTACHMENT_ROOTS')) {
    $values[$name] = [Environment]::GetEnvironmentVariable($name, 'User')
    if ($null -ne $values[$name]) { Set-Item -Path ("Env:{0}" -f $name) -Value $values[$name] }
}
$checks = New-Object System.Collections.Generic.List[object]
function Add-Check([string]$Name, [bool]$Ok, [string]$Detail) {
    $checks.Add([pscustomobject]@{ name=$Name; ok=$Ok; detail=$Detail })
}

$missing = @($required | Where-Object { [string]::IsNullOrWhiteSpace([string]$values[$_]) })
Add-Check 'User environment' ($missing.Count -eq 0) $(if ($missing.Count) { 'Missing: ' + ($missing -join ', ') } else { 'Required variables configured; values hidden' })

$python = Get-Command python -ErrorAction SilentlyContinue | Select-Object -First 1
Add-Check 'Python' ($null -ne $python) $(if ($python) { 'Available' } else { 'Not found' })
if ($python) {
    & $python.Source -c 'import websocket' 2>$null
    Add-Check 'websocket-client' ($LASTEXITCODE -eq 0) $(if ($LASTEXITCODE -eq 0) { 'Available' } else { 'Not installed' })
}

$codex = Get-Command codex -ErrorAction SilentlyContinue | Select-Object -First 1
Add-Check 'Codex CLI' ($null -ne $codex) $(if ($codex) { 'Available' } else { 'Not found in PATH' })

$napcatOk = $false
$napcatDetail = 'NapCat config file is missing or unreadable'
$napcatFile = [string]$values['QQ_NAPCAT_CONFIG_FILE']
if ($napcatFile -and (Test-Path -LiteralPath $napcatFile -PathType Leaf)) {
    try {
        $json = Get-Content -Raw -Encoding utf8 -LiteralPath $napcatFile | ConvertFrom-Json
        $server = @($json.network.httpServers) | Where-Object { [string]$_.name -eq 'Codex QQ Assistant' } | Select-Object -First 1
        $tokenMatches = $null -ne $server -and [string]$server.token -ceq [string]$values['QQ_ONEBOT_ACCESS_TOKEN']
        $napcatOk = $null -ne $server -and [bool]$server.enable -and [bool]$server.enableWebsocket -and $tokenMatches
        $napcatDetail = if ($napcatOk) { 'Endpoint, WebSocket, and token match; value hidden' } else { 'Endpoint missing, disabled, or token mismatch' }
    } catch { $napcatDetail = 'NapCat JSON cannot be parsed' }
}
Add-Check 'NapCat OneBot 11' $napcatOk $napcatDetail

$task = Get-ScheduledTask -TaskName 'Codex-QQ-Responder' -ErrorAction SilentlyContinue
Add-Check 'Logon scheduled task' ($null -ne $task) $(if ($task) { "Registered; state: $($task.State)" } else { 'Not registered' })

$codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skill = Join-Path $codexHome 'skills\qq-codex-assistant'
$responder = Join-Path $skill 'scripts\qq_codex_responder.py'
$skillOk = (Test-Path -LiteralPath (Join-Path $skill 'SKILL.md')) -and (Test-Path -LiteralPath $responder)
Add-Check 'Codex skill' $skillOk $(if ($skillOk) { 'Installed' } else { 'Installation incomplete' })

if ($python -and $skillOk -and $missing.Count -eq 0) {
    $raw = & $python.Source $responder --check-config 2>$null
    $responderOk = $LASTEXITCODE -eq 0
    Add-Check 'Responder config check' $responderOk $(if ($responderOk) { 'Passed' } else { 'Failed; run responder --check-config for a safe error' })
}

$allOk = @($checks | Where-Object { -not $_.ok }).Count -eq 0
[pscustomobject]@{ ok=$allOk; checks=$checks; secretsDisplayed=$false; liveMessageSent=$false } | ConvertTo-Json -Depth 5
if (-not $allOk) { exit 2 }
