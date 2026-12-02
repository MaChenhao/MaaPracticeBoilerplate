"""Root entry point forwarding to tools/configure.py without module-name shadowing."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_TOOLS_CONFIGURE = Path(__file__).resolve().parent / "tools" / "configure.py"


def _load_tools_configure():
    spec = importlib.util.spec_from_file_location("_maa_tools_configure", _TOOLS_CONFIGURE)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load {_TOOLS_CONFIGURE}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


if __name__ == "__main__":
    raise SystemExit(_load_tools_configure().main())
