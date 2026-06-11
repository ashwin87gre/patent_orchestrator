# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run the server (port 8003 to coexist with patent-search-app on 8000,
# patent_summary_generation_service on 8001, and patent-description-service on 8002)
uvicorn server:app --host 0.0.0.0 --port 8003

# Quick smoke test (~5-10 s, drafter only, no search call)
curl -X POST http://localhost:8003/generate-claims \
  -H "Content-Type: application/json" \
  -d '{"summary": "<patent summary>", "description": "<patent description>", "test_mode": true}'

# Full pipeline (~45-90 s, requires patent-search-app on :8000)
curl -X POST http://localhost:8003/generate-claims \
  -H "Content-Type: application/json" \
  -d '{"summary": "<patent summary>", "description": "<patent description>"}'

# Run all test inputs directly (bypasses server, requires patent-search-app on :8000)
python3 claim_generator.py

# Run specific test inputs by index
python3 claim_generator.py 0 1
```

## Required environment variables

```bash
export COHERE_API_KEY="..."
# Optional: override the default http://localhost:8000/search
export PATENT_SEARCH_URL="http://other-host:8000/search"
```

No `SERPAPI_KEY` is needed in this terminal - it is only required by `patent-search-app`. But that key MUST be set in the terminal that starts the search service or the full pipeline will fail with HTTP 502 when this service forwards a request.

## Architecture

**`server.py`** - Thin FastAPI layer. Single endpoint `POST /generate-claims` that takes `{summary, description, test_mode, minimal}` and returns `{claims: {claim_N: {text, matches}}}`. Empty `summary` or `description` returns 400. If the upstream patent search service is unreachable, returns 502. Delegates to `claim_generator.py`.

**`claim_generator.py`** - All generation and orchestration logic. Entry point is `generate_claims(summary, description, test_mode=False) -> dict`. Three-agent generation pipeline using Cohere `command-r-08-2024`, followed by a single forwarding call to the patent search service:

1. **Drafter** (`draft_claims`) - Expands the supplied summary + description into a numbered claims block with exactly one independent claim and 2-4 dependents (3-5 total). Format is the same `1. ... 2. ...` shape that `patent-search-app/patent_search.py:parse_claims` understands, so the result can be forwarded verbatim. Temperature 0.5.
2. **Critic** (`critique_claims`) - Plays a senior patent attorney; returns a bulleted list of concrete issues (scope drift beyond the inputs, multi-sentence claims, improper dependency, indefinite language, wrong claim count). Temperature 0.3. If acceptable, returns the literal token `NO ISSUES` and the refiner is skipped.
3. **Refiner** (`refine_claims`) - Given (summary, description, draft, critique), produces the final revised claims in the same numbered format. Temperature 0.3.
4. **Search forward** (`search_prior_art`) - `requests.post` to `PATENT_SEARCH_URL` (default `http://localhost:8000/search`) with `{summary, detailed_description, claims}`. Reads the `claim_matches` field from the response. Skipped in `test_mode`.
5. **Output reshape** (`_assemble_output`) - Maps the search service's `ClaimMatch` records into the `{claim_N: {text, matches: [{matching_claim, score, patent_number}]}}` shape the user requested. `patent_number` is parsed from each Google Patents URL by `extract_patent_number` (regex on `/patent/<NUMBER>/`); the search service is not modified.

In `test_mode`, only the drafter runs; the critic, refiner, and search call are all skipped, and every claim's `matches` list is empty. Used for fast pipeline-correctness checks during development - quality of the output and prior-art comparison are not meaningful.

In `minimal` mode (independent of `test_mode`), the drafter target narrows to "1 independent + 1 dependent" (exactly 2 seed claims). Critic, refiner, and the search call still run, so prior-art matches are real - this just reduces total Cohere calls per request from ~28 to ~17-18, which fits inside the 20-call/min Cohere trial-key rate limit. The count phrases in all three prompts (drafter, critic, refiner) are switched via `_count_phrases(minimal)` so the critic enforces the right count and the refiner does not re-introduce extra dependents.

**`test_inputs.py`** - Static list of `(summary, description)` fixtures used as inputs for batch evaluation via `claim_generator.py __main__`. Index 0 is the real summary that `patent_summary_generation_service` produced for the 360-degree-laptop-hinge idea, paired with the description that `patent-description-service` produced for that same summary. Indices 1-2 are hand-written.

