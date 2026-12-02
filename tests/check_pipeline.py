"""General MaaFramework pipeline checker (stdlib only).

Checks one resource bundle (a dir containing pipeline/ and image/):
  - node names are unique across all pipeline/*.json files (JSON and JSONC)
  - every next / on_error reference resolves to a node
  - every [Anchor]X reference has some node that sets anchor X
  - every object-form anchor value names an existing node (or is "" = clear)
  - every template (also inside Or/And sub-recognitions) exists under image/

Usage: python3 tests/check_pipeline.py [resource_dir ...]
       (default: assets/resource)
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BUNDLE = ROOT / "assets" / "resource"
REF_FIELDS = ("next", "on_error")
_PREFIX = re.compile(r"^\[(\w+)\]")
_OBJ_ATTRS = {"jump_back": "JumpBack", "anchor": "Anchor"}


def _drop_comments(text: str) -> str:
    out: list[str] = []
    i, n = 0, len(text)
    in_string = False
    while i < n:
        c = text[i]
        if in_string:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_string = False
            i += 1
        elif c == '"':
            in_string = True
            out.append(c)
            i += 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = n if end == -1 else end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _drop_trailing_commas(text: str) -> str:
    out: list[str] = []
    i, n = 0, len(text)
    in_string = False
    while i < n:
        c = text[i]
        if in_string:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_string = False
        elif c == '"':
            in_string = True
            out.append(c)
        elif c == ",":
            j = i + 1
            while j < n and text[j].isspace():
                j += 1
            if j >= n or text[j] not in "]}":
                out.append(c)
        else:
            out.append(c)
        i += 1
    return "".join(out)


def strip_jsonc(text: str) -> str:
    """Strip // and /* */ comments and trailing commas outside JSON strings."""
    return _drop_trailing_commas(_drop_comments(text))


def load_jsonc(text: str):
    """Parse JSON or JSONC text into Python objects."""
    return json.loads(strip_jsonc(text))


def load_nodes(pipeline_dir):
    """Merge all *.json in pipeline_dir into one {name: body} dict."""
    nodes, origin = {}, {}
    for f in sorted(Path(pipeline_dir).glob("*.json")):
        for name, body in load_jsonc(f.read_text(encoding="utf-8-sig")).items():
            assert name not in nodes, (
                f"duplicate node {name!r} in {origin[name]} and {f.name}"
            )
            nodes[name], origin[name] = body, f.name
    return nodes


def as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def parse_ref(ref):
    """Return (attrs, bare_name) for a next/on_error item (str or object)."""
    if isinstance(ref, dict):
        attrs = {v for k, v in _OBJ_ATTRS.items() if ref.get(k)}
        return frozenset(attrs), ref["name"]
    attrs = set()
    while m := _PREFIX.match(ref):
        attrs.add(m.group(1))
        ref = ref[m.end():]
    return frozenset(attrs), ref


def anchors_defined(nodes):
    """Anchor names set by any node (dict entries with "" only clear)."""
    names = set()
    for body in nodes.values():
        if not isinstance(body, dict):
            continue
        anchor = body.get("anchor")
        if isinstance(anchor, dict):
            names |= {k for k, v in anchor.items() if v}
        else:
            names |= set(as_list(anchor))
    return names


def _templates(value):
    """Yield every template value found anywhere inside a node body."""
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "template":
                yield from as_list(v)
            else:
                yield from _templates(v)
    elif isinstance(value, list):
        for v in value:
            yield from _templates(v)


def _check_refs(nodes, anchors):
    errs = []
    for name, body in nodes.items():
        if not isinstance(body, dict):
            continue
        for field in REF_FIELDS:
            for ref in as_list(body.get(field)):
                attrs, target = parse_ref(ref)
                if "Anchor" in attrs:
                    if target not in anchors:
                        errs.append(
                            f"{name}.{field} -> [Anchor]{target}: no node sets anchor {target!r}"
                        )
                elif target not in nodes:
                    errs.append(f"{name}.{field} -> missing node {target!r}")
    return errs


def _check_anchor_values(nodes):
    errs = []
    for name, body in nodes.items():
        if not isinstance(body, dict):
            continue
        anchor = body.get("anchor")
        if isinstance(anchor, dict):
            for key, value in anchor.items():
                if value and value not in nodes:
                    errs.append(f"{name}.anchor[{key!r}] -> missing node {value!r}")
    return errs


def _check_templates(nodes, image_dir):
    errs = []
    for name, body in nodes.items():
        for tpl in _templates(body):
            if not (image_dir / tpl).exists():
                errs.append(f"{name}.template -> missing image {tpl!r}")
    return errs


def check_bundle(resource_dir):
    """Return a list of error strings for the bundle; empty means clean."""
    resource_dir = Path(resource_dir)
    try:
        nodes = load_nodes(resource_dir / "pipeline")
    except AssertionError as exc:
        return [str(exc)]
    return (
        _check_refs(nodes, anchors_defined(nodes))
        + _check_anchor_values(nodes)
        + _check_templates(nodes, resource_dir / "image")
    )


def main(argv):
    dirs = [Path(a) for a in argv] or [DEFAULT_BUNDLE]
    failed = False
    for d in dirs:
        errs = check_bundle(d)
        for e in errs:
            print(f"ERROR {d}: {e}")
        if errs:
            failed = True
        else:
            print(f"OK {d}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
