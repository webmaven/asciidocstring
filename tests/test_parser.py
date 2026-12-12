import pytest

import asciidocstring
from asciidocstring.document import AsciiDocStringDocument


def test_indentation_stripping() -> None:
    # A standard raw indented docstring
    raw_docstring = """
        = Sample Docstring
        
        This is a paragraph under the docstring.
        It should have common indentation stripped.
        """
    doc = asciidocstring.parse(raw_docstring)
    assert isinstance(doc, AsciiDocStringDocument)
    # The clean source should be normalized without common leading whitespace
    expected = (
        "= Sample Docstring\n\n"
        "This is a paragraph under the docstring.\n"
        "It should have common indentation stripped."
    )
    assert doc.clean_source == expected


def test_unexpected_eof_safety() -> None:
    # Verify that input without a trailing newline parses cleanly and safely
    no_newline = "== Section Header"
    doc = asciidocstring.parse(no_newline)
    assert doc.clean_source == "== Section Header"
    assert doc.ast is not None


def test_strict_parsing_errors() -> None:
    # Testing that syntactically invalid input raises descriptive errors
    invalid_syntax = ":: invalid\n"
    with pytest.raises(asciidocstring.AsciiDocStringParseError) as exc_info:
        asciidocstring.parse(invalid_syntax)

    # Check that it raised our custom parse exception with context details
    assert "Parse Error" in str(exc_info.value)
    assert exc_info.value.line == 1
    assert exc_info.value.column == 1


def test_generic_parsing_errors() -> None:
    # Passing an invalid type should raise a generic AsciiDocStringParseError
    with pytest.raises(asciidocstring.AsciiDocStringParseError):
        asciidocstring.parse(None)  # type: ignore


def test_safe_parsing_mode() -> None:
    # Testing that syntactically invalid input with safe_mode=True
    # emits an AsciiDocStringWarning and returns a warning admonition AST
    invalid_syntax = ":: invalid\n"

    with pytest.warns(asciidocstring.AsciiDocStringWarning) as record:
        doc = asciidocstring.parse(invalid_syntax, safe_mode=True)

    # Check that exactly one warning was emitted
    assert len(record) == 1
    assert "Parse Error" in str(record[0].message)

    # Check that a fallback admonition warning block AST was built
    assert doc.ast is not None

    # Check that to_rest() compiles the fallback admonition successfully
    serialized = doc.to_rest()
    assert ".. warning::" in serialized
    assert "Failed to parse AsciiDoc docstring: AsciiDoc Parse Error:" in serialized
    assert ".. code-block:: asciidoc" in serialized
    assert ":: invalid" in serialized
    # Check that visual caret pointer points to first character of ":: invalid"
    assert "^" in serialized


def test_safe_parsing_mode_general_exceptions() -> None:
    # Testing that general Exception with safe_mode=True
    # also emits warning and falls back
    with pytest.warns(asciidocstring.AsciiDocStringWarning) as record:
        doc2 = asciidocstring.parse(None, safe_mode=True)  # type: ignore
    assert len(record) == 1
    assert "Failed to parse" in doc2.to_rest()


def test_safe_mode_semantic_fallback_properties() -> None:
    invalid_syntax = ":: invalid syntax"
    with pytest.warns(asciidocstring.AsciiDocStringWarning):
        doc = asciidocstring.parse(invalid_syntax, safe_mode=True)

    assert doc.summary == ""
    assert doc.description == ""
    assert doc.parameters == []
    assert doc.returns == []
    assert doc.yields == []
    assert doc.raises == []
    assert doc.receives == []
    assert doc.warns == []
    assert doc.attributes == []
    assert doc.examples == []
    assert doc.deprecated is None
    assert doc.version_added is None
    assert doc.version_changed == []
    assert doc.deprecated_role is None
    assert doc.is_experimental is False
    # to_rest() and ast should still produce the warning admonition
    assert doc.ast is not None
    assert ".. warning::" in doc.to_rest()


def test_document_repr_and_str() -> None:
    docstring = """
    A sample docstring summary.

    Some more details here.
    """
    doc = asciidocstring.parse(docstring)
    assert repr(doc) == (
        "<AsciiDocStringDocument status='valid' summary='A sample docstring summary.'>"
    )
    assert str(doc) == doc.clean_source

    invalid_syntax = ":: invalid"
    with pytest.warns(asciidocstring.AsciiDocStringWarning):
        failed_doc = asciidocstring.parse(invalid_syntax, safe_mode=True)
    assert repr(failed_doc) == (
        "<AsciiDocStringDocument status='parse_failed' summary=''>"
    )
    assert str(failed_doc) == failed_doc.clean_source


