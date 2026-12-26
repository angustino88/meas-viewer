"""Makes the Word file of Download template in the knowledge, from knowledge-template.md: python template.py

It looks like the manual, but has its own footer. Commit the file: the web pages are built with it.
"""

import os
import subprocess
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
TARGET = HERE / "../../frontend/src/features/assistant/knowledge-template.docx"
MADE = HERE / "build" / "knowledge-template.docx"
FOOTER = (b"Meadas, user manual", b"Knowledge for Meadas")

MADE.parent.mkdir(exist_ok=True)
subprocess.run(
    [os.environ.get("PANDOC", "pandoc"), "knowledge-template.md", "-o", MADE]
    + ["--reference-doc", "word-template.docx"],
    cwd=HERE,
    env={**os.environ, "SOURCE_DATE_EPOCH": "1735689600"},  # the same text gives the same file
    check=True,
)
changed = 0
with zipfile.ZipFile(MADE) as old, zipfile.ZipFile(TARGET, "w", zipfile.ZIP_DEFLATED) as new:
    for part in old.infolist():
        content = old.read(part)
        if part.filename.startswith("word/footer"):
            changed += content.count(FOOTER[0])
            content = content.replace(*FOOTER)
        new.writestr(zipfile.ZipInfo(part.filename), content, zipfile.ZIP_DEFLATED)
if not changed:
    raise SystemExit("word-template.docx has another footer now. Change FOOTER here.")
