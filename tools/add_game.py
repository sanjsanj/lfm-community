#!/usr/bin/env python3
"""
Local stdlib-only CLI helper for validating and drafting entries in data/coop_catalog.json.

Usage:
    python tools/add_game.py --validate [--catalog PATH]
    python tools/add_game.py <appid> [--dry-run] [--write] [--catalog PATH]
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CATALOG_PATH = ROOT_DIR / "data" / "coop_catalog.json"

REQUIRED_KEYS = (
    "app_id",
    "title",
    "min_players",
    "max_players",
    "friends_pass_app_id",
    "remote_play_together",
    "is_free",
    "join_method",
    "join_badge",
    "requires_friend",
    "host_steps",
    "joiner_steps",
    "genre_tags",
    "short_blurb",
    "session_length",
    "mic_note",
    "accent_color",
    "release_year",
    "install_size_hint",
    "baseline_players",
    "discovery_tag",
    "subreddit",
    "twitch_slug",
)

VALID_JOIN_METHODS = {
    "room_code",
    "steam_lobby_link",
    "steam_friend",
    "server_password",
    "crossplay_code",
    "external_id",
}
DEFAULT_JOIN_BADGES = {
    "room_code": "Room Code (No Friend Add)",
    "steam_lobby_link": "Steam Lobby Link (No Friend Add)",
    "steam_friend": "Steam Friend Invite",
    "server_password": "Server + Password",
    "crossplay_code": "Cross-Play Code",
    "external_id": "External Account / Guild ID",
}
VALID_DISCOVERY_TAGS = {"", "New", "Trending", "Cult Classic", "Revival"}
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
INSTALL_SIZE_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*(GB|MB)$", re.IGNORECASE)
HTML_TAG_RE = re.compile(r"<[^>]+>")
YEAR_RE = re.compile(r"\b(199[5-9]|20[0-2][0-9]|2030)\b")
REMOTE_PLAY_TOGETHER_CATEGORY_ID = 44


def clean_text(raw: str) -> str:
    text = HTML_TAG_RE.sub(" ", raw or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def truncate_word_boundary(text: str, max_len: int = 110) -> str:
    cleaned = clean_text(text)
    if len(cleaned) <= max_len:
        return cleaned
    clipped = cleaned[: max_len - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    if not clipped:
        clipped = cleaned[: max_len - 1].rstrip()
    return f"{clipped}â€¦"


def slugify_title(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")
    return slug or "game"


def parse_release_year(release_date_obj: Any) -> int:
    if not isinstance(release_date_obj, dict):
        return 0
    date_str = str(release_date_obj.get("date", ""))
    match = YEAR_RE.search(date_str)
    if not match:
        return 0
    year = int(match.group(1))
    return year if 1995 <= year <= 2030 else 0


def fetch_appdetails(app_id: int, timeout: int = 15) -> dict[str, Any]:
    url = f"https://store.steampowered.com/api/appdetails?appids={app_id}&cc=us&l=en"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "lfm-catalog-tool/1.0 (+https://github.com/sanjsanj/lfm-community)",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError(f"Unexpected JSON root for app_id {app_id}")
    entry = payload.get(str(app_id))
    if not isinstance(entry, dict) or not entry.get("success"):
        raise ValueError(f"Steam Store API returned success=false for app_id {app_id}")
    data = entry.get("data")
    if not isinstance(data, dict):
        raise ValueError(f"Missing data object for app_id {app_id}")
    return data


def build_draft_entry(
    app_id: int,
    data: dict[str, Any],
    overrides: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    ovr = overrides or {}
    title = str(data.get("name", "")).strip()
    is_free = bool(data.get("is_free", False))
    release_year = parse_release_year(data.get("release_date"))
    short_blurb = truncate_word_boundary(str(data.get("short_description", "")), 110)

    categories = data.get("categories") or []
    remote_play_together = bool(ovr.get("remote_play_together")) or any(
        isinstance(cat, dict) and int(cat.get("id", -1)) == REMOTE_PLAY_TOGETHER_CATEGORY_ID
        for cat in categories
    )

    genres: list[str] = []
    for genre in data.get("genres") or []:
        if isinstance(genre, dict):
            desc = str(genre.get("description", "")).strip()
            if desc and desc not in genres:
                genres.append(desc)
        if len(genres) >= 3:
            break
    if is_free and "Free to Play" not in genres:
        if len(genres) >= 3:
            genres[-1] = "Free to Play"
        else:
            genres.append("Free to Play")
    if len(genres) < 2:
        genres.append("Co-op")

    twitch_slug = slugify_title(title)

    join_method = str(ovr.get("join_method") or "").strip()
    if join_method and join_method not in VALID_JOIN_METHODS:
        raise ValueError(f"Invalid --join-method {join_method!r}; expected one of {sorted(VALID_JOIN_METHODS)}")

    join_badge = str(ovr.get("join_badge") or "").strip()
    if not join_badge and join_method:
        join_badge = DEFAULT_JOIN_BADGES.get(join_method, "")

    host_steps = str(ovr.get("host_steps") or "").strip()
    joiner_steps = str(ovr.get("joiner_steps") or "").strip()
    friends_pass_app_id = int(ovr.get("friends_pass_app_id") or 0)
    requires_friend = bool(ovr.get("requires_friend")) if "requires_friend" in ovr else (join_method == "steam_friend")

    entry: dict[str, Any] = {
        "app_id": int(app_id),
        "title": title,
        "min_players": 2,
        "max_players": 4,
        "friends_pass_app_id": friends_pass_app_id,
        "remote_play_together": remote_play_together,
        "is_free": is_free,
        "join_method": join_method or "TODO: room_code | steam_lobby_link | steam_friend | server_password | crossplay_code | external_id",
        "join_badge": join_badge or "TODO: verify join badge (e.g. Room Code (No Friend Add))",
        "requires_friend": requires_friend,
        "host_steps": host_steps or "TODO: verify host steps",
        "joiner_steps": joiner_steps or "TODO: verify joiner steps",
        "genre_tags": genres,
        "short_blurb": short_blurb,
        "session_length": "30-60m",
        "mic_note": "Voice recommended",
        "accent_color": "#38BDF8",
        "release_year": release_year,
        "install_size_hint": "TODO: e.g. 5 GB",
        "baseline_players": 1000,
        "discovery_tag": "",
        "subreddit": f"TODO: {re.sub(r'[^A-Za-z0-9_]', '', title)}",
        "twitch_slug": twitch_slug,
    }

    todo_fields: list[str] = []
    if not join_method:
        todo_fields.append("join_method")
    if not join_badge:
        todo_fields.append("join_badge")
    if "requires_friend" not in ovr and not join_method:
        todo_fields.append("requires_friend")
    if not host_steps:
        todo_fields.append("host_steps")
    if not joiner_steps:
        todo_fields.append("joiner_steps")
    if "friends_pass_app_id" not in ovr:
        todo_fields.append("friends_pass_app_id")
    todo_fields.extend(["install_size_hint", "subreddit", "twitch_slug (verify slug)"])
    return entry, todo_fields


def load_catalog(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or not isinstance(data.get("games"), list):
        raise ValueError(f"{path} must be a JSON object with a 'games' array.")
    return data


def save_catalog_atomic(path: Path, data: dict[str, Any]) -> None:
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp_path, path)


def validate_catalog(path: Path) -> tuple[int, list[str]]:
    errors: list[str] = []
    try:
        catalog = load_catalog(path)
    except Exception as exc:  # noqa: BLE001
        return 0, [f"Failed to load {path}: {exc}"]

    games: list[Any] = catalog["games"]
    seen_ids: set[int] = set()

    for idx, game in enumerate(games):
        label = f"games[{idx}]"
        if not isinstance(game, dict):
            errors.append(f"{label}: entry must be a JSON object")
            continue

        title = str(game.get("title", "")).strip()
        if title:
            label = f"games[{idx}] ({title})"

        for key in REQUIRED_KEYS:
            if key not in game:
                errors.append(f"{label}: missing required key '{key}'")

        app_id = game.get("app_id")
        if isinstance(app_id, bool) or not isinstance(app_id, int) or app_id <= 0:
            errors.append(f"{label}: app_id must be a positive integer, got {app_id!r}")
        elif app_id in seen_ids:
            errors.append(f"{label}: duplicate app_id {app_id}")
        else:
            seen_ids.add(app_id)

        min_p = game.get("min_players")
        max_p = game.get("max_players")
        if isinstance(min_p, bool) or not isinstance(min_p, int) or min_p < 2:
            errors.append(f"{label}: min_players must be an int >= 2, got {min_p!r}")
        if isinstance(max_p, bool) or not isinstance(max_p, int) or (isinstance(min_p, int) and max_p < min_p):
            errors.append(f"{label}: max_players ({max_p!r}) must be >= min_players ({min_p!r})")

        join_method = game.get("join_method")
        if join_method not in VALID_JOIN_METHODS:
            errors.append(f"{label}: invalid join_method {join_method!r} (expected one of {sorted(VALID_JOIN_METHODS)})")

        accent = str(game.get("accent_color", ""))
        if not HEX_COLOR_RE.match(accent):
            errors.append(f"{label}: accent_color must be #RRGGBB, got {accent!r}")

        for req_str in ("title", "join_badge", "host_steps", "joiner_steps", "session_length", "mic_note", "install_size_hint", "twitch_slug"):
            val = game.get(req_str)
            if not isinstance(val, str) or not val.strip():
                errors.append(f"{label}: '{req_str}' must be a non-empty string")

        for k, v in game.items():
            if isinstance(v, str) and "TODO" in v:
                errors.append(f"{label}: '{k}' still contains a TODO marker")
            elif isinstance(v, list):
                for item in v:
                    if isinstance(item, str) and "TODO" in item:
                        errors.append(f"{label}: '{k}' item still contains a TODO marker")

        genre_tags = game.get("genre_tags")
        if not isinstance(genre_tags, list) or len(genre_tags) < 2 or not all(isinstance(t, str) and t.strip() for t in genre_tags):
            errors.append(f"{label}: genre_tags must be a list of >= 2 non-empty strings")

        blurb = game.get("short_blurb")
        if not isinstance(blurb, str) or not (1 <= len(blurb.strip()) <= 110):
            blen = len(blurb.strip()) if isinstance(blurb, str) else 0
            errors.append(f"{label}: short_blurb length must be 1..110 chars, got {blen}")

        release_year = game.get("release_year")
        if isinstance(release_year, bool) or not isinstance(release_year, int) or not (2005 <= release_year <= 2030):
            errors.append(f"{label}: release_year must be in 2005..2030, got {release_year!r}")

        size_hint = str(game.get("install_size_hint", "")).strip()
        size_match = INSTALL_SIZE_RE.match(size_hint)
        if not size_match or float(size_match.group(1)) <= 0:
            errors.append(f"{label}: install_size_hint must match '<num> GB|MB' (>0), got {size_hint!r}")

        baseline = game.get("baseline_players")
        if isinstance(baseline, bool) or not isinstance(baseline, int) or baseline <= 0:
            errors.append(f"{label}: baseline_players must be an int > 0, got {baseline!r}")

        discovery_tag = game.get("discovery_tag")
        if discovery_tag not in VALID_DISCOVERY_TAGS:
            errors.append(f"{label}: invalid discovery_tag {discovery_tag!r}")

        subreddit = str(game.get("subreddit", "")).strip()
        if subreddit.startswith("r/") or subreddit.startswith("/r/"):
            errors.append(f"{label}: subreddit must omit 'r/' prefix, got {subreddit!r}")

    return len(games), errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate or draft entries for data/coop_catalog.json.")
    parser.add_argument("appid", nargs="?", type=int, help="Steam AppID to fetch from the public Store API.")
    parser.add_argument("--validate", action="store_true", help="Validate coop_catalog.json schema and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Print draft entry JSON without modifying the catalog.")
    parser.add_argument("--write", action="store_true", help="Append the drafted entry atomically to coop_catalog.json.")
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG_PATH, help="Path to coop_catalog.json.")
    parser.add_argument("--join-method", type=str, default="", help="Override join_method (must be a valid join method).")
    parser.add_argument("--join-badge", type=str, default="", help="Override join_badge text.")
    parser.add_argument("--host-steps", type=str, default="", help="Override host_steps text.")
    parser.add_argument("--joiner-steps", type=str, default="", help="Override joiner_steps text.")
    parser.add_argument("--friends-pass", type=int, default=0, help="Friend's Pass Steam AppID (0 if none).")
    parser.add_argument("--requires-friend", action="store_true", help="Mark requires_friend=true.")
    parser.add_argument("--remote-play-together", action="store_true", help="Mark remote_play_together=true.")
    args = parser.parse_args()

    if args.validate:
        count, errors = validate_catalog(args.catalog)
        if errors:
            print(f"FAIL: {args.catalog} ({count} entries, {len(errors)} error(s)):", file=sys.stderr)
            for err in errors:
                print(f"  - {err}", file=sys.stderr)
            return 1
        print(f"OK: {args.catalog} validated ({count} entries, 0 errors, 0 duplicate AppIDs).")
        return 0

    if args.appid is None or args.appid <= 0:
        parser.error("Provide a positive <appid> or --validate.")

    if args.join_method and args.join_method not in VALID_JOIN_METHODS:
        print(
            f"ERROR: Invalid --join-method {args.join_method!r} (expected one of {sorted(VALID_JOIN_METHODS)}).",
            file=sys.stderr,
        )
        return 1

    try:
        data = fetch_appdetails(args.appid)
    except urllib.error.URLError as exc:
        print(f"ERROR: Network failure fetching app_id {args.appid}: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: Could not fetch metadata for app_id {args.appid}: {exc}", file=sys.stderr)
        return 1

    overrides: dict[str, Any] = {}
    if args.join_method:
        overrides["join_method"] = args.join_method
    if args.join_badge:
        overrides["join_badge"] = args.join_badge
    if args.host_steps:
        overrides["host_steps"] = args.host_steps
    if args.joiner_steps:
        overrides["joiner_steps"] = args.joiner_steps
    if args.friends_pass > 0:
        overrides["friends_pass_app_id"] = args.friends_pass
    if args.requires_friend:
        overrides["requires_friend"] = True
    if args.remote_play_together:
        overrides["remote_play_together"] = True

    entry, todo_fields = build_draft_entry(args.appid, data, overrides=overrides)

    if args.write and not args.dry_run:
        catalog = load_catalog(args.catalog)
        if any(int(g.get("app_id", 0)) == args.appid for g in catalog["games"] if isinstance(g, dict)):
            print(f"ERROR: app_id {args.appid} already exists in {args.catalog}.", file=sys.stderr)
            return 1
        catalog["games"].append(entry)
        save_catalog_atomic(args.catalog, catalog)
        print(f"Appended draft entry for {entry['title']} ({args.appid}) to {args.catalog}.", file=sys.stderr)

    print(json.dumps(entry, indent=2, ensure_ascii=False))
    print("Human-verified TODO fields: " + ", ".join(todo_fields), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
