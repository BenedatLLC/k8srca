"""Where a note says its evidence came from, in words a reader can check (design 017 §3.2).

A note ends with the object read, what was read and when, built from the saved
call: the tool, its arguments and its time. The agent writes none of it, and a
reader can read the same thing again with their own tools. The common tools get
a description written for each; any other tool is named with its arguments.

Arguments are printed as the agent wrote them, search patterns and queries
included, since those are what a reader needs to run the call again. The MCP
servers do not redact arguments, so anything in them that looks like a secret
is masked first (`mask`; design 017 §3.7).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

#: Keys and labels named like a credential: as a whole word, or the end of one
#: (`db_password`, `X-Api-Token`). Their value is masked.
_KEYS = r"(?:password|passwd|secret|token|apikey|api_key|auth|credential|private_key)"
_KEYED = re.compile(
    rf"(?i)(\b[\w.-]*{_KEYS}\b[\"']?\s*(?:=~|!=|=|:)\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&}})\]]+)")
_AUTH = re.compile(r"(?i)\b(Bearer|Basic)(\s+)[A-Za-z0-9._~+/=-]+")
#: An unbroken run of 32 or more base64 or hex characters: a key, a token, a
#: certificate body. It must hold a digit and a letter, and not start with `/`,
#: so a long metric name or a URL path is not mistaken for one; a random
#: 32-character key lacks a digit about once in 800.
_BLOB = re.compile(r"(?<![A-Za-z0-9+/=])(?!/)(?=[A-Za-z0-9+/]*\d)(?=[A-Za-z0-9+/]*[A-Za-z])"
                   r"[A-Za-z0-9+/]{32,}={0,2}(?![A-Za-z0-9+/=])")

MASK = "***"


def _quoted(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[0] + MASK + value[0]
    return MASK


def mask(text: str) -> str:
    """`text` with anything that looks like a secret printed as `***`."""
    text = _KEYED.sub(lambda m: m.group(1) + _quoted(m.group(2)), text)
    text = _AUTH.sub(lambda m: m.group(1) + m.group(2) + MASK, text)
    return _BLOB.sub(MASK, text)


def _masked_args(arguments: dict) -> dict:
    out = {}
    for k, v in (arguments or {}).items():
        if re.search(rf"(?i)(^|_){_KEYS}$", str(k)):
            out[k] = MASK
        elif isinstance(v, str):
            out[k] = mask(v)
        elif isinstance(v, list):
            out[k] = [mask(x) if isinstance(x, str) else x for x in v]
        else:
            out[k] = v
    return out


def when(at: str | None) -> str:
    """`read 16:50 UTC`, from an ISO 8601 time; empty when there is none."""
    if not at:
        return ""
    try:
        t = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
    except ValueError:
        return ""
    if t.tzinfo is not None:
        t = t.astimezone(timezone.utc)
    return f"read {t:%H:%M} UTC"


def _obj(a: dict, *names: str) -> str:
    ns = a.get("namespace")
    for n in names:
        if a.get(n):
            return f"{ns}/{a[n]}" if ns else str(a[n])
    return ""


def _in(a: dict) -> str:
    return f"in {a['namespace']}" if a.get("namespace") else "in every namespace"


def _lines(a: dict) -> str:
    parts = []
    if a.get("container"):
        parts.append(f"container {a['container']}")
    if a.get("tail") or a.get("tail_lines") or a.get("lines"):
        parts.append(f"last {a.get('tail') or a.get('tail_lines') or a.get('lines')} lines")
    if a.get("since") or a.get("since_seconds") or a.get("window"):
        s = a.get("since") or a.get("window") or f"{a['since_seconds']}s"
        parts.append(f"since {s}")
    if a.get("previous"):
        parts.append("the previous container")
    return ", ".join(parts)


def _generic(tool: str, a: dict) -> str:
    name = re.sub(r"^k8s_", "", tool) or "tool"
    args = ", ".join(f"{k}={json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v}"
                     for k, v in a.items())
    return f"{name}({args})"


def _common(tool: str, a: dict) -> str | None:
    t = re.sub(r"^k8s_", "", tool)
    if t in ("get_logs_for_pod_and_container", "get_logs_for_pod", "get_pod_logs"):
        extra = _lines(a)
        return f"logs of {_obj(a, 'pod_name', 'pod', 'name')}" + (f", {extra}" if extra else "")
    if t == "get_log_pattern_summary":
        parts = [f"log pattern summary of {_obj(a, 'pod_name', 'pod', 'name', 'workload')}"]
        if a.get("container"):
            parts.append(f"container {a['container']}")
        if a.get("pattern"):
            parts.append(f'pattern "{a["pattern"]}"')
        return ", ".join(parts)
    if t == "get_workload_report":
        kind = f"{a['kind']} " if a.get("kind") else ""
        return f"workload report for {kind}{_obj(a, 'name')}"
    if t == "get_events":
        parts = [f"events {_in(a)}"]
        if a.get("name") or a.get("involved_object"):
            parts.append(f"for {a.get('kind', '') + '/' if a.get('kind') else ''}"
                         f"{a.get('name') or a.get('involved_object')}")
        if a.get("event_type"):
            parts.append(f"{a['event_type']} only")
        return ", ".join(parts)
    if t == "get_pod_events":
        return f"events for pod {_obj(a, 'pod_name', 'pod', 'name')}"
    if t == "get_namespace_health":
        return f"namespace health of {a.get('namespace', 'every namespace')}"
    if t == "get_pod_summaries":
        return f"pod summaries {_in(a)}"
    if t == "get_node_summaries":
        return "node summaries"
    if t == "prom_query":
        at = f" at {a['time']}" if a.get("time") else ""
        return f"Prometheus query {a.get('promql', a.get('query', ''))}{at}"
    if t == "prom_query_range":
        rng = f" from {a['start']} to {a['end']}" if a.get("start") and a.get("end") else ""
        step = f", step {a['step']}" if a.get("step") else ""
        return f"Prometheus query {a.get('promql', a.get('query', ''))}{rng}{step}"
    return None


def describe(tool: str | None, arguments: dict | None, at: str | None = None) -> str:
    """The saved call in words: `logs of default/checkout-6vbdp, container checkout,
    last 100 lines, read 16:50 UTC`. Secret-looking argument values are masked."""
    a = _masked_args(arguments or {})
    text = (_common(tool or "", a) or _generic(tool or "", a)) if tool else "a tool result"
    stamp = when(at)
    return f"{text}, {stamp}" if stamp else text
