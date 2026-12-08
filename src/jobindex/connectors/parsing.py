"""Bounded parsing for connector payloads (A22, SEC-16).

Every connector payload is untrusted input. These helpers are the only
supported entry points for parsing response bodies:

- ``parse_json_bounded`` rejects payloads whose nesting depth or node
  count exceeds the caps *before* the recursive JSON scanner can be
  driven into deep recursion, and raises :class:`ConnectorParseError`
  for malformed JSON (never a bare ``JSONDecodeError`` leaking past the
  connector boundary).
- ``parse_xml_bounded`` parses with entity resolution and network
  access disabled and rejects DTD-bearing documents and oversized trees.
- ``check_tree_bounds`` applies the node/depth caps to an already-parsed
  lxml tree (HTML fragments parsed by connectors).

Caps are generous relative to real job-board payloads (the largest
observed listing is a few thousand postings) and exist to turn
pathological payloads into classified parse failures instead of
unbounded CPU/memory consumption.
"""

from __future__ import annotations

import json
from typing import Any

from jobindex.connectors.context import ConnectorParseError

MAX_JSON_DEPTH = 100
# Node caps sized to the 64 MiB body cap: ~30 nodes/posting at the
# measured Greenhouse width admits ~16,000 postings before the cap
# binds; depth pre-scan remains the primary nesting guard.
MAX_JSON_NODES = 500_000
MAX_TREE_NODES = 500_000
MAX_TREE_DEPTH = 200


def _json_depth_prescan(text: str) -> None:
    """Reject over-deep JSON before ``json.loads`` recurses into it.

    String-aware bracket scan: brackets inside strings (and escaped
    quotes) do not count. Raises ConnectorParseError past the cap.
    """
    depth = 0
    in_string = False
    escaped = False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise ConnectorParseError("JSON nesting depth exceeds bound")
        elif ch in "]}":
            depth -= 1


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
    _json_depth_prescan(text)
    try:
        value = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ConnectorParseError("Malformed JSON payload") from exc
    _json_node_count(value)
    return value


def check_tree_bounds(root: Any) -> None:
    """Apply node/depth caps to a parsed lxml tree (iterative walk)."""
    count = 0
    stack: list[tuple[Any, int]] = [(root, 0)]
    while stack:
        node, depth = stack.pop()
        count += 1
        if count > MAX_TREE_NODES:
            raise ConnectorParseError("Parsed tree node count exceeds bound")
        if depth > MAX_TREE_DEPTH:
            raise ConnectorParseError("Parsed tree depth exceeds bound")
        for child in node:
            stack.append((child, depth + 1))


def parse_xml_bounded(content: bytes) -> Any:
    """Parse XML with entities/network off; reject DTDs and huge trees."""
    from lxml import etree

    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, recover=False,
        huge_tree=False,
    )
    try:
        root = etree.fromstring(content, parser)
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
    check_tree_bounds(root)
    return root


__all__ = [
    "MAX_JSON_DEPTH",
    "MAX_JSON_NODES",
    "MAX_TREE_DEPTH",
    "MAX_TREE_NODES",
    "check_tree_bounds",
    "parse_json_bounded",
    "parse_xml_bounded",
]
