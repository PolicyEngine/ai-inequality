"""Scripts that a text or the Makefile runs by path start that way, and with ``-m``."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = re.compile(r"python3? analysis/(\w+)\.py")
TEXTS = [
    ROOT / "Makefile",
    ROOT / "README.md",
    ROOT / "analysis" / "AI_SCENARIOS.md",
    *(ROOT / "analysis").glob("*.py"),
]


def documented():
    names = {name for path in TEXTS if path.exists() for name in SCRIPT.findall(path.read_text())}
    # A text may name a script that is no longer here.
    return sorted(name for name in names if (ROOT / "analysis" / f"{name}.py").exists())


def start(name, folder):
    """Import a script as Python starts it, without running its main block.

    ``python analysis/x.py`` puts ``analysis`` on the path, and ``-m`` the root.
    """
    code = (
        f"import runpy, sys; sys.path[0] = {str(folder)!r}; "
        f"sys.argv = [{name!r}]; "
        + (
            f"runpy.run_module('analysis.{name}', run_name='started')"
            if folder == ROOT
            else f"runpy.run_path({str(folder / (name + '.py'))!r}, run_name='started')"
        )
    )
    return subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)


def check(done):
    missing = re.search(r"No module named '(\w+)'\s*$", done.stderr)
    if missing and missing[1] != "analysis" and not (ROOT / "analysis" / f"{missing[1]}.py").exists():
        pytest.skip(f"{missing[1]} isn't installed")
    assert done.returncode == 0, done.stderr


def test_the_paper_and_comparison_commands_are_found():
    assert {
        "compare_data_builds", "emit_paper_values", "paper_figures", "reconcile_budget_lab"
    } <= set(documented())


@pytest.mark.parametrize("folder", [ROOT / "analysis", ROOT], ids=["by path", "with -m"])
@pytest.mark.parametrize("name", documented())
def test_a_script_starts(name, folder):
    check(start(name, folder))
