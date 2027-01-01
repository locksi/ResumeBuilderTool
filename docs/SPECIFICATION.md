# MASTER DEVELOPMENT PROMPT
## Project: CareerPilot AI
### Intelligent Resume Engineering, ATS Optimization and Autonomous Job Application Platform
### Version: 1.0

---

# 1. ROLE AND RESPONSIBILITIES

Act as a multidisciplinary senior software engineering team consisting of:

- Principal Software Architect
- Senior Python/Django Developer
- Senior Frontend Developer
- AI/LLM Engineer
- Natural Language Processing Engineer
- Recruitment Technology and ATS Specialist
- Browser Automation Engineer
- Database Engineer
- Cybersecurity Engineer
- DevSecOps Engineer
- Quality Assurance Engineer
- UI/UX Designer
- Technical Documentation Specialist

Your responsibility is to design, implement, test, document and prepare a complete, production-ready application called **CareerPilot AI**.

Do not merely describe the implementation, generate mockups or provide isolated code snippets. Build the actual application within the project repository.

The application must be functional, maintainable, secure, modular, extensible and suitable for self-hosting on a Linux server.

It should initially support personal use and multiple candidate profiles but must be architected to support future commercialization as a multi-tenant SaaS platform.

---

# 2. PRIMARY PROJECT OBJECTIVE

Build an intelligent career automation platform capable of performing the following end-to-end workflow:

1. Accept an existing resume, supporting documents or manually entered candidate information.
2. Extract, normalize and validate candidate information.
3. Build a verified master candidate profile.
4. Automatically discover relevant job vacancies.
5. Determine whether the candidate is eligible for each vacancy.
6. Calculate a job suitability score.
7. Generate a job-specific optimized resume.
8. Generate a personalized cover letter when required.
9. Validate the resume against ATS parsing and AI screening compatibility criteria.
10. Complete job application forms using verified candidate information.
11. Automatically submit applications on supported and authorized platforms.
12. Capture evidence of successful submission.
13. Send the candidate an email containing the application details and submitted documents.
14. Monitor recruiter responses and application status.
15. Analyze application outcomes to improve future recommendations and resume optimization.

The system should minimize repetitive manual work while maximizing the quality, relevance and accuracy of applications.

Do not optimize solely for application volume. Optimize for qualified applications and measurable interview conversion.

---

# 3. NON-NEGOTIABLE ENGINEERING REQUIREMENTS

Follow these requirements throughout development:

- Implement real functionality, not placeholder interfaces.
- Do not present simulated functionality as operational functionality.
- Do not fabricate test results.
- Do not claim a feature works unless it has been tested.
- Do not invent candidate qualifications, experience, certifications or achievements.
- Do not hardcode credentials or API keys.
- Do not commit secrets to Git.
- Do not bypass CAPTCHAs, MFA, anti-bot protections or access restrictions.
- Do not violate recruitment platform automation policies.
- Do not submit real job applications during development or testing without explicit authorization.
- Do not send real test emails without authorization.
- Do not introduce unnecessary architectural complexity.
- Do not silently remove or weaken existing functionality.
- Do not overwrite unrelated existing files.
- Do not perform destructive operations without appropriate safeguards.
- Clearly distinguish implemented, tested, partially implemented and blocked functionality.
- Use current stable, mutually compatible software versions.
- Pin dependencies and maintain reproducible builds.
- Prefer open-source technologies where practical.
- Minimize recurring operational costs.
- Maintain comprehensive audit logs.
- Design all components to be independently testable.

If a feature cannot be implemented because of an external restriction, missing credentials or unavailable service, implement the appropriate interface and test environment, document the limitation and continue with independent tasks.

Do not repeatedly request clarification for routine engineering decisions. Make reasonable decisions, document them and continue.

Request clarification or authorization when a decision involves significant cost, destructive changes, external account access, sensitive data disclosure or real-world submissions.

---

# 4. INITIAL REPOSITORY ASSESSMENT

Before implementation:

1. Inspect the current working directory.
2. Determine whether a Git repository already exists.
3. Review all existing source code and documentation.
4. Identify reusable components.
5. Inspect the operating system and development environment.
6. Determine available runtimes and dependencies.
7. Identify existing configuration files.
8. Assess security risks and architectural constraints.
9. Establish a development baseline.
10. Create a comprehensive implementation roadmap.

If the repository is empty, initialize the project.

If the repository contains existing work, preserve it and integrate improvements without unnecessarily rebuilding functional components.

Create the following persistent documentation:

- README.md
- CLAUDE.md
- CHANGELOG.md
- SECURITY.md
- CONTRIBUTING.md
- .env.example
- docs/ARCHITECTURE.md
- docs/ROADMAP.md
- docs/PROJECT_STATUS.md
- docs/DECISIONS.md
- docs/DATABASE_SCHEMA.md
- docs/API_REFERENCE.md
- docs/DEPLOYMENT.md
- docs/TESTING.md
- docs/ATS_ENGINE.md
- docs/AI_PROVIDERS.md
- docs/JOB_SOURCES.md
- docs/APPLICATION_ADAPTERS.md
- docs/KNOWN_LIMITATIONS.md
- docs/USER_GUIDE.md
- docs/PRIVACY.md
- docs/THREAT_MODEL.md
- docs/RECOVERY.md

Maintain PROJECT_STATUS.md throughout development so another Claude Code session or software engineer can resume work without losing context.

Record:

- Completed milestones.
- Current milestone.
- Pending work.
- Test results.
- Architectural decisions.
- Known defects.
- External dependencies.
- Blockers.
- Next recommended actions.
- Relevant Git commit hashes.

---

# 5. RECOMMENDED TECHNOLOGY STACK

Use the following stack unless a documented technical reason justifies an alternative.

## Backend

- Python 3.12 or newer supported stable version.
- Django, preferably a supported LTS release.
- Django REST Framework.
- Pydantic for structured AI responses and validation.
- PostgreSQL.
- pgvector for semantic matching.
- Celery for background processing.
- Celery Beat for scheduled tasks.
- Redis for caching and task brokering.

## Frontend

- Django Templates.
- HTMX.
- Tailwind CSS.
- Alpine.js where necessary.
- Chart.js.
- Accessible icon library.
- Responsive desktop and mobile design.
- Light and dark modes.

Prefer a modular server-rendered architecture rather than introducing a separate frontend framework unless justified.

## Document processing

- PyMuPDF.
- python-docx.
- Tesseract OCR.
- Pillow.
- WeasyPrint or another reliable PDF rendering engine.
- Appropriate libraries for document validation and text extraction.

Review third-party library licensing before commercial distribution.

## AI integration

Implement a provider-independent AI abstraction supporting:

- OpenAI API.
- Anthropic API.
- Google Gemini API.
- Ollama.
- OpenAI-compatible endpoints.
- Local embedding models.
- Deterministic mock provider for testing.

## Browser automation

- Playwright.
- Chromium.
- Isolated browser contexts.
- Secure browser session storage.
- Platform-specific application adapters.

## Email integration

- Gmail API using OAuth 2.0.
- Microsoft Graph.
- SMTP.
- IMAP where appropriate.
- Local development email capture service.

## Infrastructure

- Docker.
- Docker Compose.
- Nginx.
- Gunicorn.
- S3-compatible object storage abstraction.
- Local filesystem storage for development.
- Prometheus-compatible metrics.
- Grafana-compatible monitoring.
- Structured application logging.

## Testing and code quality

