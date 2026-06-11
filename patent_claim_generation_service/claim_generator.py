import os
import re
import cohere
import requests


MODEL = "command-r-08-2024"

DEFAULT_PATENT_SEARCH_URL = "http://localhost:8000/search"
SEARCH_TIMEOUT_SECONDS = 180


class PatentSearchUnavailable(RuntimeError):
    """Raised when the upstream patent search service cannot be reached or returns an error."""


DRAFTER_PROMPT = """You are a patent draftsperson. Given the "Summary of the Invention" and the "Detailed Description of the Embodiments" of a patent application, draft the "Claims" section.

Requirements:
- Produce exactly one independent claim, followed by {dep_phrase}. The total number of claims must be {total_phrase}.
- Number the claims starting at 1, in the form "1. <claim text>\\n\\n2. <claim text>\\n\\n3. <claim text>". Use a digit, a period, and a single space as the separator. Do not nest sub-numbering inside a claim.
- Each claim must be a single sentence ending in a period. The independent claim should follow the form "A <article of manufacture or method>, comprising: <elements>" (use a colon followed by a list of elements joined with semicolons, all within one sentence). Each dependent claim should follow the form "The <article> of claim N, wherein <narrowing limitation>.".
- Dependent claims must reference an earlier claim by number. Do not reference a claim that does not yet exist.
- Do NOT use indefinite or aspirational language. The following words are forbidden: "about", "approximately", "substantially", "preferably", "optionally", "may", "might", "could", "or the like", "and/or". Use definite language only.
- Stay strictly within the scope of the supplied summary AND description. Do NOT introduce features, components, applications, or numerical specifications that are not present in or directly implied by the inputs.
- Do not include any preamble, headings (no "Claims:" line), bullet points, or explanatory text. Output ONLY the numbered claims, separated by blank lines.

Summary of the Invention:
{summary}

Detailed Description of the Embodiments:
{description}"""


CRITIC_PROMPT = """You are a senior patent attorney reviewing a draft "Claims" section against the "Summary of the Invention" and "Detailed Description of the Embodiments" it was generated from. Produce a critique the drafter can act on.

Check specifically for:
- Scope drift: features, components, applications, or numerical specifications appearing in a claim that are NOT supported by the summary OR the description. Quote the offending phrase.
- Wrong claim count: there must be exactly one independent claim plus {dep_phrase} (total {total_phrase}).
- Multi-sentence claims: every claim must be a single sentence with one terminating period.
- Improper format: the independent claim should be of the form "A <article>, comprising: <elements>" with elements joined by semicolons; dependent claims should be of the form "The <article> of claim N, wherein ...".
- Improper dependency: a dependent claim that references a non-existent or later-numbered claim, or a dependent claim that does not actually narrow the claim it depends on.
- Indefinite or aspirational language: any of "about", "approximately", "substantially", "preferably", "optionally", "may", "might", "could", "or the like", "and/or" appearing in any claim.
- Marketing or promotional language anywhere in the claims.
- Preamble, headings, bullets, or explanatory text appearing alongside the claims.

Output a short bulleted list of concrete, actionable issues. If a claim is already strong on a point, do not mention it. If the draft is fully acceptable, output the single line: NO ISSUES.

Summary of the Invention:
{summary}

Detailed Description of the Embodiments:
{description}

Draft claims:
{draft}"""


REFINER_PROMPT = """You are a patent draftsperson producing the final "Claims" section. You are given the "Summary of the Invention", the "Detailed Description of the Embodiments", a first draft of the claims, and a critique from a reviewing attorney. Produce a revised set of claims that resolves every point in the critique while staying strictly within the scope of the summary and description.

Requirements (same as the drafter, repeated for emphasis):
- Exactly one independent claim followed by {dep_phrase} (total {total_phrase}).
- Numbered "1. ... 2. ... 3. ...", separated by blank lines. Each claim is a single sentence.
- Independent claim: "A <article>, comprising: <elements>" with elements joined by semicolons.
- Dependent claims: "The <article> of claim N, wherein ...".
- No indefinite language ("about", "approximately", "substantially", "preferably", "optionally", "may", "might", "could", "or the like", "and/or").
- No features absent from the summary or description.
- Output ONLY the numbered claims. No preamble, no headings, no bullets, no explanation, no list of changes.

Summary of the Invention:
{summary}

Detailed Description of the Embodiments:
{description}

Draft claims:
{draft}

Reviewer critique:
{critique}"""


