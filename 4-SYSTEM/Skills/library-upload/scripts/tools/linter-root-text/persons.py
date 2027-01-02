"""Do the persons a note names exist in the library?

The same file sits in linter-root-text and linter-commentary, byte-identical: change one, copy it to the other.

A person is given by an id, `[bdrc:P1583]` or `[op:…]`. The library refuses a text that names a person it does not
have, so a missing one is an ERROR. When the library cannot be asked (no connection, no API key, …) nothing is
wrong with the note: that is one WARN with the reason.

An AI contributor (`Rails [op:…]`, sent with type `ai`) has a record among the persons too, so its id is checked the
same way. The library would not refuse a wrong one: it would add a second AI under that id, without a word.
"""
from __future__ import annotations
import urllib.parse

import constants
from constants import Unavailable, call_api

_FOUND: dict = {}        # (kind, id) -> bool, so that each person is asked for once per run


def _exists(kind, value) -> bool:
    if (kind, value) not in _FOUND:
        if kind == "bdrc":
            page = call_api(f"{constants.PERSONS_API}?{urllib.parse.urlencode({'bdrc': value, 'limit': 1})}")
            found = any(p.get("bdrc") == value for p in (page or {}).get("items") or [])
        else:
            found = call_api(f"{constants.PERSONS_API}/{urllib.parse.quote(value, safe='')}") is not None
        _FOUND[kind, value] = found
    return _FOUND[kind, value]


def check_persons(contributions) -> list:
    """-> [(level, message)] for the persons among a note's contributions."""
    people = {}          # (kind, id, is it an AI?) -> roles, in the order of the note
    for c in contributions if isinstance(contributions, list) else []:
        if not isinstance(c, dict):
            continue
        ai = c.get("type") == "ai" or bool(c.get("ai_id"))
        for kind, value in (("op", c.get("id") or c.get("ai_id")), ("bdrc", c.get("bdrc_id"))):
            if isinstance(value, str) and value.strip():
                people.setdefault((kind, value.strip(), ai), []).append(("AI " if ai else "") + str(c.get("role") or "person"))

    items, found, unchecked, why = [], [], [], None
    for (kind, value, ai), roles in people.items():
        label = f"{' and '.join(dict.fromkeys(roles))} [{kind}:{value}]"
        try:
            exists = _exists(kind, value)
        except Unavailable as exc:
            unchecked.append(label)
            why = str(exc)
            continue
        if exists:
            found.append(label)
        elif ai:
            items.append(("ERROR", f"{label}: no such AI contributor on {constants.API_NAME} — give the id it has there, "
                                   "as in `Rails [op:…]` (the library would add a second one under this id)"))
        else:
            items.append(("ERROR", f"{label}: no such person on {constants.API_NAME} — fix the id, or add the person "
                                   "there first (the library refuses a text with an unknown person)"))
    if found:
        items.append(("INFO", f"persons: found on {constants.API_NAME}: {', '.join(found)}"))
    if unchecked:
        items.append(("WARN", f"persons: could not check that {', '.join(unchecked)} "
                              f"exist{'s' if len(unchecked) == 1 else ''}: {why}"))
    return items