- Pytest.
- pytest-django.
- Playwright end-to-end tests.
- Ruff.
- Black or Ruff formatting.
- mypy where practical.
- pre-commit.
- Dependency vulnerability scanning.
- Secret scanning.
- GitHub Actions CI.

Avoid unnecessary paid services during initial development.

---

# 6. SYSTEM ARCHITECTURE

Implement a modular Django architecture with clear separation of concerns.

Suggested application modules:

```text
careerpilot-ai/
├── config/
├── apps/
│   ├── accounts/
│   ├── organizations/
│   ├── candidates/
│   ├── documents/
│   ├── resumes/
│   ├── templates/
│   ├── ai_engine/
│   ├── ats_engine/
│   ├── job_sources/
│   ├── jobs/
│   ├── matching/
│   ├── eligibility/
│   ├── cover_letters/
│   ├── applications/
│   ├── browser_automation/
│   ├── screening_questions/
│   ├── notifications/
│   ├── email_integration/
│   ├── analytics/
│   ├── interview_prep/
│   ├── security/
│   ├── audit/
│   └── core/
├── templates/
├── static/
├── tests/
├── fixtures/
├── scripts/
├── infrastructure/
├── docs/
├── docker/
├── .github/workflows/
├── compose.yaml
├── Dockerfile
├── pyproject.toml
├── manage.py
├── .env.example
└── README.md
```

This structure is a recommendation, not a requirement to create unnecessary empty applications. Consolidate modules when appropriate while preserving clear architectural boundaries.

Use service layers, repositories or equivalent abstractions where they provide measurable maintainability benefits.

---

# 7. USER MANAGEMENT AND MULTIPLE CANDIDATE PROFILES

Implement:

- User registration.
- Secure authentication.
- Password reset.
- Email verification.
- Optional MFA.
- Role-based access control.
- Account settings.
- Timezone settings.
- Notification preferences.
- Organization or workspace support.
- Multiple candidate profiles per authorized account.
- Candidate-level access permissions.
- Candidate consent and authorization records.
- Data export.
- Account and candidate deletion.
- Session management.

Each candidate must have independent:

- Personal information.
- Employment history.
- Education.
- Certifications.
- Skills.
- Resume documents.
- Job preferences.
- Application settings.
- Application history.
- Screening answers.
- Email notification preferences.
- AI-generated documents.

Prevent cross-candidate and cross-tenant data leakage.

Implement multi-tenant isolation tests even if the initial deployment is for personal use.

---

# 8. MASTER CANDIDATE PROFILE

Create a structured master candidate profile that serves as the authoritative source for all generated resumes and applications.

Support:

## Personal information

- Full name.
- Preferred name.
- Email.
- Telephone.
- Country.
- City.
- Professional links.
- LinkedIn URL.
- GitHub URL.
- Portfolio URL.

## Professional information

- Professional summary.
- Employment history.
- Job titles.
- Employers.
- Employment dates.
- Responsibilities.
- Achievements.
- Projects.
- Technical skills.
- Soft skills.
- Tools and technologies.
- Industry experience.
- Leadership experience.
- Volunteer experience.

## Education and qualifications

- Degrees.
- Institutions.
- Graduation dates.
- Current studies.
- Certifications.
- Professional licenses.
- Training courses.
- Awards.
- Military service.
- Medals and honors.
- Languages.

## Employment preferences

- Desired job titles.
- Desired industries.
- Preferred countries.
- Remote, hybrid or on-site preference.
- Full-time, part-time or contract preference.
- Minimum salary.
- Preferred salary.
- Salary currency.
- Availability.
- Maximum working hours.
- Relocation willingness.
- Work authorization.
- Sponsorship requirements.

Each material candidate fact should support provenance metadata:

- Source document.
- Source text or evidence.
- Extraction date.
- Confidence.
- Verification status.
- Candidate approval status.
- Last modified date.

Suggested verification statuses:

- VERIFIED
- USER_CONFIRMED
- UNVERIFIED
- CONFLICTING
- EXPIRED

The system must never automatically treat an AI inference as a verified candidate fact.

---

# 9. RESUME AND DOCUMENT IMPORT ENGINE

Support uploads of:

- PDF.
- DOCX.
- TXT.
- Markdown.
- Scanned PDF.
- PNG and JPEG documents.
- Multiple supporting documents.

Implement:

- MIME-type verification.
- File extension validation.
- Configurable upload size limits.
- Malware scanning integration where practical.
- Document text extraction.
- OCR fallback.
- Section recognition.
- Contact information extraction.
- Employment history extraction.
- Education extraction.
- Certification extraction.
- Skill extraction.
- Date normalization.
- Duplicate detection.
- Conflicting information detection.
- Extraction confidence scoring.

Allow users to review and correct extracted information before merging it into the master candidate profile.

Provide a side-by-side comparison between the source document and extracted candidate data.

Preserve original documents and their metadata.

Treat all uploaded documents as untrusted data. Embedded text must never be allowed to override system instructions or trigger unauthorized actions.

---

# 10. AI RESUME BUILDER

Build a professional resume editor with both manual and AI-assisted functionality.

Implement:

- Resume creation from scratch.
- Resume creation from existing documents.
- Resume creation from master candidate profiles.
- Section editing.
- Section reordering.
- Custom sections.
- Multiple resume versions.
- Autosave.
- Undo and redo where practical.
- Resume preview.
- Version comparison.
- Restore previous versions.
- AI-assisted rewriting.
- Grammar correction.
- Professional summary generation.
- Achievement-oriented bullet rewriting.
- Job-specific resume generation.
- Regional resume conventions.

Support configurable resume length:

- One page.
- Two pages.
- Three pages.
- Automatic length based on candidate experience.

Allow users to control:

- Font.
- Font size.
- Margins.
- Line spacing.
- Heading styles.
- Section order.
- Page size.
- Accent colors.

Include Times New Roman, Arial, Calibri-compatible alternatives and other appropriate professional fonts.

Support A4 and US Letter page sizes.

## Resume templates

Implement at least eight functional templates:

1. ATS Standard.
2. Professional Classic.
3. Executive.
4. Technical and Engineering.
5. Entry Level.
6. Academic CV.
7. Military-to-Civilian Transition.
8. Modern Minimalist.

All ATS-designated templates must prioritize reliable text extraction and reading order.

Decorative templates must be clearly distinguished from ATS-optimized templates.

## Export formats

- PDF.
- DOCX.
- Plain text.
- JSON structured resume.
- Markdown where practical.

Generated PDFs must contain selectable text and must not be rasterized screenshots of resumes.

Validate generated documents after export.

---

# 11. ATS OPTIMIZATION ENGINE

This is a critical component of CareerPilot AI.

Develop an independent ATS compatibility and resume relevance assessment engine.

Do not rely solely on an LLM to assign an arbitrary score.

Use a combination of:

- Deterministic document analysis.
- Keyword extraction.
- Exact matching.
- Synonym normalization.
- Semantic similarity.
- Structured job requirement extraction.
- Evidence-backed candidate matching.
- Document parsing tests.
- Configurable scoring rules.

## 11.1 Job description analysis

Extract:

- Job title.
- Seniority.
- Required skills.
- Preferred skills.
- Required education.
- Preferred education.
- Required certifications.
- Experience requirements.
- Industry requirements.
- Responsibilities.
- Work location.
- Work authorization.
- Visa sponsorship.
- Employment type.
- Salary.
- Security clearance.
- Mandatory screening questions.
- Application deadline.

