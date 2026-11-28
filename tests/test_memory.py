import unittest

from research_memory import memory


class MemoryTests(unittest.TestCase):
    def test_chunk_preserves_long_paragraphs_and_respects_limit(self):
        source = "word " * 500
        chunks = memory._chunk(source, size=100)
        self.assertEqual("".join(chunks).replace(" ", ""), source.strip().replace(" ", ""))
        self.assertTrue(all(0 < len(chunk) <= 100 for chunk in chunks))

    def test_chunk_prefers_paragraph_boundaries(self):
        self.assertEqual(memory._chunk("first paragraph\n\nsecond paragraph", size=30),
                         ["first paragraph", "second paragraph"])

    def test_chunk_rejects_invalid_size(self):
        with self.assertRaises(ValueError):
            memory._chunk("notes", size=0)

    def test_add_study_rejects_empty_inputs(self):
        with self.assertRaises(ValueError):
            memory.add_study("", "notes")
        with self.assertRaises(ValueError):
            memory.add_study("study", "  ")

    def test_add_study_upserts_and_removes_stale_chunks(self):
        class Collection:
            def __init__(self):
                self.saved = {}
            def upsert(self, documents, metadatas, ids):
                for doc, metadata, item_id in zip(documents, metadatas, ids):
                    self.saved[item_id] = (doc, metadata)
            def get(self, where, include):
                return {"ids": [key for key, (_, meta) in self.saved.items()
                                if meta["study"] == where["study"]]}
            def delete(self, ids):
                for item_id in ids:
                    self.saved.pop(item_id, None)

        collection = Collection()
        original = memory.get_collection
        memory.get_collection = lambda: collection
        try:
            self.assertEqual(memory.add_study("pilot study", "one\n\ntwo\n\nthree"), 3)
            self.assertEqual(memory.add_study("pilot study", "updated notes only"), 1)
            self.assertEqual(len(collection.saved), 1)
            self.assertEqual(next(iter(collection.saved.values()))[0], "updated notes only")
        finally:
            memory.get_collection = original


if __name__ == "__main__":
    unittest.main()
