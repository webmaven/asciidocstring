"""Document parser and primary AsciiDocStringDocument interface."""

import inspect
import re
import warnings
from typing import TYPE_CHECKING, Any, Literal

from asciidoctrine import AsciiDocSyntaxError, Document, parse_to_ast

from .models import (
    DeprecationDoc,
    DocstringAttribute,
    DocstringDeprecated,
    DocstringExample,
    DocstringParam,
    DocstringRaise,
    DocstringReceive,
    DocstringReturn,
    DocstringWarn,
    DocstringYield,
    TestBlock,
    VersionDoc,
)

if TYPE_CHECKING:
    from .semantics import SemanticExtractorVisitor


DocstringStyle = Literal["asciidoc", "auto", "google", "numpy", "sphinx"]


def _has_test_marker(attrs: dict[str, Any]) -> bool:
    """Return True if a listing's attributes carry a ``test`` marker."""
    if attrs.get("style") == "test":
        return True
    role = attrs.get("role")
    if isinstance(role, str) and "test" in role.split():
        return True
    if isinstance(role, (list, tuple, set)) and "test" in role:
        return True
    options = attrs.get("options") or attrs.get("opts")
    if isinstance(options, str) and "test" in [o.strip() for o in options.split(",")]:
        return True
    if isinstance(options, (list, tuple, set)) and "test" in options:
        return True
    for k, v in attrs.items():
        if str(k).isdigit() and v == "test":
            return True
    return False


class AsciiDocStringParseError(ValueError):
    """Raised when parsing of an AsciiDoc docstring fails.

    [attributes]
    `line` (int, optional)::
        Line number where the syntax error occurred. Defaults to `None`.
    `column` (int, optional)::
        Column offset where the error occurred. Defaults to `None`.
    `context` (str, optional)::
        Contextual source snippet around the error. Defaults to `None`.
    """

    def __init__(
        self,
        message: str,
        line: int | None = None,
        column: int | None = None,
        context: str | None = None,
    ):
        super().__init__(message)
        self.line = line
        self.column = column
        self.context = context


class AsciiDocStringWarning(UserWarning):
    """Warning issued when docstring parsing fails while running under `safe_mode`.

    Enables non-fatal parsing recovery and diagnostics during safe-mode execution.
    """


