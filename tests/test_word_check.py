"""The check for comparison and status words (design 016 §3.3), and the
classification of every fact key it reads."""

import ast
from pathlib import Path

from k8srca.facts import Fact
from k8srca.facts.words import KINDS, PREFIXES, kinds, problem, unbacked, words_in

FACTS_DIR = Path(__file__).resolve().parents[1] / "src" / "k8srca" / "facts"


def comparison(leader=("kube-system",), running=True, statement=None, fid="F9"):
    statement = statement or ("Of the 7 namespaces the cluster listed at 00:01:48, all 7 read in "
                              "one call at 00:01:49: kube-system has the most pods (16) and the "
                              "most Running (16); then openebs, 9 (9 Running)")
    return Fact("cluster/namespaces", "pods_by_namespace",
                {"leader": list(leader), "leader_unique": len(leader) == 1,
                 "running_counted": running}, statement, id=fid,
                source={"tool": "comparison of k8s_get_pod_summaries results"})


READY = Fact("kube-system/namespace", "pods_ready", {"pods": 16, "ready": 16},
             "kube-system has 16 pods, 16 with every container ready", id="F2")
PHASE = Fact("kube-system/namespace", "pods_phase", {"Running": 16},
             "kube-system has 16 pods: 16 Running", id="F3")
NAMES = Fact("cluster/namespaces", "namespaces", ["default", "kube-system"],
             "the cluster has 2 namespaces: default, kube-system", id="F1")
AGENT = Fact("default/Workload/payment", "process_logged_fatal_error", True,
             "payment's log shows an uncaught RangeError", id="F11", by="agent")


def flagged(answer, facts):
    return [(f.word, f.group) for f in unbacked(answer, facts)]


def test_example_1_the_ready_fact_backs_neither_most_nor_running():
    # Design 016 §3.5, example 1: the posted answer cited kube-system's pods_ready fact.
    assert flagged("**kube-system** has the most running pods, with **16** [F2].", [READY]) == [
        ("most", "leader"), ("running", "status")]


def test_example_1_the_comparison_fact_backs_both():
    assert flagged("**kube-system** has the most running pods, with **16** [F9].",
                   [comparison()]) == []


def test_a_partial_comparison_names_no_leader_and_backs_no_leader_word():
    partial = comparison(leader=(), statement="Of the 7 namespaces the cluster listed at "
                         "00:01:48, 2 read: kube-system 16 pods (16 Running), openebs 9 (9 Running)")
    assert ("most", "leader") in flagged("kube-system has the most pods [F9].", [partial])


def test_a_tie_backs_most_but_not_the_only_or_no_other():
    tie = comparison(leader=("kube-system", "openebs"),
                     statement="kube-system and openebs have the most pods (9 each)")
    assert flagged("kube-system has the most pods [F9].", [tie]) == []
    assert flagged("kube-system is the only namespace with 9 pods [F9].", [tie]) == [
        ("the only", "leader")]
    assert flagged("No other namespace has as many pods [F9].", [tie]) == [("no other", "leader")]
    assert flagged("kube-system is the only namespace with 16 pods [F9].", [comparison()]) == []


def test_fewest_needs_the_word_in_the_comparison():
    assert flagged("sregym has the fewest pods [F9].", [comparison()]) == [("fewest", "leader")]


def test_a_quantifier_needs_an_aggregate_fact_not_the_namespace_list():
    assert flagged("all namespaces are healthy [F1].", [NAMES]) == [("all", "quantifier")]
    assert flagged("every pod in kube-system is ready [F2].", [READY]) == []


def test_a_status_word_needs_a_fact_that_counts_that_phase():
    assert flagged("16 pods are running [F3].", [PHASE]) == []
    assert flagged("no pod has failed [F3].", [PHASE]) == [("failed", "status")]
    no_phase = comparison(running=False)
    assert flagged("kube-system has the most running pods [F9].", [no_phase]) == [
        ("running", "status")]


def test_facts_the_agent_recorded_never_back_the_words():
    assert flagged("every life since then ends the same way [F11].", [AGENT]) == [
        ("every", "quantifier")]


def test_each_sentence_reads_its_own_citations():
    answer = "kube-system has 16 pods [F9]. It has the most pods."
    assert flagged(answer, [comparison()]) == [("most", "leader")]


def test_a_sentence_with_a_word_and_no_marker_is_flagged():
    assert flagged("All nodes are Ready.", [READY]) == [("all", "quantifier")]


def test_words_match_whole_and_most_likely_is_not_a_comparison():
    assert words_in("**Most likely:** the install almost finished") == []
    assert words_in("ALL of them") == [("all", "quantifier")]
    assert words_in("the only one") == [("the only", "leader")]


def test_next_steps_are_not_checked():
    assert flagged("ns has 2 pods [F2].\n\n**Next steps:** restart all pods.", [READY]) == []


def test_the_revision_prompt_asks_for_one_listing_when_a_leader_word_fails():
    flags = unbacked("kube-system has the most pods [F2].", [READY])
    text = problem(flags, [READY])
    assert '"most"' in text and "get_pod_summaries" in text
    assert problem([], [READY]) is None


def test_an_unlisted_key_backs_nothing():
    assert kinds(Fact("x", "something_new", 1, "x", id="F1")) == frozenset()


# -- every key the facts layer states is classified (design 016 §3.3) ------------

def stated_keys() -> tuple[set[str], set[str]]:
    """The keys the facts layer's code constructs, and the prefixes of those it
    builds from a pattern, read from its syntax tree."""
    keys, prefixes = set(), set()
    for path in FACTS_DIR.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "Fact"):
                continue
            k = node.args[1] if len(node.args) > 1 else next(
                (kw.value for kw in node.keywords if kw.arg == "key"), None)
            if isinstance(k, ast.Constant):
                keys.add(k.value)
            elif isinstance(k, ast.JoinedStr) and isinstance(k.values[0], ast.Constant):
                prefixes.add(k.values[0].value)
            else:
                raise AssertionError(f"{path.name}:{node.lineno}: a fact key the test cannot read")
    return keys, prefixes


def test_every_key_the_facts_layer_states_is_classified():
    keys, prefixes = stated_keys()
    assert keys - set(KINDS) == set(), "classify these keys in words.KINDS"
    assert prefixes - set(PREFIXES) == set(), "classify these prefixes in words.PREFIXES"


#: Keys classified ahead of the code that states them: the comparison fact,
#: which plan 016's step 2 builds.
PLANNED = {"pods_by_namespace"}


def test_every_classified_key_is_one_the_facts_layer_states():
    keys, prefixes = stated_keys()
    assert set(KINDS) - keys - PLANNED == set(), "these keys in words.KINDS are stated nowhere"
    assert set(PREFIXES) - prefixes == set()
