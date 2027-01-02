"""Provider configuration, routing, limits, the rewrite fact check and the settings pages."""

import httpx
import pytest
from django.core.cache import cache

from apps.ai_engine import assist, config, gateway
from apps.ai_engine.models import AIRequest, ProviderSetting, TaskRoute
from apps.ai_engine.providers import PROVIDERS, Completion, ProviderError, is_local_url
from apps.ai_engine.schemas import RewrittenBullets
from apps.ats_engine.integrity import rewrite_problems
from apps.resumes.builder import from_profile

from .conftest import consent


def reply(payload):
    def send(url, **kwargs):
        return httpx.Response(200, json=payload, request=httpx.Request("POST", url))

    return send


@pytest.mark.parametrize(
    "original,rewritten",
    [
        ("Handled backups.", "Handled backups, reducing downtime by 40%."),
        ("Handled backups.", "Managed backup operations."),
        ("Handled backups.", "Handled Terraform backups."),
        ("Handled backups.", "Handled backups for Microsoft."),
        ("Patched 40 servers monthly.", "Patched servers monthly."),
        ("Answered the phone.", "Answered the phone and significantly improved customer satisfaction."),
        ("Filed records.", "Filed records while coordinating strategic vendor partnerships across departments."),
        ("Filed records.", "   "),
        ("Helped with resetting user passwords", "Reset user passwords."),
        ("Assisted the audit team", "Ran the audit."),
    ],
)
def test_rewrites_that_add_something_are_rejected(original, rewritten):
    assert rewrite_problems(original, rewritten)


@pytest.mark.parametrize(
    "original,rewritten",
    [
        ("responsible for backups of the file server", "Handled backups of the file server."),
        ("Patched 40 Linux servers monthly", "Patched 40 Linux servers each month."),
        ("Led a team of 4 technicians.", "Led a team of 4 technicians."),
    ],
)
def test_faithful_rewrites_are_accepted(original, rewritten):
    assert rewrite_problems(original, rewritten) == []


def test_only_private_addresses_count_as_local():
    for url in ("http://localhost:11434", "http://127.0.0.1:1", "http://ollama:11434", "http://10.0.0.5/v1"):
        assert is_local_url(url), url
    for url in ("https://api.openai.com/v1", "http://ollama.example.com", "", "http://8.8.8.8"):
        assert not is_local_url(url), url


def test_ollama_native_protocol_and_discovery(monkeypatch):
    provider = PROVIDERS["ollama"]
    seen = {}

    def post(url, json=None, **kwargs):
        seen.update(url=url, body=json)
        body = {"message": {"content": '{"bullets": ["a"]}'}, "prompt_eval_count": 7, "eval_count": 3, "done_reason": "stop"}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    old_style = provider.env_config()
    old_style.base_url = "http://localhost:11434/v1"
    result = provider.complete("rewrite_bullets", "sys", {"bullets": ["a"]}, RewrittenBullets, "m", old_style)
    assert seen["url"] == "http://localhost:11434/api/chat" and seen["body"]["format"]["properties"]["bullets"]
    assert (result.input_tokens, result.output_tokens) == (7, 3)
    monkeypatch.setattr(httpx, "post", reply({"message": {"content": "{"}, "done_reason": "length"}))
    with pytest.raises(ProviderError, match="cut off"):
        provider.complete("t", "s", {}, RewrittenBullets, "m")
    monkeypatch.setattr(httpx, "get", reply({"models": [{"name": "b"}, {"name": "a"}]}))
    assert provider.list_models(provider.env_config()) == ["a", "b"]


def test_embeddings_are_parsed(monkeypatch):
    ollama, openai = PROVIDERS["ollama"], PROVIDERS["openai"]
    monkeypatch.setattr(httpx, "post", reply({"embeddings": [[1.0, 0.0]], "prompt_eval_count": 2}))
    assert ollama.embed(["x"], "m", ollama.env_config()) == ([[1.0, 0.0]], 2)
    monkeypatch.setattr(httpx, "post", reply({"data": [{"embedding": [0.5]}], "usage": {"prompt_tokens": 1}}))
    assert openai.embed(["x"], "m", openai.env_config()) == ([[0.5]], 1)
    with pytest.raises(ProviderError):
        PROVIDERS["anthropic"].embed(["x"], "m", PROVIDERS["anthropic"].env_config())