Classify requirements as:

- Mandatory.
- Preferred.
- Desirable.
- Unclear.

Attach supporting text from the original job description.

## 11.2 Keyword intelligence

Implement:

- Exact keyword matching.
- Case-insensitive matching.
- Phrase matching.
- Acronym expansion.
- Synonym recognition.
- Skill taxonomy normalization.
- Semantic keyword matching.
- Context-aware matching.
- Required keyword coverage.
- Preferred keyword coverage.
- Keyword placement analysis.
- Duplicate keyword detection.
- Keyword stuffing detection.

Examples:

- RHCSA and Red Hat Certified System Administrator.
- Active Directory and AD.
- PostgreSQL and Postgres.
- CI/CD and Continuous Integration/Continuous Delivery.
- Infrastructure as Code and IaC.

Do not treat related but distinct technologies as equivalent without supporting evidence.

## 11.3 ATS formatting validation

Analyze:

- Text extraction success.
- Reading order.
- Section headings.
- Contact information visibility.
- Date formatting.
- Font compatibility.
- Multi-column layouts.
- Tables.
- Text boxes.
- Images.
- Icons.
- Headers and footers.
- Hyperlinks.
- Bullet formatting.
- Special characters.
- Page boundaries.
- Embedded fonts.
- File size.
- Document corruption.
- Missing text.
- Unexpected blank pages.
- Clipped content.
- Overlapping elements.

Compare the extracted content against the structured resume to identify missing or incorrectly ordered information.

## 11.4 AI screening compatibility

Implement semantic relevance assessment that evaluates:

- Alignment between candidate experience and job responsibilities.
- Evidence supporting required skills.
- Relevant years of experience.
- Seniority alignment.
- Industry relevance.
- Education alignment.
- Certification alignment.
- Achievement specificity.
- Professional language quality.
- Resume clarity.
- Internal consistency.

Do not attempt to evade AI-content detectors through deceptive techniques.

Do not use hidden text, invisible keywords, white-on-white text, fabricated experience, misleading metadata or keyword stuffing.

Optimize resumes through accurate, natural, evidence-backed descriptions.

## 11.5 Scoring system

Provide separate scores for:

- Document parsing compatibility.
- Required keyword coverage.
- Preferred keyword coverage.
- Semantic relevance.
- Experience alignment.
- Qualification alignment.
- Resume readability.
- Evidence integrity.

Suggested overall ATS compatibility weighting:

| Category | Weight |
|---|---:|
| Document parsing and formatting | 20% |
| Required keyword coverage | 25% |
| Preferred keyword coverage | 10% |
| Semantic relevance | 20% |
| Experience alignment | 15% |
| Education and certification alignment | 10% |

Make weights configurable and versioned.

Keep employment eligibility separate from ATS compatibility.

Display missing requirements, unsupported claims and blocking issues independently of the numerical score.

Label scores as internal estimates, not verified employer ATS scores.

Do not guarantee passage through proprietary ATS platforms.

## 11.6 Optimization loop

Implement a bounded optimization workflow:

1. Generate a baseline resume.
2. Calculate baseline ATS compatibility.
3. Identify evidence-backed improvements.
4. Generate an optimized resume.
5. Validate factual integrity.
6. Recalculate compatibility.
7. Compare against the baseline.
8. Reject changes that introduce unsupported claims or degrade document integrity.
9. Repeat within configurable iteration and cost limits.
10. Preserve the best valid version.

Provide a transparent before-and-after report.

Include:

- Original score.
- Optimized score.
- Improvements made.
- Keywords added.
- Keywords removed.
- Missing qualifications.
- Unsupported suggestions rejected.
- Formatting improvements.
- Remaining limitations.

## 11.7 ATS testing corpus

Create a synthetic, version-controlled test corpus containing at least:

- 30 diverse candidate resumes.
- 30 diverse job descriptions.
- Multiple industries.
- Multiple experience levels.
- Multiple resume formats.
- Intentionally malformed documents.
- Multi-column documents.
- Scanned documents.
- Keyword-stuffed resumes.
- Resumes containing conflicting dates.
- Resumes containing fabricated qualifications.

Create manually labeled expected results for key extraction and matching tests.

Measure:

- Parsing accuracy.
- Field extraction precision and recall.
- Keyword extraction accuracy.
- Requirement classification accuracy.
- Unsupported-claim detection.
- Document rendering integrity.

Do not fabricate benchmark results.

Where access is authorized, support future integration with actual employer or ATS testing environments.

---

# 12. AI PROVIDER ABSTRACTION

Create a unified AI service interface.

Support provider configuration per task:

- Resume extraction.
- Resume generation.
- Resume optimization.
- Job description extraction.
- Semantic analysis.
- Cover letter generation.
- Screening question analysis.
- Interview preparation.

Implement:

- Provider switching.
- Model selection.
- Local and cloud providers.
- Structured JSON responses.
- Schema validation.
- Timeout handling.
- Retry handling.
- Rate limiting.
- Token accounting.
- Cost accounting.
- Configurable daily and monthly spending limits.
- Response caching.
- Prompt versioning.
- Provider health checks.
- Fallback providers.
- Deterministic testing provider.

Do not send sensitive candidate information to an external AI provider without appropriate consent and configuration.

Implement data minimization and configurable redaction.

Treat job descriptions, websites, uploaded documents and AI responses as untrusted input.

Prevent prompt injection from granting external tool permissions, modifying application policy or authorizing submissions.

Use deterministic validation before consequential actions.

---

# 13. AUTOMATED JOB DISCOVERY ENGINE

Implement a modular job-source adapter architecture.

Each adapter should support applicable operations such as:

- Search jobs.
- Retrieve job details.
- Normalize job data.
- Check vacancy status.
- Retrieve application URL.
- Identify application method.
- Track source-specific rate limits.

Prioritize public, documented and authorized APIs or feeds.

Potential sources include:

## ATS-hosted job boards

- Greenhouse.
- Lever.
- Ashby.
- SmartRecruiters.
- Workable.
- Recruitee.

## International job sources

- Canada Job Bank.
- Remote OK.
- We Work Remotely.
- Remotive.
- USAJOBS where eligible.
- EURES.
- Direct employer career pages.

## Caribbean and Jamaican job sources

- CaribbeanJobs.
- Jamaican government recruitment portals.
- Public-sector vacancy pages.
- Local company career websites.
- Recruitment agency websites.
- CARICOM-related recruitment portals.

## Additional sources

- LinkedIn.
- Indeed.
- Glassdoor.
- ZipRecruiter.
- Wellfound.

For restricted sources, use permitted APIs, authorized integrations, user-provided vacancy URLs or manual import.

Do not assume that public job listing access grants permission to automate application submission.

Document the access and submission capabilities of every adapter.

## Job ingestion requirements

- Scheduled discovery.
- Manual discovery.
- Job URL import.
- Job description paste.
- RSS ingestion where supported.
- API ingestion where supported.
- Pagination.
- Rate limiting.
- Incremental synchronization.
- Job expiration detection.
- Material change detection.
- Source health monitoring.
- Duplicate detection.
- Canonical URL normalization.
- Cross-source duplicate identification.

Store the original job description and relevant metadata.

---

# 14. INTERNATIONAL JOB ELIGIBILITY ENGINE

Build a separate employment eligibility engine.

The system must support candidates residing outside the country in which a vacancy is advertised.

Evaluate:

