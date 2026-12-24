"""Offline Checkmk v0.1.0 exercise. No site, credentials, or real transport."""
from hashlib import sha256
from http.client import HTTPException
import json
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock


# Only run the known release. Do not import an installed notification script.
DIGEST = "33d554f24aff75dc01dfd21f659f7e7dc087ffde8c2c150baf5958f47c53e685"


def load_hook():
    path = Path(__file__).resolve().with_name("wxpusher_spt")
    if path.is_symlink() or not path.is_file():
        raise SystemExit("Put a regular copy of wxpusher_spt v0.1.0 beside this file.")
    source = path.read_bytes()
    if sha256(source).hexdigest() != DIGEST:
        raise SystemExit("Use the original wxpusher_spt from v0.1.0. Check SHA256SUMS.")
    hook = ModuleType("checkmk_exercise")
    exec(compile(source, "wxpusher_spt", "exec"), hook.__dict__)
    return hook


# Each row represents a separate call, including the repeated recovery at the end.
# Input: object, event, label, simulated response. Expected: status, code, text stem.
CASES = [
    ("HOST", "PROBLEM", "R02", "ok", "ACCEPTED", 0, "host problem"),
    ("HOST", "RECOVERY", "R02", "ok", "ACCEPTED", 0, "host recovered"),
    ("SERVICE", "PROBLEM", "R07", "ok", "ACCEPTED", 0, "service problem"),
    ("SERVICE", "RECOVERY", "R07", "ok", "ACCEPTED", 0, "service recovered"),
    ("SERVICE", "CUSTOM", "R07", "-", "SKIPPED", 0, ""),
    ("HOST", "DOWNTIMESTART", "R02", "-", "SKIPPED", 0, ""),
    ("SERVICE", "RECOVERY", "R7", "-", "CONFIG", 2, ""),
    ("SERVICE", "RECOVERY", "R07", "denied", "FINAL", 2, "service recovered"),
    ("SERVICE", "RECOVERY", "R07", "timeout", "TRANSIENT", 1, "service recovered"),
    ("SERVICE", "RECOVERY", "R07", "429", "TRANSIENT", 1, "service recovered"),
    ("SERVICE", "RECOVERY", "R07", "ok", "ACCEPTED", 0, "service recovered"),
]


def run_case(hook, number, case):
    kind, event, label, reply, expected, code, stem = case
    env = {
        "NOTIFY_WHAT": kind,
        "NOTIFY_NOTIFICATIONTYPE": event,
        "NOTIFY_PARAMETER_1": label,
    }
    # Substitute dependencies only inside the private module. Keep notify, send
    # and accepted intact. No real site path or process environment is supplied.
    hook.os = None
    hook.read_token = Mock(return_value="offline")
    factory = Mock()
    client = SimpleNamespace(HTTPSConnection=factory, HTTPException=HTTPException)
    hook.http = SimpleNamespace(client=client)
    connection = factory.return_value
    response = connection.getresponse.return_value
    response.status = 429 if reply == "429" else 200
    response.read.return_value = json.dumps({
        "code": 1000, "data": [{"code": 1001 if reply == "denied" else 1000}]
    }).encode("ascii")
    if reply == "timeout":
        connection.getresponse.side_effect = TimeoutError

    outcome = hook.notify(env)
    attempts = connection.request.call_count
    counts = (hook.read_token.call_count, factory.call_count, attempts,
              connection.getresponse.call_count, connection.close.call_count)
    if counts != (int(bool(stem)),) * 5:
        raise AssertionError(f"Row {number}: unexpected credential or request count")
    if outcome != getattr(hook, expected) or outcome[0] != code:
        raise AssertionError(f"Row {number}: unexpected hook result")
    text = ""
    if attempts:
        method, _, raw, _ = connection.request.call_args.args
        body = json.loads(raw)
        text = f"Checkmk {stem} [{label}]. Check the dashboard."
        if method != "POST" or body != {"spt": "offline", "content": text}:
            raise AssertionError(f"Row {number}: unexpected request body")
    print(f"{number:2} {kind:7} {event:13} {label:4} {reply:7} "
          f"{attempts:4} {outcome[0]:4} {expected}")
    return text


def main():
    hook = load_hook()
    print(" # Kind    Event         Rule Mock    POST Exit Result")
    texts = [run_case(hook, i, case) for i, case in enumerate(CASES, 1)]
    print("\nFirst four simulated messages:")
    for text in texts[:4]:
        print(text)
    print("\nOffline checks passed. No real requests.")


if __name__ == "__main__":
    main()
