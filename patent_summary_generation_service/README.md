# Patent Summary Generation Service

Takes a free-form invention idea and produces a formal patent-style "Summary of the Invention" section using a three-agent pipeline (**Drafter → Critic → Refiner**) backed by Cohere `command-r-08-2024`.

The output is designed to be dropped into the `summary` field of the sibling [`patent-search-app`](../patent-search-app) to retrieve similar existing patents.

---

## Prerequisites

- Python 3.10 or newer (`python3 --version`)
- A Cohere API key — free at [dashboard.cohere.com](https://dashboard.cohere.com). The same key works for `patent-search-app`.

---

## Step 1 — Move into the project

```bash
cd /home/ssen/patent_summary_generation_service
```

---

## Step 2 — Install dependencies

```bash
pip install -r requirements.txt
```

This installs `cohere`, `fastapi`, `uvicorn`, and `pydantic`.

---

## Step 3 — Export your Cohere API key

```bash
export COHERE_API_KEY="your-cohere-key-here"
```

Verify it is set:

```bash
echo "COHERE_API_KEY length: ${#COHERE_API_KEY}"
```

No `SERPAPI_KEY` is needed for this service — it does not call any external search.

---

## Step 4 — Smoke-test the pipeline directly (no server)

Run the full Drafter → Critic → Refiner pipeline against one of the built-in test ideas. Index `2` is a hardware idea (a 360° laptop hinge):

```bash
python3 summary_generator.py 2
```

Expected: a 200–400-word formal summary, ~10–20 s end-to-end. You can pass multiple indices to run several in a row:

```bash
python3 summary_generator.py 0 3 5
```

Run all 10 test ideas:

```bash
python3 summary_generator.py
```

The full list lives in `test_ideas.py`.

---

## Step 5 — Start the HTTP server

> **Important:** `uvicorn` inherits the environment of the shell that launches it. `COHERE_API_KEY` (Step 3) must be exported **in the same terminal** before you run this command. If you `export` in a different terminal, the server will crash on the first request with `KeyError: 'COHERE_API_KEY'` (HTTP 500).

In one terminal:

```bash
# Either: re-export in this terminal first
export COHERE_API_KEY="your-cohere-key-here"
uvicorn server:app --host 0.0.0.0 --port 8001

# Or: pass the key inline so you cannot forget
COHERE_API_KEY="your-cohere-key-here" uvicorn server:app --host 0.0.0.0 --port 8001
```

Port 8001 is used so this service can run alongside `patent-search-app` (which uses 8000). You should see:

```
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8001
```

Leave this terminal running and open a second one for the next steps.

---

## Step 6 — Fast smoke test against the server (test mode, ~3–5 s)

In the second terminal:

```bash
curl -X POST http://localhost:8001/generate-summary \
  -H "Content-Type: application/json" \
  -d '{
        "idea": "a laptop hinge that lets the screen rotate 360 degrees and locks itself into tablet, tent, and stand modes",
        "test_mode": true
      }'
```

`test_mode: true` runs only the Drafter — use it to verify the wiring, not the quality.

---

## Step 7 — Full pipeline against the server (~10–20 s)

```bash
curl -X POST http://localhost:8001/generate-summary \
  -H "Content-Type: application/json" \
  -d '{
        "idea": "a laptop hinge that lets the screen rotate 360 degrees and locks itself into tablet, tent, and stand modes"
      }'
```

Response shape (real output from the 360°-laptop-hinge idea above):

```json
{
  "summary": "The present invention relates to the field of portable computing devices, specifically addressing the need for enhanced flexibility and usability in laptop designs. In the prior art, traditional laptop hinges typically allow only limited movement, restricting the device's functionality and user experience. This invention aims to overcome this limitation by introducing a novel hinge mechanism that revolutionizes the way laptops can be utilized.\n\nThe invention comprises a laptop hinge mechanism that enables a full 360-degree rotation of the screen, thereby offering a wide range of usage modes. This innovative hinge design allows the laptop to transform seamlessly into various configurations, including tablet, tent, and stand modes. By incorporating this mechanism, the laptop gains the versatility to adapt to different user preferences and scenarios, enhancing its overall utility.\n\nThe principal novel features of this invention lie in its ability to provide a secure and stable rotation mechanism that locks into specific positions, ensuring a reliable and user-friendly experience. In one embodiment, the hinge incorporates a series of precise locking mechanisms that engage at predetermined angles, corresponding to the desired usage modes. This ensures that the laptop remains stable and secure in each configuration, providing a seamless transition between modes.\n\nFurthermore, the implementation of this invention involves a careful consideration of the hinge's structural integrity and durability. The hinge is designed to withstand repeated use and provide a smooth and controlled rotation, ensuring a long-lasting and reliable performance. This invention thus offers a significant advancement in laptop design, providing users with a highly flexible and adaptable computing experience."
}
```

---

## Step 8 (optional) — Chain the output into `patent-search-app`

With `patent-search-app` running on port 8000, generate a summary, then pipe it into the search service:

```bash
# 1. Generate the summary and capture it
SUMMARY=$(curl -s -X POST http://localhost:8001/generate-summary \
  -H "Content-Type: application/json" \
  -d '{"idea": "a laptop hinge that lets the screen rotate 360 degrees and locks itself into tablet, tent, and stand modes"}' \
  | python3 -c "import sys, json; print(json.load(sys.stdin)['summary'])")

# 2. Feed it into the search service
curl -X POST http://localhost:8000/search \
  -H "Content-Type: application/json" \
  -d "$(python3 -c 'import json, os; print(json.dumps({"summary": os.environ["SUMMARY"]}))')"
```

This returns the top 10 existing patents most similar to the generated summary.

---

## Stopping the server

In the terminal running `uvicorn`, press **Ctrl-C**.

---

## Behaviour reference

| Input | Behaviour |
|---|---|
| `idea` empty or whitespace | `400 Bad Request` with `{"detail": "idea must not be empty"}` |
| `test_mode: true` | Drafter only — Critic and Refiner skipped. ~3–5 s. |
| `test_mode: false` (default) | Full Drafter → Critic → Refiner pipeline. ~10–20 s. |
| Critic returns `NO ISSUES` | Draft is returned directly; Refiner is skipped. |

---

## Troubleshooting

- **`Internal Server Error` (HTTP 500) on every request, with `KeyError: 'COHERE_API_KEY'` in the uvicorn terminal** — the shell that started `uvicorn` does not have `COHERE_API_KEY` exported. Stop uvicorn (`Ctrl-C`), `export` the key in that terminal (or pass it inline as in Step 5), and restart.
- **`cohere.errors.UnauthorizedError`** — `COHERE_API_KEY` is set but invalid or expired. Generate a new one at [dashboard.cohere.com](https://dashboard.cohere.com) and re-export it.
- **`Address already in use`** when starting `uvicorn` — something is already on port 8001. Find it with `ss -tlnp | grep :8001` (or `lsof -i :8001`), kill it, or pass `--port <other>`.
- **Marketing-language slipping into the output** (e.g. *"revolutionizes"*, *"groundbreaking"*) — expected with `command-r-08-2024`; tighten the prompts in `summary_generator.py` or swap the refiner to a stronger model (`command-r-plus`, or Anthropic Claude).
