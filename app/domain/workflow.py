from .engine import RULING_ID, Ruling, evaluate, parse_day
from .terminology import compile_glossary, validate_incompatible


def publish_terms(payload, records, policy, context):
    version = payload.get("version")
    glossary = payload.get("glossary")
    examples = payload.get("examples")
    if not isinstance(version, str) or not 1 <= len(version) <= 40 or version == policy["glossary_version"]:
        raise ValueError("supply a new glossary version")
    if not isinstance(examples, list) or not 2 <= len(examples) <= 30:
        raise ValueError("provide two to thirty bilingual term checks")
    proposed = {**policy, "glossary_version": version, "glossary": glossary}
    compile_glossary(proposed)
    validate_incompatible(proposed)
    languages = set()
    for sample in examples:
        if not isinstance(sample, dict) or not isinstance(sample.get("query"), dict):
            raise ValueError("each check requires a query")
        query = sample["query"]
        result = evaluate(query, records, proposed, context)
        actual = next(iter(result["items"]), {}).get("id")
        if actual != sample.get("expected") or actual is None:
            raise ValueError("term check did not locate the expected ruling")
        languages.add(query.get("language", "zh"))
    if languages != {"zh", "en"}:
        raise ValueError("term checks must cover both title languages")
    return {"policy": proposed, "response": {"glossary_version": version, "validated": len(examples)}}


def lookup(payload, records):
    prior = next((row for row in records if row.get("kind") == "ruling" and row["id"] == payload.get("id")), None)
    if prior is None or prior.get("state") != "published":
        raise ValueError("no published ruling matches")
    if type(payload.get("revision")) is not int or payload["revision"] != prior["revision"]:
        raise ValueError("ruling revision mismatch")
    return Ruling.parse(prior)


def supersede(payload, records):
    base = lookup(payload, records)
    row = base.row
    new_id = payload.get("replacement_id")
    if not isinstance(new_id, str) or not RULING_ID.fullmatch(new_id) or any(item["id"] == new_id for item in records):
        raise ValueError("replacement ID must be an unused ruling ID")
    if base.end is not None or base.withdrawal is not None:
        raise ValueError("expired or retired rulings cannot be superseded")
    newer = {**row, "id": new_id, "revision": row["revision"] + 1}
    for field in ("issued", "effective", "labels", "catalog_number", "paragraph"):
        newer[field] = payload.get(field)
    converted = Ruling.parse(newer)
    if converted.start <= base.start:
        raise ValueError("replacement must start later than its predecessor")
    if any(item.get("family") == row["family"] and item.get("region") == row["region"]
           and item.get("revision", 0) >= newer["revision"] for item in records):
        raise ValueError("family already has a new ruling")
    return {"changes": [{**row, "expires": newer["effective"]}, newer],
            "response": {"previous": row["id"], "current": new_id, "starts": newer["effective"]}}


def apply(command, payload, records, policy, context):
    if command == "publish_glossary":
        return publish_terms(payload, records, policy, context)
    if command == "supersede_ruling":
        return supersede(payload, records)
    if command == "retire_ruling":
        ruling = lookup(payload, records)
        day = parse_day(payload.get("on"))
        if day < ruling.start or ruling.end is not None and day >= ruling.end:
            raise ValueError("retirement must occur within the ruling validity interval")
        if ruling.withdrawal is not None and day != ruling.withdrawal:
            raise ValueError("ruling has a different retirement date already")
        change = {**ruling.row, "retired_on": day.isoformat()}
        return {"changes": [change] if ruling.withdrawal is None else [],
                "response": {"id": change["id"], "retired_on": change["retired_on"]}}
    raise ValueError("unknown ruling operation")
