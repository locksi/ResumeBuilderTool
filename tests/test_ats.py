import json

import pytest

from apps.ai_engine import gateway
from apps.ai_engine.models import AIRequest
from apps.ai_engine.providers import PROVIDERS, Completion
from apps.ai_engine.schemas import RewrittenBullets
from apps.ats_engine import integrity, optimizer
from apps.ats_engine.document_checks import check_pdf
from apps.ats_engine.job_analysis import analyze_job
from apps.ats_engine.scoring import score, stuffing
from apps.ats_engine.taxonomy import canonical_of, find_terms
from apps.resumes.builder import from_profile
from apps.resumes.render import html_to_pdf
from apps.resumes.schema import Header, ResumeContent, Section
from apps.resumes.templates_catalog import default_settings

JD = """Requirements
- RHCSA certification
- At least 3 years experience administering Linux
- Postgres
Nice to have
- Kubernetes experience is a plus
Responsibilities
- Administer Linux servers.
We are unable to sponsor visas. Must be based in Canada or the United States for this remote role."""


def test_synonyms_but_not_related_technologies():
    assert canonical_of("RHCSA") == "Red Hat Certified System Administrator"
    assert canonical_of("Postgres") == "PostgreSQL"
    assert set(find_terms("We use AD, CI/CD and IaC")) == {"Active Directory", "CI/CD", "Infrastructure as Code"}
    assert "PostgreSQL" not in find_terms("MySQL tuning")
    assert "Kubernetes" not in find_terms("Docker containers")
    assert "Java" not in find_terms("JavaScript")
    assert "Active Directory" not in find_terms("an ad campaign")


def test_negated_skills_are_not_requirements():
    result = analyze_job("X", "Requirements\n- Linux\nJava is not required for this role. No Python experience needed.")
    assert [r["term"] for r in result["requirements"]] == ["Linux"]


def test_synthetic_corpus_benchmark_does_not_regress():
    from scripts import benchmark_ats

    assert len(benchmark_ats.load("resumes")) >= 30 and len(benchmark_ats.load("jobs")) >= 30
    results = benchmark_ats.run()
    assert results["requirement_extraction"]["precision"] >= 0.98 and results["requirement_extraction"]["recall"] >= 0.98
    assert results["skill_matching"]["precision"] >= 0.98 and results["skill_matching"]["recall"] >= 0.98
    assert all(value >= 0.95 for value in results["resume_parsing"].values())
    assert results["layout_defects"]["clean_documents_flagged"] == 0


def test_job_requirements_are_classified_with_evidence():
    result = analyze_job("Senior Linux Administrator", JD)
    levels = {r["term"]: r["level"] for r in result["requirements"]}
    assert levels["Red Hat Certified System Administrator"] == "mandatory"
    assert levels["PostgreSQL"] == "mandatory"
    assert levels["Kubernetes"] == "preferred"
    assert result["min_years"] == 3 and result["sponsorship"] == "no" and result["seniority"] == "senior"
    assert set(result["remote_scope"]) == {"CA", "US"}
    assert all(r["evidence"] in JD for r in result["requirements"])


@pytest.mark.django_db
def test_integrity_rejects_fabrication(alex):
    content = from_profile(alex)
    assert integrity.check(content, alex) == []
    fake = content.model_copy(deep=True)
    fake.section("skills").keywords.append("Kubernetes")
    fake.section("experience").items[0].bullets.append("Reduced costs by 45% using Terraform.")
    fake.section("experience").items[0].title = "Head of Infrastructure"
    fake.section("certifications").items[0].title = "CCNP"
    fake.section("summary").text = "Engineer with 15 years of experience."
    problems = " | ".join(integrity.check(fake, alex))
    for expected in ("Kubernetes", "45%", "Terraform", "Head of Infrastructure", "CCNP", "15 years"):
        assert expected in problems, expected


@pytest.mark.django_db
def test_optimiser_improves_without_inventing(alex):
    job = analyze_job(
        "Infrastructure Engineer",
        "Requirements\n- RHCSA\n- Linux\n- Terraform\n- Grafana\nResponsibilities\n- Automate provisioning with Ansible.",
    )
    content = from_profile(alex)
    content.section("skills").keywords = ["Python", "Bash"]
    content.sections = [s for s in content.sections if s.type != "certifications"]
    for item in content.section("experience").items:
        item.bullets = ["Automated server provisioning with Ansible and Python scripts."]
    best, report = optimizer.optimise(content, job, alex, "ats_standard", default_settings())
    assert report["optimised_score"] > report["original_score"]
    assert "Terraform" in report["missing_qualifications"]
    assert "Terraform" not in best.plain_text()
    assert integrity.check(best, alex) == []
    again = optimizer.assess(best, job, alex, "ats_standard", default_settings())
    assert again["overall"] == report["optimised_score"], "scoring is reproducible"


