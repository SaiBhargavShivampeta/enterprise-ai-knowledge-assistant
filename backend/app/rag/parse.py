"""Parse a single PDF in a disposable process with bounded output."""

import io
import json
import sys

from pypdf import PdfReader


def extract(raw):
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (12, 12))
    pdf = PdfReader(io.BytesIO(raw))
    if pdf.is_encrypted or len(pdf.pages) > 150:
        raise ValueError()
    rows = []
    for i, page in enumerate(pdf.pages):
        text = " ".join((page.extract_text() or "").split())
        for offset in range(0, len(text), 620):
            rows.append((i, text[offset : offset + 720]))
            if len(rows) > 500:
                raise ValueError()
            if offset + 720 >= len(text):
                break
    if not rows:
        raise ValueError()
    return len(pdf.pages), rows


if __name__ == "__main__":
    from pypdf.errors import PdfReadError

    try:
        print(json.dumps(extract(sys.stdin.buffer.read())))
    except (PdfReadError, ValueError):
        sys.exit(42)
