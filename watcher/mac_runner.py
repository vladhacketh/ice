"""Warn when the Mac does not pick up the watcher at puck drop.

The workflow token cannot list self-hosted runners. The watch job is
queued on ice-mac, and this waits to see if that job leaves the queue.
A miss sends an error webhook. It does not start a GitHub-hosted watcher.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

_root = Path(__file__).resolve().parents[1]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))
if (_root / "icepath.py").is_file():
    import icepath  # noqa: F401

import webhook

ATTEMPTS = 6
PAUSE = 10
OFFLINE = "ice-mac is offline at puck drop"


def watch_state(payload) -> str:
    """started, queued, or missing. started means the Mac took the job."""
    jobs = payload.get("jobs") if isinstance(payload, dict) else None
    for job in jobs or []:
        if not isinstance(job, dict) or job.get("name") != "watch":
            continue
        if job.get("status") in ("in_progress", "completed"):
            return "started"
        return "queued"
    return "missing"


def wait_for_watch(fetch, attempts=ATTEMPTS, pause=PAUSE, sleep=time.sleep) -> str:
    state = "missing"
    for attempt in range(attempts):
        state = watch_state(fetch())
        if state == "started":
            return state
        if attempt + 1 != attempts:
            sleep(pause)
    return state


def _jobs(repo: str, token: str, run_id: str):
    url = f"https://api.github.com/repos/{repo}/actions/runs/{run_id}/jobs?per_page=100"
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + token,
            "User-Agent": "ice-paper",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"jobs HTTP {error.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise RuntimeError("jobs did not answer") from None
    if not isinstance(payload, dict):
        raise RuntimeError("jobs did not answer")
    return payload


def main() -> int:
    repo = (os.environ.get("GH_REPO") or os.environ.get("GITHUB_REPOSITORY") or "").strip()
    token = (os.environ.get("GH_TOKEN") or "").strip()
    run_id = (os.environ.get("GITHUB_RUN_ID") or "").strip()
    if not repo or not token or not run_id:
        webhook.error("runner", "could not read the watcher at puck drop")
        webhook.flush()
        print("could not read the watcher at puck drop", flush=True)
        return 0
    try:
        state = wait_for_watch(lambda: _jobs(repo, token, run_id))
    except RuntimeError:
        webhook.error("runner", "could not read the watcher at puck drop")
        webhook.flush()
        print("could not read the watcher at puck drop", flush=True)
        return 0
    if state != "started":
        webhook.error("runner", OFFLINE)
        webhook.flush()
        print(OFFLINE, flush=True)
        return 0
    print("ice-mac picked up the watcher", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
