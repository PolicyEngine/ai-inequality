"""Fix two things in the rendered HTML that the /paper iframe needs.

The /paper page frames the manuscript in an iframe that runs no scripts, so
anything Quarto does with JavaScript never happens there.

- Wide figures and tables scroll sideways inside their own box on a narrow
  screen. A box that scrolls needs focus for the arrow keys to move it, and
  Quarto gives those boxes none, so this adds tabindex="0" to each one.
- Quarto's link-external-newwindow option works by script. A link that opens
  in the frame would replace the paper, so this gives every external link
  target="_blank" and rel="noopener noreferrer" in the HTML itself.

It runs as the project's post-render step and changes only the HTML output.
"""

import os
import re
from pathlib import Path

BOX = re.compile(r'<div aria-describedby="(?:fig|tbl)-[\w-]+?-caption-[0-9a-f-]+"')
EXTERNAL = re.compile(r'<a href="https?://[^"]*"(?![^>]*\btarget=)')


def focusable(html: str) -> str:
    return BOX.sub(lambda m: m.group(0) + ' tabindex="0"', html)


def new_tab(html: str) -> str:
    return EXTERNAL.sub(lambda m: m.group(0) + ' target="_blank" rel="noopener noreferrer"', html)


def main():
    files = os.environ.get("QUARTO_PROJECT_OUTPUT_FILES", "").split("\n")
    for name in filter(None, files):
        path = Path(name)
        if path.suffix != ".html":
            continue
        text = path.read_text(encoding="utf-8")
        boxed = focusable(text)
        assert boxed != text, f"no figure or table boxes found in {path}"
        linked = new_tab(boxed)
        assert linked != boxed, f"no external links found in {path}"
        path.write_text(linked, encoding="utf-8")


if __name__ == "__main__":
    main()
