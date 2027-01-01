param(
    [switch]$Symlink,
    [string[]]$Agent = @("antigravity", "claude", "codex", "agents"),
    [string]$Skill = "",
    [string]$Target = ""
)

$ErrorActionPreference = "Stop"
$RepoDir = Split-Path -Parent $MyInvocation.MyCommand.Path

$DestRoots = @()
if ($Target) {
    $DestRoots += $Target
} else {
    foreach ($a in $Agent) {
        switch ($a.ToLower()) {
            "antigravity" { $DestRoots += (Join-Path $HOME ".gemini\config\skills") }
            "claude"      { $DestRoots += (Join-Path $HOME ".claude\skills") }
            "codex"       { $DestRoots += (Join-Path $HOME ".codex\skills") }
            "agents"      { $DestRoots += (Join-Path $HOME ".agents\skills") }
            default       { throw "Unknown agent target: $a" }
        }
    }
}

$SkillDirs = Get-ChildItem -Path (Join-Path $RepoDir "skills") -Directory | Where-Object {
    (Test-Path (Join-Path $_.FullName "SKILL.md")) -and (-not $Skill -or $_.Name -eq $Skill)
}

if (-not $SkillDirs) {
    throw "No matching skills found under $RepoDir\skills"
}

foreach ($sd in $SkillDirs) {
    foreach ($root in $DestRoots) {
        if (-not (Test-Path $root)) { New-Item -ItemType Directory -Path $root -Force | Out-Null }
        $dest = Join-Path $root $sd.Name
        if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
        if ($Symlink) {
            New-Item -ItemType SymbolicLink -Path $dest -Target $sd.FullName | Out-Null
            Write-Host "  [symlink] $dest -> $($sd.FullName)"
        } else {
            Copy-Item -Recurse -Force $sd.FullName $dest
            Write-Host "  [copy]    $($sd.FullName) -> $dest"
        }
    }
}

Write-Host "Installed $($SkillDirs.Count) skill(s) across $($DestRoots.Count) target(s)."
