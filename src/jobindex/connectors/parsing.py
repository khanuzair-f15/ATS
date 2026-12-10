"""Bounded parsing for connector payloads (A22, SEC-16).

Every connector payload is untrusted input. These helpers are the only
supported entry points for parsing response bodies, and every bound is
enforced *during* parsing — a pathological payload is aborted
mid-stream, never fully materialized and then measured:

- ``parse_json_bounded`` runs a string-aware tokenizer pre-scan that
  counts nesting depth and nodes (containers + scalar values, dict
  keys excluded to match the materialized node count) and aborts past
  the caps before ``json.loads`` builds any object. The post-parse
  iterative count remains as an exact backstop.
- ``parse_xml_bounded`` streams with ``iterparse``: element count,
  depth and text bytes are accounted on start/end events and the parse
  aborts past the caps without completing the tree. Entity resolution,
  DTD loading and network access stay disabled, ``<!ENTITY``
  declarations are rejected before parsing, and DTD-bearing documents
  are rejected after it.
- ``parse_html_bounded`` / ``parse_html_fragment_bounded`` feed an
  lxml HTML pull parser in chunks and count elements, depth and text
  bytes on start/end events, aborting mid-stream past the caps; the
  tree never grows past the caps plus one chunk.
  ``check_tree_bounds`` remains the exact backstop.
- ``check_tree_bounds`` applies the node/depth/text caps to an
  already-parsed lxml tree.

Caps are generous relative to real job-board payloads (the largest
observed listing is a few thousand postings) and exist to turn
pathological payloads into classified parse failures instead of
unbounded CPU/memory consumption. The A21 body cap (64 MiB
decompressed) remains the outer bound on input size.
"""

from __future__ import annotations

import json
import re
from typing import Any

from jobindex.connectors.context import ConnectorParseError

MAX_JSON_DEPTH = 100
# Node caps sized to the 64 MiB body cap: ~30 nodes/posting at the
# measured Greenhouse width admits ~16,000 postings before the cap
# binds; depth pre-scan remains the primary nesting guard.
MAX_JSON_NODES = 500_000
MAX_TREE_NODES = 500_000
MAX_TREE_DEPTH = 200
# Text volume cap: text is a subset of the input bytes (entity
# decoding does not amplify), so this binds well below the body cap
# while staying far above any observed description/listing text.
MAX_TREE_TEXT_BYTES = 32 * 1024 * 1024


# Tokenizer for the JSON pre-scan. Alternatives, in order: a complete
# string (possessive runs keep unterminated/backslash-heavy strings
# linear — no backtracking blowup), a lone quote (unterminated string:
# the rest of the input is string content), one structural character,
# whitespace, or a literal run (numbers/true/false/null and any other
# non-delimiter run, mirroring the per-character state machine).
_JSON_TOKEN = re.compile(
    r'"(?:[^"\\]++|\\[\s\S])*"'  # complete string
    r'|"'  # lone quote: unterminated string begins
    r"|[{\[\]},:]"  # structural
    r"|\s+"  # whitespace
    r"|[^,\]}\s]+"  # literal run
)


def _json_prescan(text: str) -> None:
    """Reject over-deep / over-large JSON before ``json.loads`` runs.

    Tokenizer pass counting depth and nodes with the same semantics
    as a per-character scan. A node is a container or a scalar
    *value*; dict keys are tracked (so their strings are not
    miscounted as values) but not counted, matching the materialized
    node count. Raises ConnectorParseError past either cap — before
    any object is built.
    """
    depth = 0
    nodes = 0
    max_nodes = MAX_JSON_NODES
    max_depth = MAX_JSON_DEPTH
    # Open containers: True for objects (next string may be a key),
    # False for arrays. ``expect_key`` mirrors the innermost object.
    containers: list[bool] = []
    expect_key = False

    for token in _JSON_TOKEN.findall(text):
        first = token[0]
        if first == '"':
            if len(token) == 1:
                # Unterminated string: remaining input is string
                # content; json.loads rejects it downstream.
                break
            if not expect_key:
                nodes += 1
                if nodes > max_nodes:
                    raise ConnectorParseError("JSON node count exceeds bound")
            expect_key = False
        elif first == "{" or first == "[":
            depth += 1
            if depth > max_depth:
                raise ConnectorParseError("JSON nesting depth exceeds bound")
            nodes += 1
            if nodes > max_nodes:
                raise ConnectorParseError("JSON node count exceeds bound")
            is_object = first == "{"
            containers.append(is_object)
            expect_key = is_object
        elif first == "}" or first == "]":
            depth -= 1
            if containers:
                containers.pop()
            # A closed container is a value in its parent; the next
            # string can only be a key after a comma, which re-arms
            # expect_key below.
            expect_key = False
        elif first == ",":
            expect_key = bool(containers and containers[-1])
        elif first == ":" or first.isspace():
            continue
        else:
            # Literal run: one scalar value node.
            nodes += 1
            if nodes > max_nodes:
                raise ConnectorParseError("JSON node count exceeds bound")


