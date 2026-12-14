"""The runner audit stays in the workflows and the chain limit. Rules stay put."""

import sys
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if (_ice_root / "icepath.py").is_file():
    if str(_ice_root) not in sys.path:
        sys.path.insert(0, str(_ice_root))
    import icepath  # noqa: F401

import os
import sys

import yaml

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
    test_fade_workflow()
    print("runner audit checks passed")
