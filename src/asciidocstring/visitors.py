"""AST visitors for reStructuredText serialization and doctest extraction."""

import re
from typing import Any

from asciidoctrine.nodes import Listing, NodeVisitor

from .models import TestBlock

__all__ = [
    "TestBlock",
    "TestBlockExtractorVisitor",
    "ReSTSerializerVisitor",
]


class TestBlockExtractorVisitor(NodeVisitor):
    """AST visitor to locate and extract Python test blocks from a docstring.

    Traverses the AsciiDoc AST looking for source code listings matching the
    target language, filtering by test markers when configured.

    [attributes]
    `target_language` (str):: Normalized lowercase language identifier.
    `requires_test_marker` (bool):: Flag indicating if test markers are required.
    `extracted_tests` (list[TestBlock]):: Accumulated list of extracted test
      blocks.
    """

    def __init__(self, target_language: str, requires_test_marker: bool) -> None:
        """Initialize a new test block extractor visitor instance.

        [parameters]
        `target_language` (str):: Target programming language identifier to filter.
        `requires_test_marker` (bool):: If `True`, only listings with explicit test
          markers are extracted.
        """
        self.target_language = target_language.lower()
        self.requires_test_marker = requires_test_marker
        self.extracted_tests: list[TestBlock] = []

    def extract(self, node: Any) -> list[TestBlock]:
        """Reset state, traverse the node tree, and return extracted test blocks.

        [parameters]
        `node` (Any):: The root AST node or document node to traverse.

        [returns]
        `list[TestBlock]`:: List of extracted test code blocks matching criteria.
        """
        self.extracted_tests = []
        self.visit(node)
        return self.extracted_tests

    def visit_listing(self, node: Listing) -> None:
        """Process code listing blocks."""
        attrs = node.attributes or {}
        style = attrs.get("style", "")
        lang = attrs.get("language", "").lower()

        # A Listing node with style='source' represents a source code block
        is_source = style == "source" or node.name == "listing"
        is_target_lang = (lang == self.target_language) or (
            not lang and self.target_language == "python"
        )

        # Sgthand [.test] parsed as 'role': 'test', or positional [source,python,test]
        has_test_marker = (
            "test" in attrs
            or attrs.get("role") == "test"
            or attrs.get("3") == "test"
            or "test" in attrs.get("positional", [])
        )

        if is_source and is_target_lang:
            if self.requires_test_marker and not has_test_marker:
                return  # Skip since test marker is required but not present

            # Extract content using stripped_code
            content = node.stripped_code

            # Identify interactive session
            is_interactive = ">>> " in content

            # Fetch line numbers from node locations if available
            line_number = 1
            if hasattr(node, "location") and node.location:
                line_number = node.location[0].get("line", 1)

            self.extracted_tests.append(
                TestBlock(
                    content=content,
                    language=lang or self.target_language,
                    line_number=line_number,
                    is_interactive=is_interactive,
                    attributes=attrs,
                )
            )


