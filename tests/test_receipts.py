import tempfile
import time
import tracemalloc
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from app import receipts
from app.db import Store
from app.domain.contracts import RECORDS
from app.errors import Conflict, Forbidden
from tests.support import CatalogCase, PUBLISHER, VIEWER


class ReceiptTests(CatalogCase):
    def publish_change(self, key, sequence, record=None, withdrawn=False):
        event = {"id": key, "sequence": sequence}
        if withdrawn:
            event["withdrawn"] = True
        else:
            event["record"] = record or {"id": key, "title": f"version {sequence}"}
        return self.edit("ingest", {"events": [event]}, f"ingest-{key}-{sequence}")

    def release_current(self, key):
        return self.edit("publish", {"expected_generation": self.catalog.status()["generation"],
                                     "revision": 1}, key)

    def test_receipt_splits_carried_versions_from_intermediate_drafts(self):
        self.seed()
        # Four superseded drafts of one document plus a withdrawal of another, then a
        # release that carries exactly one version per document.
        for sequence in range(2, 6):
            self.publish_change("NR-041A", sequence, {**RECORDS[0], "title": f"draft {sequence}"})
        self.publish_change("NR-573", 2, withdrawn=True)
        release = self.release_current("release-1")
        receipt = self.catalog.receipt(PUBLISHER, release["generation"])
        self.assertEqual(receipt["batch_changes"], 5)
        self.assertEqual(receipt["released_versions"], 1)
        self.assertEqual(receipt["intermediate_drafts"], 3)
        self.assertEqual(receipt["withdrawn"], 1)
        self.assertEqual(receipt["non_withdrawn"], 4)
        self.assertEqual(receipt["released_versions"] + receipt["intermediate_drafts"],
                         receipt["non_withdrawn"])
        self.assertTrue(receipt["balanced"])

    def test_reregistering_original_content_is_a_new_carried_change(self):
        self.seed()
        original = RECORDS[0]
        self.publish_change("NR-041A", 2, {**original, "title": "temporary"})
        self.publish_change("NR-041A", 3, original)
        release = self.release_current("release-2")
        receipt = self.catalog.receipt(PUBLISHER, release["generation"])
        self.assertEqual((receipt["released_versions"], receipt["intermediate_drafts"]), (1, 1))
        first = receipt
        # Reading the same receipt again, and again after a later publish, is unchanged and adds nothing.
        self.assertEqual(self.catalog.receipt(PUBLISHER, release["generation"]), first)
        earlier = self.catalog.receipt(PUBLISHER, 1)
        self.assertEqual(earlier["released_versions"], 5)

    def test_old_receipt_is_reproducible_after_later_releases(self):
        self.seed()
        self.publish_change("NR-041A", 2, {**RECORDS[0], "title": "draft a"})
        self.publish_change("NR-041A", 3, {**RECORDS[0], "title": "draft b"})
        second = self.release_current("release-3")
        before = self.catalog.receipt(PUBLISHER, second["generation"])
        self.publish_change("NR-041A", 4, {**RECORDS[0], "title": "draft c"})
        third = self.release_current("release-4")
        self.assertEqual(self.catalog.receipt(PUBLISHER, second["generation"]), before)
        after = self.catalog.receipt(PUBLISHER, third["generation"])
        self.assertEqual((after["released_versions"], after["intermediate_drafts"]), (1, 0))

    def test_receipt_is_not_persisted_and_reads_are_repeatable(self):
        generation = self.seed()
        release_count = len(self.catalog.info(PUBLISHER)["releases"])
        first = self.catalog.receipt(PUBLISHER, generation)
        second = self.catalog.receipt(PUBLISHER, generation)
        self.assertEqual(first, second)
        self.assertEqual(len(self.catalog.info(PUBLISHER)["releases"]), release_count)

    def test_failed_publish_keeps_the_previous_receipt(self):
        generation = self.seed()
        earlier = self.catalog.receipt(PUBLISHER, generation)
        with self.assertRaises(Conflict):
            self.edit("publish", {"expected_generation": generation + 99, "revision": 1}, "failed")
        self.assertEqual(self.catalog.receipt(PUBLISHER, generation), earlier)
        self.assertEqual(self.catalog.info(PUBLISHER)["input_high_water"],
                         earlier["batch_through"])

    def test_concurrent_reads_only_see_complete_releases(self):
        self.seed()
        gate = Barrier(2)

        def writer():
            gate.wait(timeout=5)
            for index in range(6):
                self.publish_change(RECORDS[0]["id"], index + 2,
                                    {**RECORDS[0], "title": f"round {index}"})
                self.release_current(f"concurrent-{index}")
            finished.append(True)

        def reader():
            gate.wait(timeout=5)
            observed = []
            while not finished:
                info = self.catalog.info(PUBLISHER)
                observed.append(info["current"]["generation"])
                for release in info["releases"]:
                    receipt = self.catalog.receipt(PUBLISHER, release["generation"])
                    self.assertTrue(receipt["balanced"])
                    self.assertEqual(receipt["released_versions"]
                                     + receipt["intermediate_drafts"],
                                     receipt["non_withdrawn"])
            for _ in range(3):
                observed.append(self.catalog.status()["generation"])
            return observed

        finished = []
        with ThreadPoolExecutor(max_workers=2) as pool:
            writer_future = pool.submit(writer)
            observed = pool.submit(reader).result()
            writer_future.result()
        # Reads interleave with publishes, and every observed generation keeps a fixed receipt.
        self.assertGreaterEqual(len(set(observed)), 3)
        self.assertEqual(observed[-1], 7)
        for generation in set(observed):
            self.assertEqual(self.catalog.receipt(PUBLISHER, generation)["generation"],
                             generation)

    def test_concurrent_receipt_reads_do_not_add_releases(self):
        self.seed()
        self.publish_change(RECORDS[0]["id"], 2, {**RECORDS[0], "title": "pending"})
        release = self.release_current("readers")
        before = len(self.catalog.info(PUBLISHER)["releases"])
        gate = Barrier(4)

        def read(_):
            gate.wait(timeout=5)
            return self.catalog.receipt(PUBLISHER, release["generation"])

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(read, range(4)))
        self.assertEqual(results, [results[0]] * 4)
        self.assertEqual(len(self.catalog.info(PUBLISHER)["releases"]), before)

    def test_viewer_cannot_read_receipts(self):
        self.seed()
        with self.assertRaises(Forbidden):
            self.catalog.receipt(VIEWER, 1)


