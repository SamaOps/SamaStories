"""A fake Claude that answers each schema with plausible, letter-faithful data."""
from app.ai import schemas


class FakeClaude:
    def __init__(self):
        self.calls = []
        self.image_check_ok = True

    def json(self, *, system, content, schema, model, max_tokens=6000):
        self.calls.append(schema)
        if schema is schemas.UNDERSTAND:
            return {
                "speaker": "Kavita", "reader": "Sama team", "address": "Dear all",
                "present_moment": "Tuesday afternoon in the learning room",
                "emotional_centre": "A facilitator lets a child paint her own way.",
                "the_turn": "She doesn't say 'use the brush'.",
                "arc": [{"what": "Paper rolled out", "feeling": "quiet focus", "quote": "brown paper rolled out on the floor", "shift": "stepped into paint"}],
                "living_details": ["brown paper", "yellow paint", "small chappals"],
                "voice": {"description": "Observant and gentle", "quotes": ["She left the brushes where they were."]},
                "must_keep": ["Meera is four"],
                "handle_with_care": "Meera's real name",
                "emotional_character": {"childhood_wonder": 0.9, "love_and_motherhood": 0.7, "nostalgia": 0.5, "personal_growth": 0.8, "travel_and_exploration": 0.1, "nature_and_discovery": 0.2},
                "unclear": [],
                "continuity": "a small girl, brown paper",
                # Compatibility keys
                "centre": "A facilitator lets a child paint her own way.",
                "point_of_view": "Kavita",
                "tone": "quiet",
                "key_moment": "She doesn't say 'use the brush'.",
                "change": "She notices how often adults instruct.",
                "carry_forward": "Letting children find their way.",
                "must_stay_accurate": ["Meera is four"],
                "keep_private": ["Meera's real name"],
                "highlights": ["brown paper rolled out on the floor", "she leaves the brushes", "both hands in the yellow, then the blue"],
                "questions": [],
                "language": "English"
            }
        if schema is schemas.INTERPRETATIONS:
            return {
                "emotional_character": {
                    "childhood_wonder": 0.9, "love_and_motherhood": 0.7, "personal_growth": 0.8,
                    "nostalgia": 0.5, "travel_and_exploration": 0.1, "nature_and_discovery": 0.2
                },
                "interpretations": [
                    {
                        "style": "storybook",
                        "kind": "best fit",
                        "title": "Hands in the Yellow",
                        "lens": "Childhood wonder discovered through pure colour.",
                        "why_this_letter": "Celebrates watching a small human create freely without instruction.",
                        "motif": "bright yellow paint against warm brown paper",
                        "palette": ["#fdfbf7", "#f5d76e", "#5dade2"],
                        "arc": [{"beat": "Quiet opening", "quote": "brown paper on the floor"}],
                        "preview": [{"line": "Tuesday afternoon, brown paper on the floor.", "sketch": "A quiet classroom"}]
                    },
                    {
                        "style": "living_canvas",
                        "kind": "second reading",
                        "title": "Stepping into Green",
                        "lens": "An intimate memory of tenderness and creative agency.",
                        "why_this_letter": "Tender observation of a child's instinctive expression.",
                        "motif": "swirling brushstrokes of paint across paper",
                        "palette": ["#1b263b", "#e0a96d", "#778da9"],
                        "arc": [{"beat": "First paint", "quote": "Both hands in the yellow"}],
                        "preview": [{"line": "Both hands in the yellow.", "sketch": "Hands pressing into paint"}]
                    },
                    {
                        "style": "literary_minimalism",
                        "kind": "surprise",
                        "title": "The Art of Not Speaking",
                        "lens": "A quiet reckoning with the choice to step back.",
                        "why_this_letter": "Highlights the adult realizing when not to intervene.",
                        "motif": "a single trail of green footprints",
                        "palette": ["#f8f9fa", "#343a40", "#6c757d"],
                        "arc": [{"beat": "The restraint", "quote": "I am glad I didn't"}],
                        "preview": [{"line": "I had my mouth open to say, 'Use the brush.'", "sketch": "An adult pausing"}]
                    }
                ]
            }
        if schema is schemas.POSTCARDS:
            return {"postcards": [
                {"text": "Tuesday afternoon, brown paper on the floor.", "source": "brown paper on the floor", "visual": "Paper on a floor", "why": "scene", "colour": False, "photo": 1},
                {"text": "She left the brushes where they were.", "source": "left them where they were", "visual": "A girl by brushes", "why": "choice", "colour": False, "photo": None},
                {"text": "Both hands in the yellow.", "source": "Both hands in the yellow", "visual": "Hands in paint", "why": "colour", "colour": True, "photo": None}]}
        if schema == schemas.REWRITE:
            return {"text": "She put both hands in the yellow. Then the blue.", "source": "Both hands in the yellow", "why": "moment"}
        if schema == schemas.CHECK:
            return {"checks": [{"n": 1, "ok": True, "issue": "", "suggestion": ""}, {"n": 2, "ok": False, "issue": "label-like", "suggestion": "She looked, and left them."}],
                    "sequence": "One connected story."}
        if schema == schemas.PICTURE_BRIEF:
            return {"prompt": "A long strip of brown paper on a classroom floor in afternoon light.", "people_visible": False, "must_not_show": ["adults"]}
        if schema == schemas.IMAGE_CHECK:
            ok = self.image_check_ok
            return {"ok": ok, "problems": [] if ok else ["readable text"], "fix": "" if ok else "Remove all text."}
        if schema == schemas.MOTION:
            return {"clips": [{"n": 3, "motion": "Locked camera; light drifts across the paint."}]}
        raise AssertionError(f"unexpected schema: {schema}")