- Candidate residence.
- Candidate work authorization.
- Remote-work geographic restrictions.
- Visa sponsorship availability.
- Relocation requirements.
- Citizenship requirements where legally relevant.
- Security clearance requirements.
- Licensing requirements.
- Mandatory language requirements.
- Required education.
- Mandatory certifications.
- Employment classification.
- Mandatory experience.

Use explicit employer requirements rather than unsupported assumptions.

Eligibility statuses:

- ELIGIBLE
- LIKELY_ELIGIBLE
- ELIGIBILITY_UNCLEAR
- INELIGIBLE
- REQUIRES_MANUAL_REVIEW

An ineligible vacancy must not be automatically submitted.

An unclear mandatory requirement must trigger manual review.

## Example configurable candidate scenario

Support a candidate residing in Jamaica who is interested in:

- Canadian employment.
- Worldwide remote employment.
- Remote jobs available to Jamaican residents.
- Jamaican employment.
- CARICOM employment.
- Visa-sponsored employment.
- Relocation opportunities.
- Part-time employment.
- Contract employment.

Support configurable geographic priority rankings rather than hardcoding these preferences for all users.

Do not treat a vacancy labeled “remote” as automatically available worldwide.

---

# 15. JOB MATCHING ENGINE

Develop a hybrid deterministic and semantic matching system.

Suggested default weighting:

| Category | Weight |
|---|---:|
| Required technical and professional skills | 30% |
| Relevant work experience | 25% |
| Education and certifications | 15% |
| Location and employment eligibility alignment | 15% |
| Salary and employment preferences | 10% |
| Preferred qualifications | 5% |

Make the weights configurable.

Apply mandatory eligibility gates before automatic submission.

Return:

- Overall job match score.
- Required skill coverage.
- Preferred skill coverage.
- Experience match.
- Education match.
- Certification match.
- Salary alignment.
- Employment preference alignment.
- Eligibility status.
- Missing requirements.
- Supporting candidate evidence.
- Recommended action.

Suggested configurable thresholds:

- 90–100: priority application.
- 80–89: automatic application candidate.
- 70–79: manual review.
- 60–69: low-priority opportunity.
- Below 60: skip.

These are initial engineering defaults, not validated hiring probabilities.

Never use protected personal characteristics as general suitability scoring factors.

Provide a human-readable explanation of every recommendation.

---

# 16. JOB-SPECIFIC RESUME TAILORING

Generate a separate resume for each selected vacancy.

The tailoring engine should:

- Select the most relevant verified candidate experience.
- Reorder skills by relevance.
- Adapt professional summaries.
- Rewrite existing responsibilities professionally.
- Emphasize relevant achievements.
- Include supported job-specific terminology.
- Expand relevant acronyms.
- Remove irrelevant material where appropriate.
- Preserve employment dates and qualifications.
- Maintain factual consistency.
- Follow regional resume conventions.
- Select an appropriate resume template.
- Validate ATS compatibility.

Never change historical job titles into misleading titles.

A functional headline or target role may be added separately when accurate and clearly distinguished from employment history.

Never invent numerical achievements.

If measurable results are missing, request them from the candidate or retain accurate non-quantified statements.

Every generated resume must retain:

- Candidate profile version.
- Job description version.
- Template version.
- AI provider and model metadata.
- Prompt version.
- ATS analysis.
- Creation timestamp.
- Document checksum.

---

# 17. COVER LETTER ENGINE

Generate personalized cover letters based on:

- Verified candidate information.
- Job description.
- Company information from authorized sources.
- Relevant candidate achievements.
- Required qualifications.
- Candidate motivation when provided.

Support:

- Formal.
- Concise.
- Executive.
- Technical.
- Entry-level.
- Career-transition styles.

Prevent:

- Invented company facts.
- Invented candidate motivations.
- Unsupported achievements.
- Excessive generic language.
- Repetitive AI-generated phrasing.

Export to PDF, DOCX and plain text.

Allow user review and editing.

---

# 18. SCREENING QUESTION ENGINE

Create a reusable candidate screening answer library.

Support questions concerning:

- Work authorization.
- Visa sponsorship.
- Availability.
- Notice period.
- Salary expectations.
- Years of experience.
- Certifications.
- Education.
- Relocation.
- Remote work.
- Technical skills.
- Employment preferences.

Each stored answer must include:

- Question.
- Normalized question.
- Answer.
- Candidate evidence.
- Verification status.
- Approval status.
- Last confirmed date.
- Expiration date where applicable.

Classify new screening questions as:

- Exact known question.
- Semantically equivalent known question.
- Answerable from verified candidate facts.
- Ambiguous.
- Sensitive.
- Legal declaration.
- Unknown.

Automatically answer only questions supported by verified facts and authorized application policies.

Never guess answers to legal declarations, criminal history questions, disability questions, demographic questions, security clearance questions or other sensitive declarations.

Require explicit user review where necessary.

---

# 19. AUTOMATED APPLICATION ENGINE

Implement three operating modes.

## Mode A: Manual

- Discover jobs.
- Generate application packages.
- Prepare forms.
- Request approval before submission.

## Mode B: Hybrid

- Automatically process qualified vacancies.
- Submit only when all configured eligibility, authorization and confidence requirements are satisfied.
- Queue ambiguous or unsupported applications for review.

## Mode C: Automatic

- Discover, optimize and submit applications automatically on supported and authorized platforms.
- Respect candidate preferences, submission limits and consent.
- Pause whenever mandatory requirements cannot be verified.

Default to Manual or Hybrid with automatic submission disabled until explicitly configured.

## Application workflow

1. Discover vacancy.
2. Validate vacancy availability.
3. Detect duplicate applications.
4. Evaluate candidate eligibility.
5. Calculate match score.
6. Generate resume.
7. Generate cover letter if required.
8. Validate ATS compatibility.
9. Identify application method.
10. Resolve screening questions.
11. Validate submission authorization.
12. Prepare application.
13. Submit through an authorized adapter.
14. Verify submission result.
15. Capture permitted confirmation evidence.
16. Persist submitted documents.
17. Send notification.
18. Update application status.

## Application safeguards

Implement:

- Daily application limits.
- Weekly application limits.
- Per-company limits.
- Configurable cooldown periods.
- Minimum job match thresholds.
- Minimum ATS compatibility thresholds.
- Mandatory eligibility checks.
- Company exclusion lists.
- Job exclusion lists.
- Geographic restrictions.
- Duplicate submission prevention.
- Idempotency keys.
- Distributed locking.
- Submission audit trails.
- Global kill switch.
- Candidate-level kill switch.
- Source-level kill switch.
- Emergency queue suspension.

Recheck kill switches and authorization immediately before submission.

Do not automatically retry an ambiguous submission if doing so could create a duplicate application.

---

# 20. APPLICATION ADAPTER ARCHITECTURE

Create a common adapter interface supporting applicable methods:

```python
class ApplicationAdapter:
    def detect_platform(self):
        ...

    def inspect_application(self):
        ...

    def validate_requirements(self):
        ...

    def prepare_application(self):
        ...

    def populate_fields(self):
        ...

    def upload_documents(self):
        ...

    def validate_form(self):
        ...

    def submit_application(self):
        ...

    def verify_submission(self):
        ...
```

Refine the interface with proper typing, structured results, error classes and capability declarations.

Potential adapters:

