# Patent Description Generation Service

Takes a formal patent **summary** and produces an 800-1500 word "Detailed Description of the Embodiments" using a three-agent pipeline (**Drafter -> Critic -> Refiner**) backed by Cohere `command-r-08-2024`.

This is the middle stage of a three-service pipeline:

```
idea -> [patent_summary_generation_service] -> summary -> [THIS SERVICE] -> description -> [patent-search-app] -> top 10 similar patents
```

---

## Prerequisites

- Python 3.10 or newer (`python3 --version`)
- A Cohere API key - free at [dashboard.cohere.com](https://dashboard.cohere.com). The same key works for the other two services.

---

## Step 1 - Move into the project

```bash
cd /home/ssen/patent-description-service
```

---

## Step 2 - Install dependencies

```bash
pip install -r requirements.txt
```

Installs `cohere`, `fastapi`, `uvicorn`, and `pydantic`.

---

## Step 3 - Export your Cohere API key

```bash
export COHERE_API_KEY="your-cohere-key-here"
```

Verify it is set:

```bash
echo "COHERE_API_KEY length: ${#COHERE_API_KEY}"
```

---

## Step 4 - Smoke-test the pipeline directly (no server)

Run the full Drafter -> Critic -> Refiner pipeline against a built-in test summary. Index `0` is the real output that `patent_summary_generation_service` produced for the 360-degree-laptop-hinge idea:

```bash
python3 description_generator.py 0
```

Expected: an 800-1500 word "Detailed Description" section, ~25-40 s end-to-end. The script prints the description and the word count.

Run all 3 test summaries:

```bash
python3 description_generator.py
```

The full list lives in `test_summaries.py`.

---

## Step 5 - Start the HTTP server

> **Important:** `uvicorn` inherits the environment of the shell that launches it. `COHERE_API_KEY` (Step 3) must be exported **in the same terminal** before this command, or every request will return HTTP 500 with `KeyError: 'COHERE_API_KEY'` in the uvicorn terminal.

```bash
# Either: export in this terminal first
export COHERE_API_KEY="your-cohere-key-here"
uvicorn server:app --host 0.0.0.0 --port 8002

# Or: pass it inline so you cannot forget
COHERE_API_KEY="your-cohere-key-here" uvicorn server:app --host 0.0.0.0 --port 8002
```

Port 8002 lets this service run alongside `patent-search-app` (port 8000) and `patent_summary_generation_service` (port 8001). You should see:

```
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8002
```

Leave this terminal running and open a second one for the next steps.

---

## Step 6 - Fast smoke test against the server (test mode, ~5-10 s)

In the second terminal:

```bash
curl -X POST http://localhost:8002/generate-description \
  -H "Content-Type: application/json" \
  -d '{
        "summary": "The present invention relates to portable computing devices, specifically a laptop hinge mechanism that enables 360-degree rotation of the screen, allowing the device to be used in tablet, tent, and stand modes through a locking mechanism that engages at predetermined angles.",
        "test_mode": true
      }'
```

`test_mode: true` runs only the Drafter - use it to verify the wiring, not the quality.

---

## Step 7 - Full pipeline against the server (~25-40 s)

```bash
curl -X POST http://localhost:8002/generate-description \
  -H "Content-Type: application/json" \
  -d '{
        "summary": "The present invention relates to portable computing devices, specifically a laptop hinge mechanism that enables 360-degree rotation of the screen, allowing the device to be used in tablet, tent, and stand modes through a locking mechanism that engages at predetermined angles."
      }'
```

Example response (full pipeline, real output for the laptop-hinge summary above):

```json
{
  "description": "## Field of the Invention\nThe present invention resides in the field of portable computing devices, particularly focusing on the hinge mechanism of laptop computers. ...\n\n[truncated — full content shown rendered below]"
}
```

The `description` value is markdown with `\n` escapes. Rendered:

```markdown
## Field of the Invention

The present invention resides in the field of portable computing devices, particularly focusing on the hinge mechanism of laptop computers. It aims to enhance the versatility and usability of these devices by introducing a novel hinge design.

## Background

Traditional laptop computers offer limited flexibility in terms of usage modes. The standard clamshell design, while suitable for typing and viewing content, restricts the device's ability to adapt to different user needs and environments. This invention seeks to address this limitation by providing a laptop with a more adaptable hinge mechanism.

## Detailed Description of the Embodiments

The present invention introduces a laptop hinge mechanism that facilitates 360-degree rotation of the screen, thereby enabling multiple usage modes. This mechanism allows the device to transform into a tablet, tent, or stand mode, expanding its utility and catering to a broader range of user preferences and scenarios.

At the heart of this invention is a sophisticated locking mechanism, which engages at predetermined angles, ensuring stability and security in each mode. This mechanism is designed to withstand frequent adjustments and provide a smooth, reliable experience.

### Embodiment: Hinge Mechanism and Locking System

In one embodiment, the hinge mechanism comprises a pair of interconnected hinges, each attached to the base and screen of the laptop. These hinges are engineered to allow smooth and controlled rotation, ensuring the screen can be positioned at any angle relative to the base.

The locking mechanism, an integral part of the hinge system, comprises a series of precisely positioned detents and a locking pin. As the screen is rotated, the detents, strategically placed at specific angles, engage with the locking pin, securing the screen in place. This mechanism ensures the device remains stable and prevents accidental movement, even when in a fully extended position.

The locking pin, in one embodiment, is spring-loaded, allowing for easy engagement and disengagement. A simple push or pull action can release the pin, enabling the user to adjust the screen angle. The detents are designed to provide a tactile and audible feedback, indicating to the user when the screen is securely locked in position.

### Alternative Embodiment: Hinge Design Variations

In another embodiment, the hinge mechanism may incorporate a different design, utilizing a single hinge with a more complex internal structure. This design could offer a more compact solution, reducing the overall thickness of the laptop.

The single hinge embodiment may employ a series of interconnected gears and cogs, allowing for precise and controlled rotation. This design could provide an alternative locking mechanism, where the gears engage with specific notches, securing the screen at predetermined angles.

### Advantages over Prior Art

The present invention offers several advantages over traditional laptop designs. Firstly, it provides a seamless transition between different usage modes, enhancing the device's versatility. Users can quickly and easily switch between typing, viewing, and tablet modes, catering to various tasks and environments.

Secondly, the locking mechanism ensures a secure and stable experience. The predetermined angles, coupled with the locking system, prevent accidental movement, providing a reliable and safe user experience. This is particularly beneficial in situations where the device may be used on uneven surfaces or during travel.

Furthermore, the 360-degree rotation capability opens up new possibilities for device usage. The tent mode, for instance, allows for better viewing angles in crowded spaces, while the stand mode provides a hands-free experience, ideal for presentations or video conferencing.

In conclusion, the present invention offers a significant enhancement to the standard laptop design, providing a more adaptable and user-friendly device. With its innovative hinge mechanism and locking system, it opens up new avenues for laptop usage, catering to a broader range of user needs and preferences.
```

---

## Step 8 (optional) - Chain all three services end-to-end

Assumes the three services are running on ports 8000 (search), 8001 (summary), 8002 (this).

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

# 3. summary + description -> top 10 similar patents
curl -X POST http://localhost:8000/search \
  -H "Content-Type: application/json" \
  -d "$(python3 -c 'import json, os; print(json.dumps({"summary": os.environ["SUMMARY"], "detailed_description": os.environ["DESCRIPTION"]}))')"
```

---

## Stopping the server

In the terminal running `uvicorn`, press **Ctrl-C**.

---

## Behaviour reference

| Input | Behaviour |
|---|---|
| `summary` empty or whitespace | `400 Bad Request` with `{"detail": "summary must not be empty"}` |
| `test_mode: true` | Drafter only - Critic and Refiner skipped. ~5-10 s. |
| `test_mode: false` (default) | Full Drafter -> Critic -> Refiner pipeline. ~25-40 s. |
| Critic returns `NO ISSUES` | Draft is returned directly; Refiner is skipped. |

---

## Troubleshooting

- **`Internal Server Error` (HTTP 500) on every request, with `KeyError: 'COHERE_API_KEY'` in the uvicorn terminal** - the shell that started `uvicorn` does not have `COHERE_API_KEY` exported. Stop uvicorn (`Ctrl-C`), `export` the key in that terminal (or pass it inline as in Step 5), and restart.
- **`cohere.errors.UnauthorizedError`** - `COHERE_API_KEY` is set but invalid or expired. Generate a new one at [dashboard.cohere.com](https://dashboard.cohere.com) and re-export it.
- **`Address already in use`** when starting `uvicorn` - something is already on port 8002. Find it with `ss -tlnp | grep :8002`, kill it, or pass `--port <other>`.
- **Description introduces components not in the summary** - the model sometimes confabulates implementation details when asked to *expand* a summary. The critic prompt explicitly checks for this but does not always catch it. Mitigations, in increasing cost: tighten the critic to call out specific banned phrases; swap the refiner to `command-r-plus`; move the pipeline to Anthropic Claude.
