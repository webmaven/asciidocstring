"""Tests for asciidocstring P1 contracts (#17)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest

import asciidocstring


def test_section_aliases_and_classify_section_title() -> None:
    """SECTION_ALIASES and classify_section_title are exported and normalize titles."""
    assert "SECTION_ALIASES" in asciidocstring.__all__
    assert "classify_section_title" in asciidocstring.__all__

    assert isinstance(asciidocstring.SECTION_ALIASES, dict)
    assert "parameters" in asciidocstring.SECTION_ALIASES

    assert asciidocstring.classify_section_title("Parameters") == "parameters"
    assert asciidocstring.classify_section_title("Args:") == "parameters"
    assert asciidocstring.classify_section_title("Returns") == "returns"
    assert asciidocstring.classify_section_title("Exceptions") == "raises"
    assert asciidocstring.classify_section_title("Version-Added") == "versionadded"
    assert asciidocstring.classify_section_title("Unknown Heading") is None


def test_parse_rejects_str_safe_mode() -> None:
    """Passing a str for safe_mode raises TypeError instead of acting as style."""
    with pytest.raises(TypeError):
        asciidocstring.parse("Hello", "google")  # type: ignore[arg-type]


def test_from_sections_builds_directly_without_lark() -> None:
    """from_sections() populates semantics directly without calling parse_to_ast."""
    sections = [
        SimpleNamespace(kind=SimpleNamespace(value="text"), value="Compute sum."),
        SimpleNamespace(
            kind=SimpleNamespace(value="parameters"),
            value=[
                SimpleNamespace(
                    name="x", annotation="int", description="First", value=None
                ),
                SimpleNamespace(
                    name="y", annotation="int", description="Second", value="0"
                ),
            ],
        ),
        SimpleNamespace(
            kind=SimpleNamespace(value="returns"),
            value=[SimpleNamespace(name="", annotation="int", description="Total")],
        ),
        SimpleNamespace(
            kind=SimpleNamespace(value="raises"),
            value=[
                SimpleNamespace(
                    name="", annotation="ValueError", description="Bad input"
                )
            ],
        ),
        SimpleNamespace(
            kind=SimpleNamespace(value="examples"),
            value=[("code", ">>> 1 + 1\n2")],
        ),
        SimpleNamespace(
            kind=SimpleNamespace(value="deprecated"),
            value=SimpleNamespace(version="2.0", description="Use add_all()."),
        ),
    ]

    with patch(
        "asciidocstring.document.parse_to_ast",
        side_effect=AssertionError("Lark should not be called"),
    ):
        doc = asciidocstring.from_sections(sections)

    assert doc.summary == "Compute sum."
    assert len(doc.parameters) == 2
    assert doc.parameters[0].name == "x"
    assert doc.parameters[0].type_name == "int"
    assert doc.parameters[1].default == "0"
    assert len(doc.returns) == 1
    assert doc.returns[0].type_name == "int"
    assert len(doc.raises) == 1
    assert doc.raises[0].type_name == "ValueError"
    assert len(doc.examples) == 1
    assert "1 + 1" in doc.examples[0].content
    assert doc.deprecated is not None
    assert doc.deprecated.version == "2.0"
