from dataclasses import dataclass
import re
import unicodedata


LABEL = re.compile(r"[a-z][a-z0-9_-]{0,49}")


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().replace("-", " ").split())


def compile_glossary(policy):
    glossary = policy.get("glossary")
    if not isinstance(glossary, dict) or not 1 <= len(glossary) <= 100:
        raise ValueError("glossary must contain 1 to 100 concept groups")
    by_phrase = {}
    for concept, aliases in glossary.items():
        if not isinstance(concept, str) or not LABEL.fullmatch(concept) or not isinstance(aliases, list) or not 1 <= len(aliases) <= 16:
            raise ValueError("malformed concept or aliases")
        for spelling in aliases:
            if not isinstance(spelling, str) or not 1 <= len(spelling.strip()) <= 60:
                raise ValueError("blank or oversized term")
            phrase = normalized(spelling)
            if not phrase or not any(char.isalnum() for char in phrase):
                raise ValueError("term must contain letters or digits")
            earlier = by_phrase.get(phrase)
            if earlier is not None and earlier != concept:
                raise ValueError(f"ambiguous term: {phrase}")
            by_phrase[phrase] = concept
    return by_phrase


@dataclass(frozen=True)
class Evidence:
    concept: str
    phrase: str
    begin: int
    end: int

    def to_dict(self):
        return {"concept": self.concept, "matched": self.phrase, "span": [self.begin, self.end]}


def extract(text, dictionary):
    clean = normalized(text)
    found = []
    for phrase, concept in dictionary.items():
        escaped = re.escape(phrase)
        if phrase[0].isascii() and phrase[0].isalnum():
            escaped = r"(?<![a-z0-9])" + escaped
        if phrase[-1].isascii() and phrase[-1].isalnum():
            escaped += r"(?![a-z0-9])"
        found.extend(Evidence(concept, phrase, match.start(), match.end()) for match in re.finditer(escaped, clean))
    used = []
    floor = 0
    for evidence in sorted(found, key=lambda item: (item.begin, -(item.end - item.begin), item.concept)):
        if evidence.begin < floor:
            continue
        used.append(evidence)
        floor = evidence.end
    return used


def validate_incompatible(policy):
    groups = policy.get("incompatible")
    if not isinstance(groups, list) or len(groups) > 40:
        raise ValueError("invalid excluded concept pairs")
    for pair in groups:
        if (not isinstance(pair, list) or len(pair) != 2 or pair[0] == pair[1]
                or any(not isinstance(key, str) or key not in policy["glossary"] for key in pair)):
            raise ValueError("excluded pairs require two known concepts")
    return [frozenset(group) for group in groups]