def _count_phrases(minimal: bool) -> tuple[str, str]:
    """Return (dep_phrase, total_phrase) for the prompts based on the minimal flag.

    Default: 1 independent + 2-4 dependents = 3-5 total claims.
    Minimal: 1 independent + 1 dependent = exactly 2 claims. Used to keep the
    downstream search service's per-claim LLM scoring below the 20-call/min
    Cohere trial-key rate limit.
    """
    if minimal:
        return "exactly 1 dependent claim", "exactly 2"
    return "2 to 4 dependent claims", "between 3 and 5"


PATENT_NUMBER_RE = re.compile(r"/patent/([A-Z]{2}\d+[A-Z]?\d?)")
CLAIM_SPLIT_RE = re.compile(r"(?<!\w)(\d+)\s*\.\s")


def parse_claims(claims_text: str) -> list[str]:
    """Split a numbered claims block into individual claim bodies.

    Mirrors the parser used by patent-search-app/patent_search.py:parse_claims so
    that input_claim_number values returned by the search service align with the
    claim list this service produces.
    """
    parts = CLAIM_SPLIT_RE.split(claims_text.strip())
    claims: list[str] = []
    i = 1
    while i + 1 < len(parts):
        body = parts[i + 1].strip()
        if body:
            claims.append(body)
        i += 2
    return claims


def extract_patent_number(url: str) -> str:
    """Extract a publication number (e.g. US12345678B2) from a Google Patents URL.

    Falls back to the raw URL when the pattern does not match, so the consumer
    always has a stable identifier even if Google Patents changes its URL shape.
    """
    match = PATENT_NUMBER_RE.search(url or "")
    return match.group(1) if match else (url or "")


def draft_claims(co: cohere.Client, summary: str, description: str, minimal: bool = False) -> str:
    dep_phrase, total_phrase = _count_phrases(minimal)
    response = co.chat(
        message=DRAFTER_PROMPT.format(
            summary=summary,
            description=description,
            dep_phrase=dep_phrase,
            total_phrase=total_phrase,
        ),
        model=MODEL,
        temperature=0.5,
    )
    return response.text.strip()


def critique_claims(
    co: cohere.Client, summary: str, description: str, draft: str, minimal: bool = False
) -> str:
    dep_phrase, total_phrase = _count_phrases(minimal)
    response = co.chat(
        message=CRITIC_PROMPT.format(
            summary=summary,
            description=description,
            draft=draft,
            dep_phrase=dep_phrase,
            total_phrase=total_phrase,
        ),
        model=MODEL,
        temperature=0.3,
    )
    return response.text.strip()


def refine_claims(
    co: cohere.Client,
    summary: str,
    description: str,
    draft: str,
    critique: str,
    minimal: bool = False,
) -> str:
    dep_phrase, total_phrase = _count_phrases(minimal)
    response = co.chat(
        message=REFINER_PROMPT.format(
            summary=summary,
            description=description,
            draft=draft,
            critique=critique,
            dep_phrase=dep_phrase,
            total_phrase=total_phrase,
        ),
        model=MODEL,
        temperature=0.3,
    )
    return response.text.strip()


