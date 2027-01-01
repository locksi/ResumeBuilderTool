# Hand-written evaluation set

110 resumes and 110 vacancies across 22 occupations, split by occupation into `dev.txt` and `test.txt`.
All people, employers and vacancies are fictional. Written for this project in January 2027.

**Independence:** labels are the facts and phrases the author wrote down, not output of the corpus generator or the
skill list. The author is also the developer of the engine, so this is *not* third-party validation.

## Format
- `F|occupation|industry`
- `R|name|level`, then `S|summary`, `W|title|employer|start|end`, `-bullet`, `E|degree|institution|year`,
  `C|key|name|issuer|year`, `K|skills`, `OK|supported claim`, `NO|unsupported claim`, `P|overlap|reversed`
- `J|title|company|location|level`, then the advert text. `[[required]]`, `{{preferred}}`, `[[!key|text]]` required
  credential matching `C|key`. Markers are stripped before the engine sees the text.

## Leakage rules
Engine changes are informed by `dev.txt` failures only. The baseline in `results.json` was taken before any change.
`test.txt` was run once after the changes. If the engine is changed again because of a test failure, this split is
spent and new test material is needed.
