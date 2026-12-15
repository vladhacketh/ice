"""Push the live logs to ice-paper while a watcher is still running.

The watch step used to commit only when it ended. This publishes
paper/log.json, paper/alerts.json, and bot/log.json on a side worktree,
so the process that is writing those files is left on its own checkout.

A push that loses to the puck-line job is not rebased as text. The tip
is fetched and the same snapshot is merged again by record identity.
Fade rows stay, watcher rows stay, and a retry does not insert a second
copy. The window still commits once more after the watch step ends.
"""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import argparse
import json
import os
import subprocess
import time

import paper_merge

INTERVAL = 300
ATTEMPTS = 3
WORKTREE = Path(os.environ.get("PAPER_WORKTREE", "/tmp/ice-paper-publish"))
START_LOG = Path(os.environ.get("PAPER_LOG_START", "/tmp/log-start.json"))
COMMIT_MESSAGE = "Log the goal paper alerts."


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _run(args, cwd, check=True):
    completed = subprocess.run(args, cwd=cwd, text=True, capture_output=True)
    if check and completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"{' '.join(args)} failed: {detail}")
    return completed


def read_json(path: Path):
    """Read one log. A half-written file is tried again, then skipped."""
    if not path.is_file():
        return None
    last = None
    for _try in range(5):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            last = error
            time.sleep(0.2)
    print(f"paper publish skipped {path.name}: {last}", flush=True)
    return None


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def combine(start_log, our_log, latest_log, our_alerts, latest_alerts, our_bot, latest_bot):
    """The three files as they should look on the tip.

    None means that side has no file. The log uses the watcher/fade
    section merge. The other two files union every record.
    """
    log = None
    if our_log is not None:
        log = paper_merge.merge_watcher(start_log or {}, our_log, latest_log or {})
    alerts = paper_merge.merge_tree(latest_alerts, our_alerts) if our_alerts is not None else None
    bot = paper_merge.merge_tree(latest_bot, our_bot) if our_bot is not None else None
    return log, alerts, bot


def _paths(root: Path):
    alert = os.environ.get("ALERT_LOG") or "paper/alerts.json"
    alert_path = Path(alert)
    if not alert_path.is_absolute():
        alert_path = root / alert_path
    log_path = alert_path.parent / "log.json"
    bot = os.environ.get("BOT_LOG") or "bot/log.json"
    bot_path = Path(bot)
    if not bot_path.is_absolute():
        bot_path = root / bot_path
    return alert_path, log_path, bot_path


def _prepare(repo: Path, dest: Path) -> None:
    _run(["git", "fetch", "origin", "ice-paper"], repo)
    if dest.exists() and (dest / ".git").exists():
        _run(["git", "fetch", "origin", "ice-paper"], dest)
        _run(["git", "reset", "--hard", "origin/ice-paper"], dest)
        _run(["git", "clean", "-fd"], dest)
        return
    if dest.exists():
        raise RuntimeError(f"{dest} is in the way of the ice-paper worktree")
    dest.parent.mkdir(parents=True, exist_ok=True)
    _run(["git", "worktree", "add", "--detach", str(dest), "origin/ice-paper"], repo)


def _apply(dest: Path, repo: Path) -> bool:
    """Merge the live files onto dest. True when there is something to commit."""
    alert_path, log_path, bot_path = _paths(repo)
    start_log = read_json(START_LOG) if START_LOG.is_file() else {}
    our_log = read_json(log_path)
    our_alerts = read_json(alert_path)
    our_bot = read_json(bot_path)
    if our_log is None and our_alerts is None and our_bot is None:
        print("paper publish: no live logs", flush=True)
        return False
    latest_log = read_json(dest / "paper" / "log.json")
    latest_alerts = read_json(dest / "paper" / "alerts.json")
    latest_bot = read_json(dest / "bot" / "log.json")
    log, alerts, bot = combine(
        start_log, our_log, latest_log, our_alerts, latest_alerts, our_bot, latest_bot,
    )
    changed = False
    if log is not None and log != (latest_log or {}):
        write_json(dest / "paper" / "log.json", log)
        changed = True
    if alerts is not None and alerts != (latest_alerts or {}):
        write_json(dest / "paper" / "alerts.json", alerts)
        changed = True
    if bot is not None and bot != (latest_bot or {}):
        write_json(dest / "bot" / "log.json", bot)
        changed = True
    return changed


def publish_once(root: Path | None = None) -> str:
    """One commit of the live logs, retried by re-merging onto the new tip."""
    repo = root or repo_root()
    dest = WORKTREE
    last = "no live logs"
    for attempt in range(1, ATTEMPTS + 1):
        _prepare(repo, dest)
        if not _apply(dest, repo):
            print("paper publish: nothing new", flush=True)
            return "unchanged"
        _run(["git", "config", "user.name", "ice-paper"], dest)
        _run(["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"], dest)
        present = [
            name for name in ("paper/log.json", "paper/alerts.json", "bot/log.json")
            if (dest / name).is_file()
        ]
        if not present:
            print("paper publish: nothing new", flush=True)
            return "unchanged"
        _run(["git", "add", "--", *present], dest)
        staged = _run(["git", "diff", "--cached", "--quiet"], dest, check=False)
        if staged.returncode == 0:
            print("paper publish: nothing new", flush=True)
            return "unchanged"
        _run(["git", "commit", "-m", COMMIT_MESSAGE], dest)
        pushed = _run(["git", "push", "origin", "HEAD:ice-paper"], dest, check=False)
        if pushed.returncode == 0:
            print("paper publish: pushed", flush=True)
            return "pushed"
        detail = (pushed.stderr or pushed.stdout or "").strip()
        print(f"paper publish push failed, attempt {attempt}: {detail}", flush=True)
        last = detail or "push failed"
        if attempt != ATTEMPTS:
            time.sleep(attempt * 5)
    raise RuntimeError(f"ice-paper push failed: {last}")


def publish_forever(seconds: int) -> None:
    while True:
        time.sleep(seconds)
        try:
            publish_once()
        except Exception as error:
            print(f"paper publish failed: {error}", flush=True)


def main(argv) -> int:
    parser = argparse.ArgumentParser(description="Publish the live paper logs to ice-paper.")
    parser.add_argument("--every", type=int, default=0, help="Repeat after this many seconds.")
    parser.add_argument("--once", action="store_true", help="Publish one snapshot and exit.")
    args = parser.parse_args(argv)
    if args.every:
        publish_forever(args.every)
        return 0
    publish_once()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