class AsciiDocStringDocument:
    """Primary interface representing a parsed AsciiDoc docstring document.

    Provides access to the underlying Abstract Semantic Graph (ASG) AST,
    structured semantic models (parameters, returns, exceptions, yields,
    and attributes), reStructuredText rendering, and doctest extraction.

    [source,python]
    ----
    import asciidocstring

    doc = asciidocstring.parse('''
        Compute the sum of two integers.

        [parameters]
        `a` (int):: The first integer operand.
        `b` (int):: The second integer operand.

        [returns]
        `int`:: Sum of `a` and `b`.
    ''')
    assert doc.summary == "Compute the sum of two integers."
    assert len(doc.parameters) == 2
    ----
    """

    def __init__(self, raw_source: str, safe_mode: bool = False):
        """Initialize and parse an AsciiDoc docstring document.

        [parameters]
        `raw_source` (str)::
            Raw docstring text, potentially with leading indentation.
        `safe_mode` (bool, optional)::
            If `True`, catch parse errors and emit warnings instead of raising.
            Defaults to `False`.

        [raises]
        `AsciiDocStringParseError`::
            If parsing fails and `safe_mode` is `False`.
        """
        self.raw_source = raw_source
        self.safe_mode = safe_mode
        self._semantics_cache: SemanticExtractorVisitor | None = None
        self._parse_failed: bool = False
        try:
            self.clean_source = self._clean(raw_source)
            self._ast: Document | None = self._parse(self.clean_source)
        except AsciiDocSyntaxError as e:
            self.clean_source = getattr(self, "clean_source", str(raw_source))
            err = AsciiDocStringParseError(
                f"AsciiDoc Parse Error: {e.args[0] if e.args else str(e)}",
                line=e.line,
                column=e.column,
                context=e.context,
            )
            if self.safe_mode:
                self._handle_parse_error(err)
            else:
                raise err from e
        except Exception as e:
            self.clean_source = getattr(self, "clean_source", str(raw_source))
            err = AsciiDocStringParseError(f"AsciiDoc Parse Error: {e}")
            if self.safe_mode:
                self._handle_parse_error(err)
            else:
                raise err from e

    def __repr__(self) -> str:
        status = "parse_failed" if self._parse_failed else "valid"
        return f"<AsciiDocStringDocument status={status!r} summary={self.summary!r}>"

    def __str__(self) -> str:
        return self.clean_source

    def _clean(self, source: str) -> str:
        """Strip common leading indentation from docstrings."""
        return inspect.cleandoc(source)

    def _parse(self, source: str) -> Any:
        """Parse cleaned AsciiDoc using asciidoctrine's Lark parser."""
        return parse_to_ast(source)

    def _handle_parse_error(self, err: AsciiDocStringParseError) -> None:
        """Emit warning and fall back to careted admonition warning."""
        self._parse_failed = True
        warnings.warn(str(err), AsciiDocStringWarning, stacklevel=3)

        # Build clean source with caret pointing to syntax error if available
        source_with_caret = self.clean_source
        if err.line is not None and err.column is not None:
            lines = self.clean_source.splitlines()
            if 1 <= err.line <= len(lines):
                col_idx = max(0, err.column - 1)
                caret_line = " " * col_idx + "^"
                lines.insert(err.line, caret_line)
                source_with_caret = "\n".join(lines)

        from asciidoctrine.nodes import Admonition, Document, Listing, Paragraph, Text

        self.ast = Document(
            blocks=[
                Admonition(
                    variant="warning",
                    blocks=[
                        Paragraph(
                            inlines=[
                                Text(value=f"Failed to parse AsciiDoc docstring: {err}")
                            ]
                        ),
                        Listing(
                            inlines=[Text(value=source_with_caret)],
                            attributes={"language": "asciidoc"},
                        ),
                    ],
                )
            ]
        )

    def extract_tests(
        self, language: str = "python", requires_test_marker: bool = False
    ) -> list[TestBlock]:
        """Extract executable code blocks from the parsed AST.

        [parameters]
        `language` (str, optional)::
            Programming language filter for listing blocks. Defaults to `"python"`.
        `requires_test_marker` (bool, optional)::
            When `True`, only extract code blocks tagged with
            `[source,python,test]` or `[.test]`. Defaults to `False`.

        [returns]
        `list[TestBlock]`::
            Extracted test blocks with code content, line numbers, and flags.
        """
        target_lang = language.lower()
        results: list[TestBlock] = []
        for ex in self.semantics.examples:
            ex_lang = (ex.language or "").lower()
            is_target_lang = (ex_lang == target_lang) or (
                not ex_lang and target_lang == "python"
            )
            if not is_target_lang:
                continue
            if requires_test_marker and not _has_test_marker(ex.attributes):
                continue
            results.append(ex)
        return results

    @property
    def semantics(self) -> "SemanticExtractorVisitor":
        """Semantic extractor visitor holding all parsed docstring models.

        [returns]
        `SemanticExtractorVisitor`::
            The visitor containing populated semantic collections.
        """
        if self._semantics_cache is None:
            from .semantics import SemanticExtractorVisitor

            visitor = SemanticExtractorVisitor()
            if not self._parse_failed:
                visitor.extract(self.ast)
            self._semantics_cache = visitor
        return self._semantics_cache

    @property
    def ast(self) -> Document:
        """Parsed AsciiDoc AST `Document` (lazily parsed for `from_semantics` docs)."""
        if self._ast is None:
            self._ast = (
                self._parse(self.clean_source) if self.clean_source else Document()
            )
        return self._ast

    @ast.setter
    def ast(self, value: Document) -> None:
        self._ast = value

    @classmethod
    def from_semantics(
        cls,
        semantics: "SemanticExtractorVisitor",
        raw_source: str = "",
    ) -> "AsciiDocStringDocument":
        """Construct a document directly from a populated visitor without parsing."""
        doc = cls.__new__(cls)
        doc.raw_source = raw_source
        doc.safe_mode = False
        doc.clean_source = raw_source
        doc._ast = None
        doc._semantics_cache = semantics
        doc._parse_failed = False
        return doc

    @property
    def summary(self) -> str:
        """One-line summary extracted as the first paragraph of the docstring.

        [returns]
        `str`:: The first paragraph text, or an empty string if parse failed.
        """
        if self._parse_failed:
            return ""
        return self.semantics.summary

    @property
    def description(self) -> str:
        """Full extended description of the docstring.

        [returns]
        `str`:: Leading description paragraphs, or an empty string if parse failed.
        """
        if self._parse_failed:
            return ""
        return self.semantics.description

    @property
    def parameters(self) -> list[DocstringParam]:
        """List of documented parameters extracted from the docstring.

        [returns]
        `list[DocstringParam]`:: Documented parameters with names, types, and defaults.
        """
        if self._parse_failed:
            return []
        return self.semantics.parameters

    @property
    def returns(self) -> list[DocstringReturn]:
        """List of documented return value specifications.

        [returns]
        `list[DocstringReturn]`:: Return value annotations and descriptions.
        """
        if self._parse_failed:
            return []
        return self.semantics.returns

    @property
    def yields(self) -> list[DocstringYield]:
        """List of documented yield value specifications.

        [returns]
        `list[DocstringYield]`:: Generator yield specifications.
        """
        if self._parse_failed:
            return []
        return self.semantics.yields

    @property
    def raises(self) -> list[DocstringRaise]:
        """List of documented exceptions that may be raised.

        [returns]
        `list[DocstringRaise]`:: Exception types and trigger conditions.
        """
        if self._parse_failed:
            return []
        return self.semantics.raises

    @property
    def receives(self) -> list[DocstringReceive]:
        """List of documented generator receive specifications.

        [returns]
        `list[DocstringReceive]`:: Generator receive types and descriptions.
        """
        if self._parse_failed:
            return []
        return self.semantics.receives

    @property
    def warns(self) -> list[DocstringWarn]:
        """List of documented warnings that may be issued.

        [returns]
        `list[DocstringWarn]`:: Warning categories and trigger descriptions.
        """
        if self._parse_failed:
            return []
        return self.semantics.warns

    @property
    def attributes(self) -> list[DocstringAttribute]:
        """List of documented class or module attributes.

        [returns]
        `list[DocstringAttribute]`:: Attributes with names, types, and descriptions.
        """
        if self._parse_failed:
            return []
        return self.semantics.attributes

    @property
    def examples(self) -> list[DocstringExample]:
        """List of example and test code blocks extracted from the docstring.

        [returns]
        `list[DocstringExample]`:: Source code example blocks.
        """
        if self._parse_failed:
            return []
        return self.semantics.examples

    @property
    def deprecated(self) -> DocstringDeprecated | None:
        """Deprecation notice if present, otherwise None.

        [returns]
        `DocstringDeprecated | None`::
            Deprecation notice with version and reason, or `None`.
        """
        if self._parse_failed:
            return None
        return self.semantics.deprecated

    @property
    def version_added(self) -> VersionDoc | None:
        """Version in which the feature was added if documented, otherwise None.

        [returns]
        `VersionDoc | None`::
            Version added annotation with version and optional note, or `None`.
        """
        if self._parse_failed:
            return None
        return self.semantics.version_added

    @property
    def version_changed(self) -> list[VersionDoc]:
        """List of version change annotations documented for the feature.

        [returns]
        `list[VersionDoc]`::
            Version change annotations with versions and optional notes.
        """
        if self._parse_failed:
            return []
        return self.semantics.version_changed

    @property
    def deprecated_role(self) -> DeprecationDoc | None:
        """Deprecation role metadata from :deprecated: attribute entry, otherwise None.

        [returns]
        `DeprecationDoc | None`::
            Deprecation role metadata with version, replacement, and note, or `None`.
        """
        if self._parse_failed:
            return None
        return self.semantics.deprecated_role

    @property
    def is_experimental(self) -> bool:
        """Whether the feature is marked with an :experimental: role attribute.

        [returns]
        `bool`::
            `True` if marked experimental, otherwise `False`.
        """
        if self._parse_failed:
            return False
        return self.semantics.is_experimental

    @property
    def has_semantic_sections(self) -> bool:
        """Report whether the parsed document contains any structured semantic sections.

        [returns]
        `bool`::
            `True` if any parameters, attributes, returns, yields, receives,
            raises, warns, examples, or deprecations were extracted.
        """
        if self._parse_failed:
            return False
        return bool(
            self.parameters
            or self.attributes
            or self.returns
            or self.yields
            or self.receives
            or self.raises
            or self.warns
            or self.examples
            or self.deprecated
            or self.version_added
            or self.version_changed
            or self.deprecated_role
        )