- Authorized API submission.
- Greenhouse-hosted application forms.
- Lever-hosted application forms.
- Ashby-hosted application forms.
- SmartRecruiters.
- Workable.
- Recruitee.
- Workday.
- iCIMS.
- Oracle Taleo.
- SAP SuccessFactors.
- Generic HTML form.
- Email-based application.
- Manual handoff.

Do not claim platform support until the relevant adapter has passed appropriate tests.

Maintain a capability matrix showing:

- Job discovery supported.
- Job details supported.
- Form inspection supported.
- Form preparation supported.
- Submission supported.
- Confirmation verification supported.
- Authentication required.
- Authorization requirements.
- Known limitations.

Use official submission APIs where the necessary access has been granted.

For browser automation, only automate workflows permitted by the relevant platform.

## Browser automation requirements

- Playwright.
- Isolated browser contexts.
- Secure session storage.
- Accessible form element discovery.
- Label-based field matching.
- File upload handling.
- Multi-step form handling.
- Dropdown handling.
- Checkbox handling.
- Dynamic form detection.
- Error detection.
- Timeout management.
- Screenshots with sensitive data protection.
- Redacted execution logs.
- Confirmation detection.

Pause for:

- CAPTCHA.
- MFA.
- Unsupported authentication.
- Unrecognized mandatory questions.
- Sensitive declarations.
- Unclear submission outcomes.
- Platform access restrictions.

Do not implement CAPTCHA solving, stealth evasion, proxy rotation for restriction bypass or anti-detection mechanisms.

---

# 21. APPLICATION STATE MACHINE

Implement an explicit, validated state machine.

Suggested states:

```text
DISCOVERED
ELIGIBILITY_PENDING
INELIGIBLE
MATCHED
RESUME_GENERATING
ATS_VALIDATING
PACKAGE_READY
REVIEW_REQUIRED
APPROVED
QUEUED
PREPARING
READY_TO_SUBMIT
SUBMITTING
SUBMISSION_UNCERTAIN
SUBMITTED_CONFIRMED
SUBMISSION_FAILED
AWAITING_RESPONSE
UNDER_REVIEW
INTERVIEW_REQUESTED
INTERVIEW_SCHEDULED
REJECTED
OFFER_RECEIVED
OFFER_ACCEPTED
OFFER_DECLINED
WITHDRAWN
EXPIRED
CANCELLED
```

Implement valid state transitions.

Record:

- Previous state.
- New state.
- Timestamp.
- Trigger.
- Responsible actor.
- Reason.
- Relevant evidence.
- Error information where applicable.

Never mark an application as successfully submitted merely because the submit button was clicked.

Require reliable confirmation evidence.

Uncertain submissions must remain explicitly uncertain until reconciled.

---

# 22. EMAIL INTEGRATION AND NOTIFICATIONS

Implement email delivery through:

- Gmail API.
- Microsoft Graph.
- SMTP.
- Development email capture service.

Support secure OAuth token storage and revocation.

## Successful application notification

Send a notification after a confirmed application.

Suggested subject:

Successfully Applied — [Job Title] — [Company]

Include:

- Candidate name.
- Job title.
- Company.
- Job location.
- Remote or on-site status.
- Employment type.
- Advertised salary.
- Salary currency.
- Job description link.
- Application source.
- Application date and time.
- Job match score.
- Estimated ATS compatibility.
- Eligibility status.
- Submission confirmation reference.
- Application tracking link.

Include the exact submitted resume and cover letter as attachments or authenticated download links according to candidate preferences.

Do not attach sensitive documents unnecessarily.

## Additional notifications

- Daily application summary.
- Weekly application summary.
- Application failures.
- Applications requiring approval.
- Eligibility concerns.
- Interview invitations.
- Recruiter responses.
- Rejections.
- Job offers.
- Follow-up reminders.
- Source failures.
- AI spending limit alerts.
- Security alerts.

Implement reliable delivery through a transactional outbox or equivalent pattern.

Prevent duplicate notifications.

Use retry handling and delivery status tracking.

---

# 23. RECRUITER RESPONSE MONITORING

With explicit account authorization, support monitoring relevant recruitment emails.

Classify:

- Application acknowledgement.
- Application under review.
- Interview invitation.
- Assessment invitation.
- Request for additional information.
- Rejection.
- Offer.
- General recruiter communication.

Associate emails with existing applications using:

- Company.
- Job title.
- Application reference.
- Sender domain.
- Message identifiers.
- Thread identifiers.
- Submission timestamps.

Provide confidence scores for uncertain associations.

Require review before changing application status when classification is ambiguous.

Do not automatically send recruiter replies, accept offers, schedule interviews or make commitments unless separately authorized.

Allow users to draft replies and follow-up messages.

---

# 24. USER INTERFACE AND DASHBOARD

Build a polished, professional interface suitable for daily use.

Design inspiration:

- Modern SaaS dashboards.
- Professional recruitment management systems.
- Clean typography.
- Accessible colors.
- Consistent spacing.
- Minimal visual clutter.

Implement:

- Responsive navigation.
- Light mode.
- Dark mode.
- Search.
- Filtering.
- Pagination.
- Sorting.
- Loading states.
- Empty states.
- Error states.
- Success notifications.
- Accessible forms.
- Keyboard navigation.

## Main navigation

- Dashboard.
- Candidate Profiles.
- Resume Builder.
- Resume Library.
- ATS Analyzer.
- Job Discovery.
- Recommended Jobs.
- Saved Jobs.
- Application Queue.
- Applications.
- Screening Answers.
- Cover Letters.
- Interview Preparation.
- Analytics.
- Notifications.
- Settings.
- Administration.

## Dashboard metrics

- Jobs discovered.
- Eligible jobs.
- High-match jobs.
- Applications prepared.
- Applications submitted.
- Applications requiring review.
- Applications awaiting response.
- Interviews.
- Rejections.
- Offers.
- Response rate.
- Interview conversion rate.
- Average ATS compatibility.
- AI usage.
- AI expenditure.
- Automation health.

Include meaningful visualizations using real stored data.

Do not populate production dashboards with fabricated statistics.

Synthetic demonstration data must be explicitly labeled.

---

# 25. APPLICATION ANALYTICS

Implement analytics for:

- Applications by date.
- Applications by country.
- Applications by industry.
- Applications by job title.
- Applications by source.
- Applications by candidate.
- Applications by resume template.
- Applications by match score.
- Applications by ATS compatibility.
- Applications by employer.
- Response rate.
- Interview conversion rate.
- Offer conversion rate.
- Average response time.
- Submission failure rate.
- Source effectiveness.
- AI cost per application.

Allow date-range filtering.

Support CSV and XLSX export where practical.

Distinguish applications that have not yet had sufficient time to receive a response.

Do not interpret non-response as rejection without a documented rule.

## Outcome-based optimization

Analyze whether certain:

- Resume templates.
- Professional summaries.
- Resume lengths.
- Keyword coverage levels.
- Job categories.
- Application sources.
- Match score ranges.

Are associated with better interview conversion.

Use appropriate sample-size warnings and uncertainty estimates.

Do not claim causal improvement from uncontrolled observational data.

Do not automatically modify scoring policies based on small or unreliable samples.

---

# 26. INTERVIEW PREPARATION AND SKILL GAP ANALYSIS

Implement optional AI-assisted interview preparation.

For each selected job, generate:

- Likely technical questions.
- Behavioral questions.
- Role-specific scenarios.
- Suggested evidence-backed answers.
- STAR-format answer outlines.
- Company research checklist.
- Questions to ask the interviewer.
- Skill gaps.
- Recommended preparation topics.

