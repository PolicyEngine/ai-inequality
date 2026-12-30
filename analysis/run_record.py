"""What a run records about itself: its date, the labor income it moved, its code and data.

A saved result carries these facts so that a reader, or ``join_sweep``, can
tell when its figures are from and whether two files share one setup:

- ``run_date``: the UTC date the script wrote this record;
- ``labor_income_vars``: the income variables the shift cut;
- ``code_commit``: the commit of the code that ran, ending in ``-dirty`` when a
  Python file under ``analysis/`` differed from it, or None outside a git checkout;
- ``dataset_sha256``: the sha256 of the data file the simulation loaded, or None
  when neither policyengine nor a local file gives one.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from datetime import datetime, timezone

from .labor_inputs import LABOR_VARS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRTY = "-dirty"


def _git(root, *args):
    """What a read-only git command prints, or None where it fails."""
    try:
        done = subprocess.run(
            ["git", "-C", root, *args], capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return done.stdout.strip()


def code_commit(root=ROOT):
    """The commit checked out in ``root``, marked where its Python code has changed.

    Counts new files as changes too. Saved outputs don't count: a run writes them.
    """
    commit = _git(root, "rev-parse", "HEAD")
    if not commit:
        return None
    # Names new files whatever the user's status.showUntrackedFiles says.
    changed = _git(
        root, "status", "--porcelain", "--untracked-files=all", "--", "analysis/*.py"
    )
    return commit if changed == "" else commit + DIRTY


def file_sha256(path):
    """The sha256 of the file at ``path``."""
    with open(path, "rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def is_sha256(value):
    """Whether ``value`` is a sha256 in hex, not a placeholder for one."""
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def dataset_sha256(bundle):
    """The sha256 of the data file behind a run, from its policyengine record.

    policyengine hashes an explicit local file itself
    (``runtime_dataset_sha256``). Without that, hashes the local file the record
    names. Never falls back on ``certified_data_artifact_sha256``: policyengine
    5.0.1 writes the release's there whatever file it loads.
    """
    recorded = bundle.get("runtime_dataset_sha256")
    if is_sha256(recorded):
        return recorded
    for field in ("runtime_dataset_source", "runtime_dataset_uri"):
        path = bundle.get(field)
        if path and os.path.isfile(path):
            return file_sha256(path)
    return None


def without_location(record, digest):
    """A run's record, less the path and name of a local data file.

    ``digest`` is the file's sha256. A comparison of two records must compare
    their digests too: the same file at two paths, or under two names, is the
    same data. policyengine takes a local file's dataset name from its file name.
    Without a digest the path is all that names a local file, so it stays. A
    release's address, such as ``hf://...``, and its name always stay.
    """
    if not is_sha256(digest):
        return dict(record)
    same = {key: value for key, value in record.items() if key != "runtime_dataset_source"}
    for address, name in (
        ("dataset_uri", "dataset_name"),
        ("runtime_dataset_uri", "runtime_dataset"),
    ):
        uri = same.get(address)
        if isinstance(uri, str) and ("://" not in uri or uri.startswith("file://")):
            same[address] = "a local file"
            if name in same:
                same[name] = "a local file"
    if isinstance(same.get("policyengine_bundle"), dict):
        same["policyengine_bundle"] = without_location(same["policyengine_bundle"], digest)
    return same


def run_source(bundle):
    """What a simulation ran on: its policyengine record and its data file's sha256.

    Refuses a simulation whose data file nothing identifies: two files without a
    sha256 would look the same.
    """
    digest = dataset_sha256(bundle or {})
    if not digest:
        raise RuntimeError(
            "nothing identifies the data file this simulation loaded: its policyengine "
            "record holds no runtime_dataset_sha256 and names no local file"
        )
    return {**bundle, "dataset_sha256": digest}


def require_same_source(baseline, bundle):
    """Raise unless a later simulation ran on what the baseline ran on.

    ``baseline`` is the baseline's ``run_source``. A run loads its data once per
    shift and records only the baseline's, so a file replaced during a long run
    would otherwise give shifts measured against another file.
    """
    source = run_source(bundle)
    changed = [
        f"{key} was {baseline.get(key)!r} and is now {source.get(key)!r}"
        for key in sorted(baseline.keys() | source.keys())
        if baseline.get(key) != source.get(key)
    ]
    if changed:
        raise RuntimeError(
            "the data or model changed since the baseline ran: " + "; ".join(changed)
        )


def run_record(bundle):
    """The four facts, for a result file's ``metadata``."""
    return {
        "run_date": datetime.now(timezone.utc).date().isoformat(),
        "labor_income_vars": list(LABOR_VARS),
        "code_commit": code_commit(),
        "dataset_sha256": dataset_sha256(bundle or {}),
    }