def search_prior_art(claims_text: str, summary: str, description: str) -> list[dict]:
    """Call patent-search-app /search and return its claim_matches list.

    The search service does the heavy lifting (query expansion, two-pass rerank,
    full-text fetch, claim-vs-claim similarity scoring). This service only
    forwards inputs and reads the claim_matches field from the response.
    """
    url = os.environ.get("PATENT_SEARCH_URL", DEFAULT_PATENT_SEARCH_URL)
    payload = {
        "summary": summary,
        "detailed_description": description,
        "claims": claims_text,
    }
    try:
        response = requests.post(url, json=payload, timeout=SEARCH_TIMEOUT_SECONDS)
    except requests.exceptions.ConnectionError as exc:
        raise PatentSearchUnavailable(
            f"could not connect to patent search service at {url}: {exc}"
        ) from exc
    except requests.exceptions.Timeout as exc:
        raise PatentSearchUnavailable(
            f"patent search service timed out after {SEARCH_TIMEOUT_SECONDS}s"
        ) from exc

    if response.status_code >= 400:
        raise PatentSearchUnavailable(
            f"patent search service returned HTTP {response.status_code}: {response.text[:300]}"
        )

    body = response.json()
    return body.get("claim_matches", []) or []


def _assemble_output(claim_texts: list[str], claim_matches: list[dict]) -> dict:
    """Reshape into {"claim_N": {"text": str, "matches": [{matching_claim, score, patent_number}, ...]}}.

    Every claim from the seed list appears in the output, even if the search
    service produced no matches for it (matches will be an empty list).
    """
    matches_by_claim: dict[int, list[dict]] = {}
    for entry in claim_matches:
        claim_num = entry.get("input_claim_number")
        if claim_num is None:
            continue
        rendered = []
        for top in entry.get("top_matches", []) or []:
            rendered.append(
                {
                    "matching_claim": top.get("claim_text", ""),
                    "score": float(top.get("similarity_score", 0.0)),
                    "patent_number": extract_patent_number(top.get("patent_url", "")),
                }
            )
        matches_by_claim[claim_num] = rendered

    out: dict[str, dict] = {}
    for idx, text in enumerate(claim_texts, start=1):
        out[f"claim_{idx}"] = {
            "text": text,
            "matches": matches_by_claim.get(idx, []),
        }
    return out


def generate_claims(
    summary: str, description: str, test_mode: bool = False, minimal: bool = False
) -> dict:
    """Run the Drafter -> Critic -> Refiner pipeline, then call the patent search service.

    test_mode skips the critic, refiner, AND the search call. Use it to verify
    the pipeline is wired up; quality and prior-art comparison are not
    meaningful in this mode.

    minimal narrows the drafter target from "1 independent + 2-4 dependents" to
    "1 independent + 1 dependent" (exactly 2 seed claims). Critic, refiner, and
    the search call still run, so prior-art matches are real - this just
    reduces total Cohere calls per request to ~17-18, which fits inside the
    20-call/min trial-key rate limit. test_mode and minimal are independent.
    """
    co = cohere.Client(os.environ["COHERE_API_KEY"])

    draft = draft_claims(co, summary, description, minimal=minimal)
    if test_mode:
        final_claims_text = draft
        prior_art: list[dict] = []
    else:
        critique = critique_claims(co, summary, description, draft, minimal=minimal)
        if critique.upper().startswith("NO ISSUES"):
            final_claims_text = draft
        else:
            final_claims_text = refine_claims(
                co, summary, description, draft, critique, minimal=minimal
            )
        prior_art = search_prior_art(final_claims_text, summary, description)

    claim_texts = parse_claims(final_claims_text)
    return {"claims": _assemble_output(claim_texts, prior_art)}


if __name__ == "__main__":
    import json
    import sys
    from test_inputs import TEST_INPUTS

    if len(sys.argv) > 1:
        indices = [int(i) for i in sys.argv[1:]]
        cases = [(i, TEST_INPUTS[i]) for i in indices]
    else:
        cases = list(enumerate(TEST_INPUTS))

    for i, (summary, description) in cases:
        print(f"{'='*80}")
        print(f"[{i}] SUMMARY (first 160 chars): {summary[:160]}...")
        print(f"{'='*80}\n")
        result = generate_claims(summary, description)
        print(json.dumps(result, indent=2))
        n = len(result["claims"])
        print(f"\n[claim count: {n}]\n")
