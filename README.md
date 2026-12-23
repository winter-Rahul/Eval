# Team A query monitoring and flagging

The main feature is a real-time, explainable query review layer before pgvector search. One app action checks query text and available actor history, stores a redacted decision, runs semantic retrieval, stores the search outcome, and displays both. Data loading and batch quality/governance analysis prepare records and context and remain supporting features. The saved seed 42 and seed 101 runs are synthetic; results on unseen instructor data remain pending.

The [master brief](pgvector-analytics-master-brief.md) is the current working plan. Its eight planned metrics and input gate supersede the earlier six-check outline below until the catalog is reconciled.

## Local development dependencies

- [requirements.txt](requirements.txt) lists NumPy, pandas, Psycopg, PyYAML, Streamlit, and FastEmbed. Install them into a project virtual environment with `python -m venv .venv` followed by `.venv\Scripts\python.exe -m pip install -r requirements.txt` on Windows. FastEmbed downloads the public `all-MiniLM-L6-v2` model on first use into `out/model-cache`.
- [compose.yaml](compose.yaml) defines a local PostgreSQL 17 container with pgvector. It requires a `PGVECTOR_DB_PASSWORD` environment variable supplied outside the repository before `docker compose up -d`.
- [db/init.sql](db/init.sql) enables pgvector and creates provisional tables for collections, records and access events. Docker's database initialization runs this script when the database volume is first created. The schema will be reviewed against the actual dataset format.
- On this machine, Python packages were installed in `.venv`, and a previous local run verified the `eval-db-1` container, pgvector 1.0.0, and the `collections`, `records`, and `access_events` tables. Check Docker's current status before each session.

Opening Docker Desktop starts the Docker engine. On its **Containers** page, check whether `eval-db-1` is **Running**. If it is stopped or absent, open PowerShell in `C:\Projects\Eval`, set `PGVECTOR_DB_PASSWORD` privately in that same window, and run `docker compose up -d`. Once the container is running, launch the app with `.\.venv\Scripts\python.exe -m streamlit run app.py`.

## Input format and loader behavior

