# Lightspeed feedback intelligence

This assessment combines support tickets, surveys, and App Store reviews for September–November 2026. It preserves each feedback event, tests a provisional merchant crosswalk, and turns verified metrics into product and support decisions.

## Data disclaimer

**All data in this repository is synthetic.** It was supplied by Lightspeed for a technical
assessment and does not describe real merchants, customers, tickets, surveys or reviews. Any
resemblance to real accounts is coincidental.

Because the data is synthetic and the assessment terms permit sharing, I have deliberately made
this repository public, including material that I would **never** publish if it were real
customer data:

- the raw source exports in `data/` (verbatim feedback text, ticket, survey and review IDs,
  original merchant IDs, exact timestamps and ticket resolution notes);
- proposed standardized merchant IDs and merchant groupings in `outputs/EDA_Full_Report.html`
  and the merchant analysis tables;
- the AI review queue and classification cache in `private_ai_v4/`, which contain redacted
  feedback text, source record IDs and verbatim evidence excerpts (included so the GenAI results
  can be reproduced without an API key);
- merchant-level and commercially sensitive findings, such as migration-cohort issues, product
  reliability trends and support routing patterns.

Folders prefixed `private_` keep their names because the pipeline and its documentation refer to
them. The prefix marks material that would stay internal in a real deployment.

**With real data I would:**

- keep source exports, event-level audit files and AI caches out of version control, in
  access-controlled storage;
- publish only aggregate outputs, suppress small groups and replace merchant IDs with
  non-reversible keys or remove them;
- send text to an external AI provider only under an approved data processing agreement,
  after human review of the redacted payloads;
- share merchant-level and operational findings only with the internal teams responsible.

The pipeline already separates these tiers. The default exports in `outputs/` drop feedback text,
source record IDs, original merchant IDs and exact timestamps. Event-level data is written only
to a separate folder chosen with `--local-audit`. AI requests send only redacted text with an
opaque request key, require explicit approval of each payload, and are made with `store=False`.
Publishing the private tiers here is a deliberate choice for this assessment, not a gap in those
controls.

## Repository contents

| Path | Contents |
|---|---|
| `pipeline.py` | CLI: ingestion, cleaning, merchant matching, metrics, EDA tables and exports |
| `ai_enrichment.py` | GenAI layer: redaction, approval-gated queue, cache, structured classification and synthesis |
| `reports.py` | Dashboard, PowerPoint and full EDA HTML report |
| `validate.py` | Offline contract checks, including a simulated AI client |
| `run_all.py` | Runs every offline step in order with one command |
| `Lightspeed_Feedback_Intelligence.ipynb`, `execute_notebook.py` | Narrative notebook and a headless runner |
| `data/` | The three synthetic source exports |
| `outputs/` | Deterministic offline baseline (no AI labels) and `EDA_Full_Report.html` |
| `outputs_v4_full/` | Shareable aggregates from the completed full-dataset AI run (prompt `feedback-v4`, `gpt-5.4-mini-2026-03-17`) |
| `outputs_v4/` | Earlier small v4 dry run (16 inputs), kept for reference |
| `outputs_v3/` | Earlier partial v3 run (202 labeled events), kept for reference |
| `pilot_metrics/` | Aggregates from the original 24-comment pilot |
| `private_ai_v4/` | Queue, approval record and classification cache for the v4 run (see the disclaimer) |
| `dashboard.html`, `Lightspeed_Feedback_Insights.pptx` | Deliverables built from `outputs_v4_full/` |

Event-level audit exports (`private_audit*/`) and superseded AI caches are not committed. Anyone can regenerate the audit exports locally with `--local-audit`.

## Assessment scope

| Assessment PDF | Implementation |
|---|---|
| Ingest, clean, match and consolidate three exports | Python pipeline with source readers, common schema and configurable matching |
| Analyze trends, anomalies and distributions | Executed notebook and reusable CSV metrics |
| Use both deterministic automation and AI for themes, sentiment, severity and insights | Deterministic baseline, completed historical pilot and a completed full-dataset run: 4,559 of 4,588 eligible events labeled, 29 failed validation. Human QA of the full run is pending. |
| Explain architecture, data quality, reliability, and assumptions | This README and the notebook |
| Present findings and deliver a repository or ZIP, setup and presentation | Public GitHub repository with PowerPoint and a standalone dashboard |

The PDF proposes roughly 3–4 hours and accepts one findings format. The master prompt expands the package to a notebook, script, dashboard, presentation and exports. The workspace contained no existing project README, so this file was created. The synthetic source files are included in `data/`, so the analysis can be rerun straight after cloning.

