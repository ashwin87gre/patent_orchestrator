# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run the server
uvicorn server:app --host 0.0.0.0 --port 8000

# Quick smoke test (~3s, minimal API quota)
curl -X POST http://localhost:8000/search \
  -H "Content-Type: application/json" \
  -d '{"summary": "neural network accelerator chip for edge inference", "test_mode": true}'

# Full search (~30s)
curl -X POST http://localhost:8000/search \
  -H "Content-Type: application/json" \
  -d '{"summary": "neural network accelerator chip for edge inference"}'

# Run all test queries directly (bypasses server)
python patent_search.py

# Run specific test queries by index
python patent_search.py 0 3 5
```

## Required environment variables

```bash
export COHERE_API_KEY="..."
export SERPAPI_KEY="..."
```

## Architecture

**`server.py`** — Thin FastAPI layer. Accepts a structured patent JSON body (`title`, `background`, `summary`, `detailed_description`, `claims`, `test_mode`). Only `summary` is required and drives the search; `claims` drives the optional claim-matching phase. Delegates everything to `patent_search.py`.

**`patent_search.py`** — All search logic. Entry point is `search_patents(query, ...)` which runs a two-pass pipeline:

1. **Query expansion** — Cohere `command-r-08-2024` generates 3 variant phrasings with different terminology. All 4 queries (original + 3) hit SerpAPI independently; results are deduplicated by `publication_number`. In `test_mode`, expansion is skipped.
2. **First-pass rerank** — Cohere `rerank-english-v3.0` scores all candidates using title + snippet, narrows to top 20.
3. **Full-text fetch** — Serial HTTP GETs to `patents.google.com` for top 20; regex-extracts abstract and claims from HTML. This is the latency bottleneck (~28s of the ~31s total). There is a known fragility: old patents (pre-1950s) use different HTML structure so `claims` comes back empty.
4. **Second-pass rerank** — Reranks the 20 using title + abstract + claims; returns top 10.
5. **Claim matching** (optional, when `claims` field is provided) — For each input claim, embeds all input and result claims (`embed-english-v3.0`), builds a cosine similarity matrix, takes top-5 candidates per input claim, then scores each pair with `command-r-08-2024` (temp=0.0). Always runs LLM on top-5 — no cosine threshold gate — to keep cost bounded and avoid threshold tuning.

**`test_queries.py`** — Static list of 12 test queries across domains. Used by `patent_search.py __main__` for batch evaluation.

## Key design decisions

- **Reranking query is always the original** — query variants are only for broadening SerpAPI retrieval, not passed to the reranker. The cross-encoder handles synonyms well; the original phrasing best represents user intent.
- **Two-pass design** — avoids fetching 100 patent pages; first pass with snippets narrows to 20 before the expensive full-text scrape.
- **`test_mode`** — SerpAPI `google_patents` engine rejects `num < 10` with a 400, so the minimum fetch in test mode is 10 (not 5).
- **No threshold on claim matching** — LLM always scores the top-5 embedding candidates per input claim; at most `num_input_claims × 5` LLM calls.

## Known issues

- `fetch_full_text` regex (`class="claims">(.*?)</section>`) only works on modern Google Patents HTML. Old patents return empty `claims`.
- SerpAPI query quality sometimes returns 19th-century patents for queries that should surface modern results. Query expansion parameters may need tuning.

---

## API & service decisions

### Why SerpAPI + Google Patents
- 1st choice Patentsview went down for maintenance; 2nd choice Lens.org requires token approval (too slow for hackathon).
- SerpAPI: instant key, 100 free searches/month, returns title + snippet + direct `patents.google.com` URL.
- Limitation: snippets only — no full abstracts or claims in the search response, hence the two-pass design.

### Why cross-encoder reranking over cosine similarity
Patent abstracts are full of boilerplate legal language ("the present invention relates to", "comprising", "wherein") that dominates bi-encoder vectors, causing unrelated patents to score high on cosine similarity. Cohere `rerank-english-v3.0` processes (query, document) pairs together and attends to fine-grained relevance signals that bi-encoders miss.

### Input schema change (2026-04-12)
The service input was changed from a bare `query` string to a structured patent JSON:

```json
{
  "title": "...",
  "background": "...",
  "summary": "...",
  "detailed_description": "...",
  "claims": "...",
  "test_mode": false
}
```

`summary` takes the role of the old `query` string. All other fields except `claims` are stored but not used in the search pipeline. `claims` drives the claim-matching phase.

---

## Discussion log

### Session 2026-04-12 — Input redesign + claim-level similarity matching

#### New feature: per-claim similarity matching

For each claim in the input patent, finds the top-5 most similar claims across the top-2 search results.

Pipeline (runs after second-pass rerank):
1. `parse_claims()` splits input and result patent claims using regex `r'(?<!\w)(\d+)\.\s'`
2. Two batch embed calls to `embed-english-v3.0`; vectors are L2-normalised
3. Dot product of normalised vectors → `(input_claims × result_claims)` cosine similarity matrix; top-5 per input claim selected
4. `command-r-08-2024` scores each of the 5 pairs 0.0–1.0 (temp=0.0); sorted descending

Design decision — always run LLM on top-5, no cosine threshold gate: a fixed threshold requires tuning and produces inconsistent results. Running LLM on top-5 keeps cost bounded at `num_input_claims × 5` calls max.

#### Test run results (query: "bicycle rim centrifugal debris ejection patent")

`test_mode: true` — returned 1 result ("Voice Appliance", irrelevant). Expected: test_mode only shortlists 1 candidate so result quality is not meaningful. `claim_matches` empty: fetched patent HTML returned no parseable claims.

`test_mode: false` — returned 10 results, all 19th-century bicycle patents (~1890s–1920s). `claim_matches` still empty: old patent pages use different HTML structure, `class="claims"` regex returns nothing.

Identified issues:
1. SerpAPI returning old patents — query expansion or search params may need tuning for modern results.
2. `fetch_full_text` fragility — regex only works on modern Google Patents HTML; pre-20th-century patents cause empty claims and therefore empty `claim_matches`.
