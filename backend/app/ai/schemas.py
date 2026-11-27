"""JSON schemas for every Claude / LLM answer. Used for structured outputs AND for validation."""
S = {"type": "string"}
B = {"type": "boolean"}
N = {"type": "number"}
LS = {"type": "array", "items": S}


def obj(**props):
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


UNDERSTAND = {
    "type": "object",
    "properties": {
        "speaker": S,
        "reader": S,
        "address": S,
        "present_moment": S,
        "emotional_centre": S,
        "the_turn": S,
        "arc": {"type": "array", "items": {"type": "object", "properties": {"what": S, "feeling": S, "quote": S, "shift": S}}},
        "living_details": LS,
        "voice": {"type": "object", "properties": {"description": S, "quotes": LS}},
        "must_keep": LS,
        "handle_with_care": S,
        "emotional_character": {
            "type": "object",
            "properties": {
                "childhood_wonder": N,
                "nostalgia": N,
                "love_and_motherhood": N,
                "travel_and_exploration": N,
                "personal_growth": N,
                "nature_and_discovery": N,
            }
        },
        "unclear": LS,
        "continuity": S,
        # compatibility keys
        "centre": S, "point_of_view": S, "tone": S, "key_moment": S, "change": S, "carry_forward": S,
        "highlights": LS, "must_stay_accurate": LS, "keep_private": LS, "questions": LS, "language": S
    },
    "required": ["emotional_centre"],
    "additionalProperties": True
}

INTERPRETATIONS = {
    "type": "object",
    "properties": {
        "emotional_character": {
            "type": "object",
            "properties": {
                "childhood_wonder": N,
                "nostalgia": N,
                "love_and_motherhood": N,
                "travel_and_exploration": N,
                "personal_growth": N,
                "nature_and_discovery": N,
            }
        },
        "interpretations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "style": S,
                    "kind": S,
                    "title": S,
                    "lens": S,
                    "why_this_letter": S,
                    "motif": S,
                    "palette": LS,
                    "arc": {"type": "array", "items": {"type": "object", "properties": {"beat": S, "quote": S}}},
                    "preview": {"type": "array", "items": {"type": "object", "properties": {"line": S, "sketch": S}}}
                },
                "required": ["style", "title", "lens", "why_this_letter"],
                "additionalProperties": True
            }
        }
    },
    "required": ["interpretations"],
    "additionalProperties": True
}

POSTCARDS = obj(postcards={"type": "array", "items": obj(
    text=S, source=S, visual=S, why=S, colour=B, photo={"anyOf": [{"type": "integer"}, {"type": "null"}]})})

REWRITE = obj(text=S, source=S, why=S)

CHECK = obj(checks={"type": "array", "items": obj(n={"type": "integer"}, ok=B, issue=S, suggestion=S)}, sequence=S)

PICTURE_BRIEF = obj(prompt=S, people_visible=B, must_not_show=LS)

IMAGE_CHECK = obj(ok=B, problems=LS, fix=S)

MOTION = obj(clips={"type": "array", "items": obj(n={"type": "integer"}, motion=S)})