def _json_node_count(value: Any) -> int:
    """Iterative node count (containers + scalars); no recursion."""
    count = 0
    stack: list[Any] = [value]
    while stack:
        item = stack.pop()
        count += 1
        if count > MAX_JSON_NODES:
            raise ConnectorParseError("JSON node count exceeds bound")
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return count


def parse_json_bounded(data: bytes | str) -> Any:
    """Parse JSON with depth/node bounds; ConnectorParseError on failure."""
    if isinstance(data, bytes):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ConnectorParseError("Response body is not valid UTF-8 JSON") from exc
    else:
        text = data
    _json_prescan(text)
    try:
        value = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ConnectorParseError("Malformed JSON payload") from exc
    _json_node_count(value)
    return value


def _json_value_end(text: str, start: int) -> int:
    """End index (exclusive) of the JSON value at ``start``, caps enforced.

    Same string-aware accounting as :func:`_json_prescan`, but the scan
    stops when the first value closes so an embedded object can be
    bounded *before* any of it is materialized. Raises
    ConnectorParseError past the depth/node caps or when no complete
    value is present.
    """
    depth = 0
    nodes = 0
    containers: list[bool] = []
    expect_key = False
    in_string = False
    escaped = False
    string_is_key = False
    in_literal = False
    root_is_container = False

    def count_node() -> None:
        nonlocal nodes
        nodes += 1
        if nodes > MAX_JSON_NODES:
            raise ConnectorParseError("JSON node count exceeds bound")

    idx = start
    while idx < len(text):
        ch = text[idx]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
                if not string_is_key:
                    count_node()
                    if not root_is_container:
                        return idx + 1
            idx += 1
            continue
        if in_literal:
            if ch in ",}] \t\r\n":
                in_literal = False
                count_node()
                if not root_is_container:
                    return idx
                # Fall through: the delimiter is structural.
            else:
                idx += 1
                continue
        if ch == '"':
            in_string = True
            string_is_key = expect_key
            expect_key = False
        elif ch in "[{":
            root_is_container = True
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise ConnectorParseError("JSON nesting depth exceeds bound")
            count_node()
            containers.append(ch == "{")
            expect_key = ch == "{"
        elif ch in "]}":
            depth -= 1
            if containers:
                containers.pop()
            expect_key = False
            if root_is_container and depth == 0:
                return idx + 1
        elif ch == ",":
            expect_key = bool(containers and containers[-1])
        elif ch in ": \t\r\n":
            pass
        else:
            in_literal = True
        idx += 1
    if in_literal:
        count_node()
        return idx
    raise ConnectorParseError("Embedded JSON value is incomplete")


def parse_json_value_bounded(text: str, start: int = 0) -> tuple[Any, int]:
    """Parse one embedded JSON value with pre-materialization bounds.

    Replacement for ``json.JSONDecoder().raw_decode`` on untrusted
    text: the value's extent is located under the depth/node caps
    first, then ``json.loads`` runs only on the bounded slice.
    Returns ``(value, end_index)``; trailing content is untouched.
    """
    end = _json_value_end(text, start)
    try:
        value = json.loads(text[start:end])
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ConnectorParseError("Malformed embedded JSON value") from exc
    _json_node_count(value)
    return value, end


def _text_len(part: str | None) -> int:
    """UTF-8 byte length of a text part (ASCII fast path)."""
    if not part:
        return 0
    return len(part) if part.isascii() else len(part.encode("utf-8", "surrogatepass"))


def check_tree_bounds(root: Any) -> None:
    """Apply node/depth/text caps to a parsed lxml tree (iterative walk)."""
    count = 0
    text_bytes = 0
    stack: list[tuple[Any, int]] = [(root, 0)]
    while stack:
        node, depth = stack.pop()
        count += 1
        if count > MAX_TREE_NODES:
            raise ConnectorParseError("Parsed tree node count exceeds bound")
        if depth > MAX_TREE_DEPTH:
            raise ConnectorParseError("Parsed tree depth exceeds bound")
        for part in (node.text, node.tail):
            if part:
                text_bytes += len(part.encode("utf-8", "surrogatepass"))
                if text_bytes > MAX_TREE_TEXT_BYTES:
                    raise ConnectorParseError("Parsed tree text exceeds bound")
        for child in node:
            stack.append((child, depth + 1))


