# ChatGPT Exporter Personal local build (PowerShell 5.1+).
param([switch]$Refresh)
$ErrorActionPreference = 'Stop'
# Resolve all paths relative to the checked-out project.
$RunnerDir = $PSScriptRoot
$ProjectRoot = $PSScriptRoot
$Required = @('patches\apply.py','patches\finalize.py','patches\beijing.ts','patches\creation.ts','patches\mdReferences.ts','patches\manager.ts','tests\manager-dialog.test.tsx','tests\features.test.mjs','LICENSE')
$Missing = @($Required | Where-Object { -not (Test-Path -LiteralPath (Join-Path $ProjectRoot $_)) })
Set-Location -LiteralPath $ProjectRoot
$LogFile = Join-Path $ProjectRoot 'build.log'
$Step = 'initialize'
$Stage = $null
[System.IO.File]::WriteAllText($LogFile, "ChatGPT Exporter Personal build`r`n", (New-Object System.Text.UTF8Encoding($false)))

function Log([string]$Message) {
    Write-Host $Message
    Add-Content -LiteralPath $LogFile -Value $Message -Encoding UTF8
}

function Fail([string]$Message) {
    throw "$Step : $Message"
}

function Run([string]$Executable, [string[]]$Arguments) {
    Log ("$> " + $Executable + ' ' + ($Arguments -join ' '))
    # Console and file logging. Stderr from native processes is not a
    # PowerShell terminating error: verify process exit codes explicitly.
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $Executable @Arguments 2>&1 | ForEach-Object {
            $line = $_.ToString()
            Write-Host $line
            Add-Content -LiteralPath $LogFile -Value $line -Encoding UTF8
        }
        $code = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previous
    }
    if ($null -eq $code -or $code -ne 0) {
        Fail ("Command exited with code " + $code + ' : ' + $Executable)
    }
}

function Need([string]$CommandName) {
    if (-not (Get-Command $CommandName -ErrorAction SilentlyContinue)) {
        Fail ("Missing command: " + $CommandName)
    }
}

