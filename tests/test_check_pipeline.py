"""Unit tests for tests/check_pipeline.py (stdlib only).

Run: python3 -m unittest tests/test_check_pipeline.py -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_pipeline import (  # noqa: E402
    anchors_defined,
    check_bundle,
    load_jsonc,
    load_nodes,
    parse_ref,
)

_TMP = []


def _tmpdir():
    t = tempfile.TemporaryDirectory()
    _TMP.append(t)
    return Path(t.name)


def _touch_images(root, images):
    for rel in images:
        p = root / "image" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"")


def make_bundle(nodes, images):
    return make_split_bundle([nodes], images)


def make_split_bundle(files, images=()):
    root = _tmpdir()
    (root / "pipeline").mkdir()
    (root / "image").mkdir()
    for i, nodes in enumerate(files):
        (root / "pipeline" / f"f{i}.json").write_text(
            json.dumps(nodes, ensure_ascii=False), encoding="utf-8"
        )
    _touch_images(root, images)
    return root


class CheckPipelineTest(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        while _TMP:
            _TMP.pop().cleanup()

    def test_clean_bundle_has_no_errors(self):
        d = make_bundle({"A": {"next": ["B", "[JumpBack]C"]}, "B": {}, "C": {}}, [])
        self.assertEqual(check_bundle(d), [])

    def test_missing_next_target_reported(self):
        errs = check_bundle(make_bundle({"A": {"next": ["Nope"]}}, []))
        self.assertTrue(any("A.next" in e and "Nope" in e for e in errs), errs)

    def test_on_error_as_bare_string(self):
        errs = check_bundle(make_bundle({"A": {"on_error": "Nope"}}, []))
        self.assertTrue(any("A.on_error" in e for e in errs), errs)

    def test_object_form_next_item(self):
        d = make_bundle({"A": {"next": [{"name": "B", "jump_back": True}]}, "B": {}}, [])
        self.assertEqual(check_bundle(d), [])

    def test_parse_ref_stacked_prefixes(self):
        self.assertEqual(
            parse_ref("[JumpBack][Anchor]X"), (frozenset({"JumpBack", "Anchor"}), "X")
        )

    def test_parse_ref_object_form(self):
        self.assertEqual(
            parse_ref({"name": "X", "anchor": True}), (frozenset({"Anchor"}), "X")
        )

    def test_anchor_ref_needs_definition(self):
        errs = check_bundle(make_bundle({"A": {"next": ["[Anchor]Ret"]}}, []))
        self.assertTrue(any("Ret" in e for e in errs), errs)
        ok = make_bundle(
            {"A": {"next": ["[Anchor]Ret"]}, "S": {"anchor": {"Ret": "A"}}}, []
        )
        self.assertEqual(check_bundle(ok), [])

    def test_anchor_dict_value_must_be_node_or_empty(self):
        errs = check_bundle(make_bundle({"S": {"anchor": {"Ret": "Ghost", "Old": ""}}}, []))
        self.assertTrue(any("Ghost" in e for e in errs), errs)
        self.assertFalse(any("Old" in e for e in errs), errs)

    def test_anchor_string_and_list_forms(self):
        self.assertEqual(
            anchors_defined({"a": {"anchor": "X"}, "b": {"anchor": ["Y", "Z"]}}),
            {"X", "Y", "Z"},
        )

    def test_template_file_and_folder(self):
        d = make_bundle(
            {"A": {"template": "a.png"}, "B": {"template": ["dir"]}},
            ["a.png", "dir/x.png"],
        )
        self.assertEqual(check_bundle(d), [])
        self.assertTrue(check_bundle(make_bundle({"A": {"template": "missing.png"}}, [])))

    def test_template_inside_any_of(self):
        nodes = {
            "A": {
                "recognition": "Or",
                "any_of": [{"recognition": "TemplateMatch", "template": "gone"}],
            }
        }
        errs = check_bundle(make_bundle(nodes, []))
        self.assertTrue(any("gone" in e for e in errs), errs)

    def test_duplicate_node_across_files_raises(self):
        with self.assertRaises(AssertionError):
            load_nodes(make_split_bundle([{"A": {}}, {"A": {}}]) / "pipeline")

    def test_jsonc_comments_stripped_without_breaking_strings(self):
        root = _tmpdir()
        (root / "pipeline").mkdir()
        (root / "image").mkdir()
        (root / "pipeline" / "f0.json").write_text(
            '{\n'
            '  // line comment\n'
            '  "A": {\n'
            '    "expected": ["https://example.com//x", "/*keep*/"], /* inline */\n'
            '    "next": ["B"]\n'
            '  },\n'
            '  "B": {}\n'
            '}\n',
            encoding="utf-8",
        )
        self.assertEqual(check_bundle(root), [])
        nodes = load_nodes(root / "pipeline")
        self.assertEqual(nodes["A"]["expected"], ["https://example.com//x", "/*keep*/"])

    def test_jsonc_escaped_quotes_and_multiline_block_comments(self):
        parsed = load_jsonc(
            '{\n'
            '  /* block\n'
            '     comment */\n'
            '  "text": "quote \\" // not a comment /* still string */",\n'
            '  "arr": [1, 2, ],\n'
            '}\n'
        )
        self.assertEqual(
            parsed,
            {"text": 'quote " // not a comment /* still string */', "arr": [1, 2]},
        )


if __name__ == "__main__":
    unittest.main()