def parse_xml_bounded(content: bytes) -> Any:
    """Stream-parse XML with in-parse caps; reject DTDs and huge trees."""
    from lxml import etree

    if b"<!ENTITY" in content.upper():
        raise ConnectorParseError("XML payload with DTD entities rejected")
    parser = etree.XMLPullParser(
        events=("start", "end"),
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        recover=False,
        huge_tree=False,
    )
    count = 0
    depth = 0
    text_bytes = 0

    def drain() -> None:
        nonlocal count, depth, text_bytes
        for event, elem in parser.read_events():
            node: Any = elem
            if event == "start":
                count += 1
                if count > MAX_TREE_NODES:
                    raise ConnectorParseError("Parsed tree node count exceeds bound")
                depth += 1
                if depth > MAX_TREE_DEPTH:
                    raise ConnectorParseError("Parsed tree depth exceeds bound")
            else:
                depth -= 1
                text_bytes += _text_len(node.text) + _text_len(node.tail)
                if text_bytes > MAX_TREE_TEXT_BYTES:
                    raise ConnectorParseError("Parsed tree text exceeds bound")

    try:
        # Chunked feeding keeps our caps binding ahead of libxml2's
        # internal limits: events drain (and abort) per chunk.
        for offset in range(0, len(content), 1_024):
            parser.feed(content[offset : offset + 1_024])
            drain()
        root = parser.close()
        drain()
    except etree.XMLSyntaxError as exc:
        raise ConnectorParseError("Malformed XML payload") from exc
    docinfo = root.getroottree().docinfo
    dtd = getattr(docinfo, "internalDTD", None)
    entities_fn = getattr(dtd, "entities", None) if dtd is not None else None
    if (
        getattr(docinfo, "system_url", None)
        or getattr(docinfo, "public_id", None)
        or (entities_fn is not None and list(entities_fn()))
        or "<!ENTITY" in (getattr(docinfo, "doctype", "") or "").upper()
    ):
        raise ConnectorParseError("XML payload with DTD entities rejected")
    return root


def iter_xml_subtrees(content: bytes, names: frozenset[str]) -> Any:
    """Yield ``("root", localname)`` then ``("subtree", element)`` events.

    Streaming counterpart of :func:`parse_xml_bounded` for documents
    whose consumers process one repeated subtree at a time (sitemaps):
    the same in-parse caps (nodes, depth, text bytes) and DTD
    rejections apply, but each yielded subtree is cleared and pruned
    before the next is built, so peak memory is one subtree plus the
    root shell instead of the whole tree. A yielded element is only
    valid until the iterator advances — consumers must extract what
    they need immediately. The DTD docinfo check runs at exhaustion:
    a violating document raises after the last yield, so consumers
    must treat yields as provisional until the iterator completes.
    """
    from lxml import etree

    if b"<!ENTITY" in content.upper():
        raise ConnectorParseError("XML payload with DTD entities rejected")
    parser = etree.XMLPullParser(
        events=("start", "end"),
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        recover=False,
        huge_tree=False,
    )
    count = 0
    depth = 0
    text_bytes = 0
    root_seen = False

    def drain() -> Any:
        nonlocal count, depth, text_bytes, root_seen
        for event, elem in parser.read_events():
            node: Any = elem
            if event == "start":
                count += 1
                if count > MAX_TREE_NODES:
                    raise ConnectorParseError("Parsed tree node count exceeds bound")
                depth += 1
                if depth > MAX_TREE_DEPTH:
                    raise ConnectorParseError("Parsed tree depth exceeds bound")
                if not root_seen:
                    root_seen = True
                    yield ("root", node.tag.rsplit("}", 1)[-1] if isinstance(node.tag, str) else "")
            else:
                depth -= 1
                text_bytes += _text_len(node.text) + _text_len(node.tail)
                if text_bytes > MAX_TREE_TEXT_BYTES:
                    raise ConnectorParseError("Parsed tree text exceeds bound")
                name = node.tag.rsplit("}", 1)[-1] if isinstance(node.tag, str) else ""
                if name in names and depth >= 1:
                    yield ("subtree", node)
                    node.clear()
                    parent = node.getparent()
                    if parent is not None:
                        while node.getprevious() is not None:
                            del parent[0]

    try:
        for offset in range(0, len(content), 65_536):
            parser.feed(content[offset : offset + 65_536])
            yield from drain()
        root = parser.close()
        yield from drain()
    except etree.XMLSyntaxError as exc:
        raise ConnectorParseError("Malformed XML payload") from exc
    if root is None or not root_seen:
        raise ConnectorParseError("Malformed XML payload")
    docinfo = root.getroottree().docinfo
    dtd = getattr(docinfo, "internalDTD", None)
    entities_fn = getattr(dtd, "entities", None) if dtd is not None else None
    if (
        getattr(docinfo, "system_url", None)
        or getattr(docinfo, "public_id", None)
        or (entities_fn is not None and list(entities_fn()))
        or "<!ENTITY" in (getattr(docinfo, "doctype", "") or "").upper()
    ):
        raise ConnectorParseError("XML payload with DTD entities rejected")


