"""Tests verifying AsciiDoc docstrings on semantics.py APIs."""

import inspect

import asciidocstring
from asciidocstring.semantics import SemanticExtractorVisitor


def test_semantic_extractor_class_docstring() -> None:
    doc = inspect.getdoc(SemanticExtractorVisitor)
    assert doc is not None
    assert len(doc.splitlines()) > 3
    assert "[attributes]" in doc
    assert "`summary` (str)::" in doc
    assert "`parameters` (list[DocstringParam])::" in doc
    assert "`returns` (list[DocstringReturn])::" in doc
    assert "`examples` (list[DocstringExample])::" in doc
    assert "[source,python]" in doc

    # Verify self-parsing
    parsed = asciidocstring.parse(doc)
    attr_names = [a.name for a in parsed.attributes]
    assert "summary" in attr_names
    assert "description" in attr_names
    assert "parameters" in attr_names
    assert "returns" in attr_names
    assert "yields" in attr_names
    assert "raises" in attr_names
    assert "receives" in attr_names
    assert "warns" in attr_names
    assert "attributes" in attr_names
    assert "examples" in attr_names
    assert "deprecated" in attr_names
    assert len(parsed.examples) >= 1


def test_semantic_extractor_extract_docstring() -> None:
    doc = inspect.getdoc(SemanticExtractorVisitor.extract)
    assert doc is not None
    assert "[parameters]" in doc
    assert "`ast` (Any)::" in doc
    assert "[returns]" in doc
    assert "`SemanticExtractorVisitor`::" in doc
    assert "[source,python]" in doc
    assert "----" in doc

    # Verify self-parsing
    parsed = asciidocstring.parse(doc)
    param_names = [p.name for p in parsed.parameters]
    assert param_names == ["ast"]
    assert len(parsed.returns) == 1
    assert parsed.returns[0].type_name == "SemanticExtractorVisitor"
    assert len(parsed.examples) >= 1
