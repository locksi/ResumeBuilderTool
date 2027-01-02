# Data and models this project uses

| What | Where it is used | Licence | Credit |
|---|---|---|---|
| O*NET database | `nlp/data/skills.tsv.gz` | CC BY 4.0 | U.S. Department of Labor, Employment and Training Administration. Modified: names filtered and aliases added. This product is not endorsed by USDOL/ETA. |
| ESCO classification | `nlp/data/skills.tsv.gz` | European Commission reuse, with attribution | This service uses the ESCO classification of the European Commission. Modified: labels filtered. |
| SkillSpan | training and evaluating the skill tagger | CC BY 4.0 | Zhang, Jensen, Sonniks and Plank, NAACL 2022 |
| GREEN | training and evaluating the skill tagger | CC BY 4.0 | Green, Maynard and Lin, LREC 2022 |
| all-MiniLM-L12-v2 | base of the skill tagger (`nlp/data/skill-tagger`) | Apache-2.0 | sentence-transformers |
| all-MiniLM-L6-v2 | meaning-based matching and ranking (downloaded) | Apache-2.0 | sentence-transformers |
| ms-marco-MiniLM-L6-v2 | evaluated for reranking (downloaded) | Apache-2.0 | cross-encoder |

The paths above are under `apps/ats_engine/`. The datasets themselves are not committed.
