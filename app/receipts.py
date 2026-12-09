"""Per-release receipts derived from the immutable change log.

A release's *batch* is every change whose ``change_no`` lies in
``(parent.high_water, release.high_water]``. Consecutive releases have
contiguous, disjoint batches, so together they partition the whole change log
exactly once, no matter how often a document is edited inside one batch.

Within a batch:

* a **withdrawn** change is counted as ``withdrawn`` and is neither carried
  out nor treated as an intermediate draft;
* a non-withdrawn change is **carried** (``released_versions``) when its
  ``(sequence, body)`` is exactly the version materialized for that document
  in this release;
* every other non-withdrawn change is an **intermediate draft**
  (``intermediate_drafts``) that was superseded before the release and never
  entered it.

Because ingest only accepts strictly increasing sequences, a document has at
most one change per sequence, so at most one change of a batch can be carried
per document. The identity

    released_versions + intermediate_drafts == batch_changes - withdrawn

therefore holds by construction and is checked before a receipt is returned.

Re-registering a previously used version is a new change with a new sequence;
it is carried as a new version, while the earlier change at the old sequence
remains an intermediate draft. Receipts are computed from ``changes``,
``release_documents`` and ``releases`` only - never from the mutable ``documents``
head table - so an old release's receipt can be re-read later under the same
rules and always yields the same counts. Reads take no locks and write nothing,
so a receipt always reflects one complete publish, a failed publish leaves the
previous receipt in place, and repeated reads never add a receipt.
"""

from app.errors import Conflict
from app.releases import get_release


def _summary(db, generation, lower, upper):
    row = db.execute(
        "SELECT COUNT(*) AS changes, "
        "COALESCE(SUM(c.withdrawn), 0) AS withdrawn, "
        "COALESCE(SUM(CASE WHEN c.withdrawn = 0 AND EXISTS ("
        "    SELECT 1 FROM release_documents AS d"
        "    WHERE d.generation = ? AND d.document_id = c.document_id"
        "      AND d.sequence = c.sequence AND d.body = c.body"
        ") THEN 1 ELSE 0 END), 0) AS released "
        "FROM changes AS c WHERE c.change_no > ? AND c.change_no <= ?",
        (generation, lower, upper),
    ).fetchone()
    released = row["released"]
    withdrawn = row["withdrawn"]
    changes = row["changes"]
    intermediates = changes - withdrawn - released
    return {
        "batch_changes": changes,
        "released_versions": released,
        "intermediate_drafts": intermediates,
        "withdrawn": withdrawn,
    }


def receipt(db, generation):
    """Return the receipt for one release, recomputed from stored history."""
    release = get_release(db, generation)
    parent = get_release(db, release["parent"]) if release["parent"] is not None else None
    lower = parent["high_water"] if parent is not None else 0
    upper = release["high_water"]
    if upper < lower:
        raise Conflict("Release high-water marks are inconsistent")
    counts = _summary(db, release["generation"], lower, upper)
    non_withdrawn = counts["batch_changes"] - counts["withdrawn"]
    balanced = counts["released_versions"] + counts["intermediate_drafts"] == non_withdrawn
    if not balanced:  # Defensive: only reachable if stored history was tampered with.
        raise Conflict("Release receipt does not balance",
                       details={"generation": generation, **counts})
    return {
        "generation": release["generation"],
        "parent_generation": release["parent"],
        "revision": release["revision"],
        "reason": release["reason"],
        "batch_from": lower,
        "batch_through": upper,
        **counts,
        "non_withdrawn": non_withdrawn,
        "balanced": balanced,
    }


def for_releases(db, releases):
    """Attach a receipt to each release row; batches are disjoint, so total cost is one scan."""
    return [{**release, "receipt": receipt(db, release["generation"])} for release in releases]