def test_has_semantic_sections() -> None:
    doc_with = asciidocstring.parse(
        """
        Summary.

        [parameters]
        `x` (int):: Value.
        """
    )
    assert doc_with.has_semantic_sections is True

    doc_without = asciidocstring.parse("Plain text description.")
    assert doc_without.has_semantic_sections is False


def test_parse_style_auto_google() -> None:
    google_doc = """
    Compute the area.

    Args:
        width (float): The width.
        height (float): The height.

    Returns:
        float: The calculated area.
    """
    doc = asciidocstring.parse(google_doc, style="auto")
    assert doc.has_semantic_sections is True
    assert len(doc.parameters) == 2
    assert doc.parameters[0].name == "width"
    assert doc.parameters[0].type_name == "float"
    assert len(doc.returns) == 1
    assert doc.returns[0].type_name == "float"


def test_parse_style_auto_numpy() -> None:
    numpy_doc = """
    Compute dot product.

    Parameters
    ----------
    a : list of int
        First vector.
    b : list of int
        Second vector.

    Returns
    -------
    int
        Scalar product.
    """
    # Verifies that dash underlines (----------) do not crash native parser
    doc = asciidocstring.parse(numpy_doc, style="auto")
    assert doc.has_semantic_sections is True
    assert len(doc.parameters) == 2
    assert doc.parameters[0].name == "a"
    assert len(doc.returns) == 1


def test_parse_style_auto_sphinx() -> None:
    sphinx_doc = """
    Compute distance.

    :param x: Starting coordinate.
    :type x: float
    :return: Total distance.
    :rtype: float
    """
    doc = asciidocstring.parse(sphinx_doc, style="auto")
    assert doc.has_semantic_sections is True
    assert len(doc.parameters) == 1
    assert doc.parameters[0].name == "x"
    assert len(doc.returns) == 1


def test_parse_style_auto_native_asciidoc_block() -> None:
    adoc = """
    Compute power.

    [parameters]
    `base` (int):: The base number.
    `exp` (int):: The exponent.

    [returns]
    `int`:: Result.
    """
    doc = asciidocstring.parse(adoc, style="auto")
    assert doc.has_semantic_sections is True
    assert len(doc.parameters) == 2
    assert doc.parameters[0].name == "base"
    assert len(doc.returns) == 1


def test_parse_style_auto_native_asciidoc_dlist() -> None:
    adoc = """
    Compute power.

    [args]
    `base` (int):: The base number.
    `exp` (int):: The exponent.
    """
    doc = asciidocstring.parse(adoc, style="auto")
    assert doc.has_semantic_sections is True
    assert len(doc.parameters) == 2
    assert doc.parameters[0].name == "base"


def test_parse_style_auto_plain_prose_fastpath() -> None:
    prose = "A simple plain prose docstring without any AsciiDoc markup."
    doc = asciidocstring.parse(prose, style="auto")
    assert doc.has_semantic_sections is False
    assert doc.summary == prose


def test_parse_style_auto_numpy_notes_fallback() -> None:
    # A numpy-style docstring with Notes dashes but no parameters
    docstring = """
    Some function.

    Notes
    -----
    Some notes about this function.
    """
    doc = asciidocstring.parse(docstring, style="auto")
    assert doc is not None
    assert doc.summary == "Some function."


def test_parse_style_explicit_delegation() -> None:
    google_doc = "Args:\n    x (int): Val\n"
    doc_google = asciidocstring.parse(google_doc, style="google")
    assert len(doc_google.parameters) == 1
    assert doc_google.parameters[0].name == "x"

    numpy_doc = "Parameters\n----------\ny : str\n    Val\n"
    doc_numpy = asciidocstring.parse(numpy_doc, style="numpy")
    assert len(doc_numpy.parameters) == 1
    assert doc_numpy.parameters[0].name == "y"


def test_parse_style_invalid() -> None:
    with pytest.raises(ValueError, match="Invalid style: 'unknown'"):
        asciidocstring.parse("Some doc", style="unknown")  # type: ignore[arg-type]


def test_parse_positional_style() -> None:
    google_doc = "Args:\n    x (int): Val\n"
    doc = asciidocstring.parse(google_doc, "google")
    assert len(doc.parameters) == 1
    assert doc.parameters[0].name == "x"


def test_parse_style_auto_missing_griffe_fallback() -> None:
    import sys
    from unittest.mock import patch

    with patch.dict(sys.modules, {"griffe": None}):
        adoc = "[parameters]\n`x` (int):: Val\n"
        doc = asciidocstring.parse(adoc, style="auto")
        assert len(doc.parameters) == 1
        assert doc.parameters[0].name == "x"