def _html_pull_parse(content: bytes) -> Any:
    """Chunk-fed HTML pull parse with in-parse element/depth/text caps.

    Events drain after every chunk, so a cap breach aborts the parse
    mid-stream: the tree never grows past the caps plus one chunk.
    Returns the document root element.
    """
    from lxml import etree, html

    parser = etree.HTMLPullParser(events=("start", "end", "comment", "pi"))
    # Match html.fromstring element classes (HtmlElement methods such
    # as text_content() must keep working for callers).
    parser.set_element_class_lookup(html.HtmlElementClassLookup())
    count = 0
    depth = 0
    text_bytes = 0

    def drain() -> None:
        nonlocal count, depth, text_bytes
        for event, elem in parser.read_events():
            node: Any = elem
            if event == "start":
                count += 1
                if count > MAX_TREE_NODES:
                    raise ConnectorParseError("Parsed tree node count exceeds bound")
                depth += 1
                if depth > MAX_TREE_DEPTH:
                    raise ConnectorParseError("Parsed tree depth exceeds bound")
            elif event == "end":
                depth -= 1
                text_bytes += _text_len(node.text) + _text_len(node.tail)
                if text_bytes > MAX_TREE_TEXT_BYTES:
                    raise ConnectorParseError("Parsed tree text exceeds bound")
            else:  # comment / processing instruction nodes
                count += 1
                if count > MAX_TREE_NODES:
                    raise ConnectorParseError("Parsed tree node count exceeds bound")

    try:
        for offset in range(0, len(content), 65_536):
            parser.feed(content[offset : offset + 65_536])
            drain()
        root = parser.close()
        drain()
    except ConnectorParseError:
        raise
    except Exception as exc:  # lxml raises several parse error types
        raise ConnectorParseError("Malformed HTML payload") from exc
    if root is None:
        raise ConnectorParseError("Malformed HTML payload")
    return root


def parse_html_bounded(content: bytes) -> Any:
    """Parse an HTML document under in-parse streaming bounds."""
    tree = _html_pull_parse(content)
    check_tree_bounds(tree)
    return tree


def parse_html_fragment_bounded(content: str, create_parent: str = "div") -> Any:
    """Parse an HTML fragment under in-parse streaming bounds.

    The fragment is pull-parsed inside a synthetic ``create_parent``
    wrapper (the same element ``fragment_fromstring`` would create)
    and the wrapper is returned detached, preserving fragment
    semantics for description-shaped markup.
    """
    from lxml import html

    wrapped = f"<{create_parent}>{content}</{create_parent}>".encode()
    document = _html_pull_parse(wrapped)
    for element in document.iter():
        if element.tag == create_parent:
            parent = element
            break
    else:  # pragma: no cover - wrapper always present in the parse
        raise ConnectorParseError("Malformed HTML payload")
    fragment = html.fragment_fromstring("", create_parent=create_parent)
    fragment.text = parent.text
    for child in list(parent):
        fragment.append(child)
    check_tree_bounds(fragment)
    return fragment


__all__ = [
    "MAX_JSON_DEPTH",
    "MAX_JSON_NODES",
    "MAX_TREE_DEPTH",
    "MAX_TREE_NODES",
    "MAX_TREE_TEXT_BYTES",
    "check_tree_bounds",
    "parse_html_bounded",
    "parse_html_fragment_bounded",
    "parse_json_bounded",
    "parse_xml_bounded",
]