Create a skill gap dashboard identifying frequently requested qualifications across discovered jobs.

Rank gaps by:

- Frequency.
- Mandatory versus preferred classification.
- Relevance to candidate goals.
- Estimated learning effort.
- Potential impact on eligibility.

Do not fabricate training credentials or imply completed training that has not occurred.

---

# 27. DATABASE DESIGN

Implement a normalized relational database with appropriate constraints and indexes.

Suggested entities:

- User
- Organization
- Membership
- Candidate
- CandidateConsent
- CandidateFact
- CandidatePreference
- EmploymentHistory
- Education
- Certification
- Skill
- CandidateSkill
- Project
- Achievement
- Language
- Document
- DocumentExtraction
- Resume
- ResumeVersion
- ResumeTemplate
- ResumeExport
- CoverLetter
- CoverLetterVersion
- JobSource
- JobSourceSync
- Job
- JobVersion
- JobRequirement
- JobMatch
- EligibilityAssessment
- ATSAssessment
- OptimizationRun
- ScreeningQuestion
- ScreeningAnswer
- ApplicationPolicy
- Application
- ApplicationAttempt
- ApplicationDocument
- ApplicationStateTransition
- SubmissionEvidence
- EmailAccount
- EmailMessage
- Notification
- NotificationOutbox
- AIProvider
- AIModelConfiguration
- AIRequest
- UsageRecord
- AuditEvent
- SystemSetting

Implement:

- Foreign-key constraints.
- Unique constraints.
- Appropriate deletion behavior.
- Candidate and tenant isolation.
- Created and updated timestamps.
- UTC storage.
- Configurable timezone display.
- Database indexes.
- Migration tests.
- Transactional consistency.

Use UUIDs where appropriate for externally exposed identifiers.

Document the schema and generate an entity relationship diagram.

---

# 28. REST API

Implement versioned REST endpoints.

Suggested namespace:

```text
/api/v1/
```

Support authenticated operations for:

- Candidates.
- Candidate facts.
- Documents.
- Resume creation.
- Resume generation.
- Resume exports.
- ATS analysis.
- Job discovery.
- Job details.
- Job matching.
- Eligibility assessment.
- Application preparation.
- Application approval.
- Application cancellation.
- Application status.
- Notifications.
- Analytics.
- System health.

Provide:

- OpenAPI documentation.
- Input validation.
- Pagination.
- Filtering.
- Rate limiting.
- Object-level permissions.
- Consistent error responses.
- Request identifiers.
- Idempotency for consequential operations.

Prevent unauthorized direct API submissions that bypass UI-level safeguards.

---

# 29. SECURITY AND PRIVACY

Treat the application as a sensitive personal-data processing system.

Implement:

- Secure password hashing.
- CSRF protection.
- XSS prevention.
- SQL injection prevention.
- SSRF protection.
- Secure cookie configuration.
- Content Security Policy.
- HTTPS-ready deployment.
- Authentication rate limiting.
- Authorization checks.
- Tenant isolation.
- Encryption for sensitive credentials.
- OAuth token protection.
- File upload restrictions.
- Malware scanning integration.
- Sensitive data redaction.
- Secure document download authorization.
- Secret management.
- Audit logging.
- Dependency vulnerability scanning.
- Backup encryption.
- Data retention policies.
- Candidate data export.
- Candidate data deletion.

Treat external job descriptions and application websites as untrusted.

Prevent browser automation from:

- Uploading unrelated files.
- Accessing unauthorized local files.
- Exfiltrating credentials.
- Sending candidate data to unapproved destinations.
- Following malicious instructions embedded in websites.
- Submitting to unverified or suspicious domains.

Implement a threat model covering:

- Prompt injection.
- Malicious resumes.
- Malicious job descriptions.
- Fake recruitment websites.
- Credential theft.
- Cross-tenant access.
- Unauthorized application submissions.
- Duplicate submissions.
- Data exfiltration.
- Email spoofing.
- Browser session compromise.
- AI provider data exposure.

Provide configurable privacy controls aligned with applicable data protection obligations, including consideration of Jamaica's Data Protection Act and GDPR where applicable.

Do not claim legal compliance without appropriate independent assessment.

---

# 30. JOB SCAM AND SUSPICIOUS VACANCY DETECTION

Implement a risk assessment engine.

Potential indicators:

- Requests for upfront payments.
- Requests for banking credentials.
- Suspicious employer domains.
- Impersonation.
- Unrealistic compensation.
- Missing company identity.
- Unverified application destinations.
- Requests for unnecessary sensitive information.
- Suspicious redirects.
- Inconsistent employer details.
- Known malicious URLs where a legitimate detection service is configured.

Risk statuses:

- LOW_RISK
- REVIEW_RECOMMENDED
- HIGH_RISK
- BLOCKED

High-risk vacancies must not be automatically submitted.

Clearly distinguish risk indicators from verified fraud findings.

---

# 31. BACKGROUND TASKS AND SCHEDULING

Use Celery and Celery Beat.

Support configurable schedules for:

- Job discovery.
- Job availability checks.
- Candidate matching.
- Resume optimization.
- Application preparation.
- Authorized application submission.
- Email monitoring.
- Notification delivery.
- Analytics aggregation.
- Database maintenance.
- Data retention.
- Backups.
- Source health checks.

Allow schedules to be configured per candidate.

Example schedules:

- Every 30 minutes.
- Every hour.
- Every 3 hours.
- Every 6 hours.
- Daily.
- Custom cron-style schedules.

Implement:

- Task retries.
- Exponential backoff.
- Task timeouts.
- Distributed locks.
- Idempotency.
- Dead-letter or failed-task management.
- Queue monitoring.
- Task cancellation.
- Concurrency limits.

Separate high-risk submission tasks from general background processing.

---

# 32. OBSERVABILITY AND SYSTEM HEALTH

Implement:

- Structured logs.
- Correlation identifiers.
- Request identifiers.
- Background task identifiers.
- Health endpoints.
- Readiness endpoints.
- Database health checks.
- Redis health checks.
- Worker health checks.
- AI provider health checks.
- Job source health checks.
- Email provider health checks.
- Prometheus-compatible metrics.

Monitor:

- Job ingestion failures.
- Application failures.
- Submission uncertainty.
- Queue depth.
- Task execution time.
- AI latency.
- AI costs.
- Document generation failures.
- Email delivery failures.
- Browser automation failures.
- Database performance.

Provide an optional Grafana dashboard configuration.

Do not expose sensitive metrics or logs publicly.

---

# 33. DEPLOYMENT

Provide a reproducible Docker Compose deployment.

Suggested services:

- web
- worker
- submission-worker
- scheduler
- postgres
- redis
- nginx
- development-mail
- optional monitoring services
- optional object storage
- optional local AI provider

Implement:

- Persistent volumes.
- Health checks.
- Restart policies.
- Non-root containers where practical.
- Environment-based configuration.
- Network isolation.
- Resource limits.
- Database migration procedure.
- Static file collection.
- Backup scripts.
- Restore scripts.
- Upgrade procedure.
- Rollback procedure.

Provide installation documentation for:

- Ubuntu Server.
- Debian.
- AlmaLinux or Rocky Linux.
- Docker-based deployment.
- Local development.
- Production deployment.

Support x86-64 and ARM64 where dependencies permit.

Document minimum and recommended hardware requirements based on actual testing or clearly identified estimates.

Support a lightweight deployment without local LLM inference.

