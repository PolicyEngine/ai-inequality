"""Record which sources paper/main.pdf was built from, and which PDF they built.

The digest is one sha256 over the name and contents of every file the PDF is
built from: main.tex, sections/*.tex, any *.bib, the generated values and
tables, and figures/*.pdf. ``make paper`` stores it in paper/main.pdf.inputs
after the PDF builds, with the PDF's own sha256. A test recomputes both, so a
source that changes without a rebuild fails, and so does a PDF swapped later.

Usage:
    python analysis/paper_inputs.py            # print both
    python analysis/paper_inputs.py --write    # store them, after a build
"""

import argparse
import hashlib
from pathlib import Path

PAPER = Path(__file__).resolve().parents[1] / "paper"
STAMP = "main.pdf.inputs"
PATTERNS = (
    "main.tex",
    "sections/*.tex",
    "*.bib",
    "values_generated.tex",
    "tables_generated.tex",
    "figures/*.pdf",
)


def input_files(paper_dir=PAPER):
    """The PDF's source files as sorted names relative to ``paper_dir``."""
    paper_dir = Path(paper_dir)
    return sorted(
        {
            path.relative_to(paper_dir).as_posix()
            for pattern in PATTERNS
            for path in paper_dir.glob(pattern)
        }
    )


def digest(paper_dir=PAPER):
    """One sha256 over each source file's own sha256 and name."""
    total = hashlib.sha256()
    for name in input_files(paper_dir):
        contents = hashlib.sha256((Path(paper_dir) / name).read_bytes()).hexdigest()
        total.update(f"{contents}  {name}\n".encode())
    return total.hexdigest()


def stamp(paper_dir=PAPER):
    """The two lines ``make paper`` stores: the sources' digest and the PDF's sha256."""
    pdf = hashlib.sha256((Path(paper_dir) / "main.pdf").read_bytes()).hexdigest()
    return f"inputs_sha256 {digest(paper_dir)}\npdf_sha256 {pdf}\n"


def main(argv=None, paper_dir=PAPER):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--write", action="store_true", help=f"store both in paper/{STAMP}"
    )
    args = parser.parse_args(argv)
    value = stamp(paper_dir)
    if args.write:
        (Path(paper_dir) / STAMP).write_text(value)
    print(value, end="")


if __name__ == "__main__":
    main()
