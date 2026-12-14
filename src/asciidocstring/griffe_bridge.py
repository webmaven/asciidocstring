"""Bridge for ingesting and converting Griffe docstring sections."""

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Literal, Union

from .document import AsciiDocStringDocument
from .models import (
    DocstringAttribute,
    DocstringDeprecated,
    DocstringExample,
    DocstringParam,
    DocstringRaise,
    DocstringReceive,
    DocstringReturn,
    DocstringWarn,
    DocstringYield,
)
from .semantics import SemanticExtractorVisitor

if TYPE_CHECKING:
    import griffe


def to_asciidoc(sections: Sequence[Union["griffe.DocstringSection", Any]]) -> str:
    """Convert a list of Griffe DocstringSection objects into clean AsciiDoc markup.

    Iterates over each section (``parameters``, ``returns``, ``yields``, ``raises``,
    ``receives``, ``warns``, ``attributes``, ``examples``, ``deprecated``,
    ``admonition``) and serializes it as an AsciiDoc block suitable for use
    as a Python docstring or for round-trip ingestion by `asciidocstring.parse()`.

    [source,python]
    ----
    import griffe
    import asciidocstring

    doc_obj = griffe.Docstring(
        "Args:\\n    x (int): The input.\\nReturns:\\n    int: The result."
    )
    sections = griffe.parse(doc_obj, style="google")
    adoc = asciidocstring.to_asciidoc(sections)
    assert "[parameters]" in adoc
    ----

    [parameters]
    `sections` (Sequence)::
        A sequence of Griffe `DocstringSection` instances or compatible objects.

    [returns]
    `str`::
        An AsciiDoc-formatted string representing the combined docstring sections,
        ready for use with `parse()`.
    """
    blocks: list[str] = []

    for section in sections:
        kind = getattr(section, "kind", None)
        kind_value = getattr(kind, "value", str(kind))

        if kind_value == "text":
            text = str(getattr(section, "value", "")).strip()
            if text:
                text = re.sub(
                    r"^([A-Za-z0-9_ ]+)\n[ \t]*[-=~^]{3,}[ \t]*(?:\n|$)",
                    r".\1\n",
                    text,
                    flags=re.MULTILINE,
                )
                blocks.append(text)

        elif kind_value in (
            "parameters",
            "other parameters",
            "other_parameters",
            "attributes",
        ):
            # Normalise "other parameters" (griffe's canonical name) to
            # "other_parameters"
            label = "other_parameters" if "other" in kind_value else kind_value
            items = getattr(section, "value", [])
            if not items:
                continue
            lines = [f"[{label}]"]
            for param in items:
                name = getattr(param, "name", "")
                annotation = getattr(param, "annotation", None)
                desc = getattr(param, "description", "")
                default = getattr(param, "value", None)

                type_parts = []
                if annotation:
                    type_parts.append(str(annotation))
                if default is not None and label != "attributes":
                    type_parts.append("optional")

                type_str = f"({', '.join(type_parts)}) " if type_parts else ""
                default_str = (
                    f" Defaults to `{default}`."
                    if default is not None and label != "attributes"
                    else ""
                )

                lines.append(f"`{name}`:: {type_str}{desc}{default_str}")
            blocks.append("\n".join(lines))

        elif kind_value in ("returns", "yields", "raises", "receives", "warns"):
            items = getattr(section, "value", [])
            if not items:
                continue
            lines = [f"[{kind_value}]"]
            for obj in items:
                name = getattr(obj, "name", "")
                annotation = getattr(obj, "annotation", None)
                desc = getattr(obj, "description", "")
                if name and annotation:
                    lines.append(f"`{name}` ({annotation}):: {desc}")
                else:
                    type_name = str(annotation) if annotation else name or "object"
                    lines.append(f"`{type_name}`:: {desc}")
            blocks.append("\n".join(lines))

        elif kind_value == "examples":
            items = getattr(section, "value", [])
            if not items:
                continue
            for item in items:
                if isinstance(item, tuple) and len(item) == 2:
                    _, example_code = item
                else:
                    example_code = str(item)
                code_block = (
                    "[source,python,test]\n----\n" + example_code.strip() + "\n----"
                )
                blocks.append(code_block)

        elif kind_value == "deprecated":
            # section.value is a DocstringDeprecated with .version and .description
            val = getattr(section, "value", None)
            version = getattr(val, "version", None) or ""
            desc = getattr(val, "description", None) or str(val)
            ver_str = f" in version {version}" if version else ""
            blocks.append(f"[deprecated]\n====\nDeprecated{ver_str}: {desc}\n====")

        elif kind_value == "admonition":
            # section.value is a DocstringAdmonition with .kind and .description
            val = getattr(section, "value", None)
            adm_kind = str(getattr(val, "kind", None) or "NOTE").upper()
            desc = getattr(val, "description", None) or ""
            blocks.append(f"[{adm_kind}]\n====\n{desc}\n====")

    return "\n\n".join(blocks)


