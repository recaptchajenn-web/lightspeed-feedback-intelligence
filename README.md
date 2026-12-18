# Lightspeed Feedback Intelligence

An end-to-end Python analytics pipeline that consolidates support tickets, customer surveys and App Store reviews into a unified feedback dataset. It combines deterministic analytics with GenAI-assisted classification to identify recurring themes, monitor customer experience, surface potential product and operational issues, and support evidence-based investigation.

The assessment dataset covers **September–November 2026** and contains 5,000 feedback events across three sources.

## Key findings

- **Investigate payment failures first.** The share of labeled feedback mentioning payment failures rose from 4.85% in October (77 of 1,586) to 10.53% in November (168 of 1,595). Both support tickets and app reviews showed increases. Compare the pattern with payment authorization logs.
- **Reproduce device pairing problems.** The impact screen surfaced 217 feedback events from 144 distinct inputs. Test pairing and recovery on the reported device models and firmware versions.
- **Focus the synchronization investigation on migration batch 09B.** Of its 199 support tickets, 53 (26.6%) mentioned eCommerce synchronization. Review the batch’s migration logs and stock updates.

**[Final presentation](Lightspeed_Final_Presentation.pptx)** · [Open the interactive dashboard](https://lightspeed-feedback-intelligence.streamlit.app/) · [View the generated slide deck](Lightspeed_Feedback_Insights.pptx) · [Explore the full EDA report](https://lightspeed-feedback-intelligence.streamlit.app/eda_report)

The final presentation (`Lightspeed_Final_Presentation.pptx`) was prepared manually from these results. The dashboard and generated slide deck are produced by `reports.py` as reference outputs.

## Project objectives

The solution is designed to:

- Ingest and standardize heterogeneous feedback sources.
- Preserve source-level information while creating a common analytical structure.
- Identify data-quality issues, duplicates and automated responses.
- Analyze feedback volume, distributions, trends, anomalies and satisfaction measures.
- Use GenAI to classify unstructured feedback and identify recurring issues.
- Connect quantitative findings to traceable customer evidence.
- Produce reusable analytical outputs, a dashboard and an executive presentation.

## Solution architecture

The pipeline uses a hybrid architecture. Deterministic processing handles operations that require consistency, reproducibility and exact calculations. GenAI is used for interpreting unstructured text and identifying semantic patterns that are difficult to capture with fixed rules.

```mermaid
flowchart TD
    subgraph INPUT["1. Source data"]
        A["Support tickets"]
        B["Customer surveys"]
        C["App Store reviews"]
    end

    subgraph DET["2. Deterministic processing"]
        D["Source readers and schema mapping"]
        E["Data profiling and validation"]
        F["Cleaning and canonical event model"]
        G["Duplicate and automated-response screening"]
        H["Merchant linkage scenarios"]
        I["EDA, metrics and statistical analysis"]
    end

    subgraph AI["3. GenAI enrichment"]
        J["Redaction and input preparation"]
        K["Structured AI classification"]
        L["Response and evidence validation"]
        M["Validated labels and traceability"]
    end

    subgraph OUT["4. Analytical outputs"]
        N["Integrated metrics and findings"]
        O["Dashboard"]
        P["Executive presentation"]
        Q["Notebook and analytical reports"]
        R["Auditable CSV outputs"]
    end

    A --> D
    B --> D
    C --> D
    D --> E --> F --> G
    F --> H
    F --> I
    G --> J --> K --> L --> M
    H --> N
    I --> N
    M --> N
    N --> O
    N --> P
    N --> Q
    N --> R
```

### Deterministic analytics and GenAI responsibilities

| Analytical task | Deterministic Python | GenAI |
|---|---|---|
| Data ingestion and schema mapping | Primary responsibility | Not used |
| Data cleaning and validation | Primary responsibility | Not used |
| Duplicate and automated-response screening | Rule-based checks | Not used |
| Counts, distributions and statistical metrics | Primary responsibility | Not used |
| Merchant linkage | Configurable matching scenarios | Not used |
| Themes and subthemes | Taxonomy and output validation | Semantic classification |
| Sentiment and reported impact | Validation and aggregation | Text interpretation |
| Issue tags and actionability | Validation and aggregation | Text interpretation |
| Score–sentiment alignment | Calculates and flags mismatches | Supplies sentiment labels |
| Evidence traceability | Verifies excerpts and record mappings | Supplies candidate evidence |
| Stakeholder findings | Screens evidence and calculates supporting metrics | Optional constrained synthesis |

This division keeps numerical results reproducible while using AI where contextual interpretation adds value.

## Repository structure

| Path | Purpose |
|---|---|
| `pipeline.py` | Main CLI for ingestion, cleaning, merchant matching, metrics, EDA and exports |
| `ai_enrichment.py` | AI input preparation, redaction, approval, classification, caching and synthesis |
| `reports.py` | Generates the dashboard, PowerPoint and EDA HTML report |
| `validate.py` | Offline validation and contract checks |
| `run_all.py` | Orchestrates the offline pipeline |
| `Lightspeed_Feedback_Intelligence.ipynb` | Analytical notebook |
| `execute_notebook.py` | Executes the notebook programmatically |
| `data/` | Synthetic source exports |
| `outputs/` | Deterministic analytical outputs and EDA report |
| `outputs_v4_full/` | Aggregate outputs from the completed full-dataset AI run |
| `private_ai_v4/` | AI queue, approval record and classification cache |
| `dashboard.html` | Generated interactive dashboard for reference |
| `Lightspeed_Final_Presentation.pptx` | Final presentation of findings and recommendations |
| `Lightspeed_Feedback_Insights.pptx` | Generated slide deck for reference |
| `streamlit_app.py`, `app_pages/`, `app_data.py` | Interactive Streamlit app: dashboard and the full EDA report |
| `tests_app.py` | Smoke test that both app pages render |

The repository also contains the dependency files and configuration needed to reproduce the offline workflow.

## Data and scope

All source data supplied for this assessment is synthetic. The repository includes the source exports and the AI cache to make the assessment results reproducible.

The pipeline distinguishes between aggregate analytical outputs and event-level audit data. In a production environment, raw feedback, identifiers, event-level audit files and AI caches would require access-controlled storage and appropriate retention policies. External AI processing would require approved data-handling arrangements and review of the information being transmitted.

The default shareable event exports exclude original feedback text, source record IDs, original merchant IDs and exact original timestamps. Optional event-level audit exports are written separately.

## Running the project

### Requirements

- Python 3.12
- Git (or download the repository as a ZIP)
- Dependencies listed in `requirements-lock.txt`

### Installation

Clone the repository and enter the project directory:

```bash
git clone https://github.com/recaptchajenn-web/lightspeed-feedback-intelligence.git
cd lightspeed-feedback-intelligence
```

Create and activate a virtual environment.

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

Install the dependencies:

```bash
python -m pip install -r requirements-lock.txt
```

### Execute the offline workflow

```bash
python run_all.py
```

The orchestrator runs the offline validation, deterministic processing, AI-cache replay, report generation and notebook execution. It does not make live AI API calls.

Individual components can also be run separately:

| Command | Purpose |
|---|---|
| `python validate.py` | Runs offline contract and data validation checks |
| `python pipeline.py --eda` | Cleans and consolidates the sources and generates deterministic metrics and EDA outputs |
| `python pipeline.py --ai-directory private_ai_v4 --out replay_v4` | Reconstructs AI analytical outputs from the saved cache without API calls |
| `python reports.py --metrics outputs_v4_full` | Generates the dashboard and presentation from the full AI results |
| `python execute_notebook.py` | Executes the analytical notebook |

### Interactive app

**Live app: [lightspeed-feedback-intelligence.streamlit.app](https://lightspeed-feedback-intelligence.streamlit.app/)**

`streamlit_app.py` is a two-page Streamlit app that reads the committed results. It makes no API calls and recalculates nothing.

- **Dashboard:** channel filter, KPIs, monthly volume, AI themes and sentiment, AI coverage, stakeholder actions, app-rating trend, channel scorecards, support categories, merchant linkage and eCommerce sync by cohort (from `outputs_v4_full/`).
- **EDA report:** the full 12-section `outputs/EDA_Full_Report.html` with all tables and charts.

```bash
streamlit run streamlit_app.py
```

`python tests_app.py` checks that both pages render; GitHub Actions runs it on every push.

### Optional live AI processing

Live AI processing is separate from the offline workflow. It requires the optional provider dependencies, an API key and billable API requests.

The AI workflow uses an explicit preparation and approval process before transmitting redacted inputs. The saved cache supports reproducibility and avoids repeating completed requests unnecessarily.

## Data preparation and quality

The three source exports contain:

| Source | Events |
|---|---:|
| Support tickets | 2,400 |
| Customer surveys | 1,600 |
| App Store reviews | 1,000 |
| **Total** | **5,000** |

The pipeline maps source-specific fields into a common event structure while retaining relevant channel-specific attributes.

### Key data-quality decisions

| Data issue | Treatment |
|---|---|
| Different date formats | Parsed using explicit source-aware rules; dates are validated before aggregation. |
| Missing survey comments | Valid numeric scores are retained for satisfaction analysis. |
| Duplicate tickets | Source flags and deterministic matching rules are used to identify potential duplicates. Original events remain available for intake reporting. |
| Automated responses | Automation flags, resolution information and recognized auto-reply headers are used to identify automated tickets. |
| Missing merchant IDs | Events remain in source-level analysis but are not assigned an unsupported merchant identity. |
| Mixed score scales | Original NPS, CSAT and app-rating scales are retained and analyzed separately. |
| Small subgroups | Low-volume segments are identified as descriptive rather than treated as strong prioritization evidence. |
| Support priority | Treated as source metadata because its distribution varies substantially by intake route. |

Ticket categories, platforms, versions, survey areas, intake routes and plan or cohort fields remain distinct rather than being forced into a single shared classification.

### Analytical dataset

The analytical dataset is created from the consolidated event table. It removes identified duplicate tickets, automated tickets and non-substantive messages while retaining substantive feedback across positive, negative and mixed sentiment.

| Exclusion | Rows |
|---|---:|
| Duplicate records and tickets flagged as duplicate | 168 |
| Additional automated tickets | 120 |
| Blank, punctuation-only or acknowledgement-only messages | 124 |

Five automated tickets overlap with the duplicate exclusions. The resulting analytical population contains **4,588 events**:

- 2,112 support tickets
- 1,476 surveys
- 1,000 App Store reviews

The 124 surveys without comments remain available for their original score-based analysis.

## Exploratory data analysis

The deterministic EDA examines the source data and analytical population before relying on AI-generated interpretations.

It includes:

- Source-level row counts and schema profiling.
- Missing values and data-quality checks.
- Category and attribute distributions.
- Feedback volume over time.
- Score distributions and satisfaction metrics.
- Duplicate and automated-response analysis.
- Merchant-linkage comparisons.
- Relevant segment and cohort comparisons.
- Exploratory statistical tests, with their populations and assumptions identified.

The full HTML report is available at:

`outputs/EDA_Full_Report.html`

The pipeline can also export selected EDA results in JSON format for subsequent analytical use.

### Satisfaction measures

The original score scales are preserved:

- NPS: 0–10
- CSAT: 1–5
- App Store ratings: 1–5

A standardized 0–100 score is used for selected cross-source diagnostic comparisons. It does not replace the original KPIs or imply that the instruments measure exactly the same construct.

For the supplied files, the pooled standardized satisfaction calculation is **67.65/100**, with a median of **75/100**, across 2,600 validated scored responses. The population includes valid survey scores with blank comments.

NPS, CSAT and app-rating measures are reported separately using their original definitions.

## Merchant linkage

Merchant identifiers are not assumed to represent a common identity across sources without testing.

The pipeline normalizes identifier formatting and compares alternative matching scenarios. These include provisional LS/POS grouping, keeping LS and POS identifiers separate, and five-digit candidate grouping.

| Matching scenario | Grouped events | Observed groups | Multiple channels | All three channels |
|---|---:|---:|---:|---:|
| Provisional LS/POS grouping | 4,642 | 1,730 | 709 (41.0%) | 170 |
| LS/POS kept separate | 4,642 | 2,012 | 603 (30.0%) | 106 |
| Five-digit candidate keys | 4,818 | 647 | 611 (94.4%) | 405 |

The approved review output uses the five-digit candidate rule. It preserves original identifiers and numeric cores while creating provisional grouping keys.

These are analytical candidates, not confirmed account identities. The results demonstrate that cross-channel overlap is sensitive to the matching rule. Identifier namespaces and account-versus-store granularity should be confirmed with the merchant-data owner before using candidate groups for account-level decisions or outreach.

## GenAI enrichment

The GenAI component interprets eligible feedback text and returns structured classifications. Python remains responsible for screening, aggregation, score comparisons, grouping, severity rules and evidence checks.

### Classification dimensions

The model classifies:

- Primary theme and short subthemes.
- Explicit issue tags.
- Sentiment, including mixed and unclear cases.
- Reported impact.
- Actionability.
- Evidence type, supported by an exact excerpt.
- Emotion cues and intensity as separate interpretive signals.

The taxonomy includes themes such as checkout, payments, hardware, inventory, reporting, billing, support and ecommerce. Synchronization-related tags distinguish stock, variant, catalog, order and unspecified synchronization issues.

Severity is mapped through explicit rules. For example, a clearly blocked operation is treated differently from inconvenience or an issue for which the text does not provide enough information.

### AI input population

Of 4,876 rows containing text, 4,588 pass analytical screening.

Python redacts and groups exact repeated text separately within each source, resulting in 688 distinct source–comment inputs:

| Source | Distinct inputs |
|---|---:|
| Support | 409 |
| Surveys | 73 |
| App Store reviews | 206 |
| **Total** | **688** |

Validated classifications map back to their eligible original events and metadata. API failures and validation failures remain visible rather than being silently treated as successful classifications.

### Reliability and governance controls

| Control | Implementation |
|---|---|
| Input screening | Deterministic exclusions are applied before AI preparation. |
| Redaction | Text is redacted before transmission; payloads are reviewed before approval. |
| Explicit approval | The prepared queue requires approval for the selected model before requests are sent. |
| Structured output | Responses are checked against the expected schema and permitted classification values. |
| Evidence validation | Returned excerpts are checked against the authorized input and mapped to the corresponding source events. |
| Cache and reproducibility | Cache keys incorporate redacted input, source, prompt/schema version and model. |
| Error handling | API and validation failures remain visible; checkpoints and controlled retries support recovery. |
| Human review | A stratified review sample is available to assess classification quality across sources and available language hints. |
| Denominators | Event counts and distinct source–comment input counts are retained to distinguish repeated feedback from distinct wording. |
| Score alignment | Text sentiment is compared with native-scale score bands; mismatches are treated as investigation signals. |
| Evidence traceability | Stakeholder action candidates retain links to supporting events and excerpts in the private audit outputs. |

The AI classification is not treated as proof of a technical failure or operational root cause. Customer-reported experiences, model interpretations, quantitative observations and proposed explanations are kept distinct.

### Completed full-dataset run

The completed v4 run used the `feedback-v4` prompt and the pinned model `gpt-5.4-mini-2026-03-17`.

| Measure | Result |
|---|---:|
| Eligible events | 4,588 |
| Events with validated labels | 4,559 |
| Validation failures | 29 |
| Abstentions | 0 |

Coverage by source:

| Source | Validated labels | Eligible events |
|---|---:|---:|
| Support | 2,110 | 2,112 |
| Surveys | 1,470 | 1,476 |
| App Store reviews | 979 | 1,000 |

**Validation status:** Automated structure and evidence checks passed for 4,559 of 4,588 eligible events (99.4% coverage). During a small live LLM pilot, a sample of labels was reviewed by hand. The v4 prompt was revised to require a reported stoppage before assigning **Blocked operations**, then retested on eight targeted inputs. Seven outputs passed automated validation, and six of those seven agreed with the human impact labels. Accuracy across the full dataset remains unmeasured.

## Additional analytical views

The enriched dataset supports several analyses beyond basic sentiment and theme counts.

- **Theme and sentiment trends:** Monthly comparisons use within-source shares and identify potentially emerging or increasing themes, subject to minimum coverage and volume requirements.
- **Score–sentiment alignment:** Flags high scores paired with negative sentiment and low scores paired with positive sentiment. These mismatches can reveal nuances that aggregate satisfaction scores may miss.
- **Satisfaction by theme:** Compares native-scale scores within the same source and instrument, with sample-size requirements and exploratory statistical tests.
- **Recurring merchant issues:** Identifies repeated feedback within provisional merchant groups while distinguishing events, distinct inputs and repeated wording.
- **New issue candidates:** Surfaces recurring subthemes that fall outside the existing taxonomy for further review.
- **Evidence grades:** Separates verified quantitative findings from customer-reported experiences, perceptions, suspected causes and unclear evidence.
- **Stakeholder action candidates:** Screens specific adverse experiences and provides supporting evidence and suggested verification steps.

Combined trends can be affected by changes in channel mix. Merchant-level comparisons are also dependent on the provisional matching assumptions.

## Findings and investigation priorities

The analysis identifies several areas that merit further investigation. These are evidence-backed priorities, not confirmed product defects or root causes.

### 1. Investigate iOS checkout and release reliability

The share of 1–2-star reviews increased from 29.8% in September to 46.1% in November. For iOS reviews, the proportion increased from 26.2% to 47.4%. November iOS reviews were associated with version 6.4.2.

**Suggested investigation:** Compare checkout completion, crashes, latency and active-device exposure by release and rollout cohort. The observed timing and version mix do not independently establish causation.

### 2. Track payment friction independently of ticket priority

Payments & Settlements tickets increased from 51 in September to 71 in November. Payment-related keyword mentions also increased. These are separate signals: coded ticket categories describe operational metadata, while text mentions can include both positive and negative experiences.

**Suggested investigation:** Reconcile customer-reported payment problems with authorization failures, payout records, time to recovery and verified merchant downtime.

### 3. Investigate ecommerce synchronization and migration cohorts

The explicit synchronization analysis identified 65 matching tickets. September migration batch 09B accounted for 53 of them, or 81.54%. Excluding flagged duplicate tickets leaves 49 matching tickets in that batch.

A broader variant-SKU analysis also shows a concentration of relevant support cases in batch 09B.

**Suggested investigation:** Reconcile variant IDs and stock updates against migration logs, incident records and merchant exposure before attributing the pattern to a migration issue or changing platform architecture.

### 4. Review hardware support and priority routing

Hardware was the largest support-ticket category, with 657 of 2,400 tickets. Coded priority distributions varied considerably by category and intake route.

**Suggested investigation:** Review hardware self-service opportunities, ticket category mix and the rules used to assign priority across support channels.

### 5. Maintain channel-specific satisfaction baselines

The source-specific measures are:

| Measure | Result |
|---|---:|
| NPS | +22.53 (839 responses) |
| CSAT 4–5 share | 73.59% (761 responses) |
| App Store ratings 4–5 share | 53.6% (1,000 reviews) |

These instruments measure different aspects of customer experience and should not be interpreted as interchangeable KPIs. Feedback respondents also do not necessarily represent the entire merchant population.

## Limitations and interpretation

The following limitations should be considered when using the results:

- The dataset is synthetic and covers a limited three-month period.
- Feedback volume represents submitted feedback, not the full customer or merchant population.
- Merchant groups are provisional until an official cross-source identifier mapping is confirmed.
- Product, platform, version and migration-cohort associations do not establish causality.
- Small subgroups are descriptive and should not be overinterpreted.
- Language hints based on available metadata or lexical indicators are approximate.
- GenAI labels are model interpretations and require human quality review.
- Root-cause, incident-rate, churn, revenue-impact and regulatory conclusions require additional operational or business data not supplied in this assessment.

The pipeline is structured to accommodate additional feedback sources through source readers and field mappings. New scored sources require their score type and scale to be defined and validated. Existing channel-specific metrics remain scoped to their relevant fields.

## Reproducibility

The committed v4 AI cache allows the full-dataset AI aggregates to be reconstructed without an API key:

```bash
python pipeline.py --ai-directory private_ai_v4 --out replay_v4
```

The replay uses saved classifications and does not make external API calls. It writes to a separate output directory so the committed usage history is not overwritten.

The offline workflow can also be validated through the repository's automated checks and GitHub Actions workflow.
