"""Subprocess entry point. Read one original and write UTF-8 JSON to stdout."""

import io
import json
import re
import sys
import zipfile
from pathlib import Path


def word(raw: bytes) -> str:
    from defusedxml.ElementTree import fromstring

    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        items = archive.infolist()
        if (
            len(items) > 3000
            or sum(i.file_size for i in items) > 100 * 1024 * 1024
            or any(i.flag_bits & 1 or i.filename.lower().endswith("vbaproject.bin") for i in items)
        ):
            raise ValueError("unsafe_archive")
        if "[Content_Types].xml" not in archive.namelist():
            raise ValueError("invalid_docx")
        root = fromstring(archive.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    body = root.find(ns + "body")
    if body is None:
        raise ValueError("invalid_docx")
    result = []
    for element in body:
        if element.tag == ns + "p":
            text = "".join(node.text or "" for node in element.iter(ns + "t"))
            style = element.find(f"{ns}pPr/{ns}pStyle")
            if style is not None and style.get(ns + "val", "").lower().startswith("heading"):
                text = "## " + text
            result.append(text)
        if element.tag == ns + "tbl":
            for row in element.findall(ns + "tr"):
                result.append(
                    " | ".join(
                        "".join(t.text or "" for t in cell.iter(ns + "t"))
                        for cell in row.findall(ns + "tc")
                    )
                )
    return "\n\n".join(result)


def parse(raw: bytes, kind: str, limit: int) -> list[str]:
    if kind == "pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            raise ValueError("encrypted_pdf")
        if len(reader.pages) > limit:
            raise ValueError("too_many_pages")
        pages = [page.extract_text() for page in reader.pages]
    elif kind == "docx":
        pages = [word(raw)]
    elif kind in ("txt", "md"):
        pages = [raw.decode("utf-8-sig")]
    else:
        raise ValueError("unsupported_format")
    pages = [re.sub(r"\r\n?", "\n", p).strip() for p in pages]
    if not any(pages):
        raise ValueError("no_searchable_text")
    if any("\0" in p for p in pages) or sum(map(len, pages)) > 12_000_000:
        raise ValueError("invalid_text")
    return pages


if __name__ == "__main__":
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (768 * 1024**2, 768 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (30, 31))
    try:
        result = parse(Path(sys.argv[1]).read_bytes(), sys.argv[2], int(sys.argv[3]))
        print(json.dumps({"pages": result}, ensure_ascii=True))
    except Exception as exc:  # noqa: BLE001 - parser failures never include raw document text
        known = {
            "too_many_pages",
            "encrypted_pdf",
            "no_searchable_text",
            "unsafe_archive",
            "invalid_text",
        }
        print(json.dumps({"error": str(exc) if str(exc) in known else "invalid_document"}))
