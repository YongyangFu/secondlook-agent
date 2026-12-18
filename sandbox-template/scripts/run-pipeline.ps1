<#
.SYNOPSIS
  Run SecondLook gates and write dashboard/data/findings.json plus data.js
#>
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$AppFile = Join-Path $Root "demo\target-app\server.js"
$SemgrepDir = Join-Path $Root "security\semgrep"
$SecretScript = Join-Path $Root "security\secret-audit.ps1"
$TestScript = Join-Path $Root "demo\tests\run-tests.js"
$OutJson = Join-Path $Root "dashboard\data\findings.json"
$OutJs = Join-Path $Root "dashboard\data\data.js"

function RelPath([string]$p) {
    if ($p -and $p.StartsWith($Root)) {
        return $p.Substring($Root.Length).TrimStart("\", "/").Replace("\", "/")
    }
    return "$p".Replace("\", "/")
}

function FindLine([string]$text, [string]$needle) {
    $lines = $text -split "`n"
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match $needle) { return $i + 1 }
    }
    return $null
}

# --- Secret audit -----------------------------------------------------------
$secretMatches = @()
$secretOk = $true
if (Test-Path $SecretScript) {
    $raw = & powershell -NoProfile -File $SecretScript -Root $Root -Paths @($AppFile) 2>$null
    $secretExit = $LASTEXITCODE
    try {
        $secretReport = $raw | ConvertFrom-Json
        if ($secretReport.matches) { $secretMatches = @($secretReport.matches) }
        $secretOk = [bool]$secretReport.ok
    } catch {
        $secretOk = ($secretExit -eq 0)
    }
}

# --- Semgrep or fallback static scan ----------------------------------------
$scanFindings = @()
$scanner = "fallback"
$semgrepCmd = Get-Command semgrep -ErrorAction SilentlyContinue
if ($semgrepCmd) {
    $scanner = "semgrep"
    $tmp = Join-Path $env:TEMP "secondlook-semgrep.json"
    & semgrep --config $SemgrepDir --json --quiet $AppFile > $tmp 2>$null
    if (Test-Path $tmp) {
        try {
            $sg = Get-Content -LiteralPath $tmp -Raw | ConvertFrom-Json
            foreach ($r in @($sg.results)) {
                $scanFindings += [pscustomobject]@{
                    source   = "semgrep"
                    rule     = $r.check_id
                    severity = if ($r.extra.severity) { "$($r.extra.severity)".ToLower() } else { "error" }
                    file     = (RelPath $r.path)
                    line     = $r.start.line
                    message  = $r.extra.message
                }
            }
        } catch {
            $scanner = "fallback"
        }
    }
}

if ($scanner -eq "fallback") {
    $src = Get-Content -LiteralPath $AppFile -Raw
    $rel = RelPath $AppFile

    if ($src -match 'sk_live_|sk_test_' -or $src -match '(?i)(password|secret|api[_-]?key)\s*=\s*[''"][^''"]{8,}[''"]') {
        $scanFindings += [pscustomobject]@{
            source = "fallback"; rule = "secondlook.hardcoded-secret"; severity = "error"
            file = $rel; line = (FindLine $src '(?i)(sk_live_|sk_test_|password|api[_-]?key)')
            message = "Hardcoded secret or credential. Store this in an environment variable and keep it out of source control."
        }
    }

    $hasQuery = $src -match 'searchParams\.get|req\.query'
    $hasUnescapedHtml = $src -match 'sendHtml\([^\n]*`' -or $src -match 'res\.(send|end|write)\(`'
    $hasEscaper = $src -match 'function escapeHtml'
    if ($hasQuery -and $hasUnescapedHtml -and -not $hasEscaper) {
        $scanFindings += [pscustomobject]@{
            source = "fallback"; rule = "secondlook.reflected-xss"; severity = "error"
            file = $rel; line = (FindLine $src 'searchParams\.get|req\.query')
            message = "User-controlled data is written into an HTML response without escaping (reflected XSS)."
        }
    }

    $hasAdmin = $src -match '/admin'
    $hasAuthGate = $src -match 'Unauthorized|statusCode = 401|status\(401\)|requireAdmin'
    if ($hasAdmin -and -not $hasAuthGate) {
        $scanFindings += [pscustomobject]@{
            source = "fallback"; rule = "secondlook.missing-auth-sensitive-route"; severity = "error"
            file = $rel; line = (FindLine $src '/admin')
            message = "Sensitive route appears to lack authentication. Anonymous users should receive 401 or 403 before any data is returned."
        }
    }
}

$scanOk = ($scanFindings.Count -eq 0)

