"""The five-step test from 20 CFR 404.1520(a)(4), and the rule that joins the answers.

The AI only answers one small question per step. This plain Python code, not the
AI, joins the five answers. So the final suggestion can always be explained.
"""
SUPPORTS_DISABLED = "EVIDENCE_POINTS_TO_DISABLED"
SUPPORTS_NOT_DISABLED = "EVIDENCE_POINTS_TO_NOT_DISABLED"
NEED_MORE = "MORE_EVIDENCE_NEEDED"

STEPS = {
    1: {"title": "Current work",
        "question": "Is the claimant now doing substantial gainful activity (significant paid work)?",
        "ends_on": {"YES": SUPPORTS_NOT_DISABLED}},
    2: {"title": "Severe impairment",
        "question": "Does the claimant have a severe, medically determinable impairment that "
                    "meets the 12-month duration requirement?",
        "ends_on": {"NO": SUPPORTS_NOT_DISABLED}},
    3: {"title": "Listed impairment",
        "question": "Does the impairment meet or equal an impairment in the Listings (Appendix 1)?",
        "ends_on": {"YES": SUPPORTS_DISABLED}},
    4: {"title": "Past work",
        "question": "With the remaining (residual functional) capacity, can the claimant still do "
                    "past relevant work?",
        "ends_on": {"YES": SUPPORTS_NOT_DISABLED}},
    5: {"title": "Other work",
        "question": "Considering residual functional capacity, age, education and work experience, "
                    "can the claimant adjust to other work?",
        "ends_on": {"YES": SUPPORTS_NOT_DISABLED, "NO": SUPPORTS_DISABLED}},
}


def decide(answers: list[str]) -> tuple[str | None, int | None]:
    """Give the answers so far, in step order. Returns (suggestion, step that decided it).

    (None, None) means: nothing decided yet, go to the next step.
    """
    for number, answer in enumerate(answers, start=1):
        if answer == "UNCLEAR":
            return NEED_MORE, number
        if answer in STEPS[number]["ends_on"]:
            return STEPS[number]["ends_on"][answer], number
    return None, None
