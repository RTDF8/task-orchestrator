"""Enable or remove the Task Orchestrator rule for the current local Codex profile."""
import argparse
import datetime as dt
import os
from pathlib import Path
import stat
import tempfile

BEGIN = "<!-- task-orchestrator:begin -->"
END = "<!-- task-orchestrator:end -->"
RULE = """## Task coordination

Reuse verified results on unchanged inputs. Compute and check locally in one pass. Keep simple tasks direct. Open $task-orchestrator on request or before costly separable work likely to save at least 20% each in tokens and credits. Respect user constraints."""
RU_RULE = """## Координация задач

Повторно используй проверенные результаты для неизменных данных. Считай и проверяй локально за один проход. Простые задачи выполняй напрямую. Открывай $task-orchestrator по просьбе пользователя или перед дорогой отделимой работой с ожидаемой экономией от 20% и токенов, и кредитов. Учитывай ограничения пользователя."""
V40_RULE = """## Task coordination

Work directly by default. For local files, combine any needed task and schema reads in one call. Compute and verify in one pass, returning only essential evidence. On Windows prefer PowerShell or py -3 when available. Load $task-orchestrator on request or for expensive separable work likely to save both tokens and credits. Respect user constraints."""
V40_RU_RULE = """## Координация задач

Работай напрямую. Для локальных файлов при необходимости совмести чтение задания и краткий пример структуры в одном вызове. Считай и проверяй за один проход, возвращай только нужные доказательства. В Windows предпочитай PowerShell или py -3 при наличии. Открывай $task-orchestrator по просьбе пользователя или для дорогой отделимой работы с ожидаемой экономией и токенов, и кредитов. Учитывай ограничения пользователя."""
V30_RULE = """## Task coordination

In the main chat, before starting any multi-step task, read and apply the SKILL.md for $task-orchestrator alongside any relevant specialist skills. Consider what to delegate, the cost of available models and how much reasoning each step needs. Handle simple requests directly. Respect explicit instructions, including requests to work without subagents."""
# Recognize the original Russian block without overwriting local customizations.
LEGACY_RULE = """## Координация задач

В основном чате перед началом любой многоэтапной задачи открой и примени SKILL.md навыка $task-orchestrator вместе с нужными профильными навыками. Оцени, что выгодно делегировать, стоимость доступных моделей и подходящую глубину рассуждения. Простые запросы выполняй напрямую. Соблюдай явные указания пользователя, включая просьбу работать без агентов."""
RU_BLOCK = (BEGIN + "\n" + RU_RULE + "\n" + END + "\n").encode("utf-8")
V40_BLOCK = (BEGIN + "\n" + V40_RULE + "\n" + END + "\n").encode("utf-8")
V40_RU_BLOCK = (BEGIN + "\n" + V40_RU_RULE + "\n" + END + "\n").encode("utf-8")
V30_BLOCK = (BEGIN + "\n" + V30_RULE + "\n" + END + "\n").encode("utf-8")
BLOCK = (BEGIN + "\n" + RULE + "\n" + END + "\n").encode("utf-8")
LEGACY_BLOCK = (BEGIN + "\n" + LEGACY_RULE + "\n" + END + "\n").encode("utf-8")


def read_file(path):
    if path.is_symlink() or path.resolve().parent != path.parent:
        raise ValueError(f"Linked instructions require a manual review: {path}")
    if not path.exists():
        return None
    if not path.is_file():
        raise ValueError(f"Expected a regular instruction file at {path}")
    data = path.read_bytes()
    if b"\x00" in data:
        raise ValueError(f"Expected UTF-8 text: {path}")
    data.decode("utf-8-sig")
    return data


