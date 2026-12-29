# Job sources

| Source | Method | Status |
|---|---|---|
| Greenhouse | public job board API | VERIFIED_WITH_AUTHORIZED_EXTERNAL_SERVICE (read-only live test) |
| Lever | public postings API | VERIFIED_WITH_AUTHORIZED_EXTERNAL_SERVICE (read-only live test) |
| Ashby | public job board API | VERIFIED_WITH_AUTHORIZED_EXTERNAL_SERVICE (read-only live test) |
| Remotive | public API; attribute and link back | VERIFIED_WITH_AUTHORIZED_EXTERNAL_SERVICE (read-only live test) |
| URL import | one user-supplied page, JSON-LD preferred | TESTED_WITH_MOCKS |
| Paste | user supplies text | VERIFIED_IN_LOCAL_ENVIRONMENT |
| Canada Job Bank, USAJOBS, EURES, Caribbean boards, RSS | | NOT_STARTED |

"Public API" means no sign-in is required; review each provider's current terms before production use.

Sources sync on an interval in hours. Ingestion canonicalises URLs, de-duplicates across sources, keeps a version when
text changes, expires vacancies that disappear, records failures, and flags scam indicators
(`LOW_RISK`, `REVIEW_RECOMMENDED`, `HIGH_RISK`, `BLOCKED`).

Eligibility is separate from matching. "Remote" without a stated region is `ELIGIBILITY_UNCLEAR`, not worldwide.
Match weights: skills 30, experience 25, education 15, location 15, preferences 10, preferred skills 5.
