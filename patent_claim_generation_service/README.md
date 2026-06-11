# Patent Claim Generation Service

Takes a formal patent **summary + description** and produces a small set of patent **claims** (1 independent + 2-4 dependents) using a three-agent pipeline (**Drafter -> Critic -> Refiner**) backed by Cohere `command-r-08-2024`. After drafting, it forwards the summary and the generated claims to `patent-search-app` and returns, for each claim, the most semantically similar claims from existing patents along with a similarity score and the patent number.

This is the fourth (final) stage of a four-service pipeline:

```
idea -> [summary svc :8001] -> summary -> [description svc :8002] -> description
     -> [THIS svc :8003] -> claims + per-claim prior-art matches
     -> ([search svc :8000] is called internally by THIS svc)
```

---

## Prerequisites

- Python 3.10 or newer (`python3 --version`)
- A Cohere API key - free at [dashboard.cohere.com](https://dashboard.cohere.com). The same key works for the other three services.
- A running `patent-search-app` on port 8000 (with its own `COHERE_API_KEY` and `SERPAPI_KEY` exported in the terminal that started it). This is required for the full pipeline; it is NOT required for `test_mode`.

---

## Step 1 - Move into the project

```bash
cd /home/ssen/patent_claim_generation_service
```

---

## Step 2 - Install dependencies

```bash
pip install -r requirements.txt
```

Installs `cohere`, `fastapi`, `uvicorn`, `pydantic`, and `requests`.

---

## Step 3 - Export your Cohere API key

```bash
export COHERE_API_KEY="your-cohere-key-here"
```

Verify it is set:

```bash
echo "COHERE_API_KEY length: ${#COHERE_API_KEY}"
```

Optional - point this service at a non-default search service:

```bash
export PATENT_SEARCH_URL="http://other-host:8000/search"
```

---

## Step 4 - Smoke-test the generation pipeline directly (search service must be running)

Index `0` is the real summary + description that the upstream services produced for the 360-degree-laptop-hinge idea. Running the full chain (Drafter -> Critic -> Refiner -> /search) takes ~45-90 s end-to-end.

```bash
python3 claim_generator.py 0
```

Expected: a JSON dump with 3-5 `claim_N` keys, each carrying the claim text and a list of matching prior-art claims with scores and patent numbers.

Run all 3 test inputs:

```bash
python3 claim_generator.py
```

The full list lives in `test_inputs.py`.

---

## Step 5 - Start the HTTP server

> **Important:** `uvicorn` inherits the environment of the shell that launches it. `COHERE_API_KEY` (Step 3) must be exported **in the same terminal** before this command, or every request will return HTTP 500 with `KeyError: 'COHERE_API_KEY'` in the uvicorn terminal.

```bash
# Either: export in this terminal first
export COHERE_API_KEY="your-cohere-key-here"
uvicorn server:app --host 0.0.0.0 --port 8003

# Or: pass it inline so you cannot forget
COHERE_API_KEY="your-cohere-key-here" uvicorn server:app --host 0.0.0.0 --port 8003
```

Port 8003 lets this service run alongside `patent-search-app` (port 8000), `patent_summary_generation_service` (port 8001), and `patent-description-service` (port 8002). You should see:

```
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8003
```

Leave this terminal running and open a second one for the next steps.

---

## How to call the service

Once the server from Step 5 is running, call it with a single HTTP request.

### Endpoint

```
POST http://localhost:8003/generate-claims
Content-Type: application/json
```

### Request body

```json
{
  "summary":     "<formal patent summary, non-empty>",
  "description": "<detailed description of the embodiments, non-empty>",
  "test_mode":   false,
  "minimal":     false
}
```

| Field | Type | Required | Meaning |
|---|---|---|---|
| `summary` | string | yes | The formal "Summary of the Invention". Same field that comes out of `patent_summary_generation_service`. Empty or whitespace-only -> `400`. |
| `description` | string | yes | The "Detailed Description of the Embodiments". Same field that comes out of `patent-description-service`. Empty or whitespace-only -> `400`. |
| `test_mode` | boolean | no (default `false`) | If `true`, runs only the Drafter and skips Critic, Refiner, and the upstream `/search` call. Returns claims with empty `matches`. Use only to verify wiring. |
| `minimal` | boolean | no (default `false`) | If `true`, narrows the drafter target from "1 independent + 2-4 dependents" to "1 independent + 1 dependent" (exactly 2 seed claims). Critic, refiner, and the search call still run, so `matches` are real - this just reduces total Cohere calls per request to ~17-18 so it fits inside the 20-call/min trial-key rate limit. Independent of `test_mode`. |

### Response body

```json
{
  "claims": {
    "claim_1": {
      "text": "<claim body, no leading number>",
      "matches": [
        {
          "matching_claim": "<text of a similar claim from prior art>",
          "score":          0.82,
          "patent_number":  "US10234567B2"
        }
      ]
    },
    "claim_2": { "text": "...", "matches": [ ... ] }
  }
}
```

| Field | Type | Meaning |
|---|---|---|
| `claims` | object | Map of seed-claim key (`claim_1`, `claim_2`, ... in claim-number order) to that claim's text and matches. Always contains every claim the drafter produced (typically 3-5). |
| `claims.<key>.text` | string | The seed claim body, with the leading `"N. "` numbering already stripped. |
| `claims.<key>.matches` | array | Top similar claims from existing patents, sorted by `score` descending. May be empty (the upstream search service computes claim matches against only the top-2 retrieved patents, so some seed claims may have no upstream match). |
| `claims.<key>.matches[].matching_claim` | string | Full text of the similar prior-art claim. |
| `claims.<key>.matches[].score` | number | Similarity score in `[0.0, 1.0]`, scored by an LLM in the upstream search service. Higher means more similar. |
| `claims.<key>.matches[].patent_number` | string | Publication number parsed from the prior-art Google Patents URL (e.g. `US10234567B2`, `EP1234567A1`). Falls back to the raw URL if the URL format is unexpected. |

### Status codes

| Code | When |
|---|---|
| `200` | Success. Body matches the schema above. |
| `400` | `summary` or `description` was empty or whitespace. `detail` says which. |
| `422` | A required field is missing or the JSON is malformed. Pydantic's standard validation error. |
| `500` | Unhandled error from the generation pipeline. Most commonly `KeyError: 'COHERE_API_KEY'` - the server's terminal does not have the key exported. See Troubleshooting. |
| `502` | The upstream `patent-search-app` is unreachable, timed out, or returned an error. Fix the search service and retry; nothing in this service needs to change. |

### Latency

- `test_mode: true` - **~5-10 s** (one Cohere call).
- `minimal: true` - **~30-60 s** (drafter + critic [+ refiner] + search-with-2-claims; ~17-18 total Cohere calls, fits the 20/min trial-key cap).
- Default - **~45-90 s** (Drafter + Critic + optional Refiner + the upstream search pipeline, which itself does query expansion, two reranks, full-text fetches, and per-claim LLM scoring; ~28 total Cohere calls). Set client timeouts accordingly.

### Minimal curl example

```bash
curl -X POST http://localhost:8003/generate-claims \
  -H "Content-Type: application/json" \
  -d '{
        "summary": "<formal patent summary>",
        "description": "<detailed description>"
      }'
```

### Python example

```python
import requests

resp = requests.post(
    "http://localhost:8003/generate-claims",
    json={
        "summary": "<formal patent summary>",
        "description": "<detailed description>",
        # "test_mode": True,  # uncomment for the ~5-10 s wiring test
        # "minimal":   True,  # uncomment to cap total Cohere calls under the 20/min trial limit
    },
    timeout=120,  # full pipeline can take 45-90 s
)
resp.raise_for_status()
data = resp.json()

for key, claim in data["claims"].items():
    print(f"\n{key}: {claim['text']}")
    for match in claim["matches"]:
        print(f"  - {match['score']:.2f}  {match['patent_number']}  {match['matching_claim'][:80]}...")
```

### Curl example with `minimal: true` (recommended on a Cohere trial key)

```bash
curl -X POST http://localhost:8003/generate-claims \
  -H "Content-Type: application/json" \
  -d '{
        "summary": "<formal patent summary>",
        "description": "<detailed description>",
        "minimal": true
      }'
```

This produces 2 real claims (1 independent + 1 dependent) with real prior-art matches, in ~30-60 s, using ~17-18 Cohere calls per request - inside the 20-call/min cap.

Concrete curl invocations against real inputs are in Steps 6, 7, 8, and 9 below.

---

## Step 6 - Fast smoke test against the server (test_mode, ~5-10 s, no search service required)

In the second terminal:

```bash
curl -X POST http://localhost:8003/generate-claims \
  -H "Content-Type: application/json" \
  -d '{
        "summary": "The present invention relates to portable computing devices, specifically a laptop hinge mechanism that enables 360-degree rotation of the screen, allowing the device to be used in tablet, tent, and stand modes through a locking mechanism that engages at predetermined angles.",
        "description": "In one embodiment, the laptop hinge comprises a pair of interconnected hinges and a locking mechanism comprising a series of detents and a spring-loaded locking pin. The detents are positioned at angles corresponding to tablet, tent, and stand modes; when the screen is rotated to one of those angles, the detent engages the pin and the screen is held in place. A push or pull on the pin disengages it, allowing the user to rotate to a different mode.",
        "test_mode": true
      }'
```

`test_mode: true` runs only the Drafter and skips the upstream search call - use it to verify the wiring, not the quality. Every claim's `matches` list will be empty.

---

## Step 7 - Minimal mode against the server (~30-60 s, search service must be running, fits Cohere trial-key 20/min cap)

`minimal: true` narrows the drafter to **exactly 2 seed claims** (1 independent + 1 dependent) so the full pipeline finishes in ~17-18 Cohere calls per request - inside the 20 calls/minute cap on a Cohere trial key. Critic, refiner, and the upstream `/search` call still run, so prior-art `matches` are real.

Copy-paste directly:

```bash
curl -X POST http://localhost:8003/generate-claims \
  -H "Content-Type: application/json" \
  -d '{
    "summary": "The present invention relates to portable computing devices, specifically a laptop hinge mechanism that enables 360-degree rotation of the screen, allowing the device to be used in tablet, tent, and stand modes through a locking mechanism that engages at predetermined angles.",
    "description": "In one embodiment, the laptop hinge comprises a pair of interconnected hinges and a locking mechanism comprising a series of detents and a spring-loaded locking pin. The detents are positioned at angles corresponding to tablet, tent, and stand modes; when the screen is rotated to one of those angles, the detent engages the pin and the screen is held in place. A push or pull on the pin disengages it, allowing the user to rotate to a different mode.",
    "minimal": true
  }'
```

Expected response shape (truncated):

```json
{
  "claims": {
    "claim_1": {
      "text": "A laptop hinge apparatus, comprising: a pair of interconnected hinges; a series of detents positioned at angles corresponding to tablet, tent, and stand modes; and a spring-loaded locking pin configured to engage the detents.",
      "matches": [
        { "matching_claim": "...", "score": 0.79, "patent_number": "US10234567B2" }
      ]
    },
    "claim_2": {
      "text": "The laptop hinge apparatus of claim 1, wherein the locking pin is released by a push or pull action.",
      "matches": [
        { "matching_claim": "...", "score": 0.62, "patent_number": "US9123456B1" }
      ]
    }
  }
}
```

### Real example response

Below is an actual response captured from this service against the laptop-hinge inputs above. Long claim texts are abbreviated with `...` and only `claim_1` is shown - `claim_2` follows the same shape:

```json
{
  "claims": {
    "claim_1": {
      "text": "A laptop hinge mechanism, comprising: a pair of interconnected hinges; a locking mechanism comprising a series of detents positioned at angles corresponding to tablet, tent, and stand modes; and a spring-loaded locking pin that engages with the detents to hold the screen in place at said angles, wherein a push or pull on the pin disengages the locking mechanism, allowing rotation to a predetermined angle.",
      "matches": [
        {
          "matching_claim": "The portable computer support of claim 16 wherein the screen panel is detachably hinged to the keyboard panel and reattachable facing in opposite directions.",
          "score": 0.15,
          "patent_number": "US20170152990A1"
        },
        {
          "matching_claim": "An apparatus comprising: a processor; memory accessible to the processor; a first housing that comprises opposing end edges, opposing side edges and a first display; a second housing that comprises a second display; a third housing; a rail that guides translation of the first housing with respect to the second housing; a first hinge assembly that operatively couples the first housing and the second housing; and a second hinge assembly that pivotably couples the second housing and the third housing.",
          "score": 0.15,
          "patent_number": "US20220137665A1"
        },
        {
          "matching_claim": "The portable computer support of claim 13 wherein the keyboard panel is hinged to the screen panel by a hinge that permits the screen panel to be swung through 360 degrees for positioning beneath the keyboard panel ...",
          "score": 0.12,
          "patent_number": "US20170152990A1"
        },
        {
          "matching_claim": "The apparatus of claim 1, comprising circuitry that controls orientation of an image rendered to the first display responsive to rotation of the first housing via the first hinge assembly.",
          "score": 0.12,
          "patent_number": "US20220137665A1"
        },
        {
          "matching_claim": "A portable computer support comprising: a) an upper body support member in the form of the neck or shoulder strap or cord by which the weight of the computer may be carried by the upper body of the user, b) a body propping member for positioning the computer outwardly from the torso of the user in a deployed position ...",
          "score": "<see response>",
          "patent_number": "<see response>"
        }
      ]
    },
    "claim_2": { "text": "...", "matches": [ "...", "...", "...", "...", "..." ] }
  }
}
```

Things to notice in real responses:

- **Score range is typically 0.10-0.30**, not the 0.80+ a naive reader might expect. The score comes from `score_claim_pair_llm` in `patent-search-app/patent_search.py`, which asks the LLM to rate the *inventive-concept* overlap between two patent claims; legally distinct claims in the same domain (laptops, hinges) routinely sit in the 0.10-0.20 range. Sort by `score` to find the closest prior art relative to your seed claims.
- **The same `patent_number` may appear in multiple matches** because the search service narrows to the top-2 retrieved patents and pulls multiple claims from each. Above, `US20170152990A1` and `US20220137665A1` each contribute two matches.
- **`claim_2.matches` follows the same shape**, with up to 5 matches.

If you still hit `429 Too Many Requests` from Cohere, see Troubleshooting below.

---

## Step 8 - Full pipeline against the server (~45-90 s, search service must be running on port 8000)

```bash
curl -X POST http://localhost:8003/generate-claims \
  -H "Content-Type: application/json" \
  -d '{
        "summary": "The present invention relates to portable computing devices, specifically a laptop hinge mechanism that enables 360-degree rotation of the screen, allowing the device to be used in tablet, tent, and stand modes through a locking mechanism that engages at predetermined angles.",
        "description": "In one embodiment, the laptop hinge comprises a pair of interconnected hinges and a locking mechanism comprising a series of detents and a spring-loaded locking pin. The detents are positioned at angles corresponding to tablet, tent, and stand modes; when the screen is rotated to one of those angles, the detent engages the pin and the screen is held in place. A push or pull on the pin disengages it, allowing the user to rotate to a different mode."
      }'
```

Example response shape (truncated for readability):

```json
{
  "claims": {
    "claim_1": {
      "text": "A laptop hinge apparatus, comprising: a pair of interconnected hinges; ...",
      "matches": [
        {
          "matching_claim": "A hinge mechanism for a portable computing device, comprising ...",
          "score": 0.82,
          "patent_number": "US10234567B2"
        },
        {
          "matching_claim": "A device, comprising: a base; a screen; a hinge ...",
          "score": 0.71,
          "patent_number": "US20180045678A1"
        }
      ]
    },
    "claim_2": {
      "text": "The laptop hinge apparatus of claim 1, wherein the locking pin is spring-loaded.",
      "matches": [
        { "matching_claim": "...", "score": 0.55, "patent_number": "US9123456B1" }
      ]
    },
    "claim_3": { "text": "...", "matches": [] }
  }
}
```

Notes on the response:

- Keys are `claim_1`, `claim_2`, ... in claim-number order.
- Each `text` is the claim body without the leading `"N. "` numbering.
- `matches` is a list, top-scoring first. The list MAY be empty for some claims because the search service computes claim-level matches only against the top-2 retrieved patents.
- `patent_number` is parsed from each Google Patents URL. If the URL format is unexpected, the raw URL is returned instead.

---

## Step 9 (optional) - Chain all four services end-to-end

Assumes the four services are running on ports 8000 (search), 8001 (summary), 8002 (description), 8003 (this).

```bash
IDEA="a laptop hinge that lets the screen rotate 360 degrees and locks itself into tablet, tent, and stand modes"

# 1. idea -> summary
SUMMARY=$(curl -s -X POST http://localhost:8001/generate-summary \
  -H "Content-Type: application/json" \
  -d "$(python3 -c 'import json, os; print(json.dumps({"idea": os.environ["IDEA"]}))')" \
  | python3 -c "import sys, json; print(json.load(sys.stdin)['summary'])")

# 2. summary -> description
DESCRIPTION=$(curl -s -X POST http://localhost:8002/generate-description \
  -H "Content-Type: application/json" \
  -d "$(python3 -c 'import json, os; print(json.dumps({"summary": os.environ["SUMMARY"]}))')" \
  | python3 -c "import sys, json; print(json.load(sys.stdin)['description'])")

# 3. summary + description -> claims + per-claim prior-art matches
curl -X POST http://localhost:8003/generate-claims \
  -H "Content-Type: application/json" \
  -d "$(python3 -c 'import json, os; print(json.dumps({"summary": os.environ["SUMMARY"], "description": os.environ["DESCRIPTION"]}))')"
```

---

## Stopping the server

In the terminal running `uvicorn`, press **Ctrl-C**.

---

## Behaviour reference

| Input | Behaviour |
|---|---|
| `summary` empty or whitespace | `400 Bad Request` with `{"detail": "summary must not be empty"}` |
| `description` empty or whitespace | `400 Bad Request` with `{"detail": "description must not be empty"}` |
| `test_mode: true` | Drafter only - Critic, Refiner, and search call are all skipped. Every claim's `matches` is empty. ~5-10 s. |
| `test_mode: false` (default) | Full Drafter -> Critic -> Refiner pipeline followed by a search call. ~45-90 s. |
| `minimal: true` | Drafter targets exactly 2 claims (1 independent + 1 dependent). Critic, refiner, search still run. ~17-18 Cohere calls per request - fits the 20/min trial-key cap. ~30-60 s. |
| `minimal: false` (default) | Drafter targets 3-5 claims (1 independent + 2-4 dependents). |
| Critic returns `NO ISSUES` | Draft is forwarded directly to the search service; Refiner is skipped. |
| Search service unreachable | `502 Bad Gateway` with `"could not connect to patent search service at ..."`. Fix by starting `patent-search-app` on the expected port (or by setting `PATENT_SEARCH_URL`). |
| Search service returns an error | `502 Bad Gateway` with the upstream status code and a 300-character snippet of the upstream body. |

---

## Troubleshooting

- **`Internal Server Error` (HTTP 500) with `KeyError: 'COHERE_API_KEY'` in the uvicorn terminal** - the shell that started `uvicorn` does not have `COHERE_API_KEY` exported. Stop uvicorn (`Ctrl-C`), `export` the key in that terminal (or pass it inline as in Step 5), and restart.
- **`502 Bad Gateway` with `could not connect to patent search service at http://localhost:8000/search`** - `patent-search-app` is not running. Start it in another terminal, then retry.
- **`502 Bad Gateway` with an upstream `KeyError: 'SERPAPI_KEY'` mentioned** - the search service is up, but its terminal does not have `SERPAPI_KEY` exported. Stop and restart `patent-search-app` with `SERPAPI_KEY` set.
- **`502 Bad Gateway` with `cohere.errors.too_many_requests_error.TooManyRequestsError` / `429` in the SEARCH service's terminal** - the Cohere **trial-key** rate limit (20 API calls/minute) was exceeded mid-pipeline. The default request fires ~28 Cohere calls. Two fixes:
  1. **Add `"minimal": true`** to your request (Step 7) - drops the request to ~17-18 calls, inside the cap. Try this first; no code changes.
  2. **Upgrade to a production Cohere key** at [dashboard.cohere.com/api-keys](https://dashboard.cohere.com/api-keys) and re-export `COHERE_API_KEY` in BOTH the claim-service terminal and the search-service terminal. Removes the limit entirely.
- **`cohere.errors.UnauthorizedError`** - `COHERE_API_KEY` is set but invalid or expired. Generate a new one at [dashboard.cohere.com](https://dashboard.cohere.com) and re-export it.
- **`Address already in use`** when starting `uvicorn` - something is already on port 8003. Find it with `ss -tlnp | grep :8003`, kill it, or pass `--port <other>`.
- **Some claims have no matches** - normal. The search service computes claim-level matches against only the top-2 retrieved patents, so not every input claim has a similar claim in those two patents.
- **`patent_number` in the response is a full URL, not a publication number** - Google Patents changed its URL shape. Update the regex in `claim_generator.py:PATENT_NUMBER_RE`.
