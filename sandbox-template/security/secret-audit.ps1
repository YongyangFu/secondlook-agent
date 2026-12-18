param(
    [string]$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path,
    [string[]]$Paths
)

$skipDirNames = @("node_modules", ".git", "fixtures")
$skipPathParts = @("dashboard\data", "dashboard/data")
$skipNameMatch = '(?i)(\.env\.example|package-lock\.json|yarn\.lock|pnpm-lock\.yaml|\.png|\.jpg|\.jpeg|\.gif|\.webp|\.pdf|\.zip|\.woff2?)$'

if (-not $Paths -or $Paths.Count -eq 0) {
    $Paths = @(Join-Path $Root "demo\target-app\server.js")
}

$patterns = @(
    @{ Type = "stripe_key";   Regex = 'sk_live_[A-Za-z0-9]+|sk_test_[A-Za-z0-9]+' },
    @{ Type = "aws_key";      Regex = 'AKIA[0-9A-Z]{16}' },
    @{ Type = "google_key";   Regex = 'AIza[0-9A-Za-z\-_]{20,}' },
    @{ Type = "github_token"; Regex = 'ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]+' },
    @{ Type = "slack_token";  Regex = 'xox[baprs]-[A-Za-z0-9-]+' },
    @{ Type = "private_key";  Regex = '-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----' },
    @{ Type = "password_assignment"; Regex = '(?i)(password|passwd|secret|api[_-]?key|token)\s*=\s*[''"][^''"]{8,}[''"]' }
)

function ShouldSkip([string]$FullName) {
    $rel = $FullName.Substring($Root.Length).TrimStart("\", "/")
    foreach ($part in $skipDirNames) {
        if ($rel -match "[\\/]$part[\\/]" -or $rel -match "^$part[\\/]") { return $true }
    }
    foreach ($part in $skipPathParts) {
        if ($rel -like "*$part*") { return $true }
    }
    if ([IO.Path]::GetFileName($FullName) -match $skipNameMatch) { return $true }
    return $false
}

function Redact([string]$text) {
    if ($text.Length -le 16) { return ($text.Substring(0, [Math]::Min(4, $text.Length)) + "...") }
    return ($text.Substring(0, 10) + "...")
}

$matches = @()
$files = @()
foreach ($p in $Paths) {
    if (Test-Path $p -PathType Container) {
        $files += Get-ChildItem -Path $p -Recurse -File -ErrorAction SilentlyContinue
    } elseif (Test-Path $p -PathType Leaf) {
        $files += Get-Item $p
    }
}

foreach ($file in $files) {
    if (ShouldSkip $file.FullName) { continue }
    $lines = @(Get-Content -LiteralPath $file.FullName -ErrorAction SilentlyContinue)
    for ($i = 0; $i -lt $lines.Count; $i++) {
        $line = $lines[$i]
        foreach ($pat in $patterns) {
            if ($line -match $pat.Regex) {
                $rel = $file.FullName
                if ($rel.StartsWith($Root)) {
                    $rel = $rel.Substring($Root.Length).TrimStart("\", "/")
                }
                $matches += [pscustomobject]@{
                    file    = $rel.Replace("\", "/")
                    line    = $i + 1
                    type    = $pat.Type
                    excerpt = (Redact $line.Trim())
                }
                break
            }
        }
    }
}

$report = [pscustomobject]@{
    ok      = ($matches.Count -eq 0)
    scanned = @($files | ForEach-Object { $_.FullName })
    matches = $matches
}

$report | ConvertTo-Json -Depth 6
if ($matches.Count -gt 0) { exit 1 } else { exit 0 }