try {
    Log ('Runner directory: ' + $RunnerDir)
    Log ('Project directory: ' + $ProjectRoot)
    if ($Missing.Count -gt 0) {
        Fail ('Incomplete project folder. Missing: ' + ($Missing -join ', ') + '. Extract the WHOLE ZIP first and run Build.cmd inside its own folder.')
    }
    $Step = 'dependency check'
    Log '[0/6] Checking Git, Python, Node and Corepack...'
    foreach ($name in @('git','python','node','corepack')) { Need $name }
    Run 'git' @('--version')
    Run 'python' @('--version')
    Run 'node' @('--version')
    Run 'corepack' @('--version')
    # Check the installed version in PowerShell, avoiding node -e quoting rules.
    $NodeVersionText = (& node -p 'process.versions.node' | Select-Object -First 1).Trim()
    if ($LASTEXITCODE -ne 0) { Fail 'Could not read Node version' }
    try { $NodeVersion = [Version]$NodeVersionText }
    catch { Fail ('Unrecognized Node version: ' + $NodeVersionText) }
    if ($NodeVersion -lt [Version]'22.16.0') { Fail ('Node 22.16+ required; found ' + $NodeVersionText) }
    Log ('Accepted Node version: ' + $NodeVersionText)

    $Step = 'official source check'
    Log '[1/6] Selecting a committed official master snapshot...'
    $Cache = Join-Path $ProjectRoot 'upstream'
    $Official = 'https://github.com/pionxzh/chatgpt-exporter.git'
    if (-not (Test-Path -LiteralPath $Cache)) {
        Log 'No upstream directory found; downloading official source into this folder.'
        Run 'git' @('clone', '--depth', '1', '--branch', 'master', $Official, $Cache)
    }
    if (-not (Test-Path -LiteralPath (Join-Path $Cache '.git'))) {
        Fail 'upstream must be the official Git checkout. Keep this directory and run Build.cmd from a separate project copy.'
    }
    $Origin = & git -C $Cache remote get-url origin
    if ($LASTEXITCODE -ne 0 -or $Origin -notmatch '^(https://github\.com/|git@github\.com:|ssh://git@github\.com/)pionxzh/chatgpt-exporter(?:\.git)?/?$') {
        Fail 'The upstream checkout has an unexpected origin. Use a copy cloned from pionxzh/chatgpt-exporter.'
    }
    if ($Refresh) {
        Run 'git' @('-C', $Cache, 'fetch', '--depth', '1', '--no-tags', $Official, '+refs/heads/master:refs/remotes/origin/master')
    }
    $Revision = & git -C $Cache rev-parse --verify 'refs/remotes/origin/master^{commit}'
    if ($LASTEXITCODE -ne 0 -or $Revision -notmatch '^[a-f0-9]{40,64}$') {
        Fail 'No committed upstream master snapshot is available. Run Build.cmd -Refresh.'
    }
    Log ('Source commit: ' + $Revision)
    $Stage = Join-Path $ProjectRoot ('.local-build-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $Stage -ErrorAction Stop | Out-Null
    $Upstream = Join-Path $Stage 'source'
    $SourceZip = Join-Path $Stage 'source.zip'
    Run 'git' @('-C', $Cache, 'archive', '--format=zip', ('--output=' + $SourceZip), $Revision)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::ExtractToDirectory($SourceZip, $Upstream)

    $Step = 'personal source patch'
    Log '[2/6] Applying every fail-closed patch to the clean snapshot...'
    Run 'python' @('patches/apply.py', $Upstream)

    $Step = 'dependency installation'
    Log '[3/6] Installing project dependencies...'
    Push-Location -LiteralPath $Upstream
    try {
        Run 'corepack' @('pnpm', 'install', '--frozen-lockfile')
        $Step = 'vite build'
        Log '[4/6] Building userscript...'
        Run 'corepack' @('pnpm', 'build')
        $Step = 'official tests'
        Log '[5/6] Running upstream tests...'
        Run 'corepack' @('pnpm', 'test')
    }
    finally {
        Pop-Location
    }

    $Step = 'personal feature tests'
    Log '[6/6] Checking personal functions and creating userscript...'
    Run 'node' @('--experimental-strip-types', 'tests/features.test.mjs')
    $Step = 'userscript finalize'
    $Candidate = Join-Path $Stage 'ChatGPT_Exporter_Personal.user.js'
    Run 'python' @('patches/finalize.py', (Join-Path $Upstream 'dist/chatgpt.user.js'), $Candidate, '--revision', '1')
    $Step = 'JavaScript syntax check'
    Run 'node' @('--check', $Candidate)
    $Step = 'publish local build'
    $DestDir = Join-Path $ProjectRoot 'dist'
    [IO.Directory]::CreateDirectory($DestDir) | Out-Null
    $Dest = Join-Path $DestDir 'ChatGPT_Exporter_Personal.user.js'
    if ([IO.File]::Exists($Dest)) {
        [IO.File]::Replace($Candidate, $Dest, (Join-Path $Stage 'previous.user.js'))
    } else {
        [IO.File]::Move($Candidate, $Dest)
    }
    Log 'SUCCESS: dist/ChatGPT_Exporter_Personal.user.js'
    Log 'Note: GitHub auto-update requires a published repo URL; not configured for local build.'
    exit 0
}
catch {
    Log ('FAILED at: ' + $Step)
    Log $_.Exception.Message
    Log 'Keep upstream intact. Please share the end of build.log.'
    exit 1
}
finally {
    if ($Stage -and (Test-Path -LiteralPath $Stage)) {
        $Entry = Get-Item -LiteralPath $Stage -Force
        if ($Entry.Parent.FullName -eq [IO.Path]::GetFullPath($ProjectRoot) -and
            $Entry.Name -match '^\.local-build-[a-f0-9]{32}$' -and
            -not ($Entry.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            try { Remove-Item -LiteralPath $Entry.FullName -Recurse -Force -ErrorAction Stop }
            catch { Log ('Build scratch retained at ' + $Entry.FullName + ' (' + $_.Exception.Message + ')') }
        }
    }
}
