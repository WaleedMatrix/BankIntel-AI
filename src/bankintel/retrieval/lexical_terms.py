"""Separate source fields from generated context and derive safe lexical query atoms."""

import hashlib
import re
import unicodedata
from dataclasses import dataclass

from bankintel.documents.identity import Contract
from bankintel.documents.manifest import IngestionManifest, Label
from bankintel.retrieval.contracts import Chunk, fingerprint
from bankintel.retrieval.rendering import render_table
from bankintel.retrieval.search_contracts import RetrievalError, RetrievalIssue

_MAX_ATOMS = 48
_WORD = r"[^\W_]+(?:[-./_][^\W_]+)*"
_QUERY_ATOM = re.compile(f'"([^"]+)"|({_WORD})')
_IDENTIFIER = re.compile(
    r"(?<!\w)(?=[\w./-]*\d)[a-z][a-z0-9]*(?:[-./][a-z0-9]+)+(?![\w./-])",
    re.ASCII,
)
_NUMBER = re.compile(
    r"(?<![\w.])(?:\(\s*)?[+-]?\s*[$£€₹]?\s*[0-9]+(?:,[0-9]{3})*"
    r"(?:\.[0-9]+)?%?(?:\s*\))?(?!\w)"
)


def _normalized(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold().replace("−", "-")


def _reference(value: str) -> str:
    canonical = "".join(value.split()).replace(",", "")
    if canonical.startswith("(") and canonical.endswith(")"):
        canonical = "-" + canonical[1:-1]
    return "biref" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def standalone_exact_lookup(text: str) -> bool:
    value = _normalized(text).strip()
    return bool(
        _IDENTIFIER.fullmatch(value)
        or (_NUMBER.fullmatch(value) and any(symbol in value for symbol in "$£€₹%"))
    )


def exact_references(text: str) -> tuple[str, ...]:
    source = _normalized(text)
    identifiers = tuple(_IDENTIFIER.finditer(source))
    numbers = (
        match.group(0)
        for match in _NUMBER.finditer(source)
        if all(match.end() <= item.start() or match.start() >= item.end() for item in identifiers)
    )
    return tuple(
        sorted(
            {_reference(match.group(0)) for match in identifiers}
            | {_reference(value) for value in numbers}
        )
    )


class LexicalFields(Contract):
    title: Label
    section: str
    original_text: str
    table_text: str
    source_labels: str
    generated_context: str

    @property
    def sha256(self) -> str:
        return fingerprint("bankintel:lexical-fields:v1", self)

    def channels(self) -> tuple[tuple[str, str], ...]:
        """Static channel weights. Uniform experiments give every channel equal weight."""
        return (
            ("A", _normalized(self.title)),
            ("A", _normalized(self.section)),
            ("B", _normalized(self.table_text)),
            ("C", _normalized(self.original_text)),
            ("D", _normalized(self.source_labels)),
            ("D", _normalized(self.generated_context)),
        )

    def reference_tokens(self) -> tuple[str, ...]:
        return exact_references(
            "\n".join(
                (self.title, self.section, self.original_text, self.table_text, self.source_labels)
            )
        )


def fields_for(manifest: IngestionManifest, chunk: Chunk) -> LexicalFields:
    payload = chunk.payload
    return LexicalFields(
        title=manifest.title,
        section=" / ".join(payload.section_path),
        original_text="\n\n".join(fragment.text for fragment in payload.text),
        table_text=render_table(payload.table) if payload.table is not None else "",
        source_labels=" ".join(
            (
                manifest.version.document.source_id,
                manifest.version.document.document_key,
                manifest.version.version_key,
                manifest.institution,
            )
        ),
        generated_context=payload.context_prefix,
    )


@dataclass(frozen=True)
class QueryAtom:
    text: str
    phrase: bool


def query_atoms(
    text: str, *, include_references: bool
) -> tuple[tuple[QueryAtom, ...], tuple[str, ...]]:
    source = _normalized(text)
    standalone = source.strip()
    if include_references and (_IDENTIFIER.fullmatch(standalone) or _NUMBER.fullmatch(standalone)):
        return (), (_reference(standalone),)
    atoms = tuple(
        dict.fromkeys(
            QueryAtom(match.group(1) or match.group(2), match.group(1) is not None)
            for match in _QUERY_ATOM.finditer(source)
        )
    )
    reference_source = re.sub(r'"[^"]+"', "", source)
    refs = exact_references(reference_source) if include_references else ()
    count = sum(len(re.findall(_WORD, atom.text)) or 1 for atom in atoms) + len(refs)
    if count > _MAX_ATOMS or any(len(atom.text) > 256 for atom in atoms):
        raise RetrievalError(RetrievalIssue.QUERY_LIMIT)
    return atoms, refs