@pytest.mark.django_db
def test_task_route_chooses_provider_model_and_fallback(alex, monkeypatch):
    TaskRoute.objects.create(task="rewrite_bullets", provider="ollama", model="tiny", fallback_provider="mock")
    asked = []

    def down(task, system, payload, schema, model, config=None):
        asked.append(model)
        raise ProviderError("connection failed")

    monkeypatch.setattr(PROVIDERS["ollama"], "complete", down)
    _, meta = gateway.complete("rewrite_bullets", {"bullets": ["a"]}, RewrittenBullets, candidate=alex)
    assert asked == ["tiny"] and meta["provider"] == "mock" and meta["simulated"] is True
    assert config.describe("rewrite_bullets")["model"] == "tiny"
    assert config.describe("cover_letter")["label"].startswith("Simulated")


@pytest.mark.django_db
def test_embeddings_need_an_explicit_route(alex, monkeypatch):
    with pytest.raises(gateway.AIError):
        gateway.embed(["text"], alex)
    TaskRoute.objects.create(task="embeddings", provider="ollama")
    monkeypatch.setattr(httpx, "post", reply({"embeddings": [[1.0]], "prompt_eval_count": 1}))
    vectors, meta = gateway.embed(["text"], alex)
    assert vectors == [[1.0]] and meta["model"] == "all-minilm"
    monkeypatch.setattr(httpx, "post", reply({"embeddings": [], "prompt_eval_count": 0}))
    with pytest.raises(gateway.AIError, match="wrong number"):
        gateway.embed(["text"], alex)


@pytest.mark.django_db
def test_per_candidate_budget_and_rate_limit(alex, settings, monkeypatch):
    consent(alex, "external_ai")
    monkeypatch.setattr(PROVIDERS["anthropic"], "complete", lambda *a, **k: Completion('{"bullets": ["x"]}', 100000, 100000, "m"))
    settings.AI_PROVIDER = "anthropic"
    settings.AI_CANDIDATE_DAILY_BUDGET_USD, settings.AI_DAILY_BUDGET_USD, settings.AI_MONTHLY_BUDGET_USD = 1, 100, 100
    gateway.complete("rewrite_bullets", {"bullets": ["one"]}, RewrittenBullets, candidate=alex)
    with pytest.raises(gateway.BudgetExceeded, match="candidate"):
        gateway.complete("rewrite_bullets", {"bullets": ["two"]}, RewrittenBullets, candidate=alex)
    settings.AI_CANDIDATE_DAILY_BUDGET_USD = 100
    settings.AI_REQUESTS_PER_MINUTE = 1
    cache.clear()
    gateway.complete("rewrite_bullets", {"bullets": ["three"]}, RewrittenBullets, candidate=alex)
    with pytest.raises(gateway.BudgetExceeded, match="rate limit"):
        gateway.complete("rewrite_bullets", {"bullets": ["four"]}, RewrittenBullets, candidate=alex)


@pytest.mark.django_db
def test_invented_summary_is_not_applied(alex, monkeypatch):
    content = from_profile(alex)
    monkeypatch.setattr(
        PROVIDERS["mock"], "complete", lambda *a, **k: Completion('{"summary": "AWS certified architect who saved $2M."}', 1, 1, "m")
    )
    same, meta = assist.draft_summary(content, alex)
    assert same == content and meta["accepted"] is False and meta["problems"]
    monkeypatch.undo()
    AIRequest.objects.all().delete()
    new, meta = assist.draft_summary(content, alex)
    assert meta["accepted"] and new.section("summary").text


