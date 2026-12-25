# Install Task Orchestrator

[English overview](README.md) · [Инструкция на русском](INSTALL.ru.md) · [Examples](EXAMPLES.md)

## Install with one link

[Open Task Orchestrator in Codex](https://rtdf8.github.io/task-orchestrator/). The page starts in English with the global rule, automatic updates and local statistics selected. Choose your settings and review the prepared request before sending it in the local app. You can also copy the request or send [the agent guide](INSTALL_FOR_AGENTS.md). No Git client is required. A link alone grants no permission to change a profile.

## Profile settings

The installer stores preferences in `skill-runtimes/task-orchestrator/settings.json`. For a manual installation without flags, the defaults are Adaptive, update notifications, no statistics and no routing summary. Existing selections are retained unless overridden. Run these examples in the installed skill directory. On Windows substitute `py -3.13` for `python3`.

~~~sh
python3 -I -B scripts/orchestrate.py status --offline
python3 -I -B scripts/orchestrate.py configure --mode adaptive --updates auto
python3 -I -B scripts/orchestrate.py configure --statistics on --show-report on
~~~

Each command changes only the named settings. For a live check omit `--offline`. To opt out use `--statistics off --show-report off --updates manual` with `configure`. With statistics enabled, the skill can meter consumption when measured counters are available and learn from verified paired evidence. [Local statistics](task-orchestrator/references/stats.md) · [Measurement](task-orchestrator/references/measurement.md) · [Strategy checks and rollback](task-orchestrator/references/harness.md) · [Adaptive routing](task-orchestrator/references/adaptive.md)

## Choose a setup

| Goal | Option | Changes profile guidance | Installs optional libraries |
| --- | --- | --- | --- |
| Use the skill across projects | Default | Yes | Yes |
| Leave profile guidance untouched | `--no-global-rule` | No | Yes |
| Install offline | `--core-only` | Yes | No |
| Copy only the core files | `--core-only --no-global-rule` | No | No |

You can also [copy the skill folder](#skill-only) with the built-in installer. A command-line option that skips a step leaves earlier changes in place. To undo the rule, use [removal](#removal).

## Default installation

[Download the latest stable distribution ZIP](https://github.com/RTDF8/task-orchestrator/releases/latest) and extract it, or clone the repository. Open the directory containing `install.py`. Review [the installation code](install.py), [the profile edit](task-orchestrator/scripts/activate.py) and [the optional packages](task-orchestrator/scripts/requirements.txt).

Use [Python](https://www.python.org/downloads/) 3.11 or newer. Python 3.13 is recommended. The full install needs venv, pip, internet access and compatible package wheels. You can install the core offline if your platform lacks wheels. The scripts need no OpenAI API key.

**Windows** — double-click `Install-Windows.cmd` or use PowerShell with Python 3.13.

~~~powershell
py -3.13 -I -B install.py
~~~

**macOS and Linux** — open a terminal in the extracted directory.

~~~sh
python3 -I -B install.py
~~~

On Linux you may need the venv package for your Python version. For other Python versions on Windows, substitute the matching Python launcher selector. If you have a separate Codex profile, set `CODEX_HOME` first or pass `--codex-home "path/to/profile"`. This targets a directory without switching the account in a running app.

## What changes

The destination is `CODEX_HOME`, with `~/.codex` as the default. Profiles sharing this directory also share the installed skill.

| Path inside the profile | Purpose |
| --- | --- |
| `skills/task-orchestrator/` | Skill instructions and scripts |
| `skill-runtimes/task-orchestrator/venv/` | Isolated Python environment for optional packages |
| `AGENTS.override.md` or `AGENTS.md` | One marked instruction to work directly by default and load the skill selectively |
| `skill-backups/` | Local copies before replacing an existing instruction file or updating a different skill version |

The installer selects a nonempty `AGENTS.override.md` first. Otherwise it uses `AGENTS.md`. It leaves `config.toml` alone. Running it again preserves an intact rule and stops on a damaged or customized block. If you later change which global file takes precedence, repeat activation. See [Codex instructions](https://learn.chatgpt.com/docs/agent-configuration/agents-md).

## Verify

Start a **new** chat. Check that `$task-orchestrator` appears in the skill picker. For a direct task there should be no skill preflight. To check explicit invocation, ask `$task-orchestrator explain how you compare costs`. Restart Codex if needed.

If the skill is missing, verify your active profile and workspace policies. If it is listed but the rule has no effect, check the active global instruction file, the project instructions and whether you used the skill-only method. If your client lacks subagents, the main chat can use the tools directly.

## Skill only

Ask Codex to install the nested directory with this prompt.

~~~text
$skill-installer Install https://github.com/RTDF8/task-orchestrator/tree/main/task-orchestrator
~~~

This copies the skill and skips the Python environment and global rule. Start a new chat after installation. Codex may discover the skill from its description. You can always request it explicitly when it is available.

To add the rule separately, run `python3 -I -B scripts/activate.py` from the installed skill folder. On Windows use `py -3.13 -I -B scripts/activate.py`. Add `--remove` to reverse this change. For optional readers, run the full installer from the repository root in the same profile.

For a shared repository, an alternative is to place the nested skill in `.agents/skills/task-orchestrator/`. Avoid duplicate installations. Set up dependencies for each machine, and use your team's project instructions if you want project-specific guidance. [How Codex uses skills](https://learn.chatgpt.com/docs/build-skills)

## Updates

To upgrade from v4.x or earlier, review the extracted 5.0 release. Run `py -3.13 -I -B install.py --update` on Windows or `python3 -I -B install.py --update` on macOS and Linux. Major versions require manual installation. The [team supervisor](task-orchestrator/references/team.md) needs Codex CLI with ChatGPT sign-in for live jobs. Installation does not start a team. The installer backs up and replaces only recognized unmodified blocks. Use `--no-global-rule` to leave the instructions alone.

The installer accepts the same preferences as the controller. Use `--update --mode adaptive --updates auto` for an upgrade with automatic compatible releases. Checks run at most once per UTC day on `plan --brief` or `start`. Auto mode trusts the GitHub publisher. It verifies the asset digest and refuses a new major version, changed dependencies or modified local files. See [forced checks, rollback and the optional SessionStart hook](task-orchestrator/references/adaptive.md#updates-and-an-optional-session-hook).

Download the new version and review the changes. Run the same install command with `--update` and your chosen flags. A different existing skill moves to a timestamped backup before replacement. If you previously used `--no-global-rule`, pass it again to keep that preference. Modified instruction blocks require manual review.

## Removal

1. From the extracted repository, run `python3 -I -B install.py --remove-rule` or `py -3.13 -I -B install.py --remove-rule` on Windows. Use the same profile as before. This leaves the skill available. A newly created instruction file can remain empty.
2. To uninstall the skill, move `skills/task-orchestrator` outside the skills directory. If no longer needed, remove its own `skill-runtimes/task-orchestrator` directory. Keep any backups you want.
3. Start a new chat. If you used a project-only installation, remove that copy and any rule you added to the project manually.
