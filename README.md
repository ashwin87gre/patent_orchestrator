# Patent Pipeline - Run All 4 Services

This is the **orchestrator** for the four-service patent pipeline: idea -> summary -> description -> claims (with prior-art matches). It contains a single `pipeline.sh` script that starts/stops/checks all four services, plus this README. The services themselves live in sibling directories; each has its own README.

## Expected layout

`pipeline.sh` resolves service paths relative to its own location, so the canonical layout is:

```
orchestrator/                                <- you are here
├── pipeline.sh
├── README.md
├── patent-search-app/                       <- :8000
├── patent_summary_generation_service/       <- :8001
├── patent-description-service/              <- :8002
└── patent_claim_generation_service/         <- :8003
```

If a service lives somewhere else, point at it via `SEARCH_DIR`, `SUMMARY_DIR`, `DESCRIPTION_DIR`, or `CLAIM_DIR` env vars before calling the script.

## The four services

| Service | Port | Subdirectory | Role |
|---|---|---|---|
| `patent-search-app` | `8000` | `./patent-search-app` | Google Patents search + per-claim similarity scoring |
| `patent_summary_generation_service` | `8001` | `./patent_summary_generation_service` | Drafter -> Critic -> Refiner: idea -> formal summary |
| `patent-description-service` | `8002` | `./patent-description-service` | Drafter -> Critic -> Refiner: summary -> detailed description |
| `patent_claim_generation_service` | `8003` | `./patent_claim_generation_service` | Drafter -> Critic -> Refiner: summary + description -> claims, then forwards to `:8000` for prior-art matching |

The four services are independent uvicorn processes. They communicate over HTTP only - the claim service calls the search service internally, and the chain example below stitches the rest together with `curl`.

---

## Prerequisites

1. Python 3.10+ (`python3 --version`).
2. All four service directories present as subdirectories of this `orchestrator/` directory. Override individual paths via `SEARCH_DIR`, `SUMMARY_DIR`, `DESCRIPTION_DIR`, `CLAIM_DIR` env vars if your layout differs.
3. Each service's dependencies installed:
   ```bash
   for d in ./patent-search-app \
            ./patent_summary_generation_service \
            ./patent-description-service \
            ./patent_claim_generation_service; do
     ( cd "$d" && pip install -r requirements.txt )
   done
   ```
