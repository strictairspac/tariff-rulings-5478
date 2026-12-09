from dataclasses import dataclass
from datetime import date
from fractions import Fraction
import re

from .terminology import compile_glossary, extract, validate_incompatible


DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
RULING_ID = re.compile(r"[A-Z]{2}-[0-9]{3}[A-Z]?")


def parse_day(value):
    if not isinstance(value, str) or not DAY.fullmatch(value):
        raise ValueError("on must be an ISO calendar day")
    return date.fromisoformat(value)


@dataclass(frozen=True)
class Ruling:
    row: dict
    issued: date
    start: date
    end: date | None
    withdrawal: date | None
    concepts: frozenset

    @classmethod
    def parse(cls, row):
        issued = parse_day(row.get("issued"))
        start = parse_day(row.get("effective"))
        end = parse_day(row["expires"]) if row.get("expires") is not None else None
        withdrawal = parse_day(row["retired_on"]) if row.get("retired_on") is not None else None
        if issued > start or (end is not None and start >= end) or (withdrawal is not None and withdrawal < start):
            raise ValueError("inverted ruling dates")
        if type(row.get("revision")) is not int or row["revision"] < 1:
            raise ValueError("invalid ruling revision")
        if not isinstance(row.get("concepts"), list) or not all(isinstance(item, str) for item in row["concepts"]):
            raise ValueError("invalid concept list")
        labels = row.get("labels")
        if not isinstance(labels, dict) or any(not isinstance(labels.get(code), str) or not labels[code] for code in ("zh", "en")):
            raise ValueError("a ruling needs both language headings")
        if any(not isinstance(row.get(key), str) or not row[key] for key in ("family", "paragraph", "catalog_number")):
            raise ValueError("invalid archive citation")
        return cls(row, issued, start, end, withdrawal, frozenset(row["concepts"]))

    def visible(self, day):
        return self.start <= day and (self.end is None or day < self.end) and (self.withdrawal is None or day < self.withdrawal)

    def view(self, language, query_evidence):
        return {"id": self.row["id"], "family": self.row["family"], "revision": self.row["revision"],
                "title": self.row["labels"][language], "catalog_number": self.row["catalog_number"],
                "paragraph": self.row["paragraph"], "effective": self.row["effective"],
                "expires": self.row.get("expires"), "matched": [item.to_dict() for item in query_evidence if item.concept in self.concepts]}


def current(records, region, day):
    heads = {}
    ignored = 0
    for row in records:
        if row.get("kind") != "ruling" or row.get("region") != region or row.get("state") != "published":
            continue
        try:
            ruling = Ruling.parse(row)
        except ValueError:
            ignored += 1
            continue
        if ruling.start > day:
            continue
        family = row["family"]
        key = ruling.start, row["revision"], row["id"]
        if family not in heads or key > heads[family][0]:
            heads[family] = key, ruling
    return [ruling for _, ruling in heads.values() if ruling.visible(day)], ignored


def evaluate(query, records, policy, context):
    text = query.get("text")
    region = query.get("region")
    language = query.get("language", "zh")
    if not isinstance(text, str) or not text.strip() or len(text) > 350:
        raise ValueError("text must contain the goods description or ruling ID")
    if region not in policy["regions"] or language not in ("zh", "en"):
        raise ValueError("choose a known jurisdiction and title language")
    day = parse_day(query.get("on"))
    rulings, dirty = current(records, region, day)
    result = {"items": [], "on": day.isoformat(), "glossary_version": policy["glossary_version"], "ignored_rulings": dirty}
    ident = text.strip().upper()
    if RULING_ID.fullmatch(ident):
        result["items"] = [item.view(language, []) for item in rulings if ident in (item.row["id"], item.row["family"])]
        return {**result, "mode": "direct_id"}
    evidence = extract(text, compile_glossary(policy))
    wanted = frozenset(item.concept for item in evidence)
    exclusions = validate_incompatible(policy)
    if not wanted or any(pair <= wanted for pair in exclusions):
        return {**result, "mode": "clarify_terms", "terms": [item.to_dict() for item in evidence]}
    ranked = []
    for ruling in rulings:
        covered = ruling.concepts & wanted
        if not covered or any(pair <= (ruling.concepts | wanted) for pair in exclusions):
            continue
        score = Fraction(len(covered), len(wanted | ruling.concepts))
        ranked.append((score, len(covered), ruling.start.toordinal(), ruling.row["id"], ruling))
    ranked.sort(key=lambda item: (-item[0], -item[1], -item[2], item[3]))
    return {**result, "mode": "concept_overlap", "items": [item[-1].view(language, evidence) for item in ranked[:10]]}