def prepare(home, remove=False):
    """Make edits in memory first. Never rewrite a customized or damaged block."""
    edits = []
    for name in ("AGENTS.override.md", "AGENTS.md"):
        path = home / name
        before = read_file(path)
        data = before or b""
        if name == "AGENTS.override.md" and not data.decode("utf-8-sig").strip():
            continue
        nl = b"\r\n" if data.count(b"\r\n") > data.count(b"\n") / 2 else b"\n"
        n1, n2 = data.count(BEGIN.encode()), data.count(END.encode())
        if (n1,n2) not in ((0,0),(1,1)):
            raise ValueError(f"Unexpected Task Orchestrator markers in {path}. Nothing was overwritten.")
        if n1:
            variants = (b.replace(b"\n", ending) for b in (BLOCK, RU_BLOCK, V40_BLOCK, V40_RU_BLOCK, V30_BLOCK, LEGACY_BLOCK)
                        for ending in (b"\n", b"\r\n"))
            block = next((b for b in variants if b in data), None)
            if block is None:
                raise ValueError(f"Task Orchestrator block was customized in {path}. Review it manually.")
            if remove:
                start=data.index(block)
                before_block=data[:start]
                for ending in (b"\r\n",b"\n"):
                    if before_block.endswith(ending):
                        before_block=before_block[:-len(ending)]
                        break
                edits.append((path,before,before_block+data[start+len(block):]))
            else:
                canonical = block.replace(b"\r\n", b"\n")
                if canonical in (LEGACY_BLOCK, V30_BLOCK, V40_BLOCK, V40_RU_BLOCK):
                    target = RU_BLOCK if canonical in (LEGACY_BLOCK, V40_RU_BLOCK) else BLOCK
                    ending = b"\r\n" if b"\r\n" in block else b"\n"
                    edits.append((path, before, data.replace(block, target.replace(b"\n", ending), 1)))
        elif not remove:
            block = BLOCK.replace(b"\n",nl)
            edits.append((path,before,data + (nl if data else b"") + block))
        if not remove:
            break
    return edits


def commit(home, edits):
    if not edits:
        print("No changes to global instructions needed.")
        return
    for path,before,after in edits:
        if read_file(path)!=before:
            raise ValueError(f"File changed during setup. Retry: {path}")
        home.mkdir(parents=True,exist_ok=True)
        mode=0o600
        if before is not None:
            mode=stat.S_IMODE(path.stat().st_mode)
            folder=home/"skill-backups"/"task-orchestrator-instructions"
            if folder.resolve()!=folder:
                raise ValueError("Check the linked backup directory manually.")
            folder.mkdir(mode=0o700,parents=True,exist_ok=True)
            stamp=dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            backup=folder/(path.name+"."+stamp+".bak")
            with backup.open("xb") as f:
                f.write(before)
            backup.chmod(0o600)
            print("Local backup:",backup)
        temp=None
        try:
            with tempfile.NamedTemporaryFile(dir=home,prefix=".task-orchestrator-",delete=False) as f:
                temp=Path(f.name)
                f.write(after)
                f.flush()
                os.fsync(f.fileno())
            temp.chmod(mode)
            if read_file(path)!=before:
                raise ValueError(f"File changed during setup. Retry: {path}")
            os.replace(temp,path)
        finally:
            if temp is not None and temp.exists():
                temp.unlink()
        print("Updated:",path)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-home",type=Path,help="Profile directory (default: CODEX_HOME or ~/.codex).")
    parser.add_argument("--remove",action="store_true",help="Remove only the managed instruction, keeping the skill.")
    args=parser.parse_args()
    home=(args.codex_home or Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")).expanduser().resolve()
    if not args.remove:
        roots=[home/"skills",Path.home()/".agents"/"skills"]
        if not any((root/"task-orchestrator"/"SKILL.md").is_file() for root in roots):
            raise ValueError("Install the task-orchestrator skill in this profile first.")
    commit(home,prepare(home,remove=args.remove))
    print("Start a new Codex chat to load the updated instructions.")


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError) as error:
        raise SystemExit(f"Could not configure Task Orchestrator: {error}")