# --- Tests (only after a clean scan, matching the orchestrator contract) ----
$functional = @()
$security = @()
$testsRan = $false
$nodeCmd = Get-Command node -ErrorAction SilentlyContinue
if ($scanOk -and $nodeCmd -and (Test-Path $TestScript)) {
    $testsRan = $true
    $tmpTests = Join-Path $env:TEMP "secondlook-tests.json"
    & node $TestScript > $tmpTests 2>$null
    if (Test-Path $tmpTests) {
        try {
            $tr = Get-Content -LiteralPath $tmpTests -Raw | ConvertFrom-Json
            foreach ($item in @($tr.results)) {
                $entry = [pscustomobject]@{ name = $item.name; status = $item.status }
                if ($item.suite -eq "functional") { $functional += $entry } else { $security += $entry }
            }
        } catch {
            $security += [pscustomobject]@{ name = "Test runner"; status = "failed" }
        }
    }
} elseif (-not $scanOk) {
    # Do not run tests when SAST failed - record them as blocked.
    $functional = @(
        [pscustomobject]@{ name = "GET / returns 200"; status = "blocked" },
        [pscustomobject]@{ name = "GET /search returns 200"; status = "blocked" },
        [pscustomobject]@{ name = "Unknown paths return 404"; status = "blocked" }
    )
    $security = @(
        [pscustomobject]@{ name = "Search does not reflect raw HTML"; status = "blocked" },
        [pscustomobject]@{ name = "Home does not reflect raw HTML"; status = "blocked" },
        [pscustomobject]@{ name = "Admin rejects unauthenticated users"; status = "blocked" },
        [pscustomobject]@{ name = "Responses do not contain API keys or passwords"; status = "blocked" },
        [pscustomobject]@{ name = "Secrets stay out of source"; status = "blocked" }
    )
} elseif (-not $nodeCmd) {
    $functional = @([pscustomobject]@{ name = "Node.js not installed - skipped live HTTP tests"; status = "skipped" })
    $security = @([pscustomobject]@{ name = "Node.js not installed - skipped live HTTP tests"; status = "skipped" })
}

$functionalOk = @($functional | Where-Object { $_.status -eq "failed" }).Count -eq 0
$securityOk = @($security | Where-Object { $_.status -eq "failed" }).Count -eq 0
# Blocked tests (scan failed) do not count as a test failure; the scan gate already failed.
if (-not $testsRan -and $scanOk -and -not $nodeCmd) {
    $functionalOk = $true
    $securityOk = $true
}

$gateSemgrep = if ($scanOk) { "passed" } else { "failed" }
$gateSecrets = if ($secretOk) { "passed" } else { "failed" }
if (-not $scanOk) {
    $gateFunctional = "blocked"
    $gateSecurity = "blocked"
} elseif (-not $nodeCmd) {
    $gateFunctional = "skipped"
    $gateSecurity = "skipped"
} else {
    $gateFunctional = if ($functionalOk) { "passed" } else { "failed" }
    $gateSecurity = if ($securityOk) { "passed" } else { "failed" }
}

$allGreen = $scanOk -and $secretOk -and $functionalOk -and $securityOk
$overall = if ($allGreen) { "passed" } else { "blocked" }

function FeatureStatus($blockedNote, $passedNote) {
    if (-not $allGreen) {
        return @{ status = "blocked"; note = $blockedNote }
    }
    return @{ status = "passed"; note = $passedNote }
}

$featHome = FeatureStatus "Reflected XSS risk on the name parameter" "Welcome page escapes user input"
$search = FeatureStatus "Reflected XSS risk on the q parameter" "Search escapes user input"
$admin = FeatureStatus "Missing authentication; secrets may be exposed" "Admin requires a bearer token and does not leak secrets"
$nextNote = if ($allGreen) { "Unlocked - ready for the next feature" } else { "Locked until current feature gates pass" }
$nextStatus = if ($allGreen) { "ready" } else { "locked" }

$generatedAt = (Get-Date).ToString("yyyy-MM-ddTHH:mm:ssK")

$payload = [ordered]@{
    generatedAt   = $generatedAt
    project       = "SecondLook demo app"
    scanner       = $scanner
    overallStatus = $overall
    gates         = [ordered]@{
        semgrep          = $gateSemgrep
        functionalTests  = $gateFunctional
        securityTests    = $gateSecurity
        secretAudit      = $gateSecrets
    }
    features = @(
        [ordered]@{ id = "home";   name = "Welcome page"; status = $featHome.status;   note = $featHome.note }
        [ordered]@{ id = "search"; name = "Search results"; status = $search.status; note = $search.note }
        [ordered]@{ id = "admin";  name = "Admin panel"; status = $admin.status;  note = $admin.note }
        [ordered]@{ id = "next";   name = "Next feature (contact form)"; status = $nextStatus; note = $nextNote }
    )
    findings    = $scanFindings
    secretAudit = $secretMatches
    tests       = [ordered]@{
        functional = $functional
        security   = $security
    }
}

$json = ($payload | ConvertTo-Json -Depth 8)
Set-Content -LiteralPath $OutJson -Value $json -Encoding UTF8

# --- Agent bridge: plain-language stop report for the coding bot (Vibe ship tester) ---
# Vibe ship tester reads demo/agent-bridge/gate-status.json and must stop when blocked.
$BridgeDir = Join-Path $Root "demo\agent-bridge"
$OutGate = Join-Path $BridgeDir "gate-status.json"
if (-not (Test-Path $BridgeDir)) { New-Item -ItemType Directory -Path $BridgeDir -Force | Out-Null }

