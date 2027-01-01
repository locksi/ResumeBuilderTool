# Job sources

Discovery only; none of these submit applications. "Read live" means one read-only fetch and parse on 2027-01-01;
review each provider's current terms before production use.

| Source | Identifier | Method | Status |
|---|---|---|---|
| Greenhouse, Lever, Ashby | board name | public job board APIs | read live in Phase 1 |
| Remotive | search words | public API; link back | read live |
| Remote OK | tag or `all` | public API; its terms require a followed link and naming Remote OK | read live |
| We Work Remotely | category or `all` | published RSS | read live |
| Job Bank (Canada) | search words | published Atom feed, then the posting page | read live |
| Jamaican government | `all` | Office of the Services Commissions listing and PDF circulars | read live |
| Employer careers page | page address | schema.org `JobPosting` data only | tested with mocks |
| RSS or Atom feed | feed address | any feed | read live (jis.gov.jm news feed, which is not a vacancy feed) |
| URL import, paste | | one page or text the user supplies | tested with mocks / local |
| CaribbeanJobs | | **no adapter**: no feed or API found, and permission to crawl was not established. Import single pages by URL or paste them | not implemented |
| USAJOBS, EURES, LinkedIn, Indeed | | not attempted | not implemented |

Careers pages without structured data yield nothing rather than a guess.

## Behaviour
- Page fetches honour `robots.txt` and its crawl delay. At most 15 new detail pages are read per source per sync.
- Each source has a minimum interval; a candidate's discovery interval can shorten a source's interval down to it.
- Duplicates: same URL, same employer/title/location, identical text, or the same remote role with the same permitted
  region on another board. Other places it was seen are listed on the vacancy.
- Expiry: a stated closing date or listing end date; disappearance from a complete listing (company boards, OSC,
  careers pages); not seen for 45 days; or, for feed and imported vacancies, a 404/410 or "position has been filled".
- Pay is read only where stated, annualised (2,080 hours, 52 weeks) and shown in the posting's currency. A bare `$`
  takes the currency of the job's country. Conversion uses a daily table from Exchange Rate API and is skipped when
  the table is more than seven days old.
- Geographic limits and sponsorship come from the wording only. "Remote" with no region is `ELIGIBILITY_UNCLEAR`.
  Government circulars addressed to serving officers are flagged for manual review.
- Match weights: skills 30, experience 25, education 15, location 15, preferences 10, preferred skills 5.
