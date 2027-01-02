"""The library's routes for segments, alignments and transliterations (API 2.16: testing and prod).

`detect` reads the environment's own list of routes (/openapi.json) on every run. An environment that runs
another version is refused before anything is sent, never guessed at.
"""
from __future__ import annotations

import re

MARK = "/v2/editions/{edition_id}/segmentation"          # 2.16


def _error(message, status=None):
    from .api import ApiError
    return ApiError(message, status)


def _pages(client, path) -> list:
    out, off = [], 0
    while True:
        page = client.get(f"{path}?limit=200&offset={off}")
        got = page if isinstance(page, list) else page.get("items", [])
        out += got
        if isinstance(page, list) or not page.get("has_more") or not got:
            return out
        off += len(got)


def _pair_refs(rows) -> list:
    return [(str(x["source_segment"]["reference"]), str(x["target_segment"]["reference"])) for x in rows]


class Routes:
    """One segmentation per edition, addressed by the edition's id."""
    version = "2.16"

    def __init__(self, client):
        self.c = client

    # segmentation and segments
    def segmentation(self, eid):
        """The edition's segmentation, or None."""
        return self.c.get_or_none(f"/v2/editions/{eid}/segmentation") or None

    def segments(self, eid) -> list:
        """The edition's segments; [] when it has no segmentation (a replace stopped after its DELETE)."""
        try:
            return _pages(self.c, f"/v2/editions/{eid}/segmentation/segments")
        except RuntimeError as exc:
            if getattr(exc, "status", None) == 404 and "Segmentation for edition" in str(exc):
                return []
            raise

    def post_segmentation(self, eid, body):
        return self.c.post(self.post_label(eid), body, timeout=300)

    def delete_segmentation(self, eid):
        self.c.delete(self.delete_label(eid))

    def post_label(self, eid):
        return f"/v2/editions/{eid}/segmentation"

    delete_label = post_label

    # alignments
    def alignment_label(self, src, tgt):
        return f"/v2/editions/{src}/alignments/{tgt}"

    def alignments(self, eid) -> list:
        """[{source, target}]: what this edition is aligned with."""
        rows = self.c.get(f"/v2/editions/{eid}/alignments") or []
        rows = rows.get("items", []) if isinstance(rows, dict) else rows
        return [{"source": a.get("aligned_edition_id"), "target": a.get("target_edition_id")} for a in rows]

    def pairs(self, src, tgt) -> list:
        """[(source reference, target reference)]; [] when the two are not aligned."""
        try:
            return _pair_refs(_pages(self.c, self.alignment_label(src, tgt)))
        except RuntimeError as exc:
            if getattr(exc, "status", None) in (404, 422):
                return []
            raise

    def put_pairs(self, src, tgt, pairs):
        body = [{"source_segment_reference": s, "target_segment_reference": t} for s, t in pairs]
        self.c.put(self.alignment_label(src, tgt), {"alignments": body}, timeout=300)

    def delete_pairs(self, src, tgt):
        self.c.delete(self.alignment_label(src, tgt))

    # transliterations
    def transliterations(self, text_id, root_eid) -> list:
        rows = self.c.get(f"/v2/editions/{root_eid}/transliterations") or []
        return rows.get("items", []) if isinstance(rows, dict) else rows

    def same_reader(self, edition, phonetics_for, script) -> bool:
        """True when `edition` is written in this script for these readers."""
        return ((edition.get("script") or "") == (script or "")
                and (edition.get("phonetics_for") or "") == (phonetics_for or ""))


def detect(client):
    """The routes of the environment `client` talks to. Never a guess: unknown means stop."""
    env = client.env.name
    try:
        paths = (client.spec() or {}).get("paths") or {}
    except RuntimeError as exc:
        paths, why = {}, str(exc)
    else:
        why = "its list of routes is empty"
    if paths:
        if MARK in paths:
            return Routes(client)
        raise _error(f"{env} runs an API version this tool does not support yet (it knows 2.16): nothing sent")
    m = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.\d+)?", str((client.get("/__/health") or {}).get("version") or ""))
    if m and (int(m[1]), int(m[2])) < (2, 17):      # a release says its number; dev and testing only name a commit
        return Routes(client)
    raise _error(f"cannot tell which API version {env} runs, or it is not 2.16 ({why}): nothing sent, try again")
