# Phase 3 final report

Intelligence accuracy, real-world job applications and operational readiness. Written 2027-01-02 on branch
`claude/stoic-franklin-n3e3uj`. This is the developer's own account; nothing here has been independently reviewed.

**No real job application was submitted and no email was sent to an employer.**

## Verified results

| Check | Result |
|---|---|
| Full suite | 268 passed, 7 skipped, 0 failed (PostgreSQL, Redis, Chromium; 2027-01-02) |
| Line coverage of `apps/` | 91% (8285 statements, 777 missed) |
| Baseline reproduced before Phase 3 | 197 passed, 5 skipped, 92% coverage |
| Lint and types | `ruff check`, `ruff format --check`, `mypy apps config` clean |
| Dependency audit | one advisory without a fix: Pillow CVE-2026-137940 (`ImageMath`, not imported) |
| Secret scan | clean, after ignoring two model checksums it read as keys |
| Live public job APIs | 6 read-only checks (Greenhouse, Lever, Ashby, Remotive, SmartRecruiters, Recruitee) |

CI's secret scan failed on every push from `781db08` (M20) to `bd1c798`; the tests and image build passed in the runs
checked. The cause was the two checksums, fixed in `0e326d9`, whose CI run passed in full, image build included.

## Targets

| Target | Result | Met |
|---|---|---|
| External skill recall ≥ 0.80 | SkillSpan 0.85, GREEN 0.75 (partial match) | **partly** |
| External skill precision ≥ 0.80 | 0.84, 0.95 (partial match) | yes |
| The same with exact boundaries | 0.42-0.55 | no |
| Unsupported claim recall ≥ 0.95 | 0.945 (3 of 55 missed) | **no** |
| Resume field accuracy ≥ 0.98 | 0.998 | yes |

The last two come from a set the developer wrote. Required-versus-preferred accuracy got worse (0.88 to 0.84).
Failure categories: [EXTERNAL_ATS_BENCHMARK.md](EXTERNAL_ATS_BENCHMARK.md).

## Milestones

| Milestone | What was built | Commits | Evidence and limits |
|---|---|---|---|
| M20 extraction | Trained skill tagger, O*NET/ESCO vocabulary, wording rules, external benchmark | `781db08`, `5f65c0f` | [benchmark](EXTERNAL_ATS_BENCHMARK.md) |
| M21 integrity | Claim provenance, credential standing, change-by-change approval | `62f4af9` | `test_claims.py` |
| M22 ranking | BM25 and embeddings fused, reasons shown | `2b568d8` | [evaluation](JOB_RANKING_EVALUATION.md); P@5 0.61 against 0.39 lexical |
| M23 international | Work arrangements, pay rates, saved searches, result categories | `7399e3b` | `test_search.py` |
| M24 email | Applications sent from the candidate's own account | `4747c94` | [guide](EMAIL_APPLICATIONS.md); localhost server only |
| M25 extension | Manifest V3 assistant, revocable pairing | `662bd9a` | [guide](BROWSER_EXTENSION.md); mock forms only |
| M26 local AI | Model panel, optional requirement suggestions, benchmark | `252c013` | [benchmark](MODEL_BENCHMARK.md) |
| M27 follow-up | Timeline, scheduling, reminders, drafts, reply times | `84b1fe5` | `test_followup.py` |
| M28 accounts | Recovery codes, sessions, export, deletion, key rotation | `cf5494e` | [review](SECURITY_REVIEW.md) |
| M29 requirements | Two more job sources, workspace members, notices, audit gaps, weekly summary | `b95b670`, `050051d`, `bd1c798` | [matrix](REQUIREMENTS_MATRIX.md) |
| M30 acceptance | Scenarios A-J, three-size checks of new screens | `7d74a88` | below |

## Acceptance scenarios

| | Scenario | Test | External party |
|---|---|---|---|
| A | Upload a resume, get checked PDF and DOCX | `test_acceptance_scenarios.py::test_a_…` | none |
| B | Type a profile, build a resume from scratch | `…::test_b_…` | none |
| C | Discover remote vacancies, build tailored packages | `…::test_c_…` | stand-in job source |
| D | Apply by email | `…::test_d_…` | localhost mail server |
| E | Extension fills a mock form | `test_extension.py` | mock site |
| F | Recruiter reply updates the status | `…::test_f_…` | typed-in message |
| G | Invented AI qualification stays out of the resume | `…::test_g_…` | stand-in model that invents |
| H | Jamaican excluded from US-only, kept for worldwide | `…::test_h_…` | none |
| I | Concurrent workers, one submission | `test_concurrency.py` | stand-in form |
| J | Permission withdrawn while queued, nothing sent | `…::test_j_…` (two) | none, localhost mail |

The upload-to-confirmed-submission run from Phase 2 (`test_acceptance.py`) still passes against its mock employer site.
Screenshots are in [screenshots](screenshots/); all data is synthetic.

## Status by kind

The split between features verified locally, against live services, with mocks only, needing credentials, needing a
platform's authorisation, and the production blockers is in
[REAL_WORLD_CAPABILITIES.md](REAL_WORLD_CAPABILITIES.md).

## Not done

- GREEN recall and unsupported-claim recall targets.
- Of the 171 rows in the [requirements matrix](REQUIREMENTS_MATRIX.md), 45 are partial, 3 not started, 3 deferred,
  16 tested only with mocks, 2 blocked and 1 untested. Among the open ones: Workable, USAJOBS and EURES sources,
  configurable scoring weights, a dead-letter view, alert delivery, an accessibility audit.
- The Docker image was built by CI, not run: no Compose smoke test was repeated in Phase 3.
- Firefox, real devices, real recruitment sites, live Gmail, Graph and hosted AI providers.
