"""Parse supported uploads into source-located sections."""

from __future__ import annotations

import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

_CODE_TYPES = {"py", "ts", "tsx", "js", "c", "h", "go", "rs"}
_TEXT_TYPES = {"txt", "log", "csv", "json"}
_HEADING = re.compile(r"^ {0,3}(#{1,3})[ \t]+(.+?)\s*$")
_FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})(.*)$")
_DECLARATION = re.compile(
    r"^(?:(?:export|default|async|pub(?:\([^)]*\))?|unsafe|static|inline|const)\s+)*"
    r"(?:(?:def|class|function|func|fn|struct|enum|trait|impl|interface)\s+"
    r"|[\w*]+[ \t]+[*\w \t]*\w[ \t]*\([^;]*\)[ \t]*(?:\{)?[ \t]*$"
    r"|(?:const|let|var)\s+\w+\s*=.*=>)"
)


@dataclass(frozen=True, slots=True)
class ParsedSection:
    text: str
    char_start: int
    heading_path: str = ""
    page_no: int | None = None
    line_start: int | None = None
    protected: bool = False


def get_file_type(filename: str) -> str:
    """Return the lowercase extension used in document records."""
    file_type = Path(filename).suffix.lower().lstrip(".")
    if file_type not in _CODE_TYPES | _TEXT_TYPES | {"md", "pdf"}:
        raise ValueError(f"Unsupported file type: {filename}")
    return file_type


def _located_sections(text: str, *, markdown: bool, code: bool) -> list[ParsedSection]:
    sections: list[ParsedSection] = []
    headings: list[tuple[int, str]] = []
    fence: str | None = None
    section_start = offset = 0
    section_line = 1
    previous_blank = False

    def flush(end: int) -> None:
        content = text[section_start:end]
        if content.strip():
            sections.append(
                ParsedSection(
                    text=content,
                    char_start=section_start,
                    heading_path=" > ".join(heading for _, heading in headings),
                    line_start=section_line,
                    protected=fence is not None,
                )
            )

    for line_no, line in enumerate(text.splitlines(keepends=True), start=1):
        logical_line = line.rstrip("\r\n")
        marker = _FENCE.match(logical_line) if markdown else None
        if fence is not None:
            if (
                marker
                and marker[1][0] == fence[0]
                and len(marker[1]) >= len(fence)
                and not marker[2].strip()
            ):
                flush(offset + len(line))
                section_start, section_line = offset + len(line), line_no + 1
                fence = None
        else:
            heading = _HEADING.match(logical_line) if markdown else None
            if heading or marker or (code and (previous_blank or _DECLARATION.match(logical_line))):
                flush(offset)
                section_start, section_line = offset, line_no
            if heading:
                level = len(heading[1])
                while headings and headings[-1][0] >= level:
                    headings.pop()
                title = re.sub(r"[ \t]+#+[ \t]*$", "", heading[2]).strip()
                headings.append((level, title))
            if marker:
                fence = marker[1]
        previous_blank = not logical_line.strip()
        offset += len(line)

    flush(offset)
    return sections


def _pdf_sections(content: bytes) -> list[ParsedSection]:
    sections: list[ParsedSection] = []
    offset = 0
    try:
        for page_no, page in enumerate(PdfReader(BytesIO(content)).pages, start=1):
            # PDF offsets refer to the extracted pages joined by two newlines.
            text = (page.extract_text() or "").replace("\r\n", "\n").replace("\r", "\n")
            text = "\n".join(line.rstrip() for line in text.split("\n")).strip()
            if text:
                sections.append(ParsedSection(text, offset, page_no=page_no))
            offset += len(text) + 2
    except PdfReadError as error:
        raise ValueError("Unable to read PDF") from error
    return sections


def parse_document(filename: str, content: str | bytes) -> list[ParsedSection]:
    """Parse an upload, keeping character offsets into the decoded source text."""
    file_type = get_file_type(filename)
    if file_type == "pdf":
        if not isinstance(content, bytes):
            raise ValueError("PDF parsing requires file bytes")
        return _pdf_sections(content)

    text = content.decode("utf-8-sig") if isinstance(content, bytes) else content
    return _located_sections(text, markdown=file_type == "md", code=file_type in _CODE_TYPES)