_AUTHORED_ASCIIDOC_PATTERNS = (
    # Block attributes: [parameters], [returns], [source,python], [NOTE], etc.
    re.compile(
        r"^\s*\[(?:parameters|returns|raises|receives|yields|warns|attributes|examples|deprecated|source|note|tip|important|warning|caution|quote|sidebar|\.|\#)[^\]]*\]\s*$",
        re.MULTILINE | re.IGNORECASE,
    ),
    # Description list terms: term:: or `arg` (type)::
    re.compile(r"^\s*`?[^`\n]+`?\s*::(?:::|;)?(?:\s+.*)?$", re.MULTILINE),
    # Block delimiters: 4+ repeat chars (----, ...., ****, ====, etc.) or open/table
    re.compile(
        r"^\s*(?:-{4,}|={4,}|\*{4,}|\.{4,}|_{4,}|\+{4,}|\/{4,}|\|={3,}|--)\s*$",
        re.MULTILINE,
    ),
    # Section titles: = Title, == Subtitle, etc.
    re.compile(r"^\s*={1,6}\s+\S+.*$", re.MULTILINE),
    # Admonition paragraph prefix: NOTE: , TIP: , etc.
    re.compile(r"^\s*(?:NOTE|TIP|IMPORTANT|WARNING|CAUTION):\s+\S+", re.MULTILINE),
    # Document attribute entries: :name: value
    re.compile(r"^\s*:[a-zA-Z0-9_-]+:(?:\s+.*)?$", re.MULTILINE),
    # Directives and macros: include::, ifdef::, xref:, link:, image:
    re.compile(
        r"(?:include|ifdef|ifndef|ifeval|endif)::|(?:\b(?:xref|link|image):[^\s\[]+\[)",
        re.MULTILINE,
    ),
)


