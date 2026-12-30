"""Reading the marker forms the agent writes (design 016 §3.2)."""

from k8srca.facts import Fact
from k8srca.facts.render import (NOT_CHECKED, RANGE_LIMIT, bracket_claims, malformed_markers,
                                 normalise, render, uncited_numbers)

FACTS = [Fact("default/namespace", "pods_ready", {"pods": n, "ready": n},
              f"ns{n} has {n} pods, {n} with every container ready", id=f"F{n}",
              source={"tool": "k8s_get_pod_summaries", "n": n}) for n in range(1, 40)]


def test_a_slash_list_is_read_as_the_citations_it_names():
    assert normalise("cart and email [F17/F23].") == "cart and email [F17, F23]."
    assert [f.id for f in render("x [F17/F23]", FACTS).cited] == ["F17", "F23"]


def test_a_short_range_names_each_id_in_it():
    assert normalise("[F5-F8]") == "[F5, F6, F7, F8]"
    assert normalise("[F28–F31]") == "[F28, F29, F30, F31]"  # an en dash
    assert normalise("[F5-8]") == "[F5, F6, F7, F8]"


def test_a_mixed_list_expands_its_range():
    assert normalise("[F1,F7-F9]") == "[F1, F7, F8, F9]"


def test_a_range_past_the_limit_stays_off_form_and_flagged():
    long = f"[F1-F{RANGE_LIMIT + 1}]"
    assert normalise(long) == long
    assert malformed_markers(normalise(long)) == [long]
    assert normalise(f"[F1-F{RANGE_LIMIT}]").count("F") == RANGE_LIMIT


def test_a_backwards_range_stays_as_written():
    assert normalise("[F9-F5]") == "[F9-F5]"


def test_the_marker_form_is_unchanged():
    for ok in ("[F14, F15]", "[F7][F9]", "[F3]"):
        assert normalise(ok) == ok


def test_a_claim_in_brackets_is_never_rewritten():
    claim = "[F21 shows its last restart was 12 days ago]"
    assert normalise(claim) == claim
    assert bracket_claims(claim) == [claim]
    assert bracket_claims("[F23-F74]") == []  # ids only: not a claim


def test_the_figure_check_reads_the_normalised_list():
    # 23 is in F23, which only the slash list cites.
    assert uncited_numbers("cart restarted 23 times [F17/F23].", FACTS) == []


def test_a_surviving_claim_in_brackets_gets_no_note_and_the_not_checked_line():
    text = render("checkout is fine [F21 shows its last restart was 12 days ago]; "
                  "and ns3 has 3 pods [F3].", FACTS).text
    assert "[F21 shows its last restart was 12 days ago]" in text
    assert "ns21" not in text  # no note for the fact named inside the claim
    assert text.endswith(NOT_CHECKED)
    assert "[1] ns3 has 3 pods" in text


def test_the_not_checked_line_appears_with_no_cited_facts_too():
    assert render("[F2 says so]", FACTS).text.endswith(NOT_CHECKED)


def test_no_not_checked_line_without_a_claim_in_brackets():
    assert NOT_CHECKED not in render("x [F2] and [F1-F30]", FACTS).text