4. A **Cohere API key** (free trial works; full pipeline burns ~28 calls/request - see "Cohere trial-key cap" below).
5. A **SerpAPI key** for `patent-search-app` to query Google Patents (free tier available at [serpapi.com](https://serpapi.com)).
4. A **Cohere API key** (free trial works; full pipeline burns ~28 calls/request - see "Cohere trial-key cap" below).
5. A **SerpAPI key** for `patent-search-app` to query Google Patents (free tier available at [serpapi.com](https://serpapi.com)).

---

## Quick start

From this directory (`orchestrator/`):

```bash
export COHERE_API_KEY="your-cohere-key"
export SERPAPI_KEY="your-serpapi-key"

./pipeline.sh start
```

Expected output:

```
Starting search on :8000 (cwd=/home/ssen/patent-search-app)
Starting summary on :8001 (cwd=/home/ssen/patent_summary_generation_service)
Starting description on :8002 (cwd=/home/ssen/patent-description-service)
Starting claims on :8003 (cwd=/home/ssen/patent_claim_generation_service)

  search (:8000) ready
  summary (:8001) ready
  description (:8002) ready
  claims (:8003) ready

All four services running.
  PIDs:    12345 12346 12347 12348
  Logs:    /tmp/patent_pipeline_logs/{search,summary,description,claims}.log
  Status:  ./pipeline.sh status
  Stop:    ./pipeline.sh stop
```

The `start` command:

- Validates `COHERE_API_KEY` and `SERPAPI_KEY` are set.
- Confirms each service directory exists and contains `server.py`.
- Confirms ports 8000-8003 are free.
- Backgrounds each `uvicorn server:app` process, redirecting stdout+stderr to `/tmp/patent_pipeline_logs/<name>.log`.
- Polls each service's `/openapi.json` for up to 30 s to confirm readiness.
- Records PIDs in `/tmp/patent_pipeline.pids` so `stop` can kill them later.

### Verify everything is up

```bash
./pipeline.sh status
```

Probes each service's `/openapi.json` and prints `UP` / `DOWN`.

---

## End-to-end testing

Three increasingly thorough tests, smallest first.

### A. Smoke-test the claim service in isolation (~5-10 s, drafter only)

This hits only `:8003` in `test_mode`, which skips Critic, Refiner, and the upstream `/search` call. Useful to confirm the claim service is wired up before paying for the full pipeline.

```bash
curl -X POST http://localhost:8003/generate-claims \
  -H "Content-Type: application/json" \
  -d '{
    "summary": "A laptop hinge that enables 360-degree rotation of the screen, supporting tablet, tent, and stand modes.",
    "description": "In one embodiment, the hinge comprises interconnected hinges, detents at predetermined angles, and a spring-loaded locking pin.",
    "test_mode": true
  }'
```

Expect: 3-5 seed claims with `"matches": []` for each.

### B. Full claim pipeline against the live search service (~30-90 s, real prior-art matches)

This hits `:8003` in normal mode, which runs Drafter -> Critic -> [Refiner] -> forwards to `:8000` for prior-art search and per-claim similarity scoring.

On a Cohere **trial key** (20 calls/min cap), use `"minimal": true` to keep total Cohere calls per request to ~17-18:

```bash
curl -X POST http://localhost:8003/generate-claims \
  -H "Content-Type: application/json" \
  -d '{
    "summary": "The present invention relates to portable computing devices, specifically a laptop hinge mechanism that enables 360-degree rotation of the screen, allowing the device to be used in tablet, tent, and stand modes through a locking mechanism that engages at predetermined angles.",
    "description": "In one embodiment, the laptop hinge comprises a pair of interconnected hinges and a locking mechanism comprising a series of detents and a spring-loaded locking pin. The detents are positioned at angles corresponding to tablet, tent, and stand modes; when the screen is rotated to one of those angles, the detent engages the pin and the screen is held in place. A push or pull on the pin disengages it, allowing the user to rotate to a different mode.",
    "minimal": true
  }'
```

On a **production Cohere key**, drop `"minimal"` to get the default 3-5 seed claims:

```bash
curl -X POST http://localhost:8003/generate-claims \
  -H "Content-Type: application/json" \
  -d '{
    "summary": "The present invention relates to portable computing devices, specifically a laptop hinge mechanism ...",
    "description": "In one embodiment, the laptop hinge comprises a pair of interconnected hinges ..."
  }'
```

Expected response shape (from `claims` -> `claim_N` -> `text` + `matches`):

```json
{
  "claims": {
    "claim_1": {
      "text": "A laptop hinge mechanism, comprising: ...",
      "matches": [
        { "matching_claim": "...", "score": 0.15, "patent_number": "US20170152990A1" },
        { "matching_claim": "...", "score": 0.15, "patent_number": "US20220137665A1" }
      ]
    },
    "claim_2": { "text": "...", "matches": [ ... ] }
  }
}
```

Real `score` values typically sit in **0.10-0.30** for legally distinct claims in the same domain - they come from an LLM rating the inventive-concept overlap, which is conservative by design.

### C. Full chain across all four services (~60-150 s, idea -> claims with prior-art)

This is the headline demo: a free-form idea string passes through summary, description, and claim services in sequence. Run it from any directory.

```bash
IDEA="a laptop hinge that lets the screen rotate 360 degrees and locks itself into tablet, tent, and stand modes"
export IDEA

# 1. idea -> summary  (calls :8001)
SUMMARY=$(curl -s -X POST http://localhost:8001/generate-summary \
    -H "Content-Type: application/json" \
    -d "$(python3 -c 'import json, os; print(json.dumps({"idea": os.environ["IDEA"]}))')" \
  | python3 -c "import sys, json; print(json.load(sys.stdin)['summary'])")
export SUMMARY
echo "SUMMARY (first 200 chars): ${SUMMARY:0:200}..."

# 2. summary -> description  (calls :8002)
DESCRIPTION=$(curl -s -X POST http://localhost:8002/generate-description \
    -H "Content-Type: application/json" \
    -d "$(python3 -c 'import json, os; print(json.dumps({"summary": os.environ["SUMMARY"]}))')" \
  | python3 -c "import sys, json; print(json.load(sys.stdin)['description'])")
export DESCRIPTION
echo "DESCRIPTION (first 200 chars): ${DESCRIPTION:0:200}..."

# 3. summary + description -> claims + per-claim prior-art  (calls :8003 which calls :8000 internally)
curl -X POST http://localhost:8003/generate-claims \
  -H "Content-Type: application/json" \
  -d "$(python3 -c 'import json, os; print(json.dumps({"summary": os.environ["SUMMARY"], "description": os.environ["DESCRIPTION"], "minimal": True}))')"
```

The `"minimal": True` on step 3 keeps you under the trial-key 20/min cap. Drop it on a production key for 3-5 claims instead of 2.

---

## Logs

Each service's stdout+stderr is redirected to `/tmp/patent_pipeline_logs/<name>.log`:

```bash
tail -f /tmp/patent_pipeline_logs/claims.log         # claim service
tail -f /tmp/patent_pipeline_logs/search.log         # search service (most chatty)
tail -f /tmp/patent_pipeline_logs/summary.log
tail -f /tmp/patent_pipeline_logs/description.log
```

If a request returns 502 from `:8003`, the underlying error is almost always in `search.log`. If a request returns 500 from any service, that service's log has the traceback.

---

## Stopping

```bash
./pipeline.sh stop
```

Kills only the PIDs recorded by `./pipeline.sh start`. If a service was started outside this script, find and kill it manually:

```bash
ss -tlnp | grep -E ':(8000|8001|8002|8003) '
kill <pid>
```

---

## Cohere trial-key cap

The trial Cohere key is limited to **20 API calls per minute** across `chat`, `embed`, and `rerank`. A single full-pipeline call to `:8003` makes:

| Stage | Calls |
|---|---|
| Claim service (drafter + critic + refiner) | 2-3 |
| Search service (query expansion + 2x rerank + 2x embed) | 5 |
| Search service (per-claim LLM scoring: 5 candidates per seed claim) | 5 * N |

With N=4-5 seed claims (default mode), total is **~28-33 calls**, which exceeds the cap and you will see `429 Too Many Requests` in `search.log`. Two fixes:

1. **Use `"minimal": true`** on the claim request - drops N to 2, total to ~17-18 calls. Stays inside the cap.
2. **Upgrade to a production Cohere key** at [dashboard.cohere.com/api-keys](https://dashboard.cohere.com/api-keys) and re-export `COHERE_API_KEY` before `./pipeline.sh start`. Removes the limit.

---

## Troubleshooting

- **`./pipeline.sh start` says `port X is already in use`** - something else holds the port. Either `./pipeline.sh stop` (if it was started by an earlier run of this script) or kill the process manually: `ss -tlnp | grep ":$X "`.
- **A service shows `FAILED to become ready within 30s`** - check `/tmp/patent_pipeline_logs/<name>.log`. The most common cause is a missing or invalid env var in *that* service's required set.
- **`502 Bad Gateway` from the claim service with `could not connect to patent search service`** - the search service did not come up cleanly. Check `search.log` for `KeyError: 'SERPAPI_KEY'` or `KeyError: 'COHERE_API_KEY'`.
- **`502 Bad Gateway` with `cohere ... TooManyRequestsError`** - trial-key rate limit. See "Cohere trial-key cap" above.
- **`cohere.errors.UnauthorizedError` in any log** - `COHERE_API_KEY` is set but invalid. Generate a new one at [dashboard.cohere.com](https://dashboard.cohere.com) and rerun.
- **`./pipeline.sh stop` reports `No PID file`** - the script never recorded any PIDs (either it was never run, or `/tmp/patent_pipeline.pids` was deleted). Find processes manually with the `ss -tlnp` command above.
