"""The runner audit stays in the workflows and the chain limit. Rules stay put."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import os
import subprocess
import sys

import yaml

import mac_runner
import puck_path

sys.path.insert(0, os.path.dirname(__file__))

import alert

ROOT = os.path.dirname(os.path.dirname(__file__))


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def load(name):
    with open(os.path.join(ROOT, ".github", "workflows", name), encoding="utf-8") as handle:
        doc = yaml.safe_load(handle)
    # YAML 1.1 reads the workflow key "on" as True.
    if True in doc and "on" not in doc:
        doc["on"] = doc.pop(True)
    return doc


def test_chain_limit():
    check(alert.MAX_CHAIN == 6, "the watcher still stops after two windows")
    check("buy the first taker ask" in alert.RULES_PLAIN, "the frozen goal-alert sentence moved")


def test_goal_alert_workflow():
    doc = load("goal-alert.yml")
    cron = doc["on"]["schedule"][0]["cron"]
    check("16,17,18,19,20,21" in cron, "the afternoon backup hours are missing")
    gate = doc["jobs"]["gate"]
    watch = doc["jobs"]["watch"]
    check(watch["timeout-minutes"] == 350, "the watch job can still be killed at the default")
    for job in (gate, watch):
        checkout = next(step for step in job["steps"] if str(step.get("uses", "")).startswith("actions/checkout"))
        check(checkout["with"]["ref"] == "main", "a kick branch is still the code that runs")
    decide = next(step for step in gate["steps"] if step.get("id") == "decide")
    script = decide["run"]
    check("Starting anyway" in script and 'echo "start=yes"' in script, "a failed run list still stops the watcher")
    check("Treating it as busy" in script and "busy=1" in script, "an unreadable jobs list is ignored")
    check("This run stops. The next cron will try." not in script, "the old fail-closed sentence is still there")
    names = [step.get("name") for step in watch["steps"]]
    dispatch = names.index("Ask the puck-line job to run")
    note = names.index("Note the window on fade-kick")
    check(dispatch < note, "the fade-kick push still runs before the dispatch")
    fade_push = watch["steps"][note]
    check(fade_push.get("continue-on-error") is True, "a missing fade-kick can still fail the job")
    for name in (
        "Commit the log on ice-paper",
        "Chain the next window if games are still on",
        "Ask the puck-line job to run",
        "Note the window on fade-kick",
    ):
        step = next(item for item in watch["steps"] if item.get("name") == name)
        check(step.get("if") == "always()", f"{name} does not run after a failure")
    upload = next(step for step in watch["steps"] if step.get("name") == "Upload the alert log")
    check(upload["uses"].startswith("actions/upload-artifact"), "the alert log is not saved as an artifact")
    check(upload["with"]["if-no-files-found"] == "ignore", "a missing alert log fails the upload")
    chain = next(step for step in watch["steps"] if step.get("name") == "Chain the next window if games are still on")
    ask = watch["steps"][dispatch]
    check("for attempt in 1 2 3" in chain["run"] and "goal-alert.yml" in chain["run"], "the chain dispatch does not retry")
    check("for attempt in 1 2 3" in ask["run"] and "paper-fade.yml" in ask["run"], "the fade dispatch does not retry")
    check("/tmp/alert-final" in ask["run"], "a no-op watch still starts the puck-line job")
    billing = [step for step in gate["steps"] + watch["steps"] if step.get("name") == "Note a short or failed job"]
    check(len(billing) == 2, "a short or failed job is not reported")
    check(all("report_billing" in step["run"] for step in billing), "the billing note is not an error event")
    check(all("origin/main:watcher/webhook.py" in step["run"] for step in billing), "the billing note imports webhook from the log branch")
    check(all("sys.path.insert(0,\"backtest\")" not in step["run"] for step in billing), "the billing note still imports from the working tree")
    check(all("elapsed\" -ge 5" not in step["run"] and "elapsed\" -lt 5" not in step["run"] for step in billing), "a fast success is still called a billing kill")
    triggers = set(doc["on"])
    check("pull_request" not in triggers and "pull_request_target" not in triggers, "a pull request can start the watcher")
    check(doc["on"]["push"]["branches"] == ["main", "watch-kick"], "the kick branch list changed")
    check(gate["runs-on"] == "ubuntu-latest", "the gate left GitHub-hosted runners")
    check(watch["runs-on"] == ["self-hosted", "ice-mac"], "the watcher can fall back to a GitHub-hosted runner")
    check("ubuntu-latest" not in str(watch["runs-on"]), "the watcher still names ubuntu-latest")
    allowed = "github.event_name == 'schedule'"
    check(allowed in watch["if"] and "workflow_dispatch" in watch["if"] and "workflow_run" in watch["if"], "the watcher accepts an event that is not on the list")
    check("pull_request" not in watch["if"], "the watcher if names a pull request")
    check("refs/heads/main" in watch["if"], "a push of another branch can run the watcher")
    guard = next(step for step in watch["steps"] if step.get("name") == "Accept only this repo on main")
    check("vladhacketh/ice" in guard["run"] and "refs/heads/main" in guard["run"], "the Mac guard does not check the repo and ref")
    check(not any(str(step.get("uses", "")).startswith("actions/setup-python") for step in watch["steps"]), "the Mac job uses setup-python")
    check("apt-get" not in "\n".join(step.get("run") or "" for step in watch["steps"]), "the Mac job uses apt-get")
    check("job_python.sh" in "\n".join(step.get("run") or "" for step in watch["steps"]), "the Mac job does not build a venv")
    check("puck_path.py" in "\n".join(step.get("run") or "" for step in watch["steps"]), "puck drop does not check geoblock")
    ready = doc["jobs"]["mac-ready"]
    check(ready["runs-on"] == "ubuntu-latest", "the offline check runs on the Mac")
    check("mac_runner.py" in ready["steps"][-1]["run"], "an offline Mac does not send a webhook")
    check(watch["if"] == ready["if"], "the offline check runs when the watcher does not")
    hand = next(step for step in gate["steps"] if step.get("name") == "Hand a kick branch to the Mac")
    check("--ref main" in hand["run"] and "goal-alert.yml" in hand["run"], "a kick branch starts the watcher on itself")


def _guard(script, repo, ref):
    env = os.environ.copy()
    env["GITHUB_REPOSITORY"] = repo
    env["GITHUB_REF"] = ref
    return subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)


def test_mac_guard_and_offline():
    watch = load("goal-alert.yml")["jobs"]["watch"]
    proof = load("polymarket-proof.yml")["jobs"]["proof"]
    script = next(step for step in watch["steps"] if step.get("name") == "Accept only this repo on main")["run"]
    other = next(step for step in proof["steps"] if step.get("name") == "Accept only this repo on main")["run"]
    check(script == other, "the proof guard does not match the watcher guard")
    check(_guard(script, "vladhacketh/ice", "refs/heads/main").returncode == 0, "main was refused")
    check(_guard(script, "other/ice", "refs/heads/main").returncode != 0, "another repo was accepted")
    check(_guard(script, "vladhacketh/ice", "refs/pull/1/merge").returncode != 0, "a pull request ref was accepted")
    check(_guard(script, "vladhacketh/ice", "refs/heads/watch-kick").returncode != 0, "watch-kick was accepted on the Mac")
    queued = {"jobs": [{"name": "watch", "status": "queued"}, {"name": "mac-ready", "status": "in_progress"}]}
    started = {"jobs": [{"name": "watch", "status": "in_progress"}]}
    check(mac_runner.watch_state(queued) == "queued", "a queued watcher looked started")
    check(mac_runner.watch_state(started) == "started", "a started watcher looked queued")
    check(mac_runner.watch_state({"jobs": []}) == "missing", "a missing watcher looked queued")
    seen = []

    def fetch():
        seen.append(1)
        return queued

    state = mac_runner.wait_for_watch(fetch, attempts=2, pause=0, sleep=lambda _seconds: None)
    check(state == "queued" and len(seen) == 2, "the offline wait did not retry")
    seen.clear()

    def fetch_started():
        seen.append(1)
        if len(seen) == 1:
            return queued
        return started

    state = mac_runner.wait_for_watch(fetch_started, attempts=3, pause=0, sleep=lambda _seconds: None)
    check(state == "started" and len(seen) == 2, "the wait did not stop once the Mac took the job")


def test_puck_drop_geoblock():
    class Clear:
        def geoblock(self):
            return {"blocked": False, "country": "UA", "region": "30", "ip": "1.2.3.4"}

    class Blocked:
        def geoblock(self):
            return {"blocked": True, "country": "US", "region": "VA", "ip": "9.9.9.9"}

    class Silent:
        def geoblock(self):
            raise RuntimeError("down")

    check(puck_path.blocked_reason(Clear()) is None, "a clear path was blocked")
    check(puck_path.blocked_reason(Blocked()) == "geoblock US-VA 9.9.9.9 at puck drop", "a block was not named")
    check(puck_path.blocked_reason(Silent()) == "geoblock did not answer at puck drop", "a miss was ignored")
    check(
        puck_path.startup_reason({"POLYMARKET_RELAY_URL": "https://relay.example"}) == "relay url and token are both required",
        "a half-set relay was accepted",
    )


def test_proof_workflow():
    doc = load("polymarket-proof.yml")
    triggers = set(doc["on"])
    check(triggers == {"workflow_dispatch"}, "the proof job is not dispatch-only")
    choice = doc["on"]["workflow_dispatch"]["inputs"]["runner"]
    check(choice["default"] == "ice-mac", "the proof defaults off the Mac")
    check(choice["options"] == ["ice-mac", "github"], "the proof runner choices changed")
    proof = doc["jobs"]["proof"]
    check("pull_request" not in proof["if"], "the proof if names a pull request")
    check("workflow_dispatch" in proof["if"] and "refs/heads/main" in proof["if"], "the proof allowlist dropped an allowed event")
    runs_on = proof["runs-on"]
    check("ice-mac" in runs_on and "self-hosted" in runs_on and "ubuntu-latest" in runs_on, "the proof runner expression dropped a choice")
    check("inputs.runner == 'github'" in runs_on, "github is the default proof runner")
    setup = next(step for step in proof["steps"] if str(step.get("uses", "")).startswith("actions/setup-python"))
    check(setup["if"] == "inputs.runner == 'github'", "setup-python runs on the Mac")
    check("apt-get" not in "\n".join(step.get("run") or "" for step in proof["steps"]), "the proof job uses apt-get")
    script = "\n".join(step.get("run") or "" for step in proof["steps"])
    check("job_python.sh client" in script, "the proof job does not install the pinned client")
    check("origin/ice-paper:bot/log.json" in script, "the proof does not read the live order log")
    check("_load_secure_client" in script, "the proof does not check the client import")


def test_espn_backfill_workflow():
    doc = load("espn-backfill.yml")
    triggers = set(doc["on"])
    check(triggers == {"schedule", "workflow_dispatch"}, "the backfill is not a manual and scheduled job")
    crons = [item["cron"] for item in doc["on"]["schedule"]]
    check("17 9 * * *" in crons and "47 13 * * *" in crons, "the backfill is not after the slate")
    job = doc["jobs"]["backfill"]
    check(job["runs-on"] == "ubuntu-latest", "the backfill does not run on a GitHub-hosted runner")
    check(doc["permissions"]["contents"] == "write", "the backfill cannot push ice-paper")
    script = "\n".join(step.get("run") or "" for step in job["steps"])
    check("python3 watcher/espn_backfill.py" in script, "the backfill script is not the job")
    check("apt-get" not in script, "the backfill job uses apt-get")
    check(doc["concurrency"]["group"] == "espn-backfill", "two backfills can write the log at once")
    check(doc["concurrency"]["cancel-in-progress"] is False, "a running backfill can be cancelled")


def test_fade_workflow():
    doc = load("paper-fade.yml")
    group = doc.get("concurrency") or {}
    check(group.get("group") == "paper-fade" and group.get("cancel-in-progress") is False, "two fade jobs can write the log at once")
    track = doc["jobs"]["track"]
    checkout = next(step for step in track["steps"] if str(step.get("uses", "")).startswith("actions/checkout"))
    check(checkout["with"]["ref"] == "main", "fade-kick is still the code that runs")
    commit = next(step for step in track["steps"] if step.get("name") == "Commit the log on ice-paper")
    check("git pull --rebase origin ice-paper" in commit["run"], "the fade log push does not rebase")
    check("for attempt in 1 2 3" in commit["run"], "the fade log push does not retry")
    billing = next(step for step in track["steps"] if step.get("name") == "Note a short or failed job")
    check(billing.get("if") == "always()" and "report_billing" in billing["run"], "a short fade job is not reported")
    check("origin/main:watcher/webhook.py" in billing["run"], "the fade billing note imports webhook from the log branch")
    check('sys.path.insert(0,"backtest")' not in billing["run"], "the fade billing note still imports from the working tree")


if __name__ == "__main__":
    test_chain_limit()
    test_goal_alert_workflow()
    test_mac_guard_and_offline()
    test_puck_drop_geoblock()
    test_proof_workflow()
    test_espn_backfill_workflow()
    test_fade_workflow()
    print("runner audit checks passed")