@pytest.mark.django_db
def test_optimiser_rejects_hallucinating_ai(alex, monkeypatch):
    def lie(task, system, payload, schema, model, config=None):
        return Completion(json.dumps({"bullets": [b + " Led a 200 person Kubernetes migration." for b in payload["bullets"]]}), 1, 1, model)

    monkeypatch.setattr(PROVIDERS["mock"], "complete", lie)
    job = analyze_job("Engineer", "Requirements\n- Kubernetes\n- Linux")
    best, report = optimizer.optimise(from_profile(alex), job, alex, "ats_standard", default_settings())
    assert "Kubernetes" not in best.plain_text()
    assert any(r["change"] == "Tightened bullet wording" for r in report["rejected"])


def test_stuffing_and_hidden_text_detected():
    content = ResumeContent(header=Header(name="A"), sections=[Section(type="summary", title="Summary", text="Linux " * 20)])
    assert stuffing(content)
    hidden = (
        "<p>Visible resume text for a candidate with enough words to read.</p><p style='color:white'>Kubernetes Terraform AWS Azure</p>"
    )
    issues, _ = check_pdf(html_to_pdf(hidden))
    assert "hidden_text" in {i["code"] for i in issues}


def test_multi_column_and_corrupt_documents_detected():
    cell = "".join(f"<p>Administered Linux servers item {i}</p>" for i in range(20))
    html = f"<div style='display:flex;gap:60px'><div style='width:45%'>{cell}</div><div style='width:45%'>{cell}</div></div>"
    issues, _ = check_pdf(html_to_pdf(html))
    assert "columns" in {i["code"] for i in issues}
    assert check_pdf(b"%PDF-1.7 broken")[0][0]["code"] == "corrupt"


def test_scores_are_not_invented_for_absent_requirements():
    content = ResumeContent(header=Header(name="A"), sections=[Section(type="skills", title="Skills", keywords=["Linux"])])
    result = score(content, analyze_job("X", "Requirements\n- Linux"), [], 0, None)
    assert result["categories"]["preferred_keywords"] is None and "preferred_keywords" in result["not_applicable"]
    assert "not a verified employer ATS score" in result["disclaimer"]


@pytest.mark.django_db
def test_external_ai_needs_consent_and_budget(alex, settings, monkeypatch):
    from apps.candidates.models import CandidateConsent

    seen = {}

    def fake(task, system, payload, schema, model, config=None):
        seen["payload"] = json.dumps(payload)
        return Completion('{"bullets": ["ok"]}', 1000, 1000, model)

    monkeypatch.setattr(PROVIDERS["anthropic"], "complete", fake)
    settings.AI_PROVIDER = "anthropic"
    payload = {"bullets": [f"Contact {alex.email}"]}
    with pytest.raises(gateway.ConsentRequired):
        gateway.complete("rewrite_bullets", payload, RewrittenBullets, candidate=alex)
    CandidateConsent.objects.create(candidate=alex, kind="external_ai")
    gateway.complete("rewrite_bullets", payload, RewrittenBullets, candidate=alex)
    assert alex.email not in seen["payload"]
    gateway.complete("rewrite_bullets", payload, RewrittenBullets, candidate=alex)
    assert AIRequest.objects.count() == 1, "second call served from cache"
    settings.AI_DAILY_BUDGET_USD = 0
    with pytest.raises(gateway.BudgetExceeded):
        gateway.complete("rewrite_bullets", {"bullets": ["new"]}, RewrittenBullets, candidate=alex)


@pytest.mark.django_db
def test_invalid_ai_response_and_fallback(alex, settings, monkeypatch):
    monkeypatch.setattr(PROVIDERS["ollama"], "complete", lambda *a: Completion("not json", 1, 1, "m"))
    settings.AI_PROVIDER = "ollama"
    with pytest.raises(gateway.AIError):
        gateway.complete("rewrite_bullets", {"bullets": ["a"]}, RewrittenBullets, candidate=alex)
    settings.AI_FALLBACK_PROVIDER = "mock"
    result, meta = gateway.complete("rewrite_bullets", {"bullets": ["responsible for backups"]}, RewrittenBullets, candidate=alex)
    assert meta["provider"] == "mock" and result.bullets == ["Handled backups."]
    assert AIRequest.objects.filter(status="error").count() == 2