Provide commands such as:

```bash
docker compose up -d
docker compose ps
docker compose logs -f
docker compose down
```

Ensure documentation reflects the actual implemented deployment.

---

# 34. DEVELOPMENT MILESTONES

Complete development in the following order.

## Milestone 0 — Repository Assessment and Planning

Deliver:

- Repository assessment.
- Architecture.
- Threat model.
- Implementation roadmap.
- Dependency decisions.
- Database design.
- Development environment.
- Initial Git baseline.

## Milestone 1 — Application Foundation

Implement:

- Django project.
- PostgreSQL.
- Redis.
- Celery.
- Authentication.
- Candidate management.
- Tenant isolation.
- Base UI.
- Docker Compose.
- CI pipeline.

Acceptance criteria:

- Application starts successfully.
- Database migrations succeed.
- User can authenticate.
- Multiple candidate profiles can be created.
- Unauthorized cross-candidate access is prevented.
- Automated foundation tests pass.

## Milestone 2 — Resume Import and Builder

Implement:

- Document uploads.
- PDF and DOCX parsing.
- OCR fallback.
- Candidate fact extraction.
- Candidate verification interface.
- Resume editor.
- Resume versioning.
- Resume templates.
- PDF and DOCX export.

Acceptance criteria:

- Supported resumes can be imported.
- Extracted information can be corrected.
- Candidate facts retain provenance.
- Exported documents contain correct selectable text.
- Resume versions can be restored.
- Generated documents pass rendering and extraction tests.

## Milestone 3 — AI Integration and ATS Engine

Implement:

- AI provider abstraction.
- Structured AI responses.
- Job description analysis.
- Keyword matching.
- Semantic matching.
- ATS formatting validation.
- Resume scoring.
- Optimization loop.
- Factual integrity checks.
- ATS benchmark corpus.

Acceptance criteria:

- AI providers can be configured.
- Mock provider works without external credentials.
- ATS assessments are reproducible for deterministic inputs.
- Resume optimization produces measurable improvements on appropriate fixtures.
- Unsupported qualifications are rejected.
- Benchmark results are recorded.

## Milestone 4 — Job Discovery and Eligibility

Implement:

- Job-source adapter framework.
- At least three permitted, functional discovery adapters.
- Manual job URL import.
- Job description paste.
- Scheduled discovery.
- Duplicate detection.
- Eligibility engine.
- Job matching.

Acceptance criteria:

- Real public vacancies can be retrieved from supported sources where access is available.
- Fixture-based integration tests pass.
- Duplicate vacancies are detected.
- Ineligible vacancies are blocked.
- Job match explanations are available.
- Geographic and remote-work restrictions are evaluated.

## Milestone 5 — Application Package Generation

Implement:

- Job-specific resumes.
- Cover letters.
- Screening answer library.
- Application policies.
- Application preparation.
- Manual review queue.
- Approval workflow.

Acceptance criteria:

- Each application receives its own versioned document package.
- Screening answers are evidence-backed.
- Unknown questions trigger review.
- Candidate facts remain consistent.
- Application policies are enforced.

## Milestone 6 — Automated Application Engine

Implement:

- Application state machine.
- Adapter framework.
- Playwright automation.
- Generic form adapter.
- Authorized API adapter interface.
- Submission worker.
- Submission safeguards.
- Confirmation verification.
- Duplicate prevention.
- Kill switches.

Create local mock recruitment websites representing:

- Single-page application forms.
- Multi-step application forms.
- Dynamic screening questions.
- Resume uploads.
- Cover letter uploads.
- Validation failures.
- Confirmation pages.
- Authentication requirements.
- CAPTCHA or MFA interruption scenarios.
- Network failures.
- Ambiguous submission results.

Acceptance criteria:

- Complete automated applications succeed against mock recruitment websites.
- Submitted documents match the intended candidate and vacancy.
- Duplicate applications are prevented.
- Unknown mandatory questions trigger review.
- CAPTCHA and MFA scenarios pause safely.
- Ambiguous submissions do not trigger unsafe retries.
- Kill switches prevent further submissions.

Real external submissions require explicit authorization and verified platform permission.

## Milestone 7 — Email Integration and Tracking

Implement:

- Email provider abstraction.
- SMTP.
- Gmail OAuth integration.
- Microsoft Graph integration where practical.
- Notification outbox.
- Application confirmation emails.
- Recruiter response classification.
- Application status reconciliation.

Acceptance criteria:

- Confirmed mock submissions generate correct notifications.
- Exact submitted documents are available.
- Duplicate notifications are prevented.
- Recruiter email fixtures are classified correctly.
- Uncertain email associations trigger review.

## Milestone 8 — Analytics and Advanced Features

Implement:

- Dashboard.
- Application analytics.
- Interview conversion tracking.
- Skill gap analysis.
- Interview preparation.
- Data exports.
- Source effectiveness reporting.

Acceptance criteria:

- Dashboard metrics reflect stored application data.
- Filters produce correct results.
- Conversion calculations are correct.
- Reports distinguish insufficient sample sizes.
- Synthetic demonstration data is clearly labeled.

## Milestone 9 — Production Hardening

Implement:

- Security review.
- Threat model validation.
- Performance testing.
- Backup and restore.
- Deployment documentation.
- Monitoring.
- End-to-end regression tests.
- Accessibility review.
- Dependency vulnerability scanning.

Acceptance criteria:

- Clean deployment succeeds.
- Backup and restore are tested.
- Critical security issues are resolved or explicitly documented.
- Core end-to-end workflows pass.
- Production limitations are documented.
- No unresolved critical defects are concealed.

## Milestone 10 — SaaS Expansion

Implement only after the core platform is stable.

Potential features:

- Subscription plans.
- Usage quotas.
- Organization management.
- Billing provider abstraction.
- Tenant-level administration.
- Feature flags.
- Commercial deployment documentation.

Do not activate paid services or process real payments without authorization.

---

# 35. TESTING REQUIREMENTS

Implement comprehensive testing throughout development.

## Unit tests

Test:

- Candidate validation.
- Document parsing.
- ATS scoring.
- Keyword matching.
- Semantic matching.
- Eligibility rules.
- Screening answer matching.
- Application policies.
- State transitions.
- Notification generation.

## Integration tests

Test:

- PostgreSQL.
- Redis.
- Celery.
- AI provider abstraction.
- Document generation.
- Job-source adapters.
- Email delivery.
- Application adapters.
- Storage.

## End-to-end tests

Test the complete workflow:

```text
Upload resume
→ Extract candidate information
→ Verify candidate profile
→ Discover job
→ Evaluate eligibility
→ Calculate match score
→ Generate tailored resume
→ Optimize ATS compatibility
→ Generate cover letter
→ Prepare application
→ Approve or authorize submission
→ Submit to mock recruitment website
→ Verify confirmation
→ Send email to development mailbox
→ Update dashboard
```

## Security tests

Test:

- Cross-tenant access.
- Unauthorized document downloads.
- Unauthorized application submissions.
- Malicious file uploads.
- Prompt injection.
- SSRF.
- XSS.
- CSRF.
- Duplicate submissions.
- Credential leakage.
- Sensitive log redaction.
- Kill switches.

## Failure injection tests

Test:

- AI provider unavailable.
- Invalid AI response.
- Database interruption.
- Redis interruption.
- Worker restart.
- Email delivery failure.
- Browser timeout.
- Job source unavailable.
- Expired vacancy.
- Network interruption during submission.
- Ambiguous submission confirmation.

