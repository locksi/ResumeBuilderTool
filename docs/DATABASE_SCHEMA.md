# Database schema

PostgreSQL 16 with the `pgvector` extension. Generated from the Django models; the migrations are authoritative.

## Entity relationships

```mermaid
erDiagram
  User ||--o{ AuditEvent : actor
  User ||--o{ Membership : user
  Organization ||--o{ Membership : organization
  Organization ||--o{ Candidate : organization
  Candidate ||--o{ CandidateAccess : candidate
  User ||--o{ CandidateAccess : user
  Candidate ||--o{ CandidateConsent : candidate
  User ||--o{ CandidateConsent : granted_by
  Candidate ||--o| CandidatePreference : candidate
  Document ||--o{ Employment : source_document
  Candidate ||--o{ Employment : candidate
  Document ||--o{ Education : source_document
  Candidate ||--o{ Education : candidate
  Document ||--o{ Certification : source_document
  Candidate ||--o{ Certification : candidate
  Document ||--o{ Skill : source_document
  Candidate ||--o{ Skill : candidate
  Document ||--o{ Project : source_document
  Candidate ||--o{ Project : candidate
  Document ||--o{ Language : source_document
  Candidate ||--o{ Language : candidate
  Candidate ||--o{ Document : candidate
  Document ||--o| DocumentExtraction : document
  Candidate ||--o{ Resume : candidate
  Job ||--o{ Resume : job
  Resume ||--o{ ResumeVersion : resume
  User ||--o{ ResumeVersion : created_by
  ResumeVersion ||--o{ ResumeExport : version
  Candidate ||--o{ AIRequest : candidate
  Candidate ||--o{ ATSAssessment : candidate
  ResumeVersion ||--o{ ATSAssessment : resume_version
  Job ||--o{ ATSAssessment : job
  Organization ||--o{ JobSource : organization
  Organization ||--o{ Job : organization
  JobSource ||--o{ Job : source
  Job ||--o{ JobVersion : job
  Candidate ||--o{ JobMatch : candidate
  Job ||--o{ JobMatch : job
  Candidate ||--o| ApplicationPolicy : candidate
  Candidate ||--o{ ScreeningAnswer : candidate
  Candidate ||--o{ CoverLetter : candidate
  Job ||--o{ CoverLetter : job
  Candidate ||--o{ Application : candidate
  Job ||--o{ Application : job
  ResumeVersion ||--o{ Application : resume_version
  CoverLetter ||--o{ Application : cover_letter
  User ||--o{ Application : approved_by
  Application ||--o{ ApplicationDocument : application
  Application ||--o{ ApplicationStateTransition : application
  User ||--o{ ApplicationStateTransition : actor
  Application ||--o{ ApplicationAttempt : application
  Application ||--o{ SubmissionEvidence : application
  User ||--o{ NotificationOutbox : user
  Candidate ||--o{ NotificationOutbox : candidate
  Candidate ||--o{ RecruiterMessage : candidate
  Application ||--o{ RecruiterMessage : application
```

## Tables

Every table has a UUID or integer primary key, and most carry `created_at` / `updated_at`.

### accounts

| Model | Table | Columns | Unique |
|---|---|---|---|
| Membership | `accounts_membership` | user, organization, role | user, organization |
| Organization | `accounts_organization` | name |  |
| User | `accounts_user` | password, last_login, is_superuser, first_name, last_name, is_staff, is_active, date_joined, email, timezone, email_verified, totp_secret_encrypted, notify_application_submitted, notify_review_required, notify_daily_summary, attach_documents_to_email |  |

### ai_engine

| Model | Table | Columns | Unique |
|---|---|---|---|
| AIRequest | `ai_engine_airequest` | candidate, task, provider, model, prompt_version, cache_key, input_tokens, output_tokens, cost_usd, latency_ms, status, error, response |  |

### applications

| Model | Table | Columns | Unique |
|---|---|---|---|
| Application | `applications_application` | candidate, job, state, resume_version, cover_letter, match_score, ats_score, eligibility, answers, review_reasons, report, approved_by, submitted_at, confirmation_reference, adapter | candidate, job |
| ApplicationAttempt | `applications_applicationattempt` | application, adapter, dry_run, outcome, log |  |
| ApplicationDocument | `applications_applicationdocument` | application, kind, filename, path, sha256 |  |
| ApplicationPolicy | `applications_applicationpolicy` | candidate, mode, automatic_submission_enabled, dry_run, min_match_score, min_ats_score, max_per_day, max_per_week, max_per_company_per_week, company_cooldown_days, require_verified_eligibility, allowed_countries |  |
| ApplicationStateTransition | `applications_applicationstatetransition` | application, previous, new, trigger, actor, reason, evidence |  |
| CoverLetter | `applications_coverletter` | candidate, job, number, style, text, meta | candidate, job, number |
| ScreeningAnswer | `applications_screeninganswer` | candidate, question, normalized, answer, evidence, status, approved, confirmed_at, expires_at | candidate, normalized |
| SubmissionEvidence | `applications_submissionevidence` | application, kind, text, screenshot_path |  |

