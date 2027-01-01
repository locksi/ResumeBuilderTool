"""Behaviour added after the independent evaluation, and guards on the evaluation material itself."""

import pytest

from apps.ats_engine import integrity
from apps.ats_engine.job_analysis import analyze_job
from apps.ats_engine.requirements import met
from apps.ats_engine.similarity import tokens
from apps.documents.files import extract_text
from apps.documents.parsing import overlapping_dates, parse_resume
from apps.resumes.render import html_to_pdf
from scripts.ats_eval_data import load


def test_requirements_outside_the_skill_list_are_kept_and_matched():
    job = analyze_job("Chef", "Requirements\n- Menu development\n- Food cost control\n- Linux\nDuties\n- Run the kitchen")
    phrases = {r["term"]: r for r in job["requirements"] if r["kind"] == "phrase"}
    assert set(phrases) == {"Menu development", "Food cost control"}
    stems = set(tokens("Designed menus. Developed a seasonal menu and cost every dish."))
    assert met(phrases["Menu development"], set(), stems)
    assert not met(phrases["Food cost control"], set(), set(tokens("Poured concrete")))


def test_negated_and_benefit_wording_is_not_a_requirement():
    job = analyze_job("X", "Requirements\n- No experience needed\nBenefits\n- Free lunch")
    assert job["requirements"] == []


def test_two_column_pdf_is_read_one_column_at_a_time():
    side = "".join(f"<p>Side item {i}</p>" for i in range(14))
    main = "<h2>Work Experience</h2><p>Cook — Patty Palace</p><p>Jan 2020 – Present</p>" + "".join(
        f"<p>Prepared dishes for service number {i}</p>" for i in range(14)
    )
    html = f"<div style='display:flex;gap:24px'><div style='width:32%'>{side}</div><div style='width:66%'>{main}</div></div>"
    text, _ = extract_text("pdf", html_to_pdf("<h1>A Person</h1>" + html))
    assert "Side item 0\nSide item 1" in text
    job = parse_resume(text)["employment"][0]
    assert (job["title"], job["employer"]) == ("Cook", "Patty Palace")


def test_unfamiliar_heading_and_employer_first_order_still_parse():
    text = (
        "Jo Bloggs\njo@example.com\n\nMy Journey So Far\nBlue Lagoon Hotel\nFront Desk Agent\nJanuary 2022 - Present\n- Checked in guests\n"
    )
    job = parse_resume(text)["employment"][0]
    assert (job["title"], job["employer"], job["confidence"]) == ("Front Desk Agent", "Blue Lagoon Hotel", 0.4)


def test_overlapping_paid_roles_are_raised_but_volunteering_is_not():
    def role(title, start, end):
        return {"title": title, "start_date": start, "end_date": end, "kind": "work"}

    clash = overlapping_dates([role("Clerk", "2022-01-01", None), role("Officer", "2021-01-01", "2024-06-01")])
    assert clash and clash[0]["type"] == "overlapping_dates"
    assert not overlapping_dates([role("Clerk", "2022-01-01", None), role("Volunteer Tutor", "2021-01-01", None)])
    assert not overlapping_dates([role("A", "2020-01-01", "2021-01-01"), role("B", "2021-01-01", "2022-01-01")])


@pytest.mark.django_db
def test_unsupported_qualifications_and_results_are_flagged(alex):
    evidence = integrity.Evidence(alex)
    problems = integrity.statement_problems("Holds a doctorate and spearheaded a merger.", evidence)
    assert {"Unsupported claim: doctorate", "Unsupported claim: spearheaded"} <= set(problems)


def test_evaluation_splits_are_complete_and_disjoint():
    dev, test = load("dev"), load("test")
    for resumes, vacancies in (dev, test):
        assert len(resumes) == len(vacancies) == 55 and len({r.family for r in resumes}) == 11
        assert all(r.jobs and r.supported and r.unsupported for r in resumes) and all(v.spans for v in vacancies)
    assert not {r.family for r in dev[0]} & {r.family for r in test[0]}
    assert not {r.name for r in dev[0]} & {r.name for r in test[0]}