def _looks_like_authored_asciidoc(raw: str) -> bool:
    """Return True if docstring contains AsciiDoc constructs requiring native parsing.

    Detects block attribute lines (``[parameters]``, ``[source,python]``), description
    lists (``term::``), block delimiters (``----``, ``|===``, ``====``), section titles
    (``== Title``), admonitions (``NOTE:``), and macro directives.
    """
    for pattern in _AUTHORED_ASCIIDOC_PATTERNS:
        if pattern.search(raw):
            return True
    return False


def _parse_auto(docstring: str, safe_mode: bool) -> AsciiDocStringDocument:
    """Coordinate docstring parsing between Griffe and native AsciiDoc."""
    try:
        import griffe  # noqa: F401

        from .griffe_bridge import from_griffe

        griffe_available = True
    except ImportError:
        griffe_available = False

    if not griffe_available:
        return AsciiDocStringDocument(docstring, safe_mode=safe_mode)

    # 1. Pre-emptive Griffe Bridge execution with semantic section check
    bridge_doc: AsciiDocStringDocument | None = None
    try:
        griffe_input = docstring if docstring.startswith("\n") else f"\n{docstring}"
        bridge_doc = from_griffe(griffe_input, style="auto")
        if bridge_doc.has_semantic_sections:
            bridge_doc.raw_source = docstring
            return bridge_doc
    except Exception:
        bridge_doc = None

    # 2. Authored AsciiDoc fastpath guard
    # Plain prose docstrings (no authored AsciiDoc syntax) are already fully handled
    # by bridge_doc. Skip native Lark parsing unless AsciiDoc syntax is present.
    if (
        bridge_doc is not None
        and not bridge_doc._parse_failed
        and bridge_doc.has_semantic_sections
        and not _looks_like_authored_asciidoc(docstring)
    ):
        bridge_doc.raw_source = docstring
        return bridge_doc

    # 3. Fallback to native AsciiDoc
    try:
        native_doc = AsciiDocStringDocument(docstring, safe_mode=safe_mode)
        if native_doc.has_semantic_sections:
            return native_doc
        if not native_doc._parse_failed:
            return native_doc
    except AsciiDocStringParseError:
        if bridge_doc is not None and not bridge_doc._parse_failed:
            bridge_doc.raw_source = docstring
            return bridge_doc
        if safe_mode:
            return AsciiDocStringDocument(docstring, safe_mode=True)
        raise

    # 4. If native parsing failed in safe_mode, fallback to bridge_doc if valid
    if bridge_doc is not None and not bridge_doc._parse_failed:
        bridge_doc.raw_source = docstring
        return bridge_doc

    return native_doc


