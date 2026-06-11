# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run the server (port 8001 to avoid clashing with the patent-search-app on 8000)
uvicorn server:app --host 0.0.0.0 --port 8001

# Quick smoke test (~3–5 s, drafter only)
curl -X POST http://localhost:8001/generate-summary \
  -H "Content-Type: application/json" \
  -d '{"idea": "a smart umbrella that opens automatically when it detects rain", "test_mode": true}'

# Full pipeline (~10–15 s)
curl -X POST http://localhost:8001/generate-summary \
  -H "Content-Type: application/json" \
  -d '{"idea": "a smart umbrella that opens automatically when it detects rain"}'

# Run all test ideas directly (bypasses server)
python summary_generator.py

# Run specific test ideas by index
python summary_generator.py 0 3 5
```

## Required environment variables

```bash
export COHERE_API_KEY="..."
```

No SerpAPI key is needed — this service does not call any external search.

## Architecture

**`server.py`** — Thin FastAPI layer. Single endpoint `POST /generate-summary` that takes `{idea, test_mode}` and returns `{summary}`. Empty `idea` returns 400. Delegates to `summary_generator.py`.

**`summary_generator.py`** — All generation logic. Entry point is `generate_summary(idea, test_mode=False)`. Three-agent sequential pipeline using Cohere `command-r-08-2024`:

1. **Drafter** (`draft_summary`) — Rewrites the free-form idea as a formal "Summary of the Invention" section (200–400 words, third-person prose, granted-patent phrasing). Temperature 0.5.
2. **Critic** (`critique_draft`) — Plays the role of a reviewing patent attorney; returns a bulleted list of concrete issues with the draft (informal language, vague detail, scope drift, weak novelty statement, etc.). Temperature 0.3. If the critic determines the draft is acceptable, it returns the literal token `NO ISSUES` and the refiner is skipped.
3. **Refiner** (`refine_summary`) — Given (idea, draft, critique), produces the final revised summary. Temperature 0.3.

In `test_mode`, only the drafter runs; the critic and refiner are skipped. Used for fast pipeline-correctness checks during development — quality of the output is not meaningful.

**`test_ideas.py`** — Static list of 10 example invention ideas across domains (consumer/IoT, hardware, energy, software, medical, mobility). Used by `summary_generator.py __main__` for batch evaluation.

## Key design decisions

- **Sequential pipeline, no loop** — one critic pass, then refiner. A reviewer-loop architecture (regenerate until accepted) was considered but rejected: triples cost in the worst case for marginal quality gains given that `command-r-08-2024` already produces a usable draft on the first pass.
- **`NO ISSUES` short-circuit** — when the critic finds nothing actionable, the draft is returned directly. Saves one LLM call per request without changing output quality.
- **No `cohere.Client` reuse across requests** — each `generate_summary` call constructs a fresh client, matching the patent-search-app pattern. The Cohere SDK handles connection pooling internally.
- **Same Cohere key as the search service** — the two services share `COHERE_API_KEY`. No new credential is required to run both.
- **`test_mode` semantics** — mirrors the `test_mode` flag in `patent-search-app`. "Fast path that skips the expensive stages," not "return mock data."

## Latency

- Drafter: ~3–5 s
- Critic: ~3–5 s
- Refiner: ~3–5 s
- **Full pipeline: ~10–15 s end-to-end.** Test mode: ~3–5 s.

No external HTTP beyond Cohere, so this service is much faster than `patent-search-app` (which spends ~28 s scraping Google Patents).

## Relationship to patent-search-app

The two services are independent. The intended workflow is:

1. User has a rough idea → this service → formal summary string.
2. That summary string → `patent-search-app`'s `summary` field → top 10 similar existing patents.

Nothing is shared via import; they are deployed as separate processes on different ports (this service on 8001, the search service on 8000).

## Known issues

- **Marketing language slips through** — `command-r-08-2024` produces patent-shaped prose but often emits promotional adjectives ("groundbreaking", "revolutionizes", "unprecedented") despite both the drafter and critic prompts explicitly forbidding them. The critic does not always flag these and the refiner does not always remove them. First observed on the hardware test (idea index 2, 2026-06-10). Possible mitigations, in increasing cost: (a) tighten the critic to call out specific banned phrases by name; (b) swap the refiner to `command-r-plus`; (c) move the whole pipeline to Anthropic Claude.
- **Fabricated implementation specifics** — when the input idea is brief, the drafter sometimes invents concrete components ("a series of interconnected gears and bearings", "a push-button actuator") not present in the user's input. The drafter prompt explicitly instructs against this; same root cause as above.
- **Observed full-pipeline latency** — first hardware test ran at **20.8 s**, slightly over the 10–15 s estimate in the Latency section. Cohere `chat` latency is variable; the realistic upper bound is closer to ~20 s.

## Operational gotchas

- **`uvicorn` and `COHERE_API_KEY`** — `uvicorn` inherits the environment of the shell that launches it. `COHERE_API_KEY` must be exported in that same terminal (or passed inline as `COHERE_API_KEY=... uvicorn ...`); otherwise `os.environ["COHERE_API_KEY"]` raises `KeyError` on the first request and every request returns HTTP 500. The traceback shows up only in the uvicorn terminal, not in the curl response, so it is easy to misdiagnose.
- **Port 8001 is deliberate** — picked so this service runs alongside `patent-search-app` (port 8000). If you change it, also update README Step 5 and Step 8.

## Discussion log

### Session 2026-06-10 — Service built from scratch

#### Scope clarified up front
Four `AskUserQuestion` options confirmed before any code was written:
- **Output:** just `summary` string (not full patent JSON, not summary+claims).
- **Multi-agent pattern:** Drafter → Critic → Refiner, sequential, one feedback pass (not a regenerate-until-accepted loop, not section specialists in parallel).
- **LLM:** Cohere `command-r-08-2024` for all three agents, reusing the existing `COHERE_API_KEY` from `patent-search-app`.
- **Integration:** standalone — caller chains the output into `patent-search-app` themselves.

#### Implementation
File layout mirrors `patent-search-app` exactly: `server.py` (thin FastAPI) + `summary_generator.py` (single-file core) + `test_ideas.py` (batch helper) + `CLAUDE.md` / `README.md`. Server on port 8001 to coexist with the search service.

Drafter prompt is a "Summary of the Invention" template instructing the model to cover field → problem → invention → novel features → implementation, in third-person prose, 200–400 words, no headings, no claim-style language. Critic prompt asks for actionable bullet points and supports a `NO ISSUES` short-circuit. Refiner gets `(idea, draft, critique)` and produces the final text.

#### First hardware test — quality findings
Idea index 2 ("a laptop hinge that lets the screen rotate 360 degrees and locks itself into tablet, tent, and stand modes") through the full pipeline:
- 20.8 s end-to-end (3 sequential Cohere calls).
- Output had correct patent-section structure (field → problem → invention → novelty → implementation).
- **But:** marketing language ("groundbreaking", "revolutionizes", "unprecedented") leaked through despite the drafter prompt explicitly forbidding it. Critic-refiner did not catch all of it.
- **Also:** drafter fabricated specifics not present in the input ("a set of gears and a locking pin") despite the prompt forbidding invention.
- Conclusion: structure is correct, fidelity to negative constraints is limited by the model. Captured in Known issues above.

#### 500 debugging session
First server-side run returned `HTTP 500 Internal Server Error`. Root cause: the user's `export COHERE_API_KEY=...` was pasted into the chat (not via the leading `!`), so it never executed in their shell. Uvicorn was launched without the key, and `os.environ["COHERE_API_KEY"]` raised `KeyError` on the first request. Verified by reproducing the exact request against a fresh uvicorn started with the key inline — it returned 200. Fix: stop uvicorn, export in the same terminal (or pass inline), restart. README Step 5 and Troubleshooting were updated to make this hard to repeat.

#### Repo + push
Initialized git on `master` (matching `patent-search-app`), with `__pycache__/`, virtualenvs, and `.env` ignored. Initial commit `9fd9271` covering 7 files / 446 insertions. Remote added as SSH (matching the sibling), pushed to `git@github.com:snowflake-eng/patent-summary-generation-service.git`.