## Key design decisions

- **Same Drafter -> Critic -> Refiner pattern as `patent_summary_generation_service` and `patent-description-service`** - chosen for consistency across the four services in this hackathon project.
- **Strict scope-fidelity to summary AND description** - the drafter prompt forbids introducing features, components, or specifications not present in either input; the critic prompt explicitly checks for scope drift. Claims are the most legally consequential section of a patent, so guarding against confabulation is the highest priority.
- **3-5 claims (1 independent + 2-4 dependents)** - the user picked this range deliberately. Real applications have 10-30 claims, but the search step does per-claim similarity scoring against the top-2 retrieved patents, so cost scales linearly with claim count. Three-to-five gives meaningful coverage without bloating latency.
- **Append-only search step** - the search results are NOT fed back into a second-pass refiner that narrows around prior art. The user opted for this for simplicity; a feedback loop is the natural next iteration.
- **`patent_number` parsed in this service, not added to the search service** - keeps the search service unchanged. The regex `[A-Z]{2}\d+[A-Z]?\d?` covers US/EP/WO/JP/etc. Google Patents URLs and falls back to the raw URL if no match.
- **Same Cohere key (`COHERE_API_KEY`) as the other three services** - no new credential is required to run the full chain.
- **Port 8003** - chosen so all four services can run simultaneously: 8000 (search) + 8001 (summary) + 8002 (description) + 8003 (claims).
- **`PATENT_SEARCH_URL` env var with default `http://localhost:8000/search`** - lets the search service be relocated without code changes.
- **`PatentSearchUnavailable` -> 502** - separates transport-level failures (search service down, timed out, 5xx) from generation failures, so the caller knows the claims may have been drafted but prior-art comparison failed.
- **`NO ISSUES` short-circuit** - same pattern as the summary and description services; saves one LLM call when the critic finds nothing actionable.

## Latency

- Drafter: ~5-8 s
- Critic: ~3-5 s
- Refiner: ~5-8 s
- Search forward: ~30-60 s (this is the search service's own pipeline: 4 SerpAPI calls, two Cohere reranks, full-text fetch for ~20 patents, and per-claim LLM scoring)
- **Full pipeline: ~45-90 s end-to-end.** Test mode: ~5-10 s.

## Operational gotchas

- **`uvicorn` and `COHERE_API_KEY`** - same trap as the other services: `uvicorn` inherits the env of the launching shell. `COHERE_API_KEY` must be exported in that same terminal (or passed inline as `COHERE_API_KEY=... uvicorn ...`); otherwise `os.environ["COHERE_API_KEY"]` raises `KeyError` and every request returns HTTP 500.
- **The search service must be running for the full pipeline** - `requests.post` to `localhost:8000/search` will fail if `patent-search-app` is not up. The service surfaces this as HTTP 502 with `"could not connect to patent search service at ..."` - check that `patent-search-app` is running on the expected port.
- **`SERPAPI_KEY` lives in the SEARCH service's terminal, not this one** - this service only needs `COHERE_API_KEY`. But the search service needs both `COHERE_API_KEY` and `SERPAPI_KEY` set in *its* terminal, or it returns 500 and this service surfaces a 502.
- **Port 8003 is deliberate** - so all four services coexist (8000 search, 8001 summary, 8002 description, 8003 claims). If you change it, also update the README and any chained-call examples.
- **Drafter output format must match `parse_claims`** - the drafter is prompted to produce `1. ... 2. ...` numbered claims because that is exactly what the search service's `parse_claims()` regex understands. Changing the prompt to use, e.g., `Claim 1:` will silently break per-claim alignment in the response.

## Relationship to the other services

This service is the fourth in a four-service pipeline. The intended workflow is:

1. **`patent_summary_generation_service`** (port 8001) takes a free-form invention idea and returns a formal `summary`.
2. **`patent-description-service`** (port 8002) takes that `summary` and returns a `description` (the "Detailed Description of the Embodiments" section).
3. **This service** (port 8003) takes that `summary` + `description` and returns `claims` along with per-claim prior-art matches. Internally calls...
4. **`patent-search-app`** (port 8000) - the same service used standalone in step 4-of-the-old-pipeline, now invoked transparently from this service's claim-search step.

Nothing is shared via import; the four services are deployed as independent processes on different ports. Cross-service communication is HTTP only.