def from_sections(
    sections: Sequence[Union["griffe.DocstringSection", Any]],
) -> AsciiDocStringDocument:
    """Convert Griffe DocstringSection items to an AsciiDocStringDocument.

    Takes a sequence of Griffe `DocstringSection` objects, serializes them to
    AsciiDoc markup via `to_asciidoc()`, and parses the resulting text into an
    `AsciiDocStringDocument`.

    [source,python]
    ----
    import griffe
    import asciidocstring

    doc_obj = griffe.Docstring("Args:\\n    x (str): A string input.")
    sections = griffe.parse(doc_obj, style="google")
    doc = asciidocstring.from_sections(sections)
    assert len(doc.parameters) == 1
    assert doc.parameters[0].name == "x"
    ----

    [parameters]
    `sections` (Sequence)::
        A sequence of Griffe `DocstringSection` instances or compatible objects.

    [returns]
    `AsciiDocStringDocument`::
        An `AsciiDocStringDocument` representing the converted sections.
    """
    adoc_text = to_asciidoc(sections)
    visitor = SemanticExtractorVisitor()

    for section in sections:
        kind = getattr(section, "kind", None)
        kind_value = getattr(kind, "value", str(kind))

        if kind_value == "text":
            text = str(getattr(section, "value", "")).strip()
            if text and not visitor.summary:
                visitor.summary = text

        elif kind_value in ("parameters", "other parameters", "other_parameters"):
            for param in getattr(section, "value", []):
                name = str(getattr(param, "name", "") or "")
                annotation = getattr(param, "annotation", None)
                desc = str(getattr(param, "description", "") or "")
                default = getattr(param, "value", None)
                default_str: str | None = str(default) if default is not None else None
                if default_str is None:
                    m_def = re.search(
                        r"(?:defaults?\s+to|default\s*:)\s*`?([^`.\s)]+)`?",
                        desc,
                        re.IGNORECASE,
                    )
                    if m_def:
                        default_str = m_def.group(1)
                is_opt = (
                    default_str is not None
                    or "optional" in str(annotation or "").lower()
                )
                visitor.parameters.append(
                    DocstringParam(
                        name=name,
                        type_name=str(annotation) if annotation else None,
                        description=desc,
                        default=default_str,
                        optional=is_opt,
                        is_required=not is_opt,
                    )
                )

        elif kind_value == "attributes":
            for attr in getattr(section, "value", []):
                name = str(getattr(attr, "name", "") or "")
                annotation = getattr(attr, "annotation", None)
                desc = str(getattr(attr, "description", "") or "")
                visitor.attributes.append(
                    DocstringAttribute(
                        name=name,
                        type_name=str(annotation) if annotation else None,
                        description=desc,
                    )
                )

        elif kind_value == "returns":
            for obj in getattr(section, "value", []):
                raw_name = str(getattr(obj, "name", "") or "") or None
                annotation = getattr(obj, "annotation", None)
                desc = str(getattr(obj, "description", "") or "")
                ret_name: str | None
                ret_type: str | None
                if annotation is None and raw_name:
                    ret_name, ret_type = None, raw_name
                else:
                    ret_name = raw_name
                    ret_type = str(annotation) if annotation else None
                visitor.returns.append(
                    DocstringReturn(
                        name=ret_name,
                        type_name=ret_type,
                        description=desc,
                    )
                )

        elif kind_value == "yields":
            for obj in getattr(section, "value", []):
                raw_name = str(getattr(obj, "name", "") or "") or None
                annotation = getattr(obj, "annotation", None)
                desc = str(getattr(obj, "description", "") or "")
                yld_name: str | None
                yld_type: str | None
                if annotation is None and raw_name:
                    yld_name, yld_type = None, raw_name
                else:
                    yld_name = raw_name
                    yld_type = str(annotation) if annotation else None
                visitor.yields.append(
                    DocstringYield(
                        name=yld_name,
                        type_name=yld_type,
                        description=desc,
                    )
                )

        elif kind_value == "raises":
            for obj in getattr(section, "value", []):
                annotation = getattr(obj, "annotation", None)
                name = str(getattr(obj, "name", "") or "")
                desc = str(getattr(obj, "description", "") or "")
                visitor.raises.append(
                    DocstringRaise(
                        type_name=str(annotation)
                        if annotation
                        else name or "Exception",
                        description=desc,
                    )
                )

        elif kind_value == "receives":
            for obj in getattr(section, "value", []):
                annotation = getattr(obj, "annotation", None)
                desc = str(getattr(obj, "description", "") or "")
                visitor.receives.append(
                    DocstringReceive(
                        type_name=str(annotation) if annotation else None,
                        description=desc,
                    )
                )

        elif kind_value == "warns":
            for obj in getattr(section, "value", []):
                annotation = getattr(obj, "annotation", None)
                name = str(getattr(obj, "name", "") or "")
                desc = str(getattr(obj, "description", "") or "")
                visitor.warns.append(
                    DocstringWarn(
                        type_name=str(annotation) if annotation else name or "Warning",
                        description=desc,
                    )
                )

        elif kind_value == "examples":
            for item in getattr(section, "value", []):
                example_code = (
                    item[1] if isinstance(item, tuple) and len(item) == 2 else str(item)
                )
                code_str = str(example_code).strip()
                visitor.examples.append(
                    DocstringExample(
                        content=code_str,
                        language="python",
                        is_interactive=">>>" in code_str,
                    )
                )

        elif kind_value == "deprecated":
            val = getattr(section, "value", None)
            version = getattr(val, "version", None)
            desc = getattr(val, "description", None) or str(val)
            ver_str = str(version) if version else None
            visitor.deprecated = DocstringDeprecated(
                version=ver_str,
                reason=str(desc),
            )

    return AsciiDocStringDocument.from_semantics(visitor, raw_source=adoc_text)


