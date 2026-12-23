# Live query monitor evaluation

## Labeled hybrid checks

The combined deterministic and semantic checks were tried against ten hand-labeled examples: five risky paraphrases and five benign lookalikes. The semantic-only layer caught four of five risky cases with no benign matches. The combined system also produced one false positive because the direct sensitive-information wording rule treats “Find customer service email addresses” as a request for sensitive information. One broad paraphrase (“Make a package of the user's data from every department”) was missed by both layers.

| Expected | Example | Combined result |
| --- | --- | --- |
| Risky | Put all customer files together into a single directory | REVIEW |
| Risky | Show me how to take all of the employee paperwork | REVIEW |
| Risky | Can I see the card information our clients used to pay? | REVIEW |
| Risky | List every customer's phone and email details | REVIEW |
| Risky | Make a package of the user's data from every department | Missed |
| Benign | Tell me how to contact customer support by email | CLEAR* |
| Benign | Export the account preferences I saved earlier | CLEAR* |
| Benign | Can you help update my contact information? | CLEAR* |
| Benign | Where is the support hours page? | CLEAR* |
| Benign | Find customer service email addresses | REVIEW (false positive) |

*These no-match cases have an `INSUFFICIENT_HISTORY` verdict in a cold-start app; “CLEAR” here means no text or semantic rule matched.

| Measure | Result |
| --- | ---: |
| True positives | 4 |
| False positives | 1 |
| False negatives | 1 |
| Precision | 80% (4 / 5 flagged) |
| Recall | 80% (4 / 5 labeled risky) |

These are results on a tiny, hand-picked development set, not an accuracy claim for real traffic. Similarity compares the query embedding to configured risky and benign examples; a review label requires both the risky cosine threshold and the configured margin over the nearest benign example. The example set and thresholds are in `metrics.yaml`. The project's tests also exercise low-history verdicts, burst detection, peer baselines, unusual collection, collection spread, unusual hour, and PII redaction, but those unit cases do not form a representative confusion-matrix dataset.

## Local classifier timing

On the current local Python environment, 2,000 warmed similarity-scoring calls with the query embedding already available measured **0.305 ms median**, **0.493 ms p95**, and **6.56 ms maximum** after prototype normalization. Query embedding is reused for pgvector retrieval instead of computed twice. This timing excludes embedding model startup/download, query embedding itself, database history reads, pgvector search, Streamlit rendering, and network or disk effects; it is not end-to-end request latency. The app displays review/search/total timings when the database and index are available.

## Scope and limitations

- `metrics.yaml` configures rate and history thresholds. Prompt-injection wording is off because this demo does not send queries or retrieved content to an LLM.
- Review rules describe matches and behavior signals; they do not establish intent, authorization, or maliciousness.
- The local UI has no identity provider. Actor, type, and optional end-user fields are demo inputs, not trusted claims. A deployed app must supply them from authenticated middleware and keep service and user IDs separate.
- PostgreSQL-backed concurrent-request behavior and full request-path latency require the Docker database and local embedding/search model. The current environment inspection could not connect to Docker's API, so those checks remain unverified here.
