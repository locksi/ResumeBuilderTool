import pytest

from apps.jobs import ingest, matching, ranking
from apps.jobs.raw import RawJob


def test_bm25_prefers_the_document_sharing_rare_words():
    documents = ["Linux server administration and Bash", "Retail sales assistant", "Server of meals in a restaurant"]
    scores = ranking.bm25("Linux server Bash", documents)
    assert ranking.positions(scores) == [0, 2, 1] and scores[1] == 0


def test_fusion_rewards_agreement_and_ignores_missing_methods():
    # First in both stays first; the other two tie, since each is second once and third once.
    first, second, third = ranking.fuse([3, 2, 1], [100, 1, 2], None)
    assert first > second == third
    assert ranking.fuse(None, None) == []


def test_metrics_for_a_perfect_and_an_empty_list():
    perfect = ranking.metrics([True] * 5 + [False] * 5, 5)
    assert (perfect["precision_at_5"], perfect["mrr"], perfect["ndcg_at_10"]) == (1.0, 1.0, 1.0)
    assert set(ranking.metrics([False] * 10, 5).values()) == {0.0}


@pytest.mark.django_db
def test_recommended_can_be_ordered_by_wording_with_reasons(client, user, candidates):
    candidate = candidates[0]
    org = candidate.organization
    org.jobs.all().delete()
    titles = {"Pastry Chef": "Bake pastries and cakes for a hotel kitchen.", candidate.employment.first().title: ""}
    titles[list(titles)[1]] = " ".join(candidate.employment.first().bullets)
    for number, (title, description) in enumerate(titles.items()):
        job, _ = ingest.upsert(
            org, RawJob(str(number), title, f"C{number}", "Remote - Worldwide", description, f"https://jobs.example/{number}")
        )
        matching.match(candidate, job)
    client.force_login(user)
    page = client.get(f"/jobs/recommended/?candidate={candidate.pk}&sort=relevance&all=1").content.decode()
    assert "Shared wording" in page
    assert page.index(candidate.employment.first().title) < page.index("Pastry Chef")