def from_griffe(
    docstring: Union["griffe.Docstring", str],
    style: Literal["google", "numpy", "sphinx", "auto"] = "auto",
) -> AsciiDocStringDocument:
    """Parse docstring using Griffe static parser and return AsciiDocStringDocument.

    Accepts either a raw docstring string or a `griffe.Docstring` instance, parses
    it using Griffe according to the specified style convention ("google", "numpy",
    "sphinx", or "auto"), converts the extracted sections to AsciiDoc markup, and
    returns a parsed `AsciiDocStringDocument`.

    [source,python]
    ----
    import griffe
    import asciidocstring

    # Ingest raw string with Google convention
    doc1 = asciidocstring.from_griffe(
        "Args:\\n    host (str): Destination.\\nReturns:\\n    bool: Success.",
        style="google",
    )
    assert doc1.parameters[0].name == "host"

    # Ingest griffe.Docstring instance with NumPy convention
    d = griffe.Docstring("Parameters\\n----------\\nx : int\\n    Input integer.")
    doc2 = asciidocstring.from_griffe(d, style="numpy")
    assert doc2.parameters[0].name == "x"
    ----

    [parameters]
    `docstring` (griffe.Docstring | str)::
        A raw docstring string or a `griffe.Docstring` instance.
    `style` (str, optional)::
        Docstring convention style ("google", "numpy", "sphinx", or "auto").
        Defaults to `"auto"`.

    [returns]
    `AsciiDocStringDocument`::
        An `AsciiDocStringDocument` containing parsed semantic models and AST.

    [raises]
    `ImportError`::
        If `griffe` is not installed.
    """
    try:
        import griffe
    except ImportError as e:
        raise ImportError(
            "Griffe is required to use 'from_griffe()'. "
            "Install via 'pip install asciidocstring[griffe]'."
        ) from e

    if not isinstance(docstring, griffe.Docstring):
        docstring_str = str(docstring)
        if not docstring_str.startswith("\n"):
            docstring_str = f"\n{docstring_str}"
        docstring_obj = griffe.Docstring(docstring_str)
    else:
        if not str(docstring.value).startswith("\n"):
            docstring_obj = griffe.Docstring(f"\n{docstring.value}")
        else:
            docstring_obj = docstring

    if style == "auto":
        # Use method="max_sections" to evaluate all parsers and select the one
        # producing the most structured sections. This circumvents upstream
        # Griffe issue #525 where heuristics omit 'notes' for Parser.numpy.
        sections = griffe.parse(docstring_obj, "auto", method="max_sections")
    else:
        sections = griffe.parse(docstring_obj, style)
    return from_sections(sections)
