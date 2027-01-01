#!/usr/bin/env python3
"""
Local stdlib-only CLI helper for validating and drafting entries in data/coop_catalog.json.

Accepts a numeric Steam AppID, a Steam Store URL, or a plain game title and
auto-fetches Steam Store metadata, install size hint, player baseline,
Friend's Pass AppID, and subreddit with zero API keys and zero TODO markers.

Usage:
    python tools/add_game.py --validate [--catalog PATH]
    python tools/add_game.py <appid_or_name> [--dry-run] [--write] [--catalog PATH]
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CATALOG_PATH = ROOT_DIR / "data" / "coop_catalog.json"

USER_AGENT = "lfm-catalog-tool/1.1 (+https://github.com/sanjsanj/lfm-community)"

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
DEFAULT_HOST_STEPS = {
    "room_code": "Host a co-op lobby and share the room code in party chat.",
    "steam_lobby_link": "Host a co-op lobby and share the Steam join link in party chat.",
    "steam_friend": "Accept friend request, launch the game, and send an in-game Steam invite.",
    "server_password": "Host a server and share the server name and password in party chat.",
    "crossplay_code": "Host a cross-play lobby and share the join code in party chat.",
    "external_id": "Share your in-game account or guild ID in party chat and invite party members.",
}
DEFAULT_JOINER_STEPS = {
    "room_code": "Open Join Game and enter the host's room code.",
    "steam_lobby_link": "Click the host's Steam join link from party chat to join directly.",
    "steam_friend": "Add Host on Steam, then accept their in-game Steam invite.",
    "server_password": "Open the server browser and join using the host's server name and password.",
    "crossplay_code": "Open Join Game and enter the host's cross-play join code.",
    "external_id": "Add or join the host using the external account or guild ID from party chat.",
}
VALID_DISCOVERY_TAGS = {"", "New", "Trending", "Cult Classic", "Revival"}
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
INSTALL_SIZE_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*(GB|MB)$", re.IGNORECASE)
STORAGE_SPEC_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(GB|MB)\s*(?:available|free|hd|hard|storage|space|disk)",
    re.IGNORECASE,
)
STORAGE_LABEL_RE = re.compile(r"storage\s*:\s*(\d+(?:\.\d+)?)\s*(GB|MB)", re.IGNORECASE)
HTML_TAG_RE = re.compile(r"<[^>]+>")
YEAR_RE = re.compile(r"\b(199[5-9]|20[0-2][0-9]|2030)\b")
APP_URL_RE = re.compile(r"/app/(\d+)")
REMOTE_PLAY_TOGETHER_CATEGORY_ID = 44
MAX_COMMUNITY_LINKS = 3
MAX_COMMUNITY_LINK_LABEL_LEN = 28


def is_valid_https_url(url: Any) -> bool:
    if not isinstance(url, str):
        return False
    s = url.strip()
    if not s or any(ch.isspace() for ch in s):
        return False
    parsed = urllib.parse.urlsplit(s)
    if parsed.scheme.lower() != "https":
        return False
    host = (parsed.hostname or "").strip().lower()
    return bool(host and "." in host)


def is_discord_invite_url(url: str) -> bool:
    parsed = urllib.parse.urlsplit(url.strip())
    host = (parsed.hostname or "").strip().lower()
    path = (parsed.path or "").strip().lower()
    if host == "discord.gg" or host.endswith(".discord.gg"):
        return True
    if host in ("discord.com", "discordapp.com") or host.endswith(".discord.com") or host.endswith(".discordapp.com"):
        return path == "/invite" or path.startswith("/invite/")
    return False


def _http_get_json(url: str, timeout: int = 12) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def clean_text(raw: str) -> str:
    text = HTML_TAG_RE.sub(" ", raw or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


ACCENT_PALETTE = (
    "#D97706",  # Amber
    "#38BDF8",  # Cyan
    "#10B981",  # Emerald
    "#E05A47",  # Coral
    "#8B5CF6",  # Violet
    "#14B8A6",  # Teal
    "#CA8A04",  # Gold
    "#E11D48",  # Rose
)


def infer_session_length(genres: list[str]) -> str:
    lower = {g.lower() for g in genres}
    if lower & {"simulation", "strategy", "rpg", "massively multiplayer", "survival"}:
        return "60-120m"
    if lower & {"casual", "arcade", "racing", "sports"}:
        return "15-30m"
    return "30-60m"


def pick_accent_color(app_id: int, genres: list[str]) -> str:
    lower = {g.lower() for g in genres}
    if "simulation" in lower or "strategy" in lower:
        return "#D97706"
    if "horror" in lower:
        return "#E11D48"
    if "rpg" in lower:
        return "#8B5CF6"
    return ACCENT_PALETTE[app_id % len(ACCENT_PALETTE)]


def truncate_word_boundary(text: str, max_len: int = 110) -> str:
    cleaned = clean_text(text)
    if len(cleaned) <= max_len:
        return cleaned
    window = cleaned[:max_len]
    sent_matches = list(re.finditer(r"[.!?](?:\s|$)", window))
    if sent_matches:
        end_pos = sent_matches[-1].start() + 1
        if end_pos >= 45:
            return window[:end_pos].strip()
    clipped = cleaned[: max_len - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    if not clipped:
        clipped = cleaned[: max_len - 1].rstrip()
    return f"{clipped}…"


def slugify_title(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")
    return slug or "game"


def parse_release_year(release_date_obj: Any) -> int:
    if not isinstance(release_date_obj, dict):
        return 2025
    date_str = str(release_date_obj.get("date", ""))
    match = YEAR_RE.search(date_str)
    if not match:
        return 2025
    year = int(match.group(1))
    return year if 2005 <= year <= 2030 else 2025


def parse_install_size_hint(data: dict[str, Any]) -> str:
    pc_req = data.get("pc_requirements")
    if isinstance(pc_req, dict):
        for key in ("minimum", "recommended"):
            raw_html = pc_req.get(key)
            if not isinstance(raw_html, str) or not raw_html.strip():
                continue
            text = clean_text(raw_html)
            match = STORAGE_SPEC_RE.search(text) or STORAGE_LABEL_RE.search(text)
            if match:
                num = float(match.group(1))
                unit = match.group(2).upper()
                if num > 0:
                    num_str = str(int(num)) if num.is_integer() else f"{num:.1f}"
                    return f"{num_str} {unit}"
    return "5 GB"


def resolve_app_id(raw_query: str, timeout: int = 12) -> int:
    text = (raw_query or "").strip()
    if not text:
        raise ValueError("Empty game query")
    url_match = APP_URL_RE.search(text)
    if url_match:
        return int(url_match.group(1))
    if text.isdigit():
        return int(text)

    encoded = urllib.parse.quote(text)
    url = f"https://store.steampowered.com/api/storesearch/?term={encoded}&l=english&cc=US"
    payload = _http_get_json(url, timeout=timeout)
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list) or not items:
        raise ValueError(f"No Steam Store match found for {text!r}")

    lower_q = text.lower()
    for item in items:
        if isinstance(item, dict) and str(item.get("name", "")).strip().lower() == lower_q:
            if int(item.get("id", 0)) > 0:
                return int(item["id"])
    for item in items:
        if isinstance(item, dict) and int(item.get("id", 0)) > 0:
            return int(item["id"])
    raise ValueError(f"Could not extract AppID from Steam search for {text!r}")


def fetch_appdetails(app_id: int, timeout: int = 15) -> dict[str, Any]:
    url = f"https://store.steampowered.com/api/appdetails?appids={app_id}&cc=us&l=en"
    payload = _http_get_json(url, timeout=timeout)
    if not isinstance(payload, dict):
        raise ValueError(f"Unexpected JSON root for app_id {app_id}")
    entry = payload.get(str(app_id))
    if not isinstance(entry, dict) or not entry.get("success"):
        raise ValueError(f"Steam Store API returned success=false for app_id {app_id}")
    data = entry.get("data")
    if not isinstance(data, dict):
        raise ValueError(f"Missing data object for app_id {app_id}")
    return data


def fetch_baseline_players(app_id: int, timeout: int = 8) -> int:
    url = f"https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/?appid={app_id}"
    try:
        payload = _http_get_json(url, timeout=timeout)
        count = int((payload.get("response") or {}).get("player_count", 0))
        if count <= 0:
            return 1000
        if count >= 10000:
            return max(1000, round(count, -3))
        if count >= 1000:
            return max(500, round(count, -2))
        return max(250, round(count, -1))
    except Exception:  # noqa: BLE001
        return 1000


def fetch_friends_pass_app_id(app_id: int, title: str, timeout: int = 8) -> int:
    if not title:
        return 0
    encoded = urllib.parse.quote(f"{title} Friend's Pass")
    url = f"https://store.steampowered.com/api/storesearch/?term={encoded}&l=english&cc=US"
    try:
        payload = _http_get_json(url, timeout=timeout)
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            return 0
        title_tokens = set(re.findall(r"[a-z0-9]+", title.lower()))
        for item in items:
            if not isinstance(item, dict):
                continue
            cand_id = int(item.get("id", 0))
            cand_name = str(item.get("name", "")).lower()
            if cand_id <= 0 or cand_id == app_id:
                continue
            if "friend's pass" in cand_name or "friends pass" in cand_name:
                cand_tokens = set(re.findall(r"[a-z0-9]+", cand_name))
                if title_tokens and len(title_tokens & cand_tokens) >= max(1, len(title_tokens) - 1):
                    return cand_id
    except Exception:  # noqa: BLE001
        return 0
    return 0


def fetch_subreddit_wikidata(app_id: int, timeout: int = 10) -> str:
    if app_id <= 0:
        return ""
    sparql = f'SELECT ?sub WHERE {{ ?item wdt:P1733 "{app_id}" ; wdt:P3984 ?sub . }} LIMIT 1'
    params = urllib.parse.urlencode({"format": "json", "query": sparql})
    url = f"https://query.wikidata.org/sparql?{params}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/sparql-results+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        bindings = ((payload.get("results") or {}).get("bindings") or []) if isinstance(payload, dict) else []
        for row in bindings:
            val = str(((row.get("sub") or {}).get("value") or "")).strip()
            val = re.sub(r"^/?r/", "", val, flags=re.IGNORECASE).strip("/ ")
            if val:
                return val
    except Exception as exc:  # noqa: BLE001
        print(f"# note: Wikidata subreddit lookup failed for app_id={app_id}: {exc}", file=sys.stderr)
    return ""


def fetch_subreddit(title: str, app_id: int = 0, timeout: int = 8) -> str:
    if app_id > 0:
        wd_sub = fetch_subreddit_wikidata(app_id, timeout=max(timeout, 10))
        if wd_sub:
            return wd_sub
    if not title:
        return ""
    encoded = urllib.parse.quote(title)
    url = f"https://www.reddit.com/subreddits/search.json?q={encoded}&limit=5&raw_json=1"
    try:
        payload = _http_get_json(url, timeout=timeout)
        children = ((payload.get("data") or {}).get("children") or []) if isinstance(payload, dict) else []
        title_slug = re.sub(r"[^a-z0-9]", "", title.lower())
        title_tokens = [t for t in re.findall(r"[a-z0-9]+", title.lower()) if len(t) >= 3]

        best_name = ""
        best_score = -1
        for child in children:
            sub = child.get("data") if isinstance(child, dict) else None
            if not isinstance(sub, dict):
                continue
            if sub.get("over18") or sub.get("subreddit_type") not in (None, "public"):
                continue
            subs = int(sub.get("subscribers") or 0)
            if subs < 500:
                continue
            name = str(sub.get("display_name") or "").strip()
            if not name:
                continue
            name_slug = re.sub(r"[^a-z0-9]", "", name.lower())
            sub_title = str(sub.get("title") or "").lower()

            matched = (
                (title_slug and (title_slug in name_slug or name_slug in title_slug))
                or (title_tokens and all(tok in name_slug or tok in sub_title for tok in title_tokens[:2]))
            )
            if not matched:
                continue
            score = subs + (100000 if name_slug == title_slug else 0)
            if score > best_score:
                best_score = score
                best_name = name
        return best_name
    except Exception as exc:  # noqa: BLE001
        print(f"# note: Reddit subreddit fallback failed for {title!r}: {exc}", file=sys.stderr)
        return ""


def build_draft_entry(
    app_id: int,
    data: dict[str, Any],
    overrides: dict[str, Any] | None = None,
    auto_enrich: bool = True,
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

    join_method = str(ovr.get("join_method") or "steam_friend").strip()
    if join_method not in VALID_JOIN_METHODS:
        raise ValueError(f"Invalid --join-method {join_method!r}; expected one of {sorted(VALID_JOIN_METHODS)}")

    join_badge = str(ovr.get("join_badge") or "").strip() or DEFAULT_JOIN_BADGES[join_method]
    host_steps = str(ovr.get("host_steps") or "").strip() or DEFAULT_HOST_STEPS[join_method]
    joiner_steps = str(ovr.get("joiner_steps") or "").strip() or DEFAULT_JOINER_STEPS[join_method]
    requires_friend = bool(ovr.get("requires_friend")) if "requires_friend" in ovr else (join_method == "steam_friend")

    install_size_hint = parse_install_size_hint(data)
    if "friends_pass_app_id" in ovr and int(ovr["friends_pass_app_id"] or 0) > 0:
        friends_pass_app_id = int(ovr["friends_pass_app_id"])
    elif auto_enrich:
        friends_pass_app_id = fetch_friends_pass_app_id(app_id, title)
    else:
        friends_pass_app_id = 0

    baseline_players = fetch_baseline_players(app_id) if auto_enrich else 1000
    subreddit = fetch_subreddit(title, app_id=app_id) if auto_enrich else ""

    entry: dict[str, Any] = {
        "app_id": int(app_id),
        "title": title,
        "min_players": 2,
        "max_players": 4,
        "friends_pass_app_id": friends_pass_app_id,
        "remote_play_together": remote_play_together,
        "is_free": is_free,
        "join_method": join_method,
        "join_badge": join_badge,
        "requires_friend": requires_friend,
        "host_steps": host_steps,
        "joiner_steps": joiner_steps,
        "genre_tags": genres,
        "short_blurb": short_blurb,
        "session_length": infer_session_length(genres),
        "mic_note": "Voice recommended",
        "accent_color": pick_accent_color(int(app_id), genres),
        "release_year": release_year,
        "install_size_hint": install_size_hint,
        "baseline_players": baseline_players,
        "discovery_tag": "",
        "subreddit": subreddit,
        "twitch_slug": twitch_slug,
    }
    raw_website = str(data.get("website") or "").strip()
    if is_valid_https_url(raw_website):
        entry["official_website"] = raw_website

    review_notes: list[str] = [
        f"join_method={join_method} (verify in-game invite/code flow & host_steps/joiner_steps)",
        f"install_size_hint={install_size_hint}",
        f"baseline_players={baseline_players}",
        f"subreddit={subreddit or '(none auto-detected)'}",
        f"friends_pass_app_id={friends_pass_app_id}",
    ]
    return entry, review_notes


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

        for tier2_key in ("official_website", "official_discord", "official_wiki"):
            if tier2_key in game:
                tier2_val = game.get(tier2_key)
                if not isinstance(tier2_val, str):
                    errors.append(f"{label}: '{tier2_key}' must be a string")
                elif tier2_val.strip() and not is_valid_https_url(tier2_val):
                    errors.append(f"{label}: '{tier2_key}' must be a valid https:// URL, got {tier2_val!r}")

        if "community_links" in game:
            comm_links = game.get("community_links")
            if not isinstance(comm_links, list):
                errors.append(f"{label}: 'community_links' must be a list")
            else:
                if len(comm_links) > MAX_COMMUNITY_LINKS:
                    errors.append(f"{label}: 'community_links' allows at most {MAX_COMMUNITY_LINKS} items, got {len(comm_links)}")
                for c_idx, c_item in enumerate(comm_links):
                    c_prefix = f"{label}: community_links[{c_idx}]"
                    if not isinstance(c_item, dict):
                        errors.append(f"{c_prefix} must be a JSON object")
                        continue
                    c_label = c_item.get("label")
                    if not isinstance(c_label, str) or not (1 <= len(c_label.strip()) <= MAX_COMMUNITY_LINK_LABEL_LEN):
                        errors.append(f"{c_prefix}.label must be 1..{MAX_COMMUNITY_LINK_LABEL_LEN} non-whitespace chars")
                    elif "TODO" in c_label:
                        errors.append(f"{c_prefix}.label still contains a TODO marker")
                    c_url = c_item.get("url")
                    if not is_valid_https_url(c_url):
                        errors.append(f"{c_prefix}.url must be a valid https:// URL, got {c_url!r}")
                    else:
                        if "TODO" in c_url:
                            errors.append(f"{c_prefix}.url still contains a TODO marker")
                        if is_discord_invite_url(c_url):
                            errors.append(f"{c_prefix}.url cannot be a Discord invite; only 1st-party official_discord is allowed")

    return len(games), errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate or draft entries for data/coop_catalog.json.")
    parser.add_argument("query", nargs="?", type=str, help="Steam AppID, Steam Store URL, or game name.")
    parser.add_argument("--validate", action="store_true", help="Validate coop_catalog.json schema and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Print draft entry JSON without modifying the catalog.")
    parser.add_argument("--write", action="store_true", help="Append the drafted entry atomically to coop_catalog.json.")
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG_PATH, help="Path to coop_catalog.json.")
    parser.add_argument("--join-method", type=str, default="", help="Override join_method (must be a valid join method).")
    parser.add_argument("--join-badge", type=str, default="", help="Override join_badge text.")
    parser.add_argument("--host-steps", type=str, default="", help="Override host_steps text.")
    parser.add_argument("--joiner-steps", type=str, default="", help="Override joiner_steps text.")
    parser.add_argument("--friends-pass", type=int, default=0, help="Friend's Pass Steam AppID (0 to auto-detect).")
    parser.add_argument("--requires-friend", action="store_true", help="Mark requires_friend=true.")
    parser.add_argument("--remote-play-together", action="store_true", help="Mark remote_play_together=true.")
    parser.add_argument("--print-summary-json", action="store_true", help="Print compact JSON summary line to stderr.")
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

    if not args.query or not args.query.strip():
        parser.error("Provide a Steam AppID, Store URL, or game name—or pass --validate.")

    if args.join_method and args.join_method not in VALID_JOIN_METHODS:
        print(
            f"ERROR: Invalid --join-method {args.join_method!r} (expected one of {sorted(VALID_JOIN_METHODS)}).",
            file=sys.stderr,
        )
        return 1

    try:
        app_id = resolve_app_id(args.query)
        data = fetch_appdetails(app_id)
    except urllib.error.URLError as exc:
        print(f"ERROR: Network failure resolving {args.query!r}: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: Could not fetch Steam metadata for {args.query!r}: {exc}", file=sys.stderr)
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

    entry, review_notes = build_draft_entry(app_id, data, overrides=overrides, auto_enrich=True)
    print(json.dumps(entry, indent=2, ensure_ascii=False))
    print("\n# Auto-fetched summary (verify in Draft PR before merging):", file=sys.stderr)
    for note in review_notes:
        print(f"#   - {note}", file=sys.stderr)
    if args.print_summary_json:
        summary = {
            "app_id": entry["app_id"],
            "title": entry["title"],
            "install_size_hint": entry["install_size_hint"],
            "baseline_players": entry["baseline_players"],
            "subreddit": entry["subreddit"],
            "friends_pass_app_id": entry["friends_pass_app_id"],
            "remote_play_together": entry["remote_play_together"],
        }
        print(f"SUMMARY_JSON:{json.dumps(summary, ensure_ascii=False)}", file=sys.stderr)

    if args.write and not args.dry_run:
        catalog = load_catalog(args.catalog)
        existing_ids = {int(g.get("app_id", -1)) for g in catalog["games"] if isinstance(g, dict)}
        if app_id in existing_ids:
            print(f"ERROR: app_id {app_id} ({entry['title']}) already exists in {args.catalog}.", file=sys.stderr)
            return 1
        catalog["games"].append(entry)
        save_catalog_atomic(args.catalog, catalog)
        print(f"WROTE: Appended {entry['title']} (app_id={app_id}) to {args.catalog}.", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