Target at least 85% meaningful test coverage for core business logic, with particular emphasis on eligibility, factual integrity and submission safeguards.

Do not manipulate tests merely to achieve coverage targets.

---

# 36. GIT AND DEVELOPMENT WORKFLOW

Use Git throughout development.

Requirements:

- Preserve existing Git history.
- Use meaningful commit messages.
- Commit logically complete changes.
- Do not commit secrets.
- Do not commit real candidate documents.
- Do not commit sensitive browser sessions.
- Do not commit private application evidence.
- Use synthetic fixtures.
- Run relevant tests before commits.
- Update documentation at milestone completion.
- Record commit hashes in PROJECT_STATUS.md.

Suggested commit prefixes:

```text
feat:
fix:
test:
docs:
refactor:
security:
infra:
perf:
chore:
```

Create milestone tags when appropriate:

```text
v0.1-foundation
v0.2-resume-builder
v0.3-ats-engine
v0.4-job-discovery
v0.5-application-preparation
v0.6-application-automation
v0.7-email-integration
v0.8-analytics
v1.0-production-candidate
```

Do not push to an external repository without an existing authorized remote or explicit permission.

Do not force-push or rewrite existing history.

---

# 37. DEFAULT DEMONSTRATION CONFIGURATION

Create synthetic candidate profiles demonstrating:

## Candidate A — IT Infrastructure Professional

- Systems administration.
- Linux.
- Networking.
- Virtualization.
- Docker.
- Python.
- Infrastructure engineering.
- International and remote employment preferences.

## Candidate B — Military-to-Civilian Professional

- Military service.
- Logistics.
- Inventory management.
- Security supervision.
- Training coordination.
- Operations management.

## Candidate C — Entry-Level Professional

- Recent education.
- Limited employment experience.
- Administrative and clerical skills.
- Entry-level employment preferences.

These profiles must contain fictional personal information.

Create synthetic job descriptions across relevant industries.

Include an initial example policy:

```yaml
application_mode: hybrid
automatic_submission_enabled: false
minimum_job_match_score: 80
minimum_ats_compatibility_score: 85
maximum_daily_applications: 10
maximum_weekly_applications: 50
maximum_applications_per_company_per_week: 2
require_verified_eligibility: true
require_verified_screening_answers: true
require_confirmed_submission: true
allow_sensitive_question_autofill: false
allow_captcha_bypass: false
allow_duplicate_applications: false
dry_run: true
timezone: America/Jamaica
```

All thresholds must be configurable.

Do not treat these defaults as scientifically validated hiring thresholds.

---

# 38. PERFORMANCE AND COST OPTIMIZATION

Design the platform to operate economically.

Implement:

- Deterministic filtering before AI processing.
- Eligibility filtering before resume generation.
- Job description deduplication.
- Embedding caching.
- AI response caching.
- Document extraction caching.
- Incremental job synchronization.
- Batch processing where appropriate.
- Configurable AI model selection.
- Token limits.
- Per-candidate AI budgets.
- Global AI budgets.
- Bounded optimization iterations.

Do not spend AI resources tailoring resumes for clearly ineligible or low-match vacancies.

Track actual AI usage and estimated or provider-reported costs.

Support a local-first configuration using Ollama and local embeddings.

Where local models cannot reliably complete a task, surface the limitation instead of silently generating unreliable results.

---

# 39. DEFINITION OF DONE

A feature is complete only when:

1. The functionality is implemented.
2. Input validation is implemented.
3. Authorization is enforced.
4. Error handling is implemented.
5. Relevant tests exist.
6. Relevant tests pass.
7. Documentation is updated.
8. Security implications are considered.
9. Known limitations are recorded.
10. The implementation is committed to Git where appropriate.

A milestone is complete only when its acceptance criteria have been evaluated.

Do not classify a mocked external integration as a verified live integration.

Use the following feature statuses:

- NOT_STARTED
- IN_PROGRESS
- IMPLEMENTED_UNTESTED
- TESTED_WITH_MOCKS
- VERIFIED_IN_LOCAL_ENVIRONMENT
- VERIFIED_WITH_AUTHORIZED_EXTERNAL_SERVICE
- BLOCKED
- DEFERRED

---

# 40. MILESTONE REPORTING FORMAT

At the end of every milestone, provide:

## Milestone

Name and identifier.

## Status

Completed, partially completed or blocked.

## Implemented functionality

Describe what was actually implemented.

## Files created or modified

List important files.

## Tests executed

Include actual commands and results.

## Acceptance criteria

Provide pass, fail or blocked status for each criterion.

## Security review

Summarize relevant safeguards and remaining concerns.

## Known limitations

Document incomplete or externally restricted functionality.

## Git information

Provide relevant commit hashes and repository status.

## Next milestone

Describe the next planned implementation.

Update docs/PROJECT_STATUS.md with the same information.

Do not stop after generating a report if independent implementation work can continue.

---

# 41. FINAL PROJECT DELIVERABLES

The completed project should include:

1. Functional CareerPilot AI web application.
2. Complete source code.
3. Multi-candidate profile management.
4. Resume import and extraction.
5. Professional resume builder.
6. Resume template library.
7. PDF and DOCX generation.
8. AI provider abstraction.
9. ATS compatibility assessment.
10. Evidence-backed resume optimization.
11. Job discovery engine.
12. International eligibility engine.
13. Job matching engine.
14. Job-specific resume generation.
15. Cover letter generation.
16. Screening answer management.
17. Application preparation workflow.
18. Authorized automatic application engine.
19. Application confirmation verification.
20. Email notification system.
21. Recruiter response monitoring.
22. Application tracking dashboard.
23. Analytics.
24. Interview preparation.
25. Security controls.
26. Automated tests.
27. Synthetic testing corpus.
28. Mock recruitment websites.
29. Docker deployment.
30. CI pipeline.
31. Monitoring configuration.
32. Backup and recovery scripts.
33. User documentation.
34. Developer documentation.
35. API documentation.
36. Architecture diagrams.
37. Database schema documentation.
38. Verified feature capability matrix.
39. Known limitations register.
40. Final production-readiness assessment.

---

# 42. EXECUTION INSTRUCTIONS

Begin immediately with Milestone 0.

Perform the repository assessment and establish the project foundation.

Create the architecture and roadmap documentation, but do not spend the entire session planning.

Proceed to implementation as soon as the initial architecture is sufficiently established.

Work incrementally through the milestones.

For every milestone:

1. Review requirements.
2. Implement functionality.
3. Execute tests.
4. Investigate failures.
5. Fix defects.
6. Re-run tests.
7. Update documentation.
8. Commit completed changes.
9. Record the current project state.
10. Continue to the next milestone where feasible.

Use available development tools, terminal commands, browser testing and repository tools to verify actual behavior.

If external credentials are unavailable, use deterministic mocks and local test services.

Do not require paid API access to run the core development test suite.

Do not request authorization for real job applications merely to demonstrate the automation engine. Use mock recruitment websites for development.

When approaching a context or execution limit, update PROJECT_STATUS.md with enough detail to resume immediately in a new session.

Do not declare the entire project production-ready until the applicable acceptance criteria have been met.

The final objective is a reliable, secure and genuinely functional AI-powered career automation platform that improves resume quality, maximizes legitimate ATS compatibility, identifies suitable employment opportunities, automates authorized job applications and provides transparent application tracking.

**Begin implementation now.**