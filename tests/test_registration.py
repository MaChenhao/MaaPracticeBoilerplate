"""Check that custom actions and recognitions used in pipelines are registered in agent/.

Run: python3 -m unittest tests/test_registration.py -v
"""
import re
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from check_pipeline import load_jsonc  # noqa: E402

ROOT = TESTS_DIR.parent
DEFAULT_PIPELINE_DIR = ROOT / "assets" / "resource" / "pipeline"
DEFAULT_AGENT_DIR = ROOT / "agent"


def referenced_customs(pipeline_dir: Path, kind: str) -> set[str]:
    names: set[str] = set()
    for path in sorted(Path(pipeline_dir).glob("*.json")):
        data = load_jsonc(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            continue
        for node in data.values():
            if isinstance(node, dict) and isinstance(node.get(kind), str) and node[kind]:
                names.add(node[kind])
    return names


def registered_customs(agent_dir: Path, kind: str) -> set[str]:
    pattern = re.compile(rf'@AgentServer\.{re.escape(kind)}\(\s*(["\'])([^"\']+)\1\s*\)')
    names: set[str] = set()
    for path in sorted(Path(agent_dir).glob("*.py")):
        text = path.read_text(encoding="utf-8-sig")
        names.update(match.group(2) for match in pattern.finditer(text))
    return names


def find_missing_registrations(
    pipeline_dir: Path = DEFAULT_PIPELINE_DIR,
    agent_dir: Path = DEFAULT_AGENT_DIR,
    kind: str = "custom_action",
) -> set[str]:
    return referenced_customs(pipeline_dir, kind) - registered_customs(agent_dir, kind)


class TestCustomRegistration(unittest.TestCase):
    def test_every_custom_action_is_registered(self):
        self.assertEqual(
            find_missing_registrations(DEFAULT_PIPELINE_DIR, DEFAULT_AGENT_DIR, "custom_action"),
            set(),
        )

    def test_every_custom_recognition_is_registered(self):
        self.assertEqual(
            find_missing_registrations(
                DEFAULT_PIPELINE_DIR, DEFAULT_AGENT_DIR, "custom_recognition"
            ),
            set(),
        )

    def test_single_and_double_quotes_and_jsonc_and_missing_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pipe_dir = root / "pipeline"
            agent_dir = root / "agent"
            pipe_dir.mkdir()
            agent_dir.mkdir()

            (pipe_dir / "sample.json").write_text(
                '{\n'
                '  // custom action comment\n'
                '  "ActOk": {"action": "Custom", "custom_action": "ok_single", "expected": "a//b"},\n'
                '  "ActMissing": {"action": "Custom", "custom_action": "missing_act"},\n'
                '  "RecoOk": {"recognition": "Custom", "custom_recognition": "ok_double"}\n'
                '}\n',
                encoding="utf-8",
            )
            (agent_dir / "a.py").write_text(
                "@AgentServer.custom_action('ok_single')\nclass A: pass\n",
                encoding="utf-8",
            )
            (agent_dir / "b.py").write_text(
                '@AgentServer.custom_recognition( "ok_double" )\nclass B: pass\n',
                encoding="utf-8",
            )

            self.assertEqual(
                find_missing_registrations(pipe_dir, agent_dir, "custom_action"),
                {"missing_act"},
            )
            self.assertEqual(
                find_missing_registrations(pipe_dir, agent_dir, "custom_recognition"),
                set(),
            )


if __name__ == "__main__":
    unittest.main()
