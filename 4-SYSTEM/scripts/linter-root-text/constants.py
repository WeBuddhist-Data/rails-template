from __future__ import annotations
import http.client
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from languages import (
    LANGUAGE_VALUES as _LV,
    LANGUAGE_NAME_MAP as _LNM,
    LANGUAGE_CODE_TO_NAME as _LC2N,
)

LICENSE_VALUES = frozenset({
    "cc0", "public", "cc-by", "cc-by-sa", "cc-by-nd",
    "cc-by-nc", "cc-by-nc-sa", "cc-by-nc-nd", "copyrighted", "unknown",
})
ROLE_VALUES = frozenset({"translator", "reviser", "author", "scholar"})

# Runtime copies — updated by load_languages() (all mutable so imports stay live)
LANGUAGE_VALUES: set = set(_LV)
LANGUAGE_NAME_MAP: dict = dict(_LNM)
LANGUAGE_CODE_TO_NAME: dict = dict(_LC2N)
LANG_TAG_MAP: dict = {c: c for c in _LV}

ALLOWED_KEYS = frozenset({
    "bdrc", "wiki", "date", "title", "alt_titles", "language",
    "commentary_of", "translation_of", "category_id", "license",
    "contributions", "tag_ids",
})
VAULT_ONLY_KEYS = frozenset({
    "file_type", "lang_tag", "language_tag", "source_description",
    "verse_id_format", "root_text", "covers_verses", "bdrc_work_id",
    "cbeta_id", "gretil_url", "dsbc_url", "suttacentral_id", "acip_id",
    "registered_id", "status",
})
MAPPED_DOC_KEYS = frozenset({
    "title in English", "author in English",
    "title_in_english", "author_in_english",
})
SCHEMA_FIELDS = (
    "bdrc", "wiki", "date", "title", "alt_titles", "language",
    "commentary_of", "translation_of", "category_id", "license",
    "contributions", "tag_ids",
)

# FORK(21-taras-rails, 2026-09-17): the OpenPecha host these pointed at answers
# 404 for /v2/languages, so load_languages() silently fell back to the cached
# languages.py (frozen 2026-08-05, no `ne`). This vault uploads to the
# WeBuddhist library, whose language list is public and is the one that
# matters (it carries `ne`, `mr`, …). Override with VAULT_API_BASE if needed.
_API_BASE = os.environ.get("VAULT_API_BASE", "https://library.webuddhist.com").rstrip("/")
LANGUAGES_API = f"{_API_BASE}/v2/languages"


def _call_api(url, timeout=10):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


# The library whose persons are checked (persons.py): the environment that library-upload is sending to (it sets
# VAULT_API_ENV), else the one the notes' frontmatter belongs to (prod by default). Its address and its key
# come from the library-upload skill, which reads the key from the git-ignored .env; the key is sent only to
# that library and never printed. VAULT_API_BASE names another address by hand (sent without a key).
def _library():
    """-> (address, request headers, its name)."""
    import sys
    base = (os.environ.get("VAULT_API_BASE") or "").rstrip("/")
    if base:
        return base, {}, base
    here = Path(__file__).resolve().parents[2]      # the skill's scripts/ (this is its copy), or 4-SYSTEM/
    skill = str(here if (here / "webuddhist").is_dir() else here / "Skills" / "library-upload" / "scripts")
    sys.path.insert(0, skill)
    try:
        from webuddhist import envs
        from webuddhist.vault import FRONTMATTER_ENV
        home = FRONTMATTER_ENV if FRONTMATTER_ENV in envs.ENVIRONMENTS else "prod"
        env = envs.get(os.environ.get("VAULT_API_ENV") or home)
        return env.url.rstrip("/"), env.headers(), env.name
    except (Exception, SystemExit):       # no library-upload skill in this vault: no key, so persons stay unchecked
        return "https://library-prod.webuddhist.com", {}, "prod"
    finally:
        sys.path.remove(skill)


_PERSONS_BASE, _PERSONS_HEADERS, API_NAME = _library()
PERSONS_API = f"{_PERSONS_BASE}/v2/persons"


class Unavailable(Exception):
    """The library could not be asked. The message is the reason, in words for the person who runs the linter."""


_down = None        # why the library cannot be reached at all: found out once, not once per request


def call_api(url, timeout=10):
    """-> the parsed answer, or None when the library has no such thing (404). Raises Unavailable."""
    global _down
    if _down:
        raise Unavailable(_down)
    own = url.startswith(_PERSONS_BASE + "/")              # the key goes to the library only
    headers = _PERSONS_HEADERS if own else {}
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        if exc.code in (401, 403):
            _down = (f"{API_NAME} refused the API key (HTTP {exc.code})" if headers.get("X-API-Key")
                     else f"no API key for {API_NAME} (put it in the git-ignored .env)")
            raise Unavailable(_down) from None
        raise Unavailable(f"{API_NAME} answered HTTP {exc.code}") from None
    except ValueError:
        raise Unavailable(f"{API_NAME} sent an answer that is not JSON") from None
    except OSError as exc:                             # URLError, a timeout, a dropped connection
        reason = getattr(exc, "reason", exc)
        _down = (f"{API_NAME} did not answer within {timeout} s" if isinstance(reason, TimeoutError)
                 else f"no connection to {API_NAME} ({reason})")
        raise Unavailable(_down) from None
    except http.client.HTTPException as exc:
        raise Unavailable(f"{API_NAME} broke off its answer ({type(exc).__name__})") from None


def _write_languages_file(name_map: dict, code_map: dict):
    """Persist fetched language data to languages.py."""
    lang_file = Path(__file__).parent / "languages.py"
    timestamp = datetime.now(timezone.utc).isoformat()
    lines = [
        "# AUTO-GENERATED by load_languages() — do not edit manually.",
        f"# Last updated: {timestamp}",
        f"LANGUAGE_VALUES = frozenset({{{', '.join(repr(c) for c in sorted(code_map))}}})",
        "LANGUAGE_NAME_MAP = {",
    ]
    for k, v in sorted(name_map.items()):
        lines.append(f"    {k!r}: {v!r},")
    lines.append("}")
    lines.append("LANGUAGE_CODE_TO_NAME = {")
    for k, v in sorted(code_map.items()):
        lines.append(f"    {k!r}: {v!r},")
    lines.append("}")
    content = "\n".join(lines) + "\n"
    lang_file.write_bytes(content.encode("utf-8"))


def load_languages():
    """Fetch language list from API, update runtime globals, persist to languages.py.

    Returns True when the list came from the API, False when the API could not
    be reached and the cached languages.py is used instead.
    """
    try:
        data = _call_api(LANGUAGES_API)
        if not isinstance(data, list) or not data:
            raise ValueError("unexpected response")
        name_map, code_map = {}, {}
        for entry in data:
            code = entry.get("code", "").strip()
            name = entry.get("name", "").strip()
            if code and name:
                name_map[name.lower()] = code
                code_map[code] = name
        if not code_map:
            raise ValueError("no valid entries in response")
        # Mutate in place so all importers see the update
        LANGUAGE_VALUES.clear()
        LANGUAGE_VALUES.update(code_map)
        LANGUAGE_NAME_MAP.clear()
        LANGUAGE_NAME_MAP.update(name_map)
        LANGUAGE_CODE_TO_NAME.clear()
        LANGUAGE_CODE_TO_NAME.update(code_map)
        LANG_TAG_MAP.clear()
        LANG_TAG_MAP.update({c: c for c in code_map})
        _write_languages_file(name_map, code_map)
        return True
    except Exception:
        # API unreachable — runtime values come from languages.py import
        return False