@pytest.mark.django_db
def test_settings_page_saves_encrypted_keys_and_tests_connection(user, client_for, monkeypatch):
    client = client_for(user)
    assert client.get("/settings/ai/").status_code == 200
    assert client.post("/settings/ai/", {"action": "budgets"}).status_code == 403, "ordinary users cannot change server settings"
    user.is_staff = True
    user.save()
    form = {"action": "provider", "provider_name": "openai", "api_key": "sk-test-not-real", "enabled": "on", "default_model": "m1"}
    assert client.post("/settings/ai/", form).status_code == 302
    saved = ProviderSetting.objects.get(name="openai")
    assert "sk-test-not-real" not in saved.api_key_encrypted and config.provider_config("openai").api_key == "sk-test-not-real"
    assert "sk-test-not-real" not in client.get("/settings/ai/").content.decode()
    client.post("/settings/ai/", {**form, "api_key": "", "base_url": "https://elsewhere.example/v1"})
    assert config.provider_config("openai").api_key != "sk-test-not-real", "a stored key never follows a new address"

    client.post("/settings/ai/", {"action": "test", "provider_name": "mock"})
    page = client.get("/settings/ai/").content.decode()
    assert "simulated: no model ran" in page
    client.post("/settings/ai/", {"action": "route", "task": "embeddings", "provider": "mock"})
    assert not TaskRoute.objects.filter(task="embeddings").exists()
    client.post("/settings/ai/", {"action": "route", "task": "cover_letter", "provider": "ollama", "model": "tiny"})
    assert TaskRoute.objects.get(task="cover_letter").model == "tiny"
    client.post("/settings/ai/", {"action": "budgets", "daily": "0", "monthly": "5", "candidate_daily": "1", "requests_per_minute": "3"})
    assert config.budgets()["daily"] == 0 and config.budgets()["requests_per_minute"] == 3


@pytest.mark.django_db
def test_ai_actions_in_the_interface_are_labelled(alex, user, client_for):
    from apps.resumes.models import Resume

    client = client_for(user)
    resume = Resume.objects.create(candidate=alex, name="AI", template="ats_standard", draft=from_profile(alex).model_dump(), settings={})
    for action in ("ai_bullets", "ai_summary"):
        response = client.post(f"/resumes/{resume.pk}/do/{action}/", follow=True)
        assert "Simulated AI: no model ran" in response.content.decode(), action


@pytest.mark.live
@pytest.mark.django_db
def test_real_local_model_answers_through_the_gateway(alex):
    """Needs Ollama on localhost with qwen2.5:1.5b and all-minilm pulled."""
    check = gateway.test_connection("ollama", "qwen2.5:1.5b")
    assert check["ok"], check["error"]
    assert "qwen2.5:1.5b" in check["models"]
    result, meta = gateway.complete(
        "rewrite_bullets", {"bullets": ["responsible for backups"]}, RewrittenBullets, alex, "ollama", "qwen2.5:1.5b"
    )
    assert meta["simulated"] is False and result.bullets
    assert AIRequest.objects.filter(provider="ollama", status="ok", output_tokens__gt=0).exists()
    TaskRoute.objects.create(task="embeddings", provider="ollama")
    vectors, _ = gateway.embed(["Linux servers", "pastry chef"], alex)
    assert len(vectors) == 2 and len(vectors[0]) == 384


def test_model_suggestions_keep_only_phrases_from_the_advertisement(candidates, monkeypatch):
    from apps.ai_engine import assist
    from apps.ai_engine.schemas import JobSkills
    from apps.jobs.models import Job

    job = Job(
        title="Clerk", description="You will file invoices and use a franking machine.", analysis={"requirements": [{"term": "invoices"}]}
    )
    reply = JobSkills(skills=["franking machine", "Kubernetes", "file invoices", "franking machine."])
    monkeypatch.setattr(assist.gateway, "complete", lambda *a, **k: (reply, {"simulated": False}))
    assert assist.missed_requirements(job)["phrases"] == ["franking machine"]


def test_local_models_are_listed_with_a_memory_estimate(monkeypatch, db):
    from apps.ai_engine import config
    from apps.ai_engine.providers import PROVIDERS

    rows = [
        {"name": "tiny", "gb": 0.4, "parameters": "0.5B", "quantization": "Q4"},
        {"name": "vast", "gb": 9000, "parameters": "", "quantization": ""},
    ]
    monkeypatch.setattr(PROVIDERS["ollama"], "installed", lambda conf: rows)
    result = config.local_models()
    assert [(m["name"], m["fits"]) for m in result["models"]] == [("tiny", True), ("vast", False)] and result["cores"]
