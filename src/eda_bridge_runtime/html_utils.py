"""Pure-stdlib HTML-to-Markdown extraction for zero-dependency offline EDA servers."""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser

_SKIP_TAGS = frozenset(
    {"script", "style", "noscript", "template", "nav", "aside", "form", "header", "footer"}
)
_SKIP_IDS = frozenset({"buildmetadata"})
_SKIP_CLASSES = frozenset({"headerlink", "rst-footer-buttons", "wy-breadcrumbs"})
_MAIN_IDS = frozenset({"ks-content", "mc-main-content"})
_MAIN_TAGS = frozenset({"main", "article"})
_BLOCK_TAGS = frozenset(
    {"p", "div", "section", "blockquote", "tr", "dt", "dd", "ul", "ol", "table"}
)
_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


class _StdlibMarkdownParser(HTMLParser):
    def __init__(self, *, skip_internal_links: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self.skip_internal_links = skip_internal_links
        self.title_chunks: list[str] = []
        self.first_h1: str | None = None
        self._in_title = False
        self._in_h1 = False
        self._h1_chunks: list[str] = []
        self._skip_depth = 0
        self._in_pre = False
        self._in_code = False
        self._link_stack: list[tuple[str | None, list[str]]] = []
        self._main_depth = 0
        self._found_main = False
        self._main_chunks: list[str] = []
        self._body_chunks: list[str] = []
        self._in_body = False
        self._tag_stack: list[tuple[str, bool, bool]] = []

    def _emit(self, text: str) -> None:
        if self._link_stack:
            self._link_stack[-1][1].append(text)
            return
        if self._main_depth > 0:
            self._main_chunks.append(text)
        elif self._in_body or not self._found_main:
            self._body_chunks.append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if tag == "title" and self._skip_depth == 0:
            self._in_title = True
            return
        if tag == "body":
            self._in_body = True

        classes = set(attr_map.get("class", "").split())
        elem_id = attr_map.get("id", "")
        is_void = tag in _VOID_TAGS

        is_skip = tag in _SKIP_TAGS or elem_id in _SKIP_IDS or bool(classes & _SKIP_CLASSES)
        is_main = (
            not self._found_main
            and self._skip_depth == 0
            and (
                elem_id in _MAIN_IDS
                or tag in _MAIN_TAGS
                or attr_map.get("role", "").lower() == "main"
            )
        )

        if not is_void:
            self._tag_stack.append((tag, is_skip, is_main))
        if is_skip:
            if not is_void:
                self._skip_depth += 1
            return
        if is_main and not is_void:
            self._found_main = True
            self._main_depth += 1

        if self._skip_depth > 0:
            return

        if tag == "h1" and self.first_h1 is None:
            self._in_h1 = True
            self._h1_chunks = []

        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            level = int(tag[1])
            self._emit(f"\n\n{'#' * level} ")
        elif tag == "br":
            self._emit("\n")
        elif tag == "hr":
            self._emit("\n\n---\n\n")
        elif tag == "li":
            self._emit("\n- ")
        elif tag == "pre":
            self._in_pre = True
            self._emit("\n\n```\n")
        elif tag == "code" and not self._in_pre:
            self._in_code = True
            self._emit("`")
        elif tag == "a":
            href = attr_map.get("href", "").strip()
            if self.skip_internal_links and href.startswith("#"):
                href = ""
            self._link_stack.append((href or None, []))
        elif tag in {"td", "th"}:
            self._emit(" | ")
        elif tag in _BLOCK_TAGS:
            self._emit("\n\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self._in_title = False
            return
        if tag == "body":
            self._in_body = False

        if self._skip_depth == 0:
            if tag == "h1" and self._in_h1:
                self._in_h1 = False
                heading = " ".join("".join(self._h1_chunks).split())
                if heading and self.first_h1 is None:
                    self.first_h1 = heading
            if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                self._emit("\n\n")
            elif tag == "pre":
                self._in_pre = False
                self._emit("\n```\n\n")
            elif tag == "code" and self._in_code and not self._in_pre:
                self._in_code = False
                self._emit("`")
            elif tag == "a" and self._link_stack:
                href, text_chunks = self._link_stack.pop()
                label = " ".join("".join(text_chunks).split())
                if href and label:
                    self._emit(f"[{label}]({href})")
                elif label:
                    self._emit(label)
            elif tag in {"p", "tr", "li"}:
                self._emit("\n")

        # Unwind tag stack down to matching tag if present
        for idx in range(len(self._tag_stack) - 1, -1, -1):
            stacked_tag, was_skip, was_main = self._tag_stack[idx]
            if stacked_tag == tag:
                for _, s_skip, s_main in self._tag_stack[idx:]:
                    if s_skip and self._skip_depth > 0:
                        self._skip_depth -= 1
                    if s_main and self._main_depth > 0:
                        self._main_depth -= 1
                del self._tag_stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_chunks.append(data)
            return
        if self._skip_depth > 0:
            return
        if self._in_h1:
            self._h1_chunks.append(data)
        if self._in_pre:
            self._emit(data)
        else:
            collapsed = re.sub(r"[ \t\r\n]+", " ", data)
            if collapsed:
                self._emit(collapsed)

    def render(self) -> tuple[str | None, str | None, str]:
        chunks = self._main_chunks if self._found_main and self._main_chunks else self._body_chunks
        raw_md = "".join(chunks)
        lines = [line.rstrip() for line in raw_md.splitlines()]
        cleaned = "\n".join(lines)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
        title = " ".join(html.unescape("".join(self.title_chunks)).split()) or None
        return title, self.first_h1, cleaned


def html_to_markdown(
    raw_html: str,
    *,
    skip_internal_links: bool = False,
) -> tuple[str | None, str | None, str]:
    """Convert HTML to (html_title, first_h1, markdown) using only Python stdlib."""
    parser = _StdlibMarkdownParser(skip_internal_links=skip_internal_links)
    parser.feed(raw_html)
    parser.close()
    return parser.render()
