import os
import cohere


MODEL = "command-r-08-2024"


DRAFTER_PROMPT = (
    "You are a patent draftsperson. Rewrite the user's invention idea as the "
    "\"Summary of the Invention\" section of a patent application.\n\n"
    "Requirements:\n"
    "- Formal, third-person language. No marketing tone, no first person, no questions.\n"
    "- 200–400 words, written as flowing prose (no headings, no bullet lists).\n"
    "- Cover, in this order: the technical field; the problem in the prior art that the "
    "invention addresses; a high-level description of the invention; the principal novel "
    "features; and a brief mention of how those features are implemented.\n"
    "- Use phrasing typical of granted patents (e.g. \"the present invention relates to\", "
    "\"in one embodiment\", \"comprising\"). Avoid claim language (do not start sentences "
    "with \"A device, comprising:\").\n"
    "- Do not invent specifications, numbers, or trademarked names not implied by the idea.\n"
    "- Output ONLY the summary text. No preamble, no closing remarks.\n\n"
    "User idea:\n{idea}"
)


CRITIC_PROMPT = (
    "You are a senior patent attorney reviewing a draft \"Summary of the Invention\" "
    "against the inventor's original idea. Produce a critique that the drafter can act on.\n\n"
    "Check specifically for:\n"
    "- Informal or marketing language (\"revolutionary\", \"easy to use\", \"best\").\n"
    "- Vague technical detail where the original idea is more concrete.\n"
    "- Missing or weak statement of the technical problem in the prior art.\n"
    "- Missing or unclear statement of what is novel about the invention.\n"
    "- Scope drift — features, benefits, or applications not in the original idea.\n"
    "- Redundancy, hedging, or filler sentences.\n"
    "- Claim-style phrasing that belongs in the claims section, not the summary.\n\n"
    "Output a short bulleted list of concrete issues, each one actionable. "
    "If the draft is already strong on a point, do not mention it. "
    "If the draft is fully acceptable, output the single line: NO ISSUES.\n\n"
    "Original idea:\n{idea}\n\n"
    "Draft summary:\n{draft}"
)


REFINER_PROMPT = (
    "You are a patent draftsperson producing the final \"Summary of the Invention\" "
    "section. You are given the inventor's original idea, a first draft, and a critique "
    "from a reviewing attorney. Produce a revised summary that resolves every point in "
    "the critique while staying faithful to the original idea.\n\n"
    "Requirements (same as the drafter, repeated for emphasis):\n"
    "- Formal, third-person language. 200–400 words. Flowing prose, no headings or "
    "bullets.\n"
    "- Cover field, problem, invention, novel features, and how they are implemented.\n"
    "- Do not invent specifications, numbers, or trademarked names not implied by the idea.\n"
    "- Output ONLY the revised summary text. No preamble, no list of changes.\n\n"
    "Original idea:\n{idea}\n\n"
    "Draft summary:\n{draft}\n\n"
    "Reviewer critique:\n{critique}"
)


def draft_summary(co: cohere.Client, idea: str) -> str:
    """Drafter agent: turns a free-form idea into a first-pass formal summary."""
    response = co.chat(
        message=DRAFTER_PROMPT.format(idea=idea),
        model=MODEL,
        temperature=0.5,
    )
    return response.text.strip()


def critique_draft(co: cohere.Client, idea: str, draft: str) -> str:
    """Critic agent: lists concrete issues with the draft against patent-style criteria."""
    response = co.chat(
        message=CRITIC_PROMPT.format(idea=idea, draft=draft),
        model=MODEL,
        temperature=0.3,
    )
    return response.text.strip()


def refine_summary(co: cohere.Client, idea: str, draft: str, critique: str) -> str:
    """Refiner agent: produces the final summary incorporating the critique."""
    response = co.chat(
        message=REFINER_PROMPT.format(idea=idea, draft=draft, critique=critique),
        model=MODEL,
        temperature=0.3,
    )
    return response.text.strip()


def generate_summary(idea: str, test_mode: bool = False) -> str:
    """
    Run the Drafter → Critic → Refiner pipeline on a free-form invention idea.

    test_mode skips the critic and refiner, returning the drafter output directly.
    Use it to verify the pipeline is wired up; quality is not meaningful in this mode.
    """
    co = cohere.Client(os.environ["COHERE_API_KEY"])

    draft = draft_summary(co, idea)
    if test_mode:
        return draft

    critique = critique_draft(co, idea, draft)
    if critique.upper().startswith("NO ISSUES"):
        return draft

    return refine_summary(co, idea, draft, critique)


if __name__ == "__main__":
    import sys
    from test_ideas import TEST_IDEAS

    if len(sys.argv) > 1:
        indices = [int(i) for i in sys.argv[1:]]
        ideas = [(i, TEST_IDEAS[i]) for i in indices]
    else:
        ideas = list(enumerate(TEST_IDEAS))

    for i, idea in ideas:
        print(f"{'='*80}")
        print(f"[{i}] IDEA: {idea}")
        print(f"{'='*80}\n")
        summary = generate_summary(idea)
        print(summary)
        print("\n")