### ats_engine

| Model | Table | Columns | Unique |
|---|---|---|---|
| ATSAssessment | `ats_engine_atsassessment` | candidate, resume_version, job, overall, result, scoring_version |  |

### candidates

| Model | Table | Columns | Unique |
|---|---|---|---|
| Candidate | `candidates_candidate` | organization, full_name, preferred_name, email, phone, country, city, linkedin_url, github_url, portfolio_url, headline, summary, profile_version, kill_switch, is_demo |  |
| CandidateAccess | `candidates_candidateaccess` | candidate, user, can_edit | candidate, user |
| CandidateConsent | `candidates_candidateconsent` | candidate, kind, granted_by, revoked_at |  |
| CandidatePreference | `candidates_candidatepreference` | candidate, desired_titles, desired_industries, country_priority, work_modes, employment_types, min_salary, preferred_salary, salary_currency, availability, max_weekly_hours, willing_to_relocate, authorized_countries, requires_sponsorship, citizenships, security_clearances, excluded_companies, discovery_interval_hours |  |
| Certification | `candidates_certification` | source_document, source_text, extracted_at, confidence, status, candidate, name, issuer, issued, expires, kind |  |
| Education | `candidates_education` | source_document, source_text, extracted_at, confidence, status, candidate, degree, institution, end_date, in_progress, details |  |
| Employment | `candidates_employment` | source_document, source_text, extracted_at, confidence, status, candidate, title, employer, location, start_date, end_date, is_current, kind, bullets |  |
| Language | `candidates_language` | source_document, source_text, extracted_at, confidence, status, candidate, name, level |  |
| Project | `candidates_project` | source_document, source_text, extracted_at, confidence, status, candidate, name, url, bullets |  |
| Skill | `candidates_skill` | source_document, source_text, extracted_at, confidence, status, candidate, name, category, years | candidate, name |

### core

| Model | Table | Columns | Unique |
|---|---|---|---|
| AuditEvent | `core_auditevent` | actor, organization_id, action, target_type, target_id, details |  |
| SystemSetting | `core_systemsetting` | key, value |  |

### documents

| Model | Table | Columns | Unique |
|---|---|---|---|
| Document | `documents_document` | candidate, original_name, path, mime, size, sha256, text, ocr_used, scan_status | candidate, sha256 |
| DocumentExtraction | `documents_documentextraction` | document, data, conflicts, merged_at |  |

### jobs

| Model | Table | Columns | Unique |
|---|---|---|---|
| Job | `jobs_job` | organization, source, origin, external_id, title, company, location, country, is_remote, url, apply_url, description, analysis, content_hash, fingerprint, version, status, posted_at, last_seen_at, risk_status, risk_reasons, excluded, saved, embedding |  |
| JobMatch | `jobs_jobmatch` | candidate, job, score, eligibility, action, details, profile_version, job_version | candidate, job |
| JobSource | `jobs_jobsource` | organization, kind, identifier, company_name, enabled, kill_switch, interval_hours, last_sync_at, last_error, consecutive_failures, last_counts | organization, kind, identifier |
| JobVersion | `jobs_jobversion` | job, number, description, analysis | job, number |

### notifications

| Model | Table | Columns | Unique |
|---|---|---|---|
| NotificationOutbox | `notifications_notificationoutbox` | user, candidate, kind, dedupe_key, subject, body, attachments, status, attempts, next_attempt_at, sent_at, error, read_at |  |
| RecruiterMessage | `notifications_recruitermessage` | candidate, application, message_id, sender, subject, body, classification, confidence, association_confidence, needs_review | candidate, message_id |

### resumes

| Model | Table | Columns | Unique |
|---|---|---|---|
| Resume | `resumes_resume` | candidate, name, template, settings, draft, job |  |
| ResumeExport | `resumes_resumeexport` | version, format, path, sha256, validation | version, format |
| ResumeVersion | `resumes_resumeversion` | resume, number, content, template, settings, profile_version, checksum, note, meta, created_by | resume, number |

## Invariants worth knowing

- One application per candidate and job (`uniq_candidate_job_application`).
- Notification dedupe keys are unique per user, so a retried task cannot send the same message twice.
- Resume versions are immutable snapshots; restoring creates a new version.
- Rows holding candidate facts carry a verification status and, when imported, the source document and source text.