class ReceiptScaleTests(unittest.TestCase):
    """The specified acceptance budget: 300k changes, 12 releases, one receipt under 10s / 256 MiB."""

    DOCUMENTS, RELEASES, PER_DOCUMENT = 5000, 12, 60

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory(prefix="receipt-scale-")
        cls.store = Store(Path(cls.folder.name) / "scale.sqlite3")
        cls.store.initialize()
        batch = cls.DOCUMENTS * (cls.PER_DOCUMENT // cls.RELEASES)
        with cls.store.transaction(write=True) as db:
            db.executemany(
                "INSERT INTO changes(document_id, sequence, body, withdrawn) VALUES (?,?,?,0)",
                ((f"doc-{index % cls.DOCUMENTS:05d}", index // cls.DOCUMENTS + 1,
                  f'{{"id":"doc-{index % cls.DOCUMENTS:05d}","v":{index // cls.DOCUMENTS + 1}}}')
                 for index in range(cls.DOCUMENTS * cls.PER_DOCUMENT)),
            )
            db.execute("INSERT INTO policies(body, author) VALUES ('{}', 'scale')")
            db.executemany(
                "INSERT INTO releases(generation, revision, parent, high_water, checksum, reason, actor) "
                "VALUES (?,1,?,?,'x','publish','scale')",
                ((g, g - 1 if g > 1 else None, g * batch) for g in range(1, cls.RELEASES + 1)),
            )
            db.executemany(
                "INSERT INTO release_documents(generation, document_id, sequence, body) VALUES (?,?,?,?)",
                ((g, f"doc-{index:05d}", 5 * g,
                  f'{{"id":"doc-{index:05d}","v":{5 * g}}}')
                 for g in range(1, cls.RELEASES + 1) for index in range(cls.DOCUMENTS)),
            )

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_single_receipt_reads_within_budget(self):
        with self.store.transaction() as db:
            generation = self.RELEASES
            tracemalloc.start()
            started = time.perf_counter()
            receipt = receipts.receipt(db, generation)
            elapsed = time.perf_counter() - started
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
        self.assertEqual(receipt["batch_changes"], self.DOCUMENTS * (self.PER_DOCUMENT // self.RELEASES))
        self.assertEqual(receipt["released_versions"], self.DOCUMENTS)
        self.assertEqual(receipt["intermediate_drafts"], receipt["non_withdrawn"] - self.DOCUMENTS)
        self.assertTrue(receipt["balanced"])
        self.assertLess(elapsed, 10.0)
        self.assertLess(peak, 256 * 1024 * 1024)
        print(f"\nreceipt read: {elapsed * 1000:.1f} ms, peak {peak / 1024 / 1024:.1f} MiB")

    def test_every_release_receipt_reads_within_budget(self):
        with self.store.transaction() as db:
            started = time.perf_counter()
            for generation in range(1, self.RELEASES + 1):
                self.assertTrue(receipts.receipt(db, generation)["balanced"])
            total = time.perf_counter() - started
        self.assertLess(total, 10.0)
