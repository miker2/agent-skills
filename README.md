# `agent-skills` — Portable Agent Skills Collection

A personal, cross-device repository of reusable skills following the open **Agent Skills standard (`SKILL.md`)**, compatible out of the box with **Google Antigravity**, **Claude Code**, **OpenAI Codex**, and any other runtime that supports `SKILL.md` progressive disclosure.

---

## Included Skills

| Skill | Summary | Key Tools / Scripts |
|---|---|---|
| [`pcb-design-audit`](skills/pcb-design-audit/SKILL.md) | 9-gate post-layout KiCad PCB audit & pre-order sign-off: ERC/DRC, unbroken GND plane, strict Via-to-SMD dam & VIPPO audit, silkscreen & Value parity, blocking diff-pair topology check (coupling, reference copper, via parity, skew), copper voltage-drop solve, crosstalk extraction, FieldForge full-wave MoM EM sim, KiCost BOM/cost-down, parity-verified PCBA export, NextPCB HQDFM + live JLCPCB 3D inspection, and bench checks. | `check_prerequisites.py`, `audit_pcb_dfm.py`, `audit_diff_pairs.py`, `audit_power_drop.py`, `audit_si_geometry.py`, `run_fieldforge_si.py`, `export_pcba_package.py` |

---

## Cross-Agent Standard & Discovery Paths

Antigravity, Claude Code, and OpenAI Codex all support the same **`SKILL.md` directory format** (YAML frontmatter `name` & `description` + optional `scripts/` and `references/`), differing only in where they scan for user-level global skills:

| Agent / Runtime | User-Global Skill Path | Project-Local Path |
|---|---|---|
| **Universal Cross-Agent** | `~/.agents/skills/<skill>` | `.agents/skills/<skill>` |
| **Google Antigravity** | `~/.gemini/config/skills/<skill>` *(also reads `~/.agents/skills`)* | `.agents/skills/<skill>` |
| **Claude Code** | `~/.claude/skills/<skill>` | `.claude/skills/<skill>` |
| **OpenAI Codex** | `~/.codex/skills/<skill>` *(also reads `~/.agents/skills`)* | `.agents/skills/<skill>` |

`install.sh` / `install.ps1` automatically iterate over **every skill under `skills/*/`** and symlink (or copy) each one into all configured agent directories so a single `git pull` keeps every agent on every machine in sync.

---

## Install Across Devices

### Linux / macOS
```bash
git clone https://github.com/miker2/agent-skills.git ~/repos/agent-skills
cd ~/repos/agent-skills
./install.sh
```

Options:
- `./install.sh` — Symlinks all `skills/*/` into `~/.gemini/config/skills`, `~/.claude/skills`, `~/.codex/skills`, and `~/.agents/skills` *(default: `--all --symlink`)*
- `./install.sh --antigravity` / `--claude` / `--codex` / `--agents` — Install only for selected agent(s) (combinable)
- `./install.sh --skill <name>` — Install only a single named skill
- `./install.sh --copy` — Copy files instead of symlinking
- `./install.sh --target /path/to/repo/.agents/skills` — Install into a specific project workspace

### Windows (PowerShell)
```powershell
git clone https://github.com/miker2/agent-skills.git "$HOME\repos\agent-skills"
cd "$HOME\repos\agent-skills"
.\install.ps1
```
*(Copies by default on Windows so Administrator/Developer Mode is not required; pass `-Symlink` to link, or `-Agent antigravity,claude,codex,agents` to target specific runtimes.)*

---

## Adding a New Skill

1. Create `skills/<new-skill-name>/SKILL.md` with YAML frontmatter:
   ```markdown
   ---
   name: new-skill-name
   description: >-
     Clear third-person description of what the skill does and when an agent should activate it.
   ---
   ```
2. Put reusable CLI scripts in `skills/<new-skill-name>/scripts/` and bulky docs/checklists in `skills/<new-skill-name>/references/` using relative links (`./scripts/...`, `./references/...`), avoiding agent-specific slash commands so it works identically in Antigravity, Claude Code, and Codex.
3. Add it to the table in this `README.md`, commit, push, and run `./install.sh` on each device.

### Version bumps

Any change under `skills/` needs a higher `version` in `plugin.json` than `main` has: patch for fixes, minor for new checks or skills, major for breaking changes. One bump per branch is enough. A pre-commit hook checks this; enable it once per clone:

```bash
git config core.hooksPath .githooks
```

The same check runs on every pull request, so a clone without the hook is still caught.

---

## License
Published under the [Apache-2.0](LICENSE) license.
