"""Text positions always index the immutable, normalized version text."""

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from apps.api.database import settings
from packages.rag import models


@dataclass
class Passage:
    content: str
    start_offset: int
    end_offset: int
    section: str | None
    page: int | None


def extract(path: Path, kind: str) -> list[str]:
    script = Path(__file__).with_name("parse_file.py")
    child = subprocess.run(
        [sys.executable, "-I", str(script), str(path.resolve()), kind, str(settings.max_pages)],
        check=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=45,
        env={
            k: v
            for k, v in os.environ.items()
            if k.upper() in {"SYSTEMROOT", "TEMP", "TMP", "WINDIR", "PATH"}
        },
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    if child.returncode:
        raise ValueError("parser_limit")
    data = json.loads(child.stdout)
    if "error" in data:
        raise ValueError(data["error"])
    pages: list[str] = data["pages"]
    return pages


def split(pages: list[str], pdf: bool = False) -> list[Passage]:
    size = settings.chunk_tokens
    overlap = settings.chunk_overlap
    if overlap >= size:
        raise ValueError("invalid_overlap")
    chunks = []
    base = 0
    section = None
    for page_number, page in enumerate(pages, 1):
        # Keep headings with their sections. Within each section prefer paragraph,
        # sentence and whitespace boundaries in that order.
        starts = [m.start() for m in re.finditer(r"(?m)^#{1,6}[ \t]+\S", page)]
        boundaries = sorted({0, *starts, len(page)})
        for left, right in pairwise(boundaries):
            source = page[left:right]
            if left in starts:
                section = source.splitlines()[0].lstrip("# ").strip()[:240]
            spans = models.tokenizer().encode(source, add_special_tokens=False).offsets
            pos = 0
            while pos < len(spans):
                end = min(pos + size, len(spans))
                if end < len(spans):
                    floor = pos + max(overlap + 1, size * 2 // 3)
                    for sep in ("\n\n", "\n", ". ", " "):
                        best = next(
                            (
                                k
                                for k in range(end, floor - 1, -1)
                                if sep in source[spans[k - 1][1] - 1 : spans[k][0]]
                            ),
                            None,
                        )
                        if best:
                            end = best
                            break
                a, b = spans[pos][0], spans[end - 1][1]
                content = source[a:b]
                if models.count(content) > 510:
                    raise ValueError("model_input_too_long")
                chunks.append(
                    Passage(
                        content,
                        base + left + a,
                        base + left + b,
                        section,
                        page_number if pdf else None,
                    )
                )
                if len(chunks) > settings.max_chunks:
                    raise ValueError("too_many_chunks")
                if end >= len(spans):
                    break
                pos = end - overlap
        base += len(page) + 2
    if not chunks:
        raise ValueError("no_searchable_text")
    return chunks
