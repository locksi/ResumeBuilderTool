"""Whether a profile or document evidences one requirement."""

from .similarity import tokens

# Words in a requirement phrase that describe strength or form rather than the skill itself.
FILLER = set(tokens("experience knowledge skill ability current valid working certificate certification qualification manner"))


def met(requirement: dict, terms: set[str], stems: set[str]) -> bool:
    """Known skills must be present by name; unrecognised phrases need most of their words."""
    if requirement.get("kind") != "phrase":
        return requirement["term"] in terms
    wanted = set(tokens(requirement["term"])) - FILLER or set(tokens(requirement["term"]))
    if not wanted:
        return False
    return len(wanted & stems) / len(wanted) >= (1.0 if len(wanted) <= 2 else 0.7)