## How to run the project

You only need Python. No API key, account or internet connection is needed after installation. The synthetic data is already in `data/`, and every committed result can be regenerated offline. The full sequence below was tested from a fresh clone on Windows and takes about 2 minutes to install and under 2 minutes to run.

### 1. Prerequisites

- **Python 3.12** (see `.python-version`). Check with `py -0` on Windows or `python3.12 --version` on macOS/Linux. If it is missing, install it from [python.org](https://www.python.org/downloads/).
- About 600 MB of free disk space for the environment.
- Git is optional. You can also use **Code → Download ZIP** on GitHub and extract it.

### 2. Get the code

```bash
git clone https://github.com/recaptchajenn-web/lightspeed-feedback-intelligence.git
cd lightspeed-feedback-intelligence
```

### 3. Create and activate a virtual environment

**Windows (PowerShell)**

```powershell
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
.\.venv\Scripts\Activate.ps1
```

The `Set-ExecutionPolicy` line applies only to the current PowerShell window. Windows blocks activation scripts by default. Without that line you get *"running scripts is disabled on this system"*.

**macOS / Linux**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

Your prompt now starts with `(.venv)`. From here on, `python` means the environment's Python on every platform.

### 4. Install the dependencies

```bash
python -m pip install -r requirements-lock.txt
```

`requirements-lock.txt` pins the exact versions that reproduce the committed outputs byte for byte. `requirements.txt` lists compatible ranges if you need flexibility.

### 5. Run everything, top to bottom

**One command runs everything:**

```bash
python run_all.py
```

It runs steps 1–5 below in order, stops at the first failure, and takes under 2 minutes. Add `--with-audit` to include the optional private audit exports, or `--skip-notebook` to leave the notebook untouched. It makes no API calls.

To run the steps individually, use these commands in order from the project folder. Each command prints its results and ends without errors.

| Step | Command | What it does | Time | Writes |
|---|---|---|---|---|
| 1 | `python validate.py` | Offline contract checks: schema, merchant keys, dates, duplicates, simulated AI responses | ~20 s | nothing |
| 2 | `python pipeline.py --eda` | Cleans and merges the three sources, computes all metrics and builds the 12-section EDA report | ~20 s | `outputs/` |
| 3 | `python pipeline.py --ai-directory private_ai_v4 --out replay_v4` | Rebuilds the GenAI results from the saved v4 cache, with **no API calls** | ~35 s | `replay_v4/` |
| 4 | `python reports.py --metrics outputs_v4_full` | Rebuilds the dashboard and slide deck from the full v4 AI results | ~3 s | `dashboard.html`, `Lightspeed_Feedback_Insights.pptx` |
| 5 | `python execute_notebook.py` | Runs every notebook cell and saves the notebook with its outputs | ~25 s | `Lightspeed_Feedback_Intelligence.ipynb` |
| optional | `python pipeline.py --local-audit private_audit` | Event-level audit exports with original text and IDs | ~15 s | `private_audit/` (not committed) |

To set the notebook's optional behaviour, use environment variables. `LIGHTSPEED_DATA_DIR` overrides `data/`. `LIGHTSPEED_LOCAL_AUDIT_DIR` writes the private audit exports to a separate folder. `LIGHTSPEED_FULL_EDA=1` shows the pooled satisfaction table and also rebuilds the EDA report (the committed notebook was run this way). A report rebuilt inside the notebook has the same tables and figures, but the chart images render at the notebook's resolution. The committed report comes from step 2. The scripts resolve their default paths relative to their own location, so they can also be run from another folder.

### 6. View the results

| Result | How to open |
|---|---|
| `dashboard.html` | Double-click to open in a browser. Works offline. The channel filter updates month-by-month volume and AI coverage. |
| `outputs/EDA_Full_Report.html` | Open in a browser. Works offline. |
| `Lightspeed_Feedback_Insights.pptx` | PowerPoint, Keynote or Google Slides. |
| `Lightspeed_Feedback_Intelligence.ipynb` | GitHub displays it with outputs. To run it interactively, open it in VS Code with the Python and Jupyter extensions and select the `.venv` interpreter, or run `python -m pip install notebook` and then `python -m jupyter notebook`. |
| CSV metrics | `outputs/` (deterministic baseline) and `outputs_v4_full/` (full AI run). Each file is described in the sections below. |

### What to expect after a run

- The regenerated CSVs, EDA report and dashboard are identical to the committed ones. Git may report line-ending warnings on Windows, which are harmless.
- `Lightspeed_Feedback_Insights.pptx` and the notebook can show as modified even when nothing meaningful changed. The deck embeds a creation timestamp and the notebook stores freshly rendered charts. Use `git restore <file>` to discard them.
- The GitHub Actions workflow in `.github/workflows/validate.yml` runs steps 1–3 on every push and fails if any committed CSV no longer reproduces exactly.

### Editing the presentation or dashboard

The code only **writes** `Lightspeed_Feedback_Insights.pptx` and `dashboard.html` and never reads them, so editing them by hand cannot break anything. **Step 4 (and `run_all.py`) overwrites both files**, though, and would erase manual edits. Save your edited deck under a new name, such as `Lightspeed_Feedback_Insights_final.pptx`. To regenerate without overwriting, use `python reports.py --metrics outputs_v4_full --destination rebuilt`.

### Troubleshooting

| Message | Fix |
|---|---|
| Red `NativeCommandError` text around pip's *"A new release of pip is available"* notice | Harmless. Windows PowerShell shows any message a program writes to its error stream in red. The install still succeeded. |
| `Python was not found` (Windows) | Use `py -3.12` as shown above, or install Python 3.12 from python.org. |
| `running scripts is disabled on this system` | Run the `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force` line first, or skip activation and call `.\.venv\Scripts\python.exe` in place of `python`. |
| `No module named 'pandas'` (or another package) | The environment is not active. Repeat step 3, then step 4 if needed. |
| `Expected exactly one support_tickets.json under ...` | `data/` is missing or holds two copies of the same export. Keep exactly one file per source. |
| `The private AI folder already has a writer` | An earlier AI command was interrupted. Check that none is running, then delete the empty `.writing` folder inside the AI directory. |

**Live AI runs are optional** and need an OpenAI API key and billable requests. Install `requirements-ai.txt`, set `OPENAI_API_KEY` in the environment (see `.env.example`) and follow [Authorized full workflow](#authorized-full-workflow). Nothing in steps 1–5 contacts an external service.

`--local-audit private_audit` creates the approved 33-column `private_audit/cleaned_merge_feedback.csv` and the filtered `private_audit/analytical_data.csv`. Both contain original text and IDs, so they are written locally and not committed. To audit the ID padding in pandas, read `merchant_numeric_core` with the `string` dtype. Use nullable `Int64` on import for numeric comparisons.

### Full exploratory report

Open `outputs/EDA_Full_Report.html` offline for the 12-section deterministic EDA. Rebuild it with `python pipeline.py --eda`, or set `LIGHTSPEED_FULL_EDA=1` before running the notebook. The pipeline prepares tables in memory and `reports.py` embeds the charts in the report. The existing event and metric exports remain compatible with the dashboard and slides.

Satisfaction analysis retains the 0–100 means and medians for each segment. The companion tables show counts, means and medians for the pooled standardized scores and for each available instrument on its native scale. The native KPIs are in Score distributions and standardization. Merchant analysis shows the proposed `LS-xxxxx` candidate IDs in the ranking and group detail tables.

The pooled satisfaction calculation averages the 2,600 validated 0–100 responses with equal weight per response. It yields 67.65/100 and a median of 75/100 for the supplied files. Its population includes valid survey scores with blank comments. The original NPS, CSAT and app-rating KPIs keep their separate definitions. Reported low-score counts use explicit scale-specific thresholds and describe numeric responses.

The profile reads the observed raw schema of 29 source-field entries (13 support, 8 survey and 8 review) and profiles cleaned fields separately. Statistical tests are exploratory and state their population, sample size and assumptions. Days and scores outside IQR fences stay available for audit.

Use `python pipeline.py --eda-json` to also write `outputs/eda/eda_results.json`. It contains the report tables and selected verified metrics with population, method and denominator for future synthesis. The HTML and JSON contain aggregates. Those files can be inspected without invoking the AI API.

```mermaid
flowchart TD
    T["Support JSON"] --> R["Source readers and mappings"]
    S["Survey CSV"] --> R
    A["App Store CSV"] --> R
    R --> N["Profile and validate"]
    N --> U["Append canonical feedback events"]
    U --> M["Test merchant linkage in both modes"]
    U --> L["Approved AI labels by distinct input"]
    M --> E["Shared metrics and release exports"]
    L --> E
    E --> V["Notebook, dashboard and slides"]
```

## Data quality and decisions

| Observation | Handling and reconciliation |
|---|---|
| 2,400 tickets, 1,600 surveys and 1,000 reviews | 5,000 unique source/event pairs before and after enrichment. Exact repeated rows would be removed. Conflicting event IDs fail validation for investigation. |
| Mixed date formats across ticket and survey exports | Interpret slash survey dates as US month/day/year, supported by unambiguous dates such as 10/25. Aggregate by source calendar day. The private CSV records `original_time_utc` for 2,400 timestamped tickets. Convert explicit offsets to UTC and treat the 541 timestamps without offsets as UTC. Date-only events have blank UTC times. All 5,000 dates passed validation. |
| 124 surveys without comments | Retain their valid scores. NPS uses 0–10, CSAT and reviews use 1–5. All 2,600 scores passed integral range validation. |
| 87 source-flagged and 81 newly identified duplicate tickets | Check for conflicting source IDs after exact-row deduplication. Flag the later ticket when the original merchant token, cleaned message, intake route and category match within 90 seconds. `support_duplicate_status` distinguishes `flagged_duplicate`, `missed_duplicate` and `not_flagged`. Keep the tickets in intake counts. |
| 125 tickets with automated closure or explicit auto-reply evidence | Check both resolution text and recognized auto-reply headers in the original message. The message check catches one additional ticket beyond the 124 tickets with a closure marker. |
| Review locale and lexical language hints | Review locale is review context. The 915 en-US, 62 fr-CA and 23 es-MX reviews provide sampling context. Word-list language hints allow ambiguous and unknown labels and can miss short comments. |
| 182 reviews without merchant IDs and 176 M-format tickets | Keep the events for source metrics. Missing IDs stay ungrouped. Five-digit candidate grouping can assign keys to the M-format tickets. |
| Support priority depends on intake route | Treat priority as metadata. All 128 owner-email tickets are high or urgent, compared with 300/2,145 in-app chat tickets and 0/127 webhook tickets. Investigate routing policy before using priority for triage comparisons. |

Ticket categories, platforms, versions, survey areas, intake routes and plan/cohort values remain separate. Relevant label distributions are exported. In particular, a small Web review slice (10) and a small Onboarding CSAT slice (3) are descriptive and weak bases for prioritization.

## Merchant linkage

Trim spaces, uppercase identifiers, and normalize `LS_` to `LS-`. The exact-core scenarios preserve leading zeros in the keys, keep bare numeric IDs in their own namespace, and leave `M-` unresolved. They assume a shared namespace for identical clean tokens within their format.

The main mode groups LS and POS variants only for exact shared cores. There are **282 overlapping cores and 1,341 candidate events**. Platform was comparable for 187 shared cores, with at least one shared platform for 138. Version matched on at least one value for 72 of those 187. Within reviews, locale overlapped on 104 of 112 comparable cores. The base locale distribution is heavily en-US, and platform, version and locale can vary. These are supporting context for an account-level hypothesis. They do not identify the reviewer or independently establish the account.

| Mode | Grouped events | Observed groups | Multiple channels | All three channels |
|---|---:|---:|---:|---:|
| Provisional LS/POS grouping | 4,642 | 1,730 | 709 (41.0%) | 170 |
| LS/POS kept separate | 4,642 | 2,012 | 603 (30.0%) | 106 |
| Five-digit candidate keys | 4,818 | 647 | 611 (94.4%) | 405 |

The approved review CSV uses the five-digit candidate rule. It keeps the original ID and numeric core, including 884 padded cores, and writes an `LS-` grouping key for each valid five-digit candidate. It removes one leading zero from a six-digit core when computing that key and considers LS, POS, M and digit-only IDs. Groups that combine distinct ID variants receive `provisional_numeric_core`. The comparison shows how strongly merchant overlap depends on the rule. Confirm namespaces and account or store granularity with Lightspeed’s merchant-data owner before using candidate groups for outreach.

Use `python pipeline.py --no-provisional-match --out outputs_separate` to run the main analysis with LS/POS kept separate. For an official crosswalk use `--official-crosswalk /private/crosswalk.csv` with `source,original_merchant_id,official_merchant_id`. Crosswalk keys use the exact original strings and preserve zeros. The private review CSV always uses the approved five-digit scenario.

## Extending the pipeline

Add a reader to `READERS` and a source tuple to `SOURCES`. For example, `"account_manager": ("account_notes", ".csv", COMMON | {"note_id": "source_record_id", "logged_date": "original_date", "note": "feedback_text"})` with `read_csv` works for a fourth text source on these inputs. For a scored source, add its score type and scale to validation. Reuse the shared normalization, date and key validation, append, merchant matching, and enrichment. Existing channel-specific views stay scoped to their respective score or ticket fields.

## Analytical dataset

`analytical_data.csv` uses the approved merged table as its input. The filter preserves column order, source event IDs and feedback values. It keeps substantive feedback across sentiments. Repeated wording can belong to different merchants or events, so wording alone is insufficient to drop a record.

| Exclusion applied in order | Rows |
|---|---:|
| Exact duplicate records and tickets tagged `flagged_duplicate` or `missed_duplicate` | 168 |
| Additional automated tickets based on the automation flag or an explicit auto-reply header | 120 |
| Blank, punctuation-only or acknowledgement-only messages | 124 |

The result contains 4,588 events across 2,112 tickets, 1,476 surveys and 1,000 reviews. Five of the 125 automated tickets are already counted in the duplicate exclusions. The 124 blank survey comments remain available for the original score analysis. Fresh AI queues use the same exclusions and prepare the request key and redacted feedback from the retained events. The live pilot used the earlier sample.

## AI governance and pilot

Python owns screening, counts, score comparisons, grouping and severity. The LLM assigns a primary theme, up to two short subthemes (main issue first), up to three explicit issue tags, sentiment, reported impact, actionability and the type of statement supported by one exact excerpt. Tags distinguish stock, variant, catalog, order and unspecified synchronization. Theme and tags group paraphrases, and the `other` category preserves issues outside the taxonomy for review. Emotion cues, intensity and possible sarcasm are separate model interpretations and are distinct from reported impact. Mixed and unclear are supported. An abstention is recorded when a meaningful classification cannot be made. Severity maps explicitly blocked operations to high, degraded operations to medium, inconvenience to low, explicit absence of disruption to none, and insufficient information to unknown. Theme examples include checkout, payments, hardware, inventory, reporting, billing, support and ecommerce.

Of 4,876 rows with text, 4,588 pass analytical screening. Python redacts text and groups exact matches separately within each source. This yields 409 support, 73 survey and 206 review inputs (688 total). Every validated result or abstention maps back to the original eligible event rows and their unchanged metadata. API failures remain visible. The cache is keyed by redacted input, source, schema/prompt version and model, with new requests made only for absent entries or explicitly retried errors. Changes to the prompt or schema invalidate affected cache keys. The full workflow uses only current cache results for its metrics. Releases v3 and v4 (the current prompt version, `feedback-v4`) extended the schema, so each release used a new queue. The 688 input groups and original event membership are the same. The new fields are returned in the same classification request.

| Control | Implementation |
|---|---|
| Permissions and redaction | Inspect the exact private queue before authorizing its payload digests and model. The outbound classification payload contains only an opaque request token and redacted text. Regex redaction needs review for residual names, payment details and other sensitive content. Use the environment for the API key. |
| Structured validation | Batches keep sources separate. The pipeline checks JSON, permitted categories, unique request keys and representative source/event membership. It verifies each excerpt against the authorized text and every original event it labels, recovering original whitespace. Unsupported or missing excerpts fail eligibility for enrichment. Invalid response keys fail the corresponding input. |
| Checkpoints and usage | Atomic local cache updates and a writer lock. API errors stop the current transmission and preserve later queued items. Bounded request counts, logged attempts, reported input/output/cached tokens and operator-supplied rates. Cost estimates use standard input rates for every input token and omit estimated cost if a call lacks usage. |
| Human QA | The private review sample spans sources and available language hints, prioritizing uncertain outputs within the strata. Review evidence type, actionability and emotional cues alongside themes, sentiment and impact. Language hints are approximate. The sample is descriptive QA and dataset-wide coverage counts structurally validated labels. |
| Denominators | Theme and tag incidence include event counts and distinct source–comment input counts. Percentages divide by labeled events in the source or subgroup. Combined views pool all eligible source events and retain their channel mix. Multiple tag shares can sum above 100%. Groups below 10 labeled events are flagged. Roles, product fields and onboarding cohorts use directly observed metadata. Migration-batch views use cohorts with the legacy migration prefix and show migration-tagged feedback. Blank cohort and product metadata stay unassigned. |
| Score alignment | High means NPS response 9–10 or CSAT/stars 4–5. Low means NPS response 0–6 or CSAT/stars 1–2. Flag high/negative or low/positive pairs. Mixed and unclear text are recorded separately. The denominator is validated, scored events within each source and instrument. Disagreement is a signal to investigate. |
| Stakeholder evidence | Python screens directly reported, specific adverse experiences with low model uncertainty. A finding needs at least five events and two distinct redacted wordings. It can span channels and includes source denominators. The optional GenAI synthesis ranks screened finding IDs and returns constrained rationale codes. Reports separate measured feedback, customer-reported evidence, hypotheses and proposed investigations. Private action rows preserve one exact source excerpt plus source, event ID and classification ID for every supporting event. A technical failure or root cause requires independent evidence. ARR, realized financial losses, confirmed churn and regulatory findings are outside the available data scope. |

### Additional analytical views

- **Theme and sentiment over time.** The monthly view compares shares within each source and across the combined feedback population. It zero-fills an absent label when the month has classified feedback. The review screen requires at least 10 labeled events and 80% coverage in each adjacent month and at least three current matching events across two distinct inputs. It flags a newly observed theme or tag, or an increase of at least five percentage points. Combined changes can reflect a shift in source mix.
- **Novel issue review.** The private review candidates include specific subthemes supplied under `other` that recur across at least two distinct source–comment inputs. Labels are normalized for casing and spacing. Treat these as candidates for review.
- **Satisfaction by theme.** Compare scored events with a known primary theme within the same source and instrument, including product area where present. The table gives native distributions, standardized mean differences and an exploratory rank test on one native-score median per distinct input when both sides have at least ten inputs. P-values are Bonferroni-adjusted across the table. Merchant-level dependence, selection and channel mix limit inference.
- **Recurring merchant issues.** The private view uses the five-digit candidate keys when provisional linkage is enabled, with the other linkage modes honored. It distinguishes separate event IDs, distinct inputs and repeated wording, and preserves event references for investigation.
- **Evidence grades.** Quantitative findings are verified calculations over the available data. Qualitative labels distinguish a reported experience from perception, expectation, suspected cause or unclear evidence. Operational impact is assessed separately from emotion. Hypotheses require corroboration from relevant technical or operational records.

### Completed pilot

The two CSVs in `pilot_metrics/` reproduce the aggregate tables verified in the operator’s local run. The baseline event exports and default notebook execution in `outputs/` are offline. The reports identify the saved pilot separately from current coverage. The pilot's private cache and event-level AI outputs stay on the operator’s computer. The cache from the later full v4 run is published in `private_ai_v4/` (see the data disclaimer).

The live GPT-5.4 mini pilot used the pinned model `gpt-5.4-mini-2026-03-17`. It submitted 24 comments, eight per source. Eighteen passed automated validation, six failed with a generic validation error, and zero were held. The cache did not preserve which validation check failed. Manual evaluation inspected eight rows covering seven distinct texts. Three accepted results entered reporting, one per source. The sample included English, French and Spanish. The selection and validation filters limit generalization.

| Accepted source | Theme | Sentiment | Reported impact |
|---|---|---|---|
| App review | Hardware | Negative | Reader pairing interrupted checkout, medium severity |
| Support | Inventory | Negative | Stock variant synchronization delays, medium severity |
| Survey | Checkout/POS | Positive | Smooth checkout during a rush, no reported disruption |

Use these examples to investigate reader pairing and inventory synchronization and to identify conditions where checkout stays responsive. Human review flagged excessive impact for a sarcastic review and an ambiguous payout hold, a theme disagreement for reconciliation feedback, and a store-closure auto-reply. Identical survey and review text counted once in manual evaluation. Future iterations should distinguish workflow scope, filter boilerplate before classification, and log specific validation failure reasons without storing raw payloads in logs.

### Authorized full workflow

Run these from the project directory. The completed v4 run used `private_ai_v4`. For a new prompt or schema version, use a new private folder and keep earlier folders for reference. The commands below use `private_ai_v4`.

1. Install the optional provider SDK with `python -m pip install -r requirements-ai.txt`. Set `OPENAI_API_KEY` in the process environment when ready to transmit.
2. Run `python pipeline.py --ai-directory private_ai_v4 --prepare-ai --full-ai`. Review `private_ai_v4/queue.json` locally. For a small dry run, omit `--full-ai` and set `--pilot-size 24`.
3. Approve the inspected payloads with `python pipeline.py --ai-directory private_ai_v4 --approve-ai-queue --model YOUR_MODEL`. This authorizes the whole prepared queue for that model. For selective approval, retain only the desired digests in the resulting `approval.json`.
4. Start with `python pipeline.py --ai-directory private_ai_v4 --send-approved-ai --model YOUR_MODEL --max-ai-requests 3 --local-audit private_audit`. The default request contains up to four inputs from one source. Re-run to resume, with a request allowance you choose. The original 688 inputs require 174 classification requests at the default batch size if all are processed without retries. The request cap applies per invocation. Use `--retry-failed-ai` only when ready to repeat failed or interrupted inputs. Supply `--ai-rates INPUT_USD_PER_M OUTPUT_USD_PER_M` with the selected model’s rates to see estimates for measured usage.
5. Open `private_audit/ai_review_sample.csv` and save a separate completed copy. Fill the applicable `review_*` columns. Use the model label vocabulary, pipe-separated tags for `review_issue_tags` (use `none` to review an empty tag set), and yes/no for the subtheme and evidence checks. Evaluate with `python pipeline.py --ai-directory private_ai_v4 --model YOUR_MODEL --ai-review-results private_audit/completed_reviews.csv --local-audit private_audit`. Inspect the agreement denominators and meaningful gaps in `outputs/ai_review_quality.csv`. Pass the same completed review file on subsequent runs to include human QA in current coverage.
6. Review the deterministic candidate actions and aggregate context. To have the model rank those candidates, run `python pipeline.py --ai-directory private_ai_v4 --model YOUR_MODEL --prepare-ai-synthesis`. Inspect `private_ai_v4/synthesis_queue.json`, then repeat the command with `--approve-ai-synthesis` and finally with `--send-ai-synthesis`. The packet contains verified aggregate metrics and finding IDs. If classifications change, prepare and approve the new packet. Add `--local-audit private_audit` to export action evidence locally.
7. Run `python reports.py` to refresh the dashboard and deck using releasable results. For a private dashboard with the representative verified excerpts, use `python reports.py --metrics private_audit --destination private_audit`.

| Output | Contents |
|---|---|
| `enriched_feedback.csv` | All canonical events, current AI status and event-level labels where available. |
| `ai_coverage.csv` | Eligible, labeled, abstained, failed, queued, held and unclassified event counts, with pair counts and human QA counts. |
| `ai_usage.csv` | Requests, token usage, failures and optional estimated cost by source/model, for the current invocation and relevant cached request history. |
| `ai_comparisons.csv` and `ai_score_alignment.csv` | Semantic, sentiment, evidence and actionability comparisons by source/subgroup and native score–sentiment alignment. Free-text subthemes appear in the private export. |
| `ai_theme_trends.csv` and `ai_theme_satisfaction.csv` | Adjacent-month changes in theme/tag/sentiment and within-instrument score comparisons. |
| `ai_merchant_recurrence.csv` and `ai_new_issue_candidates.csv` | Private recurrence by merchant key and potential new issues, with supporting event references. |
| `ai_stakeholder_actions.csv` | Evidence-backed action candidates and what to verify. Only the private export includes representative exact excerpts and the link back to supporting records. |
| `ai_classifications.csv` and `ai_review_sample.csv` | Private event-level classifications/abstentions and distinct-comment human review sample. |
| `ai_review_quality.csv` | Human agreement by label dimension, source and language hint when completed reviews are supplied. |

The full dataset workflow was first exercised without billable calls using simulated responses, then run live. The completed v4 run (`gpt-5.4-mini-2026-03-17`, prompt `feedback-v4`) labeled 4,559 of 4,588 eligible events: support 2,110/2,112, survey 1,470/1,476 and reviews 979/1,000. Another 29 failed validation and 0 abstained. Its shareable aggregates are in `outputs_v4_full/`, with request and token counts in `outputs_v4_full/ai_usage.csv`. Human QA of the full run has not been completed, so `ai_review_quality.csv` is empty and agreement rates are not yet available. Treat the stakeholder action candidates as screened hypotheses until that review is done.

**Reproducing the v4 results without an API key.** The published cache lets anyone regenerate the AI aggregates offline, with no network calls:

```bash
python pipeline.py --ai-directory private_ai_v4 --out replay_v4
```

Every file in `replay_v4/` matches `outputs_v4_full/` byte for byte except `ai_usage.csv`, which records only the API calls made in the current invocation (none in a replay). Use a new `--out` folder so the committed usage history is not overwritten. The replay reads the cache and does not modify it.

### Score standardization and eCommerce synchronization audit

`standardized_score_0_100` rescales valid scores using the endpoints of each source scale. CSAT and app store ratings use `(score - 1) * 25`. NPS responses use `score * 10`. The original score and score type are preserved. Rows with an invalid, missing, or inapplicable score have a blank standardized value. The existing `standardized_survey_score_0_100` column remains available for survey rows. NPS, CSAT top-box share, and app rating measures are computed separately from their original scales.

The source audit found zero repeated ID/timestamp pairs and zero exact duplicate rows. All 168 flagged duplicate tickets remain available for intake reporting. The eCommerce complaint numerator excludes explicit auto-reply headers. The cohort export also shows complaint counts with duplicate tickets excluded.

`outputs/ecommerce_sync_by_cohort.csv` groups eCommerce & Omnichannel tickets with sync or synchronization wording by onboarding cohort, which is the available migration-batch field. The 65 matching tickets contain three distinct descriptions, all describing synchronization problems. September batch 09B accounts for 53 of 65 complaints (81.54%) and 53 of its 199 support tickets (26.63%), with 42 distinct observed merchant ID tokens. Excluding all flagged duplicate tickets leaves 49 matching tickets in that batch. June batch 06A accounts for 1 of 352 tickets (0.28%), from one observed merchant ID token. These are support-ticket shares and observed merchant counts. Exposure and incident records would be required to estimate a merchant incident rate or establish the migration as cause.

### Verification of source and cohort claims

- The ticket export contains five timestamp shapes and surveys contain two date shapes. The pipeline parses dates deterministically and retains 182 of 1,000 reviews with missing merchant IDs. Merchant normalization trims whitespace, preserves leading zeros, standardizes LS casing and separator, and keeps M-format identifiers unresolved.
- Across 1,600 surveys, the pooled raw mean is 5.78625. Report NPS and CSAT separately even when using their rescaled values for diagnostics.
- Seven of 127 webhook tickets (5.51%) meet the same repeat rule that found 168 duplicates across all intake routes.
- Batch 09B accounts for 120 of 152 eCommerce & Omnichannel tickets (78.95%). Under the broader variant-SKU rule (variant, matrix or multi-attribute terms within the category), it contributes 120 of 132 cases (90.91%) and 70 distinct support merchant ID tokens in that subset. The narrower explicit sync wording rule gives 53 of 65 (81.54%) and 42 distinct tokens in 09B. These definitions do not reproduce the proposed 88.7% or 35 merchants. Treat the counts as observed support cases and ID tokens. Target batch 09B for reconciliation of variant IDs and stock updates, then compare against migration logs and exposure before changing platform-wide architecture.

## Findings and decisions

- **Investigate iOS checkout and release reliability.** Overall 1–2-star reviews rose from 89/299 (29.8%) in September to 166/360 (46.1%) in November. For iOS, the change was 49/187 (26.2%) to 130/274 (47.4%); November iOS reviews were all tagged 6.4.2. The version already had 56/111 low reviews in October. The version and time mix limit causal claims. Compare checkout completion, crashes, latency and active-device exposure by rollout cohort.
- **Track payment friction independently of ticket priority.** Payments & Settlements grew from 51/704 September tickets to 71/870 in November; payment keyword mentions moved from 48/704 to 136/870. The support category is a coded operational signal. Text mentions are overlapping, can include praise and do not establish impact. Reconcile reported problems with authorization failures, payouts, time to recovery and verified merchant downtime.
- **Target hardware self-service and audit priority routing.** Hardware was the largest ticket category (657/2,400), while Payments (130/172) and eCommerce (120/152) had high coded-priority shares. Within in-app chat, the September migration cohort had 120/193 high or urgent tickets versus 25/329 for the June cohort. Check category mix, migration task completion, and how routing and cohort tags were assigned. The ticket peak on Nov 28 was 45 versus a daily median of 26, with 37 grouped accounts among 38 grouped events and a maximum of two events per observed group. Validate with incident and release logs.
- **Use channel-specific baselines.** NPS +22.53 on 839 responses, CSAT 73.59% 4–5 on 761 responses, and 53.6% 4–5 app ratings on 1,000 reviews measure different things. Feedback events reflect people who submitted feedback. Rates are not estimates for the installed merchant population.

The shareable event CSVs contain project-specific sequence keys and structured analytical fields. Raw text, resolution, source record IDs, original merchant IDs, exact original timestamps and request keys are excluded from these exports. The EDA HTML contains proposed standardized merchant IDs. Because the data is synthetic, this repository also publishes the source exports and the v4 AI cache. See the data disclaimer at the top of this README. Date and segment combinations are still operational data. The pilot measures reported impact. Root causes require corroborating operational data.