def parse(
    docstring: str,
    safe_mode: bool = False,
    *,
    style: DocstringStyle | None = None,
) -> AsciiDocStringDocument:
    """Parse a raw Python docstring written in AsciiDoc, Google, NumPy, or Sphinx style.

    Convenience entrypoint that cleans leading docstring indentation, parses
    the docstring according to the selected ``style``, and returns an
    ``AsciiDocStringDocument`` with AST and extracted semantic models.

    Under ``style="auto"``, `asciidocstring` automatically coordinates between
    Griffe docstring ingestion (Google, NumPy, Sphinx) and native AsciiDoc parsing:
    - Pre-emptively inspects structured semantic sections via Griffe to handle
      NumPy/Google dash headers without listing-delimiter ambiguity.
    - Employs a fastpath guard for plain prose to avoid redundant Lark passes.
    - Falls back to native AsciiDoc parsing for authored AsciiDoc syntax.

    [source,python]
    ----
    import asciidocstring

    doc = asciidocstring.parse('''
        Calculate hypotenuse length.

        [parameters]
        `a` (float):: First side length.
        `b` (float):: Second side length.

        [returns]
        `float`:: Hypotenuse length.
    ''')
    assert doc.summary == "Calculate hypotenuse length."
    ----

    [parameters]
    `docstring` (str)::
        Raw docstring string to clean and parse.
    `safe_mode` (bool, optional)::
        If `True`, catch parse errors and emit warnings instead of raising.
        Defaults to `False`.
    `style` (DocstringStyle, optional)::
        Docstring style convention to parse ("asciidoc", "auto", "google",
        "numpy", or "sphinx"). Defaults to `"asciidoc"`.

    [returns]
    `AsciiDocStringDocument`::
        Parsed document representation ready for querying.

    [raises]
    `AsciiDocStringParseError`::
        If syntax or parsing fails and `safe_mode` is `False`.
    `ImportError`::
        If Griffe is required for the requested style but is not installed.
    `ValueError`::
        If an unrecognized `style` is specified.
    """
    if type(safe_mode) is not bool:
        raise TypeError(
            "safe_mode must be a bool; pass style=... as a keyword argument."
        )
    resolved_style = style if style is not None else "asciidoc"
    actual_safe_mode = bool(safe_mode)

    if resolved_style not in ("asciidoc", "auto", "google", "numpy", "sphinx"):
        raise ValueError(
            f"Invalid style: {resolved_style!r}. Supported styles are: "
            "'asciidoc', 'auto', 'google', 'numpy', 'sphinx'"
        )

    if resolved_style == "asciidoc":
        return AsciiDocStringDocument(docstring, safe_mode=actual_safe_mode)

    if resolved_style in ("google", "numpy", "sphinx"):
        try:
            from .griffe_bridge import from_griffe

            return from_griffe(docstring, style=resolved_style)
        except ImportError as e:
            if actual_safe_mode:
                warnings.warn(str(e), AsciiDocStringWarning, stacklevel=2)
                return AsciiDocStringDocument(docstring, safe_mode=True)
            raise
        except Exception as e:
            if actual_safe_mode:
                warnings.warn(str(e), AsciiDocStringWarning, stacklevel=2)
                return AsciiDocStringDocument(docstring, safe_mode=True)
            raise AsciiDocStringParseError(
                f"Failed to parse docstring with style '{resolved_style}': {e}"
            ) from e

    return _parse_auto(docstring, actual_safe_mode)
