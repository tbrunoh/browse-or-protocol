# When Should a Shopping Agent Browse, and When Should It Use a Protocol?

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24917821.svg)](https://doi.org/10.5281/zenodo.24917821)

**Route shopping questions by task. Try Shopify's protocol route for two variant price checks; keep browsing for cheapest item searches, for a single price on a light page, and for returns questions until the replacement policy tool is tested.**

On 300 sampled Shopify stores, 274 of which yielded tasks, Shopify's protocol route answered shopping questions that only read data in 8 to 10 seconds, against 66 to 68 seconds for browsing the accessibility tree, and got 10 to 11 more answers right in every 100. Neither Claude Haiku 5.5 nor GPT-6 Luna met the registered target of halving tokens per correct answer. At list prices, the protocol route cost nearly four times as much per correct answer on Claude Haiku 5.5, about 3.2 cents against 0.8 cents for browsing; on GPT-6 Luna neither route was clearly cheaper in dollars. The typical protocol run used fewer tokens; a long tail of expensive runs erased that saving.

A light page here is a store home page whose accessibility tree holds fewer than about 5,100 tokens, a fitted token threshold for one named price lookup on Claude Haiku 5.5; it is not a cutoff for both models and not a dollar threshold. Shopify's protocol route offered each store's tools that only read data from `/api/ucp/mcp` (`search_catalog`, `lookup_catalog`, `get_product`, `ask_business`) plus `search_shop_policies_and_faqs` from `/api/mcp`, which Shopify maintains until 15 January 2027. The study's agent profile did not enable `ask_business`, so returns answers most likely came from `search_shop_policies_and_faqs`; the logs did not record which tool was called, and the returns saving has not been tested on its replacement. That is why the report keeps browsing for returns for now.

Original research by [Tom Bruno](https://tbrunoh.github.io/), 6 December 2026. Read the report: [paper/Shopping-Agent-Browse-or-Protocol.pdf](paper/Shopping-Agent-Browse-or-Protocol.pdf) or the [web version](https://tbrunoh.github.io/browse-or-protocol/). Preregistered on the Open Science Framework as *What a Web Page Costs an AI Agent to Read, and Whether a Protocol Pays Back*: [osf.io/3hnbe](https://osf.io/3hnbe), with the registration in [registration/](registration/).

Version 1.0.5 (13 December 2026) is a correction. No registered result or verdict changed. The decision on returns is reversed: keep browsing for returns until the replacement policy tool is tested, because the saving most likely came from a retiring tool and the logs did not record which tool was called. The measured route is named Shopify's protocol route, since it bundled the Universal Commerce Protocol tools with the older Storefront policies tool. The findings are reordered and the estimator study has its own section. What version 1.0.4 called markup is named as served HTML tokens outside extracted visible text, and the Holm figures as bootstrap failure fractions (`code/store-study/h6p.py` now takes the task as an argument, so the returns figure of 0.89 can be reproduced with `t2`). Wording is narrowed to what was measured: 300 stores sampled and 274 yielding tasks, a 5,100 token threshold fitted on Claude Haiku 5.5 for one named price lookup, and 38% to 53% of browsing tokens on two variant price checks. The estimator errors are given as measured, 6.4% and 21.5%. The four median token counts are true medians (27,235.5, printed as 27,236, against 39,753 on Claude Haiku 5.5 and 15,145 against 23,706 on GPT-6 Luna); version 1.0.4 printed the upper of the two middle runs, and `code/store-study/report_stats.py` and `data/store-study/report_stats.json` are corrected to match. The timing of the grader update comes from the registration record and the run log. The spend is split into what the released logs record ($153.67) and what the spend ledger recorded ($157.77).

## Findings

| | Result |
|---|---|
| Tokens per correct answer, protocol over browsing (registered test H5) | Claude Haiku 5.5: 1.16 (95% interval 0.98 to 1.38), 233 stores. GPT-6 Luna: 1.14 (0.95 to 1.35), 251 stores. Target of at most 0.5 not met |
| By task, protocol over browsing | Returns policy 0.35 and 0.28; two variant price sum 0.38 and 0.53; single named price 1.06 and 0.98; cheapest in stock item 1.91 and 2.82 |
| Speed and accuracy | Median run 7.6 and 9.8 seconds through the protocol against 66 and 68 for browsing; 76% against 66% correct on Claude Haiku 5.5 and 82% against 71% on GPT-6 Luna, on 751 gradable first run tasks per model |
| Dollars per correct answer, Claude Haiku 5.5 | $0.032 against $0.008, 3.88 times (2.64 to 5.71); 183 of 898 first protocol runs crossed the 100,000-token price band |
| Single price lookup (H6) | On Claude Haiku 5.5, browsing is cheaper on home pages lighter than a fitted threshold of 5,146 accessibility tree tokens (3,986 to 6,585); on the returns question the protocol was cheaper at every observed page weight, so H6 fails as registered |
| Estimator from public crawl fields | Served HTML within a median 6.4% against 17.3% for characters divided by four; accessibility tree within 21.5% without a browser (H2); 1.4 and 0.3 points lost moving between African and other pages (H3) |
| What accounts for served HTML tokens outside extracted visible text (H4) | In the fitted model, platform 30.3% of the variation, country 1.5%, declared language 3.1%; ratio 6.6 (4.8 to 9.2) |
| Regional projection (H7) | A protocol would halve an agent's tokens on a price lookup for 7.8% of African shop home pages and 5.9% of others, a gap of 1.9 points against the registered 10 |

Registered hypotheses after the Holm correction: H2, H3 and H4 pass; H1, H5, H6 and H7 fail; the frontier check (27 of 36 pairs against a line of 80%) does not hold. Every change from the registration is listed in the report under Deviations and limitations.

## Layout

| Folder | What |
|---|---|
| `paper/` | The report as a PDF |
| `registration/` | The registration filed at osf.io/3hnbe and its dated updates of 6 and 7 December 2026 |
| `code/store-study/` | Store sampling and prescreen (`sample_stores.py`, `prescreen.py`, `make_plan.py`), task building (`tasks.py`), the two routes and the agent loop (`routes.py`, `run.py`, `models.py`, `wba.py` for Web Bot Auth signing, `keydir/` for the public key directory), grading (`grade_v2.py`, `grade_t2.py`) and analysis (`analyze_main.py`, `h6p.py`, `region.py`, `report_stats.py`) |
| `code/estimator/` | BigQuery steps on the HTTP Archive and Chrome UX Report (`est_sql.py`), Cloud Run jobs that count tokens (`tokenize/`), render pages (`render/`) and extract page questions (`keys/`), the fit and hypothesis tests (`est_fit.py`, `h4.R`), the H7 threshold (`h7_threshold.py`) and the page questions (`questions/`) |
| `data/store-study/` | Every run (`main.jsonl`: tokens and cost per request, answer, outcome, grade), store plan with page weight (`main_plan.json`), tasks and ground truth (`main_tasks.jsonl`), checks after each run (`main_verify.jsonl`), returns grades from two graders (`t2_grades.jsonl`, no policy text), the pilot, and the confirmatory results (`main_results.json`, `report_stats.json`) |
| `data/estimator/` | Labelled pages with crawl features and exact token counts (`pages_set_a_africa_*of3.parquet`, `pages_set_b_global_*of2.parquet`), out of fold predictions (`oof_*.parquet`), estimates for scored shop home pages (`shop_roots_scored_*of2.parquet`), page questions and answers (`qa_*.jsonl`), tokenizer calibration, and the results for H1 to H4 and H7 (`fit_results.json`, `h4_results.json`, `h7_results.json`, `h7_t2.json`) |

Page text is not included; it belongs to the sites and stores. Store and page URLs, token counts, agent answers, grades and code are. Email addresses in agent answers and grader notes are replaced with `[email]`. The three largest tables are split into numbered parts by row; read each set as one table with `pd.concat(pd.read_parquet(f) for f in sorted(glob.glob("data/estimator/pages_set_a_africa_*.parquet")))`.

## Reproduce

The store study needs a Google Cloud project, API access to the models and a Web Bot Auth key: `code/store-study/gen_key.py` creates the Ed25519 key in Secret Manager, `keydir/` serves its public half, and `setup.sh` installs the browser. Keys are read from Secret Manager at run time and are not part of this repository. Set `GCP_PROJECT` (and `RUN_SA`, the service account for Cloud Run and Cloud Build) before running anything. The estimator runs in BigQuery and Cloud Run: run the steps in `code/estimator/est_sql.py` in order, each with a cap on bytes billed, then `deploy.sh` for the three Cloud Run jobs, `est_load.py`, and `est_fit.py data | fit | h4data | score | h7`, with `h4.R` for the mixed model. Run the estimator steps from a working folder that holds the `data/estimator` files, `data/store-study/h7_threshold.json`, and the merged score table (concatenate `shop_roots_scored_*.parquet` into `score/shop_roots_scored.parquet`). Model calls in the store study came to $157.77 at list prices on its spend ledger, pilot and returns grading included ($153.67 of it is recorded in the released logs); the estimator cost $2.78 in model calls and about $3.96 in BigQuery.

## Disclosure

This is personal work, not tied to Google. The author is Product and Ecosystem Leader, AI Ecosystems at Google, and Google makes products the study measures or compares: Gemini models, Chrome, and the Universal Commerce Protocol, which Google developed with Shopify. The study uses no internal or confidential Google data and no Google funding. Model and cloud costs are paid by the author's company, Korext. Shopify's bots team was told about the study before the main run.

## Licence and citation

Code: Apache License 2.0 (`LICENSE`). Report, figures and data: CC BY 4.0 (`LICENSE-CONTENT.md`). Archived on Zenodo with DOI [10.5281/zenodo.24917821](https://doi.org/10.5281/zenodo.24917821) (all versions; version 1.0.0 is [10.5281/zenodo.24917822](https://doi.org/10.5281/zenodo.24917822)). Cite with `CITATION.cff`, or as: Tom Bruno (2026). When Should a Shopping Agent Browse, and When Should It Use a Protocol? Zenodo. https://doi.org/10.5281/zenodo.24917821
