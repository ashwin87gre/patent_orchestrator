# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run the server (port 8002 to avoid clashing with patent-search-app on 8000
# and patent_summary_generation_service on 8001)
uvicorn server:app --host 0.0.0.0 --port 8002

# Quick smoke test (~5-10 s, drafter only)
curl -X POST http://localhost:8002/generate-description \
  -H "Content-Type: application/json" \
  -d '{"summary": "<patent summary text>", "test_mode": true}'

# Full pipeline (~25-40 s)
curl -X POST http://localhost:8002/generate-description \
  -H "Content-Type: application/json" \
  -d '{"summary": "<patent summary text>"}'

# Run all test summaries directly (bypasses server)
python3 description_generator.py

# Run specific test summaries by index
python3 description_generator.py 0 1
```

## Required environment variables

```bash
export COHERE_API_KEY="..."
```

No SerpAPI key is needed - this service does not call any external search.

## Architecture

**`server.py`** - Thin FastAPI layer. Single endpoint `POST /generate-description` that takes `{summary, test_mode}` and returns `{description}`. Empty `summary` returns 400. Delegates to `description_generator.py`.

**`description_generator.py`** - All generation logic. Entry point is `generate_description(summary, test_mode=False)`. Three-agent sequential pipeline using Cohere `command-r-08-2024`:

1. **Drafter** (`draft_description`) - Expands the supplied summary into an 800-1500 word "Detailed Description of the Embodiments" section. Covers field, problem, overview, at least one detailed embodiment, an alternative embodiment, and advantages. Temperature 0.5.
2. **Critic** (`critique_draft`) - Plays the role of a reviewing patent attorney; returns a bulleted list of concrete issues with the draft (marketing language, scope drift beyond the summary, missing structural sections, vague embodiments, length issues, claim-style phrasing). Temperature 0.3. If acceptable, returns the literal token `NO ISSUES` and the refiner is skipped.
3. **Refiner** (`refine_description`) - Given (summary, draft, critique), produces the final revised description. Temperature 0.3.

In `test_mode`, only the drafter runs; the critic and refiner are skipped. Used for fast pipeline-correctness checks during development - quality of the output is not meaningful.

**`test_summaries.py`** - Static list of patent summaries used as inputs for batch evaluation via `description_generator.py __main__`. Index 0 is a real output of `patent_summary_generation_service` for the 360-degree-laptop-hinge idea; indices 1-2 are hand-written.

## Key design decisions

- **Same Drafter -> Critic -> Refiner pattern as `patent_summary_generation_service`** - chosen for consistency across the three services in this hackathon project. A section-specialists-in-parallel design was considered (different agents for Field/Background/Embodiments) but rejected: the output is a single string, the search service consumes it as one field, and the simpler pipeline is enough for the demo.
- **Strict scope-fidelity to the supplied summary** - the drafter prompt forbids introducing features, components, or specifications not present in the summary; the critic prompt explicitly checks for scope drift. This is the single biggest risk for the description stage because the model is asked to *expand* an idea, which makes confabulation easy.
- **Word-count target 800-1500** - explicitly checked by the critic. Real patent descriptions are far longer (5-50 pages) but this is a hackathon demo, and a longer target would multiply cost and latency for every iteration without proportional value.
- **`NO ISSUES` short-circuit** - same pattern as the summary service; saves one LLM call when the critic finds nothing actionable.
- **Same Cohere key (`COHERE_API_KEY`) as the other two services** - no new credential is required to run the full chain.
- **Port 8002** - chosen so all three services can run simultaneously: 8000 (search) + 8001 (summary) + 8002 (description).

## Latency

- Drafter: ~10-20 s (large output: 800-1500 words)
- Critic: ~5-10 s
- Refiner: ~10-20 s
- **Full pipeline: ~25-40 s end-to-end.** Test mode: ~5-10 s.

The full pipeline is slower than the summary service because the drafter and refiner each emit ~5x more tokens.

## Operational gotchas

- **`uvicorn` and `COHERE_API_KEY`** - same trap as the summary service: `uvicorn` inherits the env of the launching shell. `COHERE_API_KEY` must be exported in that same terminal (or passed inline as `COHERE_API_KEY=... uvicorn ...`); otherwise `os.environ["COHERE_API_KEY"]` raises `KeyError` and every request returns HTTP 500. The traceback only appears in the uvicorn terminal.
- **Port 8002 is deliberate** - so all three services coexist (8000 search, 8001 summary, 8002 description). If you change it, also update README Step 5 and Step 8.

## Relationship to the other services

This service is the third in a three-step pipeline. The intended workflow is:

1. **`patent_summary_generation_service`** (port 8001) takes a free-form invention idea and returns a formal `summary`.
2. **This service** (port 8002) takes that `summary` and returns a `description` (the "Detailed Description of the Embodiments" section).
3. **`patent-search-app`** (port 8000) takes a structured patent JSON whose `summary` and/or `detailed_description` fields are populated from steps 1 and 2, and returns the top 10 most similar existing patents.

Nothing is shared via import; the three services are deployed as independent processes on different ports.