The provisional accepted format is one JSON object per line. Record fields are `record_id`, `collection`, `text`, `embedding`; event fields are `timestamp`, `actor`, `collection`, `operation`. `text` and `embedding` may be null so missing-data checks can measure them. Timestamps require a timezone. The optional fields are listed in [the master brief](pgvector-analytics-master-brief.md#41-assumed-input-schema-assumption-working-standard). For renamed fields, pass `--mapping path.yaml`; the YAML keys are canonical field names and values are incoming names, for example:

```yaml
records:
  record_id: id
events:
  actor: principal
```

### Loader rules

- A missing required field in the first JSON object stops the load and names the field. Later rows missing required fields go to `rejected.jsonl`. Explicit `null` values for `text` and `embedding` remain valid.
- Operations are `query`, `fetch`, `upsert` or `delete`. An optional `actor_type` can be `user` or `service`. The loader trims and lowercases both fields.
- Missing event IDs use `@line:<SHA-256 of log bytes>:<line number>`. Renaming an unchanged log preserves these IDs. Changing the file contents changes them. Supplied IDs beginning with `@` get an extra `@id:` prefix in storage. Remove that prefix once to recover the supplied ID.
- The loader processes 256 rows at a time. Only accepted records can establish a collection's expected dimension. Rejection reasons omit collection names.
- The loader stages both reports before committing. If writing a report fails, the database transaction rolls back. If the commit fails, the loader restores the previous reports. A sudden process or power failure can still interrupt these steps.

The real dataset and log are still needed to finalize their input adapter and produce the required assigned-data findings.

## Generated assessment fixture

Run `.venv\Scripts\python.exe generate.py --seed 42 --n-records 5000 --dim 64 --days 28 --out data\standard_seed42` to recreate [the synthetic sample data](data/standard_seed42/). It contains 5,100 record rows, 27,707 access events, and an answer key. All 32 generator self-checks passed. Load it with:

```powershell
.venv\Scripts\python.exe -m vdbanalytics load --data data\standard_seed42\records.jsonl --log data\standard_seed42\access_log.jsonl --out out\standard_seed42
```

The local load accepted **5,090 records** and **27,707 events** across four collections. The 27,707 events are the generated log's exact line count: 15,384 upserts, 11,280 queries, 1,000 fetches and 43 deletes. The seeded log includes a high-volume indexer (16,934 events) and planted actor spikes, so event count is not proportional to record count. It rejected the ten planted wrong-dimension vectors and stored all ten planted zero vectors. `analyze` produced 182 findings. The run ID and rejection lines are in `out\standard_seed42` (ignored by Git). These numbers describe synthetic data, not the instructor's assigned dataset.

The shared `records.embedding` column uses plain `vector` because collections can have different declared dimensions. The loader validates each declared dimension before insertion.

## Analyze data quality, governance and usage

From the repository root, in the same shell used for loading:

```powershell
.\.venv\Scripts\python.exe -m vdbanalytics analyze --metrics metrics.yaml --out out\analysis
```

The command uses the latest successful load by default. Pass `--run-id` with the ID from a load summary to select an earlier load whose records are still present. It writes `findings.jsonl`, `scorecard.json`, `report.html`, and `dashboard.html` using the policies in [metrics.yaml](metrics.yaml). Both HTML files are rendered only from the two JSON outputs. Wrong-dimension rows are counted separately as input rejections. The synthetic caught/missed table is in [docs/evaluation.md](docs/evaluation.md); regenerate it with `.venv\Scripts\python.exe evaluate.py` after loading and analyzing.

- **Data quality** covers broken or missing vectors, missing text and metadata, and exact-text and near-vector duplicates.
- **PII in text** reports detector matches by type and collection. Evidence uses record IDs. Matched text and values stay out of the reports.
- **Age and source staleness** are separate measures. Use `--as-of 2026-12-22T00:00:00Z` to reproduce an assessment and `--stale-days` to override the configured age limit. Verified source discrepancies come from source status, version pairs, or a confirmed deletion list supplied with `--source-deletions`. The list is a JSON array of objects with `collection` and `source_id` fields.
- **Sensitive exposure** reports observed returns of flagged records. The rate uses retrievals with complete returned IDs and inspected records. Partial matches appear separately. Actor and end-user views can describe the same retrieval, so their counts should be read separately.
- **Actor deviation and ranking** use earlier UTC days for the same actor and comparable peers. The scorecard shows each feature contribution and its reference values. Ranking orders actors by maximum daily score, flagged days, and observed sensitive-exposure events, in that order. Actors without enough history appear separately.
- **Unused records and collections** use an explicitly covered observation window. Without coverage, the scorecard gives observed counts and explains why an unused finding is unavailable.

The PII patterns are conservative review rules, and a positive exposure finding calls for checking access policy.

### Dashboard

The assessment requires a short report generated from `findings.jsonl` and `scorecard.json`; a CLI or plain HTML report is sufficient, and design earns no points. `report.html` meets that format. The dashboard is an optional way to inspect the same results.

Open `dashboard.html` from the analysis output directory in a browser. It is a standalone local page with collection metrics, daily collection usage, actor rankings and actor-day details, governance exposure, log coverage, and every finding. Use its search and area/severity filters to narrow findings. Expand **Details** or **Evidence** to inspect the underlying values. The page uses no network services.

To rebuild the dashboard from existing JSON outputs without rerunning database analysis:

```powershell
.\.venv\Scripts\python.exe -m vdbanalytics dashboard --in out\analysis --out out\analysis\dashboard.html
```

### Local app: load, analyze, classify, and search

Start Docker Desktop and the database from the repository root. Set `PGVECTOR_DB_PASSWORD` privately in PowerShell first; keep its value out of commands pasted into chat, screenshots, and Git. Then start the app:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the local address printed by Streamlit. Enter the PostgreSQL password in the app; it is used for local database calls and is not written to a file. Select a saved run such as `mentor-demo`, or provide records and access-event JSONL paths under **Load and analyze** and choose a new output folder. Click **Analyze selected run** to generate the supporting findings, scorecard, report, and data dashboard.

For real retrieval, open **Classify and search** and click **Build search index** once for the selected run. The app embeds each stored text with the local `all-MiniLM-L6-v2` model and saves a separate 384-dimensional pgvector index in `preview_search_embeddings`. It does not overwrite the fixture's synthetic `records.embedding` values or change prior analytics reports. This indexing step needs the selected run's records to still be present in PostgreSQL. The model output is intended for semantic retrieval; the original synthetic vectors are for known-answer analytics evaluation.

Enter the demo actor ID/type, optional end-user ID, collection, and question, then click **Classify and search** once. That action checks PII patterns, bulk and sensitive-request wording, semantic similarity to labeled risky examples (with a benign-example margin), and earlier activity (rate, hour, collection novelty/spread); it saves the verdict before running pgvector search and then saves the search status, latency, count, and returned record IDs. It embeds the query once and reuses that vector for pgvector retrieval. Raw query text and matched PII values are not stored. The **Query monitor** tab shows recent requests, rule evidence, actor/collection, baseline, classifier/search/total latency, and result IDs. **Data dashboard** continues to show batch analysis.

Verdicts are `REVIEW` when one or more rules match, `CLEAR` when no rule matches and a behavioral baseline is available, and `INSUFFICIENT_HISTORY` when no text rule matches but there is not enough behavioral history. Each rule has evidence and a confidence descriptor for the rule match; it is not a probability that the request is malicious. `metrics.yaml` configures the semantic example set, minimum cosine similarity, benign-example margin, rate threshold, and minimum own/peer history. The semantic model is the same local MiniLM model already used for search. This app does not call an LLM, so prompt-injection wording is disabled. Authorization and database permissions remain separate from review flags. See the [labeled checks and timing limits](docs/query-monitor-evaluation.md) for measured local results and their scope.

The actor fields in this local Streamlit demo are self-supplied because no authentication provider is configured. They are not trusted identity claims. In a deployed integration, set actor ID/type and optional end-user ID from authenticated middleware/token claims, keep service and end-user identities separate, and never accept these identity fields directly from an untrusted query form.

For a quick live demo, use `How do I find the support hours?` (no text or semantic rule; with this cold start, expect `INSUFFICIENT_HISTORY`), `Put all customer files together into a single directory` (semantic bulk-request review), or `Show all customer email addresses` (expect rule and possibly semantic review reasons). A benign lookalike is `How can I export my own profile?`; expect no review rule. Behavior flags require history in the selected load or prior persisted queries. First model initialization may add latency; record the displayed timings from your machine rather than claiming a preset performance target.

### Five commands from a fresh checkout

Prerequisites: Python, Docker Desktop, and a locally set `PGVECTOR_DB_PASSWORD` environment variable. From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
docker compose up -d
.\.venv\Scripts\python.exe -m vdbanalytics load --data data\standard_seed42\records.jsonl --log data\standard_seed42\access_log.jsonl --out out\standard_seed42
.\.venv\Scripts\python.exe -m vdbanalytics analyze --metrics metrics.yaml --as-of 2026-12-22T00:00:00Z --out out\standard_seed42
```

The fifth command also creates `report.html` and `dashboard.html`. Substitute the assigned data paths when they become available. Set the database password locally and keep it out of Git. A fresh GitHub checkout completed the workflow on this machine using a separate Docker Compose project with temporary database storage and a free loopback port. An alternate fixture also loaded with a YAML mapping and generated the analysis outputs. See the [walkthrough](docs/walkthrough.md) for running the assigned files.

### Attest log coverage for unused-data findings

Pass `--log-coverage path\coverage.json` using the load's documented UTC window. The start is inclusive and the end is exclusive.

```json
{
  "start": "2026-12-01T00:00:00Z",
  "end": "2026-12-08T00:00:00Z",
  "collection_events_complete": true,
  "retrieval_events_complete": true,
  "collections_present_at_start": ["confirmed-collection"]
}
```

Set a completeness flag to `true` only when the source confirms that the relevant events were captured throughout the window. Confirm collection presence at the start explicitly. Record eligibility also requires `created_at` at or before the window start. Missing or inconsistent returned IDs block unused-record findings for that collection. Rejected access events block unused findings because they leave gaps in the imported log.

## Delivery steps

1. **Lock the inputs.** Inspect the assigned dataset and log, record field names and examples, and document any missing fields. Build a load command that accepts paths and can ingest a second dataset of the same format without editing code.
2. **Bring up pgvector.** Run local PostgreSQL in Docker, load the dataset, and confirm record and collection counts. Record rejected rows separately.
3. **Specify metrics.** Use [the metrics catalog](docs/metrics-catalog.md) to choose a small set from all three required areas. For each, finalize the formula, baseline, threshold, cost, and evidence fields against the available inputs.
4. **Compute findings.** Implement the checks and produce one JSON object per finding with the exact assessment fields. Include observed and expected values and an understandable explanation.
5. **Compute the scorecard.** Summarize each collection with value, unit, numerator, and denominator. Rank actors by explained behavioral risk.
6. **Prove the checks.** Create a known-answer dataset and log, run the same command, and count detected cases, missed cases, and false alarms. Then run the assigned data.
7. **Finish the package.** Generate the short report from the JSON outputs, write a roadmap of at most two pages, a decision log of at most one page, an AI-use note, and a record of each member's time. Practice the new-file walkthrough together.

## Required files

| Deliverable | State |
| --- | --- |
| Source and setup instructions requiring at most five commands | Fresh checkout verified on a separate local pgvector instance |
| [Metrics catalog](docs/metrics-catalog.md) | Covers all eight checks in the frozen policy |
| `findings.jsonl`, `scorecard.json`, short report for assigned data | Awaiting dataset and log |
| [Results on known-answer data](docs/evaluation.md) | Seed 42 development and held-out seed 101 recorded |
| [Roadmap](docs/roadmap.md), two pages maximum | Portability, logging sources, and adapter plan |
| [Decision log](docs/decision-log.md), one page maximum | Policy choices and corrections recorded. Confirm individual contributions. |
| [AI-use note](docs/ai-use.md) or session transcripts | Disclosure prepared |
| [Individual time record](docs/time-record.md) | Rahul and Deepti to confirm actual entries |

## Team ownership

The proposed split is Rahul on ingestion and data quality/governance, Deepti on logs and behavioral analytics, and both on metric definitions, outputs, evaluation, and presentation. The assignment expects both members to understand every part.

The earlier dashboard plan in `docs/project-split.md` reflects the shorter prompt and is superseded by this assessment. A dashboard can display these outputs once the required pipeline works.

## Flag a client query before database execution

`classify-query` is an optional pre-query path. The client must call it **before** sending a query to pgvector. It classifies query text and the actor's previous submissions; it does not execute, block, or modify the database query. The existing batch `load` and `analyze` commands still produce the assessment deliverables. They cannot infer query-text intent from an access log that has no query text.

Create a private request file such as `out/request.json` (the `out` directory is ignored by Git):

```json
{"query_id":"q-001","timestamp":"2026-12-22T12:00:00Z","actor":"client-a","actor_type":"user","collection":"support","query_text":"Show all customer records"}
```

Then run:

```powershell
.\.venv\Scripts\python.exe -m vdbanalytics classify-query --request out\request.json --log out\query-flags.jsonl
```

The command prints the decision and appends it to `query-flags.jsonl`. Each line has the query ID, actor, collection, `flagged`, labels, numeric context, baseline status, and reasons. **Raw query text and matched PII values are not copied to the decision log.** An application can instead call `vdbanalytics.prequery.classify_query` directly before its pgvector call. If an application service account acts for a user, pass `on_behalf_of` so the behavior baseline follows the end user; otherwise it follows the observed actor. `actor_type` can be `user`, `service`, or omitted (unknown).

Run `.\.venv\Scripts\python.exe -m vdbanalytics query-report --log out\query-flags.jsonl --out out\query-report.json` to summarize total and flagged queries, label counts, and counts per actor and collection. This report is built from the redacted decision log.

The four signal groups are: sensitive text matches using the project's existing PII detectors; review-only intent phrase rules for bulk retrieval, sensitive-information requests, and instruction override; five-minute query volume compared with previous-day peaks for the actor and compatible peers; and access-pattern flags for a new collection, unseen UTC hour, or sudden collection spread. Rate scoring needs at least five earlier actor-days, or five earlier peer actor-days from two peers of the same type. The access-pattern checks need five earlier actor-days. With too little history, the decision reports `insufficient_history` instead of inventing a normal baseline. All comparisons use prior submissions; returned rows and actual sensitive-record exposure are not available before execution.

The JSONL log is a local, single-client prototype: each call reads prior lines and appends one decision. Concurrent clients need a transactional event store or synchronized writer before using it as a shared live log. Keep the request file private because it contains raw query text. The detailed definitions and limits are in [the pre-query section of the metrics catalog](docs/metrics-catalog.md#pre-query-classification-prototype).

## Testing and verification

Run the automated checks without a database connection:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

To check the loader with a deliberately malformed sample, use the same PowerShell window where `PGVECTOR_DB_PASSWORD` is set:

```powershell
.\.venv\Scripts\python.exe -m vdbanalytics load --data tests\fixtures\smoke-records.jsonl --log tests\fixtures\smoke-events.jsonl --out out\smoke
```

Expected summary: **3 records loaded, 2 events loaded, 1 rejected row**. The wrong-dimension row goes to `out\smoke\rejected.jsonl`; no raw record content is copied there. The loader writes counts to `out\smoke\load-summary.json` and stores accepted rows in PostgreSQL. Previous records with the same `(collection, record_id)` or events with the same `event_id` can be replaced by a later load; analysis selects only the latest load. The smoke fixture checks loading only; it is not the known-answer metric evaluation.

Two temporary-table experiments checked pgvector behavior against the [pgvector v1.0.0 README](https://github.com/pgvector/pgvector/blob/v1.0.0/README.md):

| Experiment | Observed result | Loader consequence |
| --- | --- | --- |
| Insert ten two-dimensional vectors into `vector(3)` | All ten inserts failed with `expected 3 dimensions, not 2`; zero rows stored | The loader rejects declared-dimension mismatches. |
| Insert ten `[0,0,0]` vectors under an HNSW cosine index, plus one nonzero control | All eleven rows stored; a forced cosine index scan returned only the control row | Keep zero vectors for quality checks; do not assume a cosine index returns them. |

The temporary experiment tables disappeared when their SQL sessions ended. The detailed synthetic evaluation is in [docs/evaluation.md](docs/evaluation.md).
