"""Quotes from tool results as evidence (design 017): the quote marker, the
figures check's rules, the lookup, source notes with secrets masked, and the
working marker. All on synthetic results and facts."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from k8srca.evidence import EvidenceRecord
from k8srca.facts import Fact, FactLog
from k8srca.facts import figures as fig
from k8srca.facts.lookup import locate
from k8srca.facts.render import MAX_WORDS, check_figures, render, render_workspace, uncited_numbers
from k8srca.facts.results import Result, load
from k8srca.facts.sources import describe, mask
from k8srca.review import answer_problems

MINUS = "\u2212"
LOG = "\n".join([
    '2026-12-28T16:49:58Z level=info msg="starting checkout"',
    '2026-12-28T16:50:02Z level=error msg="dial tcp kafka:9999: connect: connection refused"',
    '[2026-12-28T16:50:05.112Z] "POST /api/checkout HTTP/1.1" 504 UT response_timeout 15000ms',
    '[2026-12-28T16:50:06.200Z] "GET /api/products HTTP/1.1" 200 - via_upstream 12ms',
])


def _result(text=None, structured=None):
    content = [SimpleNamespace(type="text", text=text)] if text is not None else []
    return SimpleNamespace(content=content, structured_content=structured, is_error=False)


def _session(tmp_path: Path, sid="sesn_1") -> Path:
    rec = EvidenceRecord(tmp_path, sid)
    rec.write("k8s_get_workload_report", {"namespace": "default", "name": "checkout"},
              _result(structured={"name": "checkout", "memory_limit": "1433Mi",
                                  "age": "P3DT20H22M7S"}))
    rec.write("k8s_get_logs_for_pod_and_container",
              {"namespace": "default", "pod_name": "checkout-6vbdp", "container": "checkout",
               "tail": 100}, _result(text=LOG))
    log = FactLog(tmp_path)
    log.add([Fact("default/Deployment/checkout", "ready", {"ready": 0},
                  "checkout: 0 of 1 pods ready")],
            {"tool": "k8s_get_workload_report", "n": 1, "at": "2026-12-28T16:50:00+00:00",
             "args": {"namespace": "default", "name": "checkout"}})
    log.add([Fact("default/Deployment/checkout", "memory_limit", "20Mi",
                  "checkout: memory limit 20Mi")], {"tool": "k8s_get_workload_report", "n": 1})
    log.add([Fact("default/Deployment/checkout", "gomemlimit", "16MiB",
                  "checkout: GOMEMLIMIT=16MiB")], {"tool": "k8s_get_workload_report", "n": 1})
    return tmp_path


# -- the quote marker (017 §3.1) --------------------------------------------------------

def test_a_quote_in_its_result_becomes_a_note_with_its_source(tmp_path):
    ws = _session(tmp_path)
    answer = ('checkout cannot reach its broker [F1][R2: "dial tcp kafka:9999:   '
              'connect: connection refused"].')
    r = render(answer, FactLog(ws).facts, load(ws))
    assert r.prose == "checkout cannot reach its broker [1][2]."
    notes = r.text.split("*Evidence*\n")[1].splitlines()
    assert notes[0] == ("[1] checkout: 0 of 1 pods ready (workload report for default/checkout, "
                        "read 16:50 UTC)")
    assert notes[1].startswith('[2] "dial tcp kafka:9999: connect: connection refused" '
                               "(logs of default/checkout-6vbdp, container checkout, "
                               "last 100 lines, read ")
    assert "R2" not in r.text and "F1" not in r.text


def test_the_quote_ends_at_the_first_closing_mark(tmp_path):
    ws = _session(tmp_path)
    r = render('504s on checkout [R2: "POST /api/checkout HTTP/1.1" 504 UT response_timeout"].',
               [], load(ws))
    assert [q.problem for q in r.quotes] == [None]
    assert r.quotes[0].text == 'POST /api/checkout HTTP/1.1" 504 UT response_timeout'
    # A quote cannot hold "]: the marker ends there.
    cut = render('x [R2: "msg="]dial tcp"].', [], load(ws))
    assert cut.quotes[0].text == "msg="


def test_a_quote_of_json_escaped_text_prints_without_its_escapes(tmp_path):
    rec = EvidenceRecord(tmp_path, "sesn_1")
    line = '"POST /api/checkout HTTP/1.1" 504 UT response_timeout'
    rec.write("k8s_get_log_pattern_summary", {"namespace": "otel-demo", "pod_name": "fp"},
              _result(text=json.dumps({"samples": [line]}, indent=2)))
    escaped = line.replace('"', '\\"')
    text = render_workspace(f'it times out [R1: "{escaped}"].', tmp_path)
    assert f'[1] "{line}" (' in text


def test_a_quote_is_checked_against_the_structured_content_too(tmp_path):
    ws = _session(tmp_path)
    assert render('[R1: "memory_limit": "1433Mi"]', [], load(ws)).quotes[0].problem is None
    assert render('[R1: "P3DT20H22M7S"]', [], load(ws)).quotes[0].problem is None


@pytest.mark.parametrize("marker, problem", [
    ('[R2: "dial tcp kafka:9998"]', "is not in result 2 as written"),
    ('[R7: "dial tcp kafka:9999"]', "names no result 7"),
    ('[R2: "ok"]', "is 2 characters"),
    ('[R2: "' + "x" * 201 + '"]', "is 201 characters"),
])
def test_a_quote_that_does_not_count_is_a_finding_and_gets_no_note(tmp_path, marker, problem):
    ws = _session(tmp_path)
    r = render(f"it fails {marker}.", [], load(ws))
    assert problem in r.quotes[0].problem
    assert r.prose == "it fails." and "*Evidence*" not in r.text
    assert any(marker in p and problem in p for p in answer_problems(f"it fails {marker} [F1].", ws))


def test_a_result_cited_without_a_quote_is_sent_back(tmp_path):
    ws = _session(tmp_path)
    assert any("[R2] cite a result without a quote" in p
               for p in answer_problems("it fails [R2] [F1].", ws))


def test_a_follow_up_can_quote_a_result_from_an_earlier_turn(tmp_path):
    ws = _session(tmp_path)
    # A later turn's container opens a new record on the same session; it numbers on.
    EvidenceRecord(ws, "sesn_1").write("k8s_get_events", {"namespace": "default"},
                                       _result(text="Warning BackOff"))
    results = load(ws)
    assert sorted(results) == [1, 2, 3]
    answer = 'as before, it is refused [F1][R2: "connect: connection refused"].'
    assert render(answer, FactLog(ws).facts, results).quotes[0].problem is None
    assert answer_problems(answer, ws) == []


def test_quotes_do_not_count_toward_the_length(tmp_path):
    ws = _session(tmp_path)
    r = render("word " * (MAX_WORDS - 1) + '[R2: "dial tcp kafka:9999: connect: connection refused"]',
               [], load(ws))
    assert r.words == MAX_WORDS - 1


# -- the figures check (017 §3.3) -----------------------------------------------------

def _unsourced(answer, texts):
    """The figures of the answer that no rule sources from the texts."""
    said = fig.Said.of(texts)
    out = []
    for line in answer.splitlines():
        found = fig.figures(line)
        for f in found:
            f.passed = fig.direct(f, said)
        for f in found:
            inputs = [g for g in fig.inputs_of(f.sentence)
                      if g.token != f.token and fig.direct(g, said)]
            if f.passed is None and not fig.worked_out(f, inputs):
                out.append(f.token)
    return out


def test_a_figure_in_a_cited_quote_passes(tmp_path):
    ws = _session(tmp_path)
    facts, results = FactLog(ws).facts, load(ws)
    quoted = 'it connects to port 9999 [R2: "dial tcp kafka:9999: connect: connection refused"].'
    assert uncited_numbers(quoted, facts, results) == []
    assert uncited_numbers("it connects to port 9999 [F1].", facts, results) == ["9999"]


def test_times_dates_and_durations_are_read_whole():
    said = ["the first error at 2026-10-31T23:13:57.893Z; age P3DT20H22M7S"]
    assert _unsourced("it began at 23:13:57, on 2026-10-31, 3d20h ago", said) == []
    assert _unsourced("it began at 23:13, on 2026\u201110\u201131", said) == []
    assert _unsourced("it began at 23:14:57", said) == ["23:14:57"]
    assert _unsourced("it is 3d21h old", said) == ["3d21h"]
    # Its pieces are no longer figures of their own.
    assert [f.token for f in fig.figures("at 23:13:57")] == ["23:13:57"]


def test_the_same_value_in_another_format_passes():
    said = ["memory limit 1433Mi; timeout 15000ms; used 1503238553600m"]
    assert _unsourced("a 1.4Gi limit, a 15s timeout, 1.4GiB used", said) == []
    assert _unsourced("a 1.5Gi limit", said) == ["1.5Gi"]
    assert _unsourced("about 1.45Gi", said) == []  # within 5% after "about"
    assert _unsourced("a 14s timeout", said) == ["14s"]
    assert _unsourced("restarting for 12+ days", ["age 13d"]) == []
    assert _unsourced("restarting for 14+ days", ["age 13d"]) == ["14"]


def test_a_figure_worked_out_in_its_sentence_passes():
    said = ["513 requests failed", "517 requests", "at 23:12:52", "at 23:20:25",
            "limit 20Mi", "GOMEMLIMIT=16MiB"]
    assert _unsourced("checkout failed 513 of 517 times (99.2%)", said) == []
    assert _unsourced("checkout failed 513/517 times (99.2%)", said) == []
    assert _unsourced("from 23:12:52 to 23:20:25, about 7.5 minutes", said) == []
    assert _unsourced("a 20Mi limit with GOMEMLIMIT at 16MiB leaves ~4MiB", said) == []
    # Not from figures in another sentence, nor from inputs with no source.
    assert _unsourced("It failed 513 times. That is 99.2% of requests.", said) == ["99.2%"]
    assert _unsourced("checkout failed 512 of 517 times (99.2%)", said) == ["512", "99.2%"]


# -- the lookup (017 §3.4) ------------------------------------------------------------------

def test_the_finding_names_an_uncited_fact_or_offers_a_line(tmp_path):
    ws = _session(tmp_path)
    facts, results = FactLog(ws).facts, load(ws)
    text = "\n".join(answer_problems(
        "checkout has a 20Mi limit [F1]. Its POST /api/checkout requests get 504 [F1].", ws))
    assert "These figures are in no fact or quote it cites: 20Mi, 504." in text
    assert "- 20Mi is stated by F2: cite it." in text
    assert '- 504 is in result 2: quote the line, as [R2: "' in text
    f = next(x for x in check_figures("POST /api/checkout requests get 504 [F1].", facts, results)
             if x.token == "504")
    found = locate(f, facts, results)
    assert found.kind == "result" and found.where == 2
    assert "POST /api/checkout" in found.quote and "504" in found.quote
    assert "GET /api/products" not in found.quote and len(found.quote) <= 200


def test_a_figure_with_a_unit_is_not_looked_up_by_its_number_alone(tmp_path):
    EvidenceRecord(tmp_path, "sesn_1").write("k8s_get_pod_summaries", {},
                                             _result(text="ip 100.64.0.1 node kind-worker"))
    f = fig.figures("throttled 100% of the time")[0]
    assert locate(f, [], load(tmp_path)) is None


def test_one_or_two_digits_are_looked_up_in_facts_only(tmp_path):
    ws = _session(tmp_path)
    f = fig.figures("it restarted 12 times")[0]
    assert f.short() and locate(f, [], load(ws)) is None


# -- sources (017 §3.2) -------------------------------------------------------------------

def test_a_note_says_what_was_read_in_words_a_reader_can_check():
    assert describe("k8s_get_service_summaries", {"namespace": "default"}) == \
        "get_service_summaries(namespace=default)"
    assert describe("prom_query_range", {"promql": "rate(x[5m])", "start": "a", "end": "b"},
                    "2026-12-28T16:50:11Z") == \
        "Prometheus query rate(x[5m]) from a to b, read 16:50 UTC"
    read = Result(n=2, tool="k8s_get_logs_for_pod_and_container",
                  arguments={"namespace": "default", "pod_name": "checkout-6vbdp"}, text=["x"])
    f = Fact("default/Workload/ad", "k", True, "ad's log ends after its banner", by="agent",
             id="F9", source={"n": 2})
    assert "(the agent's reading of logs of default/checkout-6vbdp)" in \
        render("it stops [F9].", [f], {2: read}).text


SECRETS = {
    'container_memory_working_set_bytes{token="tok3n-value"}': "tok3n-value",
    "rate(http_requests{db_password='hunter2'}[5m])": "hunter2",
    "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.e30.abc": "eyJhbGciOiJIUzI1NiJ9",
    "api_key: s3cr3t-api-key": "s3cr3t-api-key",
    "key AKIAIOSFODNN7EXAMPLEaB3dE4fG5hJ6kL7mN8p": "AKIAIOSFODNN7EXAMPLEaB3dE4fG5hJ6kL7mN8p",
    "Basic dXNlcjpwYXNzd29yZA==": "dXNlcjpwYXNzd29yZA==",
}


@pytest.mark.parametrize("planted, secret", SECRETS.items())
def test_no_planted_secret_reaches_a_rendered_note(tmp_path, planted, secret):
    rec = EvidenceRecord(tmp_path, "sesn_1")
    rec.write("prom_query", {"promql": planted, "time": "now"}, _result(text="value 42 found"))
    rec.write("k8s_get_log_pattern_summary",
              {"namespace": "default", "pod_name": "ad", "pattern": planted},
              _result(text="pattern matched 17 lines"))
    text = render_workspace('[R1: "value 42 found"] and [R2: "matched 17 lines"]', tmp_path)
    assert "*Evidence*" in text and secret not in text and "***" in text


def test_ordinary_queries_and_patterns_are_printed_as_written():
    for q in ['sum by (pod) (container_memory_working_set_bytes{namespace="default"})',
              "kube_pod_container_status_restarts_total", " 503 UC ", "error|timeout",
              "/api/v1/namespaces/default/pods/checkout-546dd7dbd9-6vbdp"]:
        assert mask(q) == q


# -- the working marker (017 §3.5, choice e) ---------------------------------------------

def test_a_working_that_matches_sources_its_figure_and_gets_a_note(tmp_path):
    ws = _session(tmp_path)
    facts, results = FactLog(ws).facts, load(ws)
    answer = f"Its limit leaves ~4MiB of headroom [= F2 {MINUS} F3]."
    r = render(answer, facts, results)
    assert [w.status for w in r.workings] == ["matches"]
    assert uncited_numbers(answer, facts, results) == []
    assert f"worked out as [1] {MINUS} [2]" in r.text
    assert "[= " not in r.prose
    assert answer_problems(answer, ws) == []


def test_a_working_that_differs_or_cannot_be_read_is_sent_back(tmp_path):
    ws = _session(tmp_path)
    wrong = answer_problems("It leaves ~7MiB of headroom [= F2 - F3] [F1].", ws)
    assert any("not the 7MiB before it" in p for p in wrong)
    bad = answer_problems("It leaves ~4MiB of headroom [= F2 minus F3] [F1].", ws)
    assert any("cannot be evaluated" in p for p in bad)
    unknown = answer_problems("It leaves ~4MiB of headroom [= F2 - F40] [F1].", ws)
    assert any("F40 names no fact" in p for p in unknown)
