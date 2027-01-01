import os
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core  # noqa: E402
from pypdf import PdfReader, PdfWriter  # noqa: E402
from pypdf.generic import (  # noqa: E402
    DecodedStreamObject, DictionaryObject, NameObject)


def make_pdf(path, prefix, pages=3, section=None):
    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica")}))
    for number in range(1, pages + 1):
        page = writer.add_blank_page(595, 842)
        lines = [f"BT /F1 24 Tf 50 760 Td ({prefix} {number}) Tj ET"]
        lines += [f"BT /F1 10 Tf 50 {680 - i * 20} Td (plain body text on the page) Tj ET"
                  for i in range(20)]
        if section:
            lines.append(f"BT /F1 16 Tf 50 720 Td ({section} {number}) Tj ET")
        stream = DecodedStreamObject()
        stream.set_data("\n".join(lines).encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    writer.write(path)


def toc(path):
    return core.read_toc(PdfReader(path))


class CoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.a = os.path.join(self.dir, "a.pdf")
        self.b = os.path.join(self.dir, "Книга.PDF")
        make_pdf(self.a, "Alpha")
        make_pdf(self.b, "Beta", 2)

    def test_search(self):
        self.assertEqual(len(core.search_pdfs(self.dir)), 2)
        self.assertEqual(core.search_pdfs(self.dir, "книга"), [self.b])

    def test_process_is_idempotent(self):
        expected = [[1, "a", 1], [2, "Alpha 1", 1], [2, "Alpha 2", 2], [2, "Alpha 3", 3]]
        for _ in range(2):
            core.process_file(self.a)
            self.assertEqual(toc(self.a), expected)

    def test_merge_keeps_order(self):
        out = os.path.join(self.dir, "out.pdf")
        core.merge_files([self.b, self.a], out)
        self.assertEqual(toc(out), [
            [1, "Книга", 1], [2, "Beta 1", 1], [2, "Beta 2", 2],
            [1, "a", 3], [2, "Alpha 1", 3], [2, "Alpha 2", 4], [2, "Alpha 3", 5]])

    def test_count_bookmarks(self):
        self.assertEqual(core.count_bookmarks(self.a), 0)
        core.process_file(self.a)
        self.assertEqual(core.count_bookmarks(self.a), 4)

    def test_sample_indices(self):
        self.assertEqual(core.sample_indices(4, 15), [0, 1, 2, 3])
        self.assertEqual(len(core.sample_indices(50, 10)), core.MIN_SAMPLE_PAGES)
        picked = core.sample_indices(400, 15)
        self.assertEqual((len(picked), len(set(picked)), picked[0]), (60, 60, 0))
        self.assertGreater(picked[-1], 390)

    def test_analyze_fonts(self):
        make_pdf(self.a, "Chapter", 200, "Section")
        read, total, sizes, h1, h2 = core.analyze_fonts(self.a, 15)
        self.assertEqual((read, total), (30, 200))
        self.assertEqual([s["size"] for s in sizes], [24, 16, 10])
        self.assertEqual([s["pages"] for s in sizes], [30, 30, 30])
        self.assertEqual([s["example"] for s in sizes][:2], ["Chapter 1", "Section 1"])
        self.assertTrue(sizes[2]["body"])
        self.assertTrue(h1[0] <= 24 <= h1[1] and h2[0] <= 16 <= h2[1])

    def test_sampled_pages_are_the_requested_ones(self):
        make_pdf(self.a, "Chapter", 12)
        pages = core.read_pages(self.a, 12, indices=[0, 5, 11])
        self.assertEqual(
            [page[0][0][1] for page in pages], ["Chapter 1", "Chapter 6", "Chapter 12"])

    def test_manual_sizes_and_recreate(self):
        make_pdf(self.a, "Chapter", 2, "Section")
        full = [[1, "a", 1], [2, "Chapter 1", 1], [3, "Section 1", 1],
                [2, "Chapter 2", 2], [3, "Section 2", 2]]
        core.process_file(self.a)
        self.assertEqual(toc(self.a), full)
        only_16 = core.Options(h1=(16, 16))
        core.process_file(self.a, options=only_16)
        self.assertEqual(toc(self.a), full)  # без перестворення нічого не змінюється
        core.process_file(self.a, options=core.Options(h1=(16, 16), recreate=True))
        self.assertEqual(toc(self.a), [[1, "a", 1], [2, "Section 1", 1], [2, "Section 2", 2]])
        core.process_file(self.a, options=core.Options(recreate=True))
        self.assertEqual(toc(self.a), full)

    def test_recreate_keeps_bookmarks_when_nothing_found(self):
        core.process_file(self.a)
        before = toc(self.a)
        core.process_file(self.a, options=core.Options(h1=(50, 60), recreate=True))
        self.assertEqual(toc(self.a), before)

    def test_failed_or_stopped_merge_writes_nothing(self):
        out = os.path.join(self.dir, "out.pdf")
        bad = os.path.join(self.dir, "bad.pdf")
        with open(bad, "w") as f:
            f.write("junk")
        with self.assertRaises(Exception):
            core.merge_files([self.a, bad], out)
        stop = threading.Event()
        stop.set()
        with self.assertRaises(core.Cancelled):
            core.merge_files([self.a, self.b], out, stop)
        self.assertFalse(os.path.exists(out))


if __name__ == "__main__":
    unittest.main()