class ReSTSerializerVisitor(NodeVisitor):
    """AST visitor to serialize parsed AsciiDoc to reStructuredText.

    Walks the asciidoctrine AST hierarchy and constructs Sphinx-compatible
    reStructuredText output with proper section adornments and directive syntax.
    """

    def __init__(self) -> None:
        self.output: list[str] = []
        self._indent_level = 0
        self._current_list_depth = 0
        self._footnotes: list[tuple[str | None, list[Any]]] = []
        self._footnote_ids: set[str] = set()

    def serialize(self, node: Any) -> str:
        """Reset state, walk AST, and return reST representation.

        [parameters]
        `node` (Any):: The root AST node or document hierarchy to serialize.

        [returns]
        `str`:: Sphinx-compatible reStructuredText string.

        [source,python]
        ----
        visitor = ReSTSerializerVisitor()
        rest_text = visitor.serialize(parsed_ast)
        ----
        """
        self.output = []
        self._indent_level = 0
        self._current_list_depth = 0
        self._footnotes = []
        self._footnote_ids = set()
        self.visit(node)

        if self._footnotes:
            self.output.append("\n")
            for fn_id, inlines in self._footnotes:
                content = "".join(self.render_inline(sub) for sub in inlines)
                if fn_id:
                    self.output.append(f".. [{fn_id}] {content}\n")
                else:
                    self.output.append(f".. [#] {content}\n")

        # Strip excess trailing newlines from end of document
        return "".join(self.output).rstrip() + "\n"

    def render_inline(self, node: Any) -> str:
        """Recursively render inline nodes and format their styles.

        [parameters]
        `node` (Any):: Inline AST node to render as formatted text.

        [returns]
        `str`:: Formatted reStructuredText inline string representation.
        """
        if node.name == "text":
            return str(node.value)
        elif node.name == "span":
            content = "".join(self.render_inline(sub) for sub in node.inlines)
            if node.variant == "strong":
                return f"**{content}**"
            elif node.variant == "emphasis":
                return f"*{content}*"
            elif node.variant == "code":
                return f"``{content}``"
            return content
        elif node.name == "ref":
            variant = getattr(node, "variant", "")
            if variant == "footnote":
                target = getattr(node, "target", "")
                if target:
                    if node.inlines:
                        if target not in self._footnote_ids:
                            self._footnote_ids.add(target)
                            self._footnotes.append((target, node.inlines))
                    return f"[{target}]_"
                else:
                    self._footnotes.append((None, node.inlines))
                    return "[#]_"
            else:
                content = "".join(self.render_inline(sub) for sub in node.inlines)
                target = getattr(node, "target", "")
                return f"`{content} <{target}>`_"
        return ""

    def visit_document(self, node: Any) -> None:
        """Render Document header title and traverse block content."""
        if hasattr(node, "header") and node.header and node.header.title:
            title_text = "".join(
                self.render_inline(inline) for inline in node.header.title.inlines
            )
            underline = "=" * len(title_text)
            self.output.append(f"{title_text}\n{underline}\n\n")

        for block in node.blocks:
            self.visit(block)

    def visit_section(self, node: Any) -> None:
        """Render Section title with standard depth-based underline indicators."""
        level = getattr(node, "level", 1)
        # Underline character mapping: depth 0 is Document (=), depth 1 is Section (-)
        char_map = {0: "=", 1: "-", 2: "~", 3: "^"}
        underline_char = char_map.get(level, "-")

        if node.title:
            title_text = "".join(
                self.render_inline(inline) for inline in node.title.inlines
            )
            underline = underline_char * len(title_text)
            self.output.append(f"{title_text}\n{underline}\n\n")

        for block in node.blocks:
            self.visit(block)

    def visit_paragraph(self, node: Any) -> None:
        """Render a plain paragraph with the current block level indentation."""
        content = "".join(self.render_inline(inline) for inline in node.inlines)
        indent = " " * self._indent_level

        lines = []
        for line in content.splitlines():
            stripped = line.strip()
            if stripped:
                lines.append(f"{indent}{stripped}")
            else:
                lines.append("")

        indented_content = "\n".join(lines)
        self.output.append(f"{indented_content}\n\n")

    def visit_listing(self, node: Any) -> None:
        """Render code block listing using Sphinx-standard code-block directives."""
        attrs = node.attributes or {}
        lang = attrs.get("language", "python")

        content = node.plain_text

        indent = " " * self._indent_level
        self.output.append(f"{indent}.. code-block:: {lang}\n\n")

        body_indent = " " * (self._indent_level + 3)
        indented_lines = []
        for line in content.splitlines():
            if line.strip():
                indented_lines.append(f"{body_indent}{line}")
            else:
                indented_lines.append("")
        body = "\n".join(indented_lines)
        self.output.append(f"{body}\n\n")

    def visit_list(self, node: Any) -> None:
        """Render bullets and handle list level nesting contexts."""
        old_depth = self._current_list_depth
        self._current_list_depth += 1

        for item in node.items:
            self.visit(item)

        self._current_list_depth = old_depth
        self._ensure_blank_line()

    def visit_listitem(self, node: Any) -> None:
        """Render list item formatting, preserving ordered vs unordered marker."""
        indent_size = (self._current_list_depth - 1) * 2
        indent = " " * indent_size

        content = ""
        if hasattr(node, "principal") and node.principal:
            content = "".join(self.render_inline(inline) for inline in node.principal)

        marker = getattr(node, "marker", "*") or "*"
        is_ordered = marker.startswith(".") or (marker and marker[0].isdigit())
        bullet = "#." if is_ordered else "*"

        self.output.append(f"{indent}{bullet} {content}\n")

        # Render nested block children under this item
        old_indent = self._indent_level
        self._indent_level += indent_size + 2
        for block in node.blocks:
            self.visit(block)
        self._indent_level = old_indent

    def visit_descriptionlist(self, node: Any) -> None:
        """Render description lists."""
        for item in node.items:
            self.visit(item)

    def _ensure_blank_line(self) -> None:
        """Ensure the output ends with exactly one blank line."""
        last_str = ""
        for s in reversed(self.output):
            if s:
                last_str = s
                break
        if not last_str:
            return

        trailing_newlines = len(last_str) - len(last_str.rstrip("\n"))
        if trailing_newlines == 0:
            self.output.append("\n\n")
        elif trailing_newlines == 1:
            self.output.append("\n")

    def visit_descriptionlistitem(self, node: Any) -> None:
        """Render a single description list item (definition)."""
        for term in node.terms:
            term_text = "".join(self.render_inline(inline) for inline in term.inlines)
            self.output.append(f"{term_text}\n")

        old_indent = self._indent_level
        # reST standard definition block is indented by 3 spaces
        self._indent_level += 3
        for block in node.blocks:
            self.visit(block)
        self._indent_level = old_indent
        self._ensure_blank_line()

    def visit_admonition(self, node: Any) -> None:
        """Render standard admonition blocks or Sphinx version directives."""
        role = ""
        if hasattr(node, "has_role"):
            if node.has_role("versionadded"):
                role = "versionadded"
            elif node.has_role("versionchanged"):
                role = "versionchanged"
            elif node.has_role("deprecated"):
                role = "deprecated"
        if not role:
            attrs = getattr(node, "attributes", {}) or {}
            attr_role = str(attrs.get("role", "")).lower()
            for cand in attr_role.split():
                if cand in ("versionadded", "versionchanged", "deprecated"):
                    role = cand
                    break

        indent = " " * self._indent_level
        if role in ("versionadded", "versionchanged", "deprecated"):
            version = ""
            title_text = getattr(node, "title_text", None)
            if not title_text and hasattr(node, "title") and node.title:
                title_text = "".join(
                    self.render_inline(inl)
                    for inl in getattr(node.title, "inlines", [])
                )
            if title_text:
                match = re.search(
                    r"(?:version\s+|v\s*)?([0-9]+(?:\.[0-9a-zA-Z_-]+)*)",
                    title_text,
                    re.IGNORECASE,
                )
                if match:
                    version = match.group(1).rstrip(".,;:").strip()
                else:
                    version = title_text.strip()
            if not version:
                node_text = getattr(node, "plain_text", "")
                if not node_text:
                    node_text = " ".join(
                        getattr(b, "plain_text", "")
                        for b in getattr(node, "blocks", [])
                    )
                match = re.search(
                    r"(?:version\s+|v\s*)?([0-9]+(?:\.[0-9a-zA-Z_-]+)*)",
                    node_text,
                    re.IGNORECASE,
                )
                if match:
                    version = match.group(1).rstrip(".,;:").strip()

            arg = f" {version}" if version else ""
            self.output.append(f"{indent}.. {role}::{arg}\n\n")
        else:
            variant = getattr(node, "variant", "note").lower()
            self.output.append(f"{indent}.. {variant}::\n\n")

        old_indent = self._indent_level
        self._indent_level += 3
        for block in getattr(node, "blocks", []):
            self.visit(block)
        self._indent_level = old_indent

    def visit_thematic_break(self, node: Any) -> None:
        """Render thematic breaks (horizontal lines)."""
        indent = " " * self._indent_level
        self.output.append(f"{indent}----\n\n")

    def visit_table(self, node: Any) -> None:
        """Render table blocks using Sphinx list-table directives."""
        indent = " " * self._indent_level
        title = ""
        if getattr(node, "title_text", None):
            title = f" {node.title_text}"
        elif hasattr(node, "title") and node.title:
            title_text = "".join(
                self.render_inline(inl) for inl in getattr(node.title, "inlines", [])
            )
            title = f" {title_text}"

        self.output.append(f"{indent}.. list-table::{title}\n\n")

        rows = getattr(node, "rows", [])
        body_indent = " " * (self._indent_level + 3)
        continuation_indent = body_indent + "    "

        for _row_idx, row in enumerate(rows):
            cells = getattr(row, "cells", [])
            for col_idx, cell in enumerate(cells):
                cell_blocks = getattr(cell, "blocks", [])
                cell_parts = []
                for b in cell_blocks:
                    inlines = getattr(b, "inlines", [])
                    cell_parts.append(
                        "".join(self.render_inline(inl) for inl in inlines).strip()
                    )
                cell_text = " ".join(cell_parts).strip()
                prefix = "* - " if col_idx == 0 else "  - "
                lines = cell_text.splitlines()
                if lines:
                    self.output.append(f"{body_indent}{prefix}{lines[0]}\n")
                    for extra_line in lines[1:]:
                        self.output.append(f"{continuation_indent}{extra_line}\n")
                else:
                    self.output.append(f"{body_indent}{prefix}\n")
        self.output.append("\n")
