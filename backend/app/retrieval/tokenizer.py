"""Tokenization shared by sparse retrieval and the offline embedder."""

import re

_TOKENS = re.compile(r"[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)*|[\u3400-\u9fff]+")
_CJK = re.compile(r"[\u3400-\u9fff]")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|[_-]")
_STOP = set("a an the is are was how what when where why of or and to for in on it can do".split())
_STOP.add("does")
_CJK_STOP = re.compile("请问|如何|怎么|什么|哪些|[的了吗呢是在和与请]")


def tokenize(text: str) -> list[str]:
    """Keep original spelling for display. Callers case-fold for matching."""
    tokens = []
    for raw in _TOKENS.findall(text):
        if _CJK.match(raw):
            for run in _CJK_STOP.split(raw):
                tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
                tokens.extend(run)
            continue
        if raw.casefold() not in _STOP:
            tokens.append(raw)
        parts = _CAMEL.split(raw)
        if len(parts) > 1 and not raw.lower().startswith("0x"):
            tokens.extend(part for part in parts if part and part.casefold() not in _STOP)
    return tokens


def technical_terms(text: str) -> set[str]:
    return {
        raw.casefold()
        for raw in _TOKENS.findall(text)
        if raw.lower().startswith("0x")
        or "_" in raw
        or ("-" in raw and any(ch.isdigit() for ch in raw))
    }
