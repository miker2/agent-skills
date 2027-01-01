#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODE="symlink"
ONLY_SKILL=""
CUSTOM_TARGET=""
AGENTS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --symlink)     MODE="symlink"; shift ;;
    --copy)        MODE="copy"; shift ;;
    --all)         AGENTS=(antigravity claude codex agents); shift ;;
    --antigravity) AGENTS+=(antigravity); shift ;;
    --claude)      AGENTS+=(claude); shift ;;
    --codex)       AGENTS+=(codex); shift ;;
    --agents)      AGENTS+=(agents); shift ;;
    --skill)       ONLY_SKILL="$2"; shift 2 ;;
    --target)      CUSTOM_TARGET="$2"; shift 2 ;;
    -h|--help)
      cat <<'EOF'
Usage: ./install.sh [options]

Options:
  --symlink          Symlink skills into target dirs (default; git pull updates automatically)
  --copy             Copy skill directories instead of symlinking
  --all              Install for Antigravity, Claude Code, Codex, and ~/.agents/skills (default)
  --antigravity      Install into ~/.gemini/config/skills
  --claude           Install into ~/.claude/skills
  --codex            Install into ~/.codex/skills
  --agents           Install into ~/.agents/skills
  --skill <name>     Install only one specific skill under skills/<name>
  --target <dir>     Install skills directly into a custom skills directory (e.g. .agents/skills)
EOF
      exit 0
      ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [[ -n "$CUSTOM_TARGET" ]]; then
  DEST_DIRS=("$CUSTOM_TARGET")
else
  if [[ ${#AGENTS[@]} -eq 0 ]]; then
    AGENTS=(antigravity claude codex agents)
  fi
  DEST_DIRS=()
  for a in "${AGENTS[@]}"; do
    case "$a" in
      antigravity) DEST_DIRS+=("$HOME/.gemini/config/skills") ;;
      claude)      DEST_DIRS+=("$HOME/.claude/skills") ;;
      codex)       DEST_DIRS+=("$HOME/.codex/skills") ;;
      agents)      DEST_DIRS+=("$HOME/.agents/skills") ;;
    esac
  done
fi

SKILLS=()
for d in "$REPO_DIR/skills"/*/; do
  [[ -f "$d/SKILL.md" ]] || continue
  name="$(basename "$d")"
  if [[ -n "$ONLY_SKILL" && "$name" != "$ONLY_SKILL" ]]; then
    continue
  fi
  SKILLS+=("$name")
done

if [[ ${#SKILLS[@]} -eq 0 ]]; then
  echo "No matching skills found under $REPO_DIR/skills/" >&2
  exit 1
fi

for skill in "${SKILLS[@]}"; do
  src="$REPO_DIR/skills/$skill"
  for dest_root in "${DEST_DIRS[@]}"; do
    mkdir -p "$dest_root"
    dest="$dest_root/$skill"
    rm -rf "$dest"
    if [[ "$MODE" == "symlink" ]]; then
      ln -s "$src" "$dest"
      echo "  [symlink] $dest -> $src"
    else
      cp -a "$src" "$dest"
      echo "  [copy]    $src -> $dest"
    fi
  done
done

echo "Installed ${#SKILLS[@]} skill(s) (${SKILLS[*]}) across ${#DEST_DIRS[@]} target(s)."