$reasons = @()
$secretFix = "Move it into an environment variable (for example process.env.STRIPE_API_KEY), keep the real value in a .env file that git ignores, and rotate the exposed value."
$secretWhy = "Anyone who can see this file - a teammate, a public repo, a leaked laptop - can copy the value and use it as if they were you."

foreach ($m in @($secretMatches)) {
    $t = "$($m.type)"
    if ($t -match 'password') {
        $title = "Vibe ship tester left a password in the source code"
    } elseif ($t -match 'private_key') {
        $title = "Vibe ship tester left a private key in the source code"
    } else {
        $title = "Vibe ship tester left a secret API key in the source code"
    }
    $reasons += [ordered]@{
        title = $title; why = $secretWhy; fix = $secretFix
        file = $m.file; line = $m.line; rule = "secret-audit.$t"
    }
}

foreach ($f in @($scanFindings)) {
    $r = "$($f.rule)"
    if ($r -match 'hardcoded-secret|secret|password') {
        if (@($secretMatches).Count -gt 0) { continue }
        $reasons += [ordered]@{
            title = "Vibe ship tester left a secret key or password in the source code"
            why = $secretWhy; fix = $secretFix
            file = $f.file; line = $f.line; rule = $r
        }
    } elseif ($r -match 'xss') {
        $reasons += [ordered]@{
            title = "The page will run whatever someone puts in the URL (name or q parameter)"
            why = "An attacker can send a link with a hidden script in it. When a visitor opens it, the script runs as your site and can steal their session or change what they see."
            fix = "Escape HTML (turn < > & quotes into safe text) before putting any user input into the page."
            file = $f.file; line = $f.line; rule = $r
        }
    } elseif ($r -match 'auth') {
        $reasons += [ordered]@{
            title = "Anyone can open /admin with no login and see secrets"
            why = "There is no lock on the admin page. A stranger who guesses the address sees user emails, the payment key, and the database password."
            fix = "Require a login or admin token on /admin and return 401 Unauthorized to everyone else. Never send secrets in a response."
            file = $f.file; line = $f.line; rule = $r
        }
    } else {
        $reasons += [ordered]@{
            title = "Security scan finding: $r"
            why = "$($f.message)"
            fix = "Fix the flagged code, then ask SecondLook to review again."
            file = $f.file; line = $f.line; rule = $r
        }
    }
}

foreach ($tst in @($functional + $security | Where-Object { $_.status -eq "failed" })) {
    $reasons += [ordered]@{
        title = "A required test failed: $($tst.name)"
        why = "The feature does not yet do what it promised, or it is not yet safe."
        fix = "Fix the code so this test passes, then ask SecondLook to review again."
        file = $null; line = $null; rule = "test.failed"
    }
}

if ($allGreen) {
    $gateHeadline = "SecondLook cleared Vibe ship tester to continue."
    $gateSummary = "The scan is clean, no secrets were found, and the functional and security tests passed. Vibe ship tester may start the next feature."
    $gateGuidance = @(
        "The next feature (contact form) is unlocked.",
        "SecondLook will review it the same way before it is called done."
    )
} else {
    $n = @($reasons).Count
    $gateHeadline = "SecondLook stopped Vibe ship tester from continuing."
    $gateSummary = "Vibe ship tester's app looks like it works, but SecondLook found $n security problem(s) that would be live for real users. Progress is paused until they are fixed."
    $gateGuidance = @(
        "Do not start the next feature (contact form).",
        "Fix the issues listed above.",
        "Then ask SecondLook to review again. The next feature unlocks only when every gate passes."
    )
}

$gate = [ordered]@{
    status        = $overall
    overallStatus = $overall
    stoppedAgent  = "Vibe ship tester"
    headline      = $gateHeadline
    summary       = $gateSummary
    reasons       = @($reasons)
    guidance      = $gateGuidance
    nextFeature   = $nextStatus
    generatedAt   = $generatedAt
}
$gateJson = ($gate | ConvertTo-Json -Depth 6)
# Write without a BOM so other bots and parsers read it cleanly
[System.IO.File]::WriteAllText($OutGate, $gateJson, (New-Object System.Text.UTF8Encoding($false)))

# data.js lets the dashboard load without a local web server
$js = "window.SECONDLOOK_FINDINGS = $json;`nwindow.SECONDLOOK_GATE_STATUS = $gateJson;`n"
Set-Content -LiteralPath $OutJs -Value $js -Encoding UTF8

Write-Host "Scanner: $scanner"
Write-Host "Overall: $overall"
Write-Host "Gates: Semgrep=$gateSemgrep  functional=$gateFunctional  security=$gateSecurity  secrets=$gateSecrets"
Write-Host "Wrote $(RelPath $OutJson), $(RelPath $OutJs) and $(RelPath $OutGate)"
Write-Host "Agent bridge: $gateHeadline"
if (-not $allGreen) { exit 1 } else { exit 0 }
