import os
import cohere


MODEL = "command-r-08-2024"


DRAFTER_PROMPT = """You are a patent draftsperson. Expand the supplied "Summary of the Invention" into the "Detailed Description of the Embodiments" section of a patent application.

Requirements:
- Formal, third-person language. No marketing tone, no first person, no rhetorical questions, no promotional adjectives such as "groundbreaking", "revolutionary", "unprecedented", "easy to use", "best", "innovative".
- 800-1500 words. Flowing prose. You may use short subheadings (e.g. "Field of the Invention", "Background", "Detailed Description") if it improves readability, but no bulleted lists.
- Cover, at minimum: the technical field; the problem in the prior art; an overview of the invention restating the summary; a detailed walk-through of at least one embodiment, naming the components and how they cooperate; an alternative embodiment or variation; and a brief statement of advantages over the prior art.
- Use phrasing typical of granted patents (e.g. "in one embodiment", "in another embodiment", "comprising", "the present invention").
- Stay strictly within the scope of the supplied summary. Do NOT introduce features, applications, components, or numerical specifications that are not present in or directly implied by the summary. If the summary is silent on a detail, you may say so explicitly ("in one embodiment, the [component] may be implemented as ...") but do not invent specifications.
- Do not write claim language (do not start sentences with "A device, comprising:").
- Output ONLY the description text. No preamble, no closing remarks, no list of changes.

Summary of the Invention:
{summary}"""


CRITIC_PROMPT = """You are a senior patent attorney reviewing a draft "Detailed Description of the Embodiments" against the "Summary of the Invention" it was generated from. Produce a critique the drafter can act on.

Check specifically for:
- Marketing or promotional language. Quote the exact offending phrases.
- Scope drift - features, components, applications, or numerical specifications appearing in the description that are NOT present in the supplied summary.
- Missing structural elements: technical field, problem statement, overview, at least one walked-through embodiment, an alternative embodiment, advantages.
- Vague embodiment description: an embodiment is supposed to name components and explain how they cooperate, not just restate the summary.
- Insufficient or excessive length (target is 800-1500 words).
- Claim-style phrasing that belongs in the claims section.
- Redundancy or filler.

Output a short bulleted list of concrete, actionable issues. If the draft is already strong on a point, do not mention it. If the draft is fully acceptable, output the single line: NO ISSUES.

Summary of the Invention:
{summary}

Draft detailed description:
{draft}"""


REFINER_PROMPT = """You are a patent draftsperson producing the final "Detailed Description of the Embodiments" section. You are given the "Summary of the Invention", a first draft, and a critique from a reviewing attorney. Produce a revised description that resolves every point in the critique while staying strictly within the scope of the summary.

Requirements (same as the drafter, repeated for emphasis):
- 800-1500 words. Flowing prose, optional short subheadings, no bullets.
- Formal third-person language. No marketing or promotional adjectives.
- Cover: field, problem, overview, at least one detailed embodiment, an alternative embodiment, advantages.
- Do NOT introduce features, components, applications, or specifications absent from the summary.
- Output ONLY the revised description text. No preamble, no list of changes.

Summary of the Invention:
{summary}

Draft detailed description:
{draft}

Reviewer critique:
{critique}"""


def draft_description(co: cohere.Client, summary: str) -> str:
    """Drafter agent: turns a patent summary into a first-pass detailed description."""
    response = co.chat(
        message=DRAFTER_PROMPT.format(summary=summary),
        model=MODEL,
        temperature=0.5,
    )
    return response.text.strip()


def critique_draft(co: cohere.Client, summary: str, draft: str) -> str:
    """Critic agent: lists concrete issues with the draft against the supplied summary."""
    response = co.chat(
        message=CRITIC_PROMPT.format(summary=summary, draft=draft),
        model=MODEL,
        temperature=0.3,
    )
    return response.text.strip()


def refine_description(co: cohere.Client, summary: str, draft: str, critique: str) -> str:
    """Refiner agent: produces the final description incorporating the critique."""
    response = co.chat(
        message=REFINER_PROMPT.format(summary=summary, draft=draft, critique=critique),
        model=MODEL,
        temperature=0.3,
    )
    return response.text.strip()


def generate_description(summary: str, test_mode: bool = False) -> str:
    """
    Run the Drafter -> Critic -> Refiner pipeline on a patent summary.

    test_mode skips the critic and refiner, returning the drafter output directly.
    Use it to verify the pipeline is wired up; quality is not meaningful in this mode.
    """
    co = cohere.Client(os.environ["COHERE_API_KEY"])

    draft = draft_description(co, summary)
    if test_mode:
        return draft

    critique = critique_draft(co, summary, draft)
    if critique.upper().startswith("NO ISSUES"):
        return draft

    return refine_description(co, summary, draft, critique)


if __name__ == "__main__":
    import sys
    from test_summaries import TEST_SUMMARIES

    if len(sys.argv) > 1:
        indices = [int(i) for i in sys.argv[1:]]
        summaries = [(i, TEST_SUMMARIES[i]) for i in indices]
    else:
        summaries = list(enumerate(TEST_SUMMARIES))

    for i, summary in summaries:
        print(f"{'='*80}")
        print(f"[{i}] SUMMARY (first 200 chars): {summary[:200]}...")
        print(f"{'='*80}\n")
        description = generate_description(summary)
        word_count = len(description.split())
        print(description)
        print(f"\n[word count: {word_count}]\n")
