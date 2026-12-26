"""The data file behind a saved result: its name and its sha256.

A run on a file that a policyengine release certifies records that release's
``certified_data_build_id`` and ``certified_data_artifact_sha256``. A run on any
other file has neither, and records the file's own ``dataset_sha256`` and its
location, ``dataset_uri``. Microcosm publishes each national build in a folder
named for it, so the location names the build. These helpers read both kinds of
record. ``src/utils/modelMetadata.js`` labels the same names for the pages.
"""

from __future__ import annotations

import re
from datetime import datetime

from .run_record import is_sha256

#: The folder of a Microcosm national build in a data file's location.
RELEASE_FOLDER = re.compile(r"/releases/microcosm-us-\d{4}-national/([^/@]+)/")
#: A build id's last part: a UTC date, with or without the time.
BUILD_STAMP = re.compile(r"(\d{8})(?:T\d{6}Z)?")
#: A commit named in a build id.
COMMIT = re.compile(r"[0-9a-f]{7,40}")


def checked_sha256(value):
    """``value`` if it is a sha256 in hex, and otherwise an error."""
    if not is_sha256(value):
        raise ValueError(f"no sha256 for the data file (found {value!r})")
    return value


def _bundle(metadata):
    return metadata.get("policyengine_bundle") or {}


def _recorded_sha256(metadata):
    """The sha256 of the file that ran, or None where the run didn't record it."""
    return metadata.get("dataset_sha256") or _bundle(metadata).get(
        "runtime_dataset_sha256"
    )


def certified_build_id(metadata):
    """The id of the certified build a run loaded, or None for any other file.

    policyengine 5.0.1 records its release's build whatever file it loads, so a
    recorded sha256 that differs from the certified one means another file ran.
    """
    recorded = _recorded_sha256(metadata)
    if recorded and recorded != metadata.get("certified_data_artifact_sha256"):
        return None
    return metadata.get("certified_data_build_id")


def data_sha256(metadata):
    """The sha256 of the data file behind a saved result.

    Raises where the result records none, so that two results without one never
    pass for results on the same file.
    """
    sha256 = _recorded_sha256(metadata)
    if not sha256 and certified_build_id(metadata):
        sha256 = metadata.get("certified_data_artifact_sha256")
    return checked_sha256(sha256)


def data_build_id(metadata):
    """The name of the data build behind a saved result.

    The certified build's id, or the build's folder in the file's location.
    """
    certified = certified_build_id(metadata)
    if certified:
        return certified
    location = metadata.get("dataset_uri") or _bundle(metadata).get(
        "runtime_dataset_uri"
    )
    folder = RELEASE_FOLDER.search(location or "")
    if folder is None:
        raise ValueError(f"the result names no data build (location {location!r})")
    return folder.group(1)


def data_label(metadata):
    """The data's name to print: its build, or a file's sha256 where it names none."""
    try:
        return data_build_id(metadata)
    except ValueError:
        return f"a data file with sha256 {data_sha256(metadata)}"


def build_parts(build_id):
    """``(commit, date)`` as a build id names them, each None where it doesn't.

    Ids end in ``<commit>-<UTC timestamp>`` or
    ``<commit>-<content hash>-<UTC timestamp>``, and a folder's name can leave
    out the timestamp.
    """
    parts = build_id.split("-")
    built = None
    stamp = BUILD_STAMP.fullmatch(parts[-1])
    if stamp:
        try:
            built = datetime.strptime(stamp.group(1), "%Y%m%d").date()
        except ValueError:
            pass
        else:
            parts = parts[:-1]
    commit = next((part for part in parts if COMMIT.fullmatch(part)), None)
    return commit, built


def check_same_data(a, b, label="the results"):
    """Raise unless two saved results' metadata name one data file.

    Compares sha256s. A result that records only the id of a certified build,
    which never changes, matches a result on the same certified build.
    """
    try:
        first, second = data_sha256(a), data_sha256(b)
    except ValueError:
        first, second = certified_build_id(a), certified_build_id(b)
        if first is None or second is None:
            raise ValueError(f"{label}: a result doesn't record its data file") from None
    if first != second:
        raise ValueError(f"{label} ran on different data files: {first} and {second}")
