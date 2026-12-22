"""paper/main.pdf is built from the committed sources (analysis/paper_inputs.py)."""

import pytest

from analysis import paper_inputs

SOURCES = (
    "main.tex",
    "sections/intro.tex",
    "refs.bib",
    "values_generated.tex",
    "tables_generated.tex",
    "figures/states.pdf",
)


@pytest.fixture
def paper(tmp_path):
    for name in (*SOURCES, "main.pdf", "main.aux"):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(name)
    return tmp_path


def test_the_committed_pdf_is_built_from_the_committed_sources():
    stamp = paper_inputs.PAPER / paper_inputs.STAMP
    assert stamp.exists(), "build the paper with `make paper`"
    assert stamp.read_text().strip() == paper_inputs.digest(), (
        "a source changed after the PDF was built; run `make paper`"
    )


def test_the_digest_covers_the_papers_sources():
    names = paper_inputs.input_files()
    assert {"main.tex", "values_generated.tex", "tables_generated.tex"} <= set(names)
    assert sum(name.startswith("sections/") for name in names) == 9
    assert sum(name.startswith("figures/") for name in names) == 6


@pytest.mark.parametrize("name", SOURCES)
def test_the_digest_moves_with_each_sources_contents_and_name(paper, name):
    assert paper_inputs.input_files(paper) == sorted(SOURCES)
    before = paper_inputs.digest(paper)
    (paper / name).write_text("changed")
    changed = paper_inputs.digest(paper)
    (paper / name).unlink()
    assert len({before, changed, paper_inputs.digest(paper)}) == 3


def test_a_renamed_source_moves_the_digest(paper):
    before = paper_inputs.digest(paper)
    (paper / "sections/intro.tex").rename(paper / "sections/opening.tex")
    assert paper_inputs.digest(paper) != before


def test_write_stores_the_digest_and_build_products_do_not_move_it(paper):
    before = paper_inputs.digest(paper)
    paper_inputs.main([], paper_dir=paper)
    assert not (paper / paper_inputs.STAMP).exists()
    paper_inputs.main(["--write"], paper_dir=paper)
    assert (paper / paper_inputs.STAMP).read_text() == before + "\n"
    (paper / "main.pdf").write_text("rebuilt")
    assert paper_inputs.digest(paper) == before
