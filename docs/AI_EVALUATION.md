# Local model evaluation

Measured with `scripts/evaluate_ai.py` against ollama, model `qwen2.5:1.5b`, embeddings `all-minilm`,
on CPU only (4 cores). Inputs are synthetic and written by the developer; this is a smoke measurement,
not a quality benchmark.

| Measure | Result |
|---|---|
| Bullet rewrites accepted by the fact check | 19 of 20 |
| Time for 20 bullets | 11 s |
| Professional summary | accepted |
| Cover letter polish | accepted |
| Interview questions returned | 2 technical, 3 behavioural |
| Related text ranked above unrelated: offline lexical similarity | 1 of 10 |
| Related text ranked above unrelated: all-minilm embeddings | 10 of 10 |
| Requests / failures in this run | 10 / 0 |

A rejected suggestion leaves the original text in place. The check looks for added facts and dropped
limits; it cannot judge meaning, so accepted wording still needs the user's review. The similarity pairs
were written to share few words, which favours embeddings.

## Every bullet

| Original | Model's suggestion | Fact check |
|---|---|---|
| responsible for backups of the file server | backed up the file server | accepted |
| helped with resetting user passwords | reset user passwords | drops that the candidate only helped or took part |
| worked on patching Windows servers every month | patched Windows servers monthly | accepted |
| was responsible for answering the support phone | answered support phone | accepted |
| responsible for managing stock in the warehouse | managed stock in the warehouse | accepted |
| did daily cash reconciliation for the front desk | reconciled cash daily for the front desk | accepted |
| wrote documentation for new starters | wrote documentation for new starters | accepted |
| looked after the office network and printers | looked after office network and printers | accepted |
| took minutes at weekly operations meetings | attended weekly operations meetings for minutes | accepted |
| helped with onboarding of 12 new employees | assisted in onboarding of 12 new employees | accepted |
| responsible for maintaining patient appointment records | maintained patient appointment records | accepted |
| worked on a migration of email accounts to Microsoft 365 | participated in email migration to Microsoft 365 | accepted |
| checked deliveries against purchase orders | checked deliveries against purchase orders | accepted |
| responsible for scheduling 8 drivers | scheduled 8 drivers | accepted |
| prepared monthly sales reports in Excel | prepared monthly sales reports in Excel | accepted |
| was responsible for cleaning and sterilising equipment | cleaned and sterilized equipment | accepted |
| helped customers with returns and exchanges | helped customers with returns and exchanges | accepted |
| worked on Ansible playbooks for server setup | worked on Ansible playbooks for server setup | accepted |
| responsible for fire safety checks | responsible for fire safety checks | accepted |
| entered invoices into the accounting system | entered invoices into the accounting system | accepted |
