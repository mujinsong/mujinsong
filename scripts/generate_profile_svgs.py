#!/usr/bin/env python3
"""Generate light and dark SVG assets for the mujinsong GitHub profile README.

Uses only the Python standard library so GitHub Actions can run it directly
with zero third-party dependencies.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

USERNAME = os.environ.get("GITHUB_PROFILE_USERNAME", "mujinsong")
GRAPHQL_URL = "https://api.github.com/graphql"
REPO_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = REPO_ROOT / "assets"

FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
FONT_MONO = "'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace"

# Fallback colors for languages if GitHub GraphQL returns null
DEFAULT_LANG_COLOR = "#8b949e"

THEMES = {
    "light": {
        "banner_bg_1": "#FFFFFF",
        "banner_bg_2": "#FAF8FF",
        "banner_bg_3": "#F3F0FF",
        "card_bg": "#FFFFFF",
        "tile_bg": "#F8FAFC",
        "tile_border": "#E8EDF3",
        "border": "#D8DEE4",
        "divider": "#EAECEF",
        "text_primary": "#1F2328",
        "text_secondary": "#57606A",
        "text_muted": "#6E7781",
        "accent": "#7C3AED",
        "accent_soft": "#8B5CF6",
        "accent_alt": "#6366F1",
        "accent_cyan": "#0EA5E9",
        "pill_bg": "#F3E8FF",
        "pill_border": "#DDD6FE",
        "pill_text": "#6D28D9",
        "tag_bg": "#FFFFFF",
        "tag_border": "#DDD6FE",
        "tag_text": "#4C1D95",
        "badge_bg": "#F6F8FA",
        "badge_border": "#D8DEE4",
        "badge_text": "#57606A",
        "dot_color": "#7C3AED",
        "dot_opacity": "0.10",
        "glow_1_opacity": "0.14",
        "glow_2_opacity": "0.09",
        "graph_line": "#8B5CF6",
        "graph_line_opacity": "0.28",
        "graph_node_bg": "#FFFFFF",
        "bar_bg": "#EAECEF",
        "bar_gap": "#FFFFFF",
        "star": "#D97706",
        "commit": "#7C3AED",
        "repo": "#0284C7",
        "pr": "#059669",
    },
    "dark": {
        "banner_bg_1": "#0D1117",
        "banner_bg_2": "#111421",
        "banner_bg_3": "#171429",
        "card_bg": "#0D1117",
        "tile_bg": "#161B22",
        "tile_border": "#262C36",
        "border": "#30363D",
        "divider": "#21262D",
        "text_primary": "#F0F6FC",
        "text_secondary": "#9EA7B3",
        "text_muted": "#7D8590",
        "accent": "#A78BFA",
        "accent_soft": "#8B5CF6",
        "accent_alt": "#818CF8",
        "accent_cyan": "#38BDF8",
        "pill_bg": "#2E1065",
        "pill_border": "#5B21B6",
        "pill_text": "#DDD6FE",
        "tag_bg": "#161B22",
        "tag_border": "#30363D",
        "tag_text": "#D0D7DE",
        "badge_bg": "#161B22",
        "badge_border": "#30363D",
        "badge_text": "#8B949E",
        "dot_color": "#A78BFA",
        "dot_opacity": "0.13",
        "glow_1_opacity": "0.25",
        "glow_2_opacity": "0.15",
        "graph_line": "#A78BFA",
        "graph_line_opacity": "0.35",
        "graph_node_bg": "#161B22",
        "bar_bg": "#21262D",
        "bar_gap": "#0D1117",
        "star": "#FBBF24",
        "commit": "#A78BFA",
        "repo": "#38BDF8",
        "pr": "#34D399",
    },
}


@dataclass
class LanguageSlice:
    name: str
    color: str
    size: int
    percent: float


@dataclass
class ProfileStats:
    username: str
    since_year: int
    total_stars: int
    total_commits: int
    total_contributions: int
    public_repos: int
    prs_and_issues: int
    followers: int
    languages: list[LanguageSlice]


def get_token() -> str:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token.strip()
    try:
        out = subprocess.check_output(
            ["gh", "auth", "token"], stderr=subprocess.DEVNULL, text=True
        ).strip()
        if out:
            return out
    except (FileNotFoundError, subprocess.CalledProcessError):
        pass
    raise RuntimeError(
        "Missing GITHUB_TOKEN / GH_TOKEN environment variable and gh auth token is unavailable."
    )


def graphql_request(query: str, variables: dict | None, token: str) -> dict:
    payload = json.dumps({"query": query, "variables": variables or {}}).encode("utf-8")
    req = urllib.request.Request(
        GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "mujinsong-profile-generator",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "ignore")
        raise RuntimeError(f"GitHub GraphQL HTTP {exc.code}: {detail}") from exc

    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL errors: {data['errors']}")
    return data["data"]


def fetch_profile_stats(username: str, token: str) -> ProfileStats:
    base_query = """
    query($login: String!, $cursor: String) {
      user(login: $login) {
        createdAt
        followers { totalCount }
        pullRequests(first: 1) { totalCount }
        issues(first: 1) { totalCount }
        contributionsCollection {
          contributionYears
        }
        repositories(
          first: 100
          after: $cursor
          ownerAffiliations: OWNER
          privacy: PUBLIC
        ) {
          totalCount
          pageInfo {
            hasNextPage
            endCursor
          }
          nodes {
            isFork
            stargazerCount
            languages(first: 10, orderBy: { field: SIZE, direction: DESC }) {
              edges {
                size
                node {
                  name
                  color
                }
              }
            }
          }
        }
      }
    }
    """

    repos: list[dict] = []
    cursor: str | None = None
    user_meta: dict | None = None

    while True:
        data = graphql_request(base_query, {"login": username, "cursor": cursor}, token)
        user = data["user"]
        if user_meta is None:
            user_meta = user
        repo_conn = user["repositories"]
        repos.extend(repo_conn["nodes"])
        if not repo_conn["pageInfo"]["hasNextPage"]:
            break
        cursor = repo_conn["pageInfo"]["endCursor"]

    assert user_meta is not None
    since_year = int(user_meta["createdAt"][:4])
    followers = int(user_meta["followers"]["totalCount"])
    public_repos = int(user_meta["repositories"]["totalCount"])
    prs_and_issues = int(user_meta["pullRequests"]["totalCount"]) + int(
        user_meta["issues"]["totalCount"]
    )
    years: list[int] = sorted(user_meta["contributionsCollection"]["contributionYears"])

    # Query every contribution year in a single batched GraphQL call
    total_commits = 0
    total_contributions = 0
    if years:
        year_fields = "\n".join(
            f'y{yr}: contributionsCollection(from: "{yr}-01-01T00:00:00Z", to: "{yr}-12-31T23:59:59Z") '
            "{ totalCommitContributions contributionCalendar { totalContributions } }"
            for yr in years
        )
        years_query = f'query($login: String!) {{ user(login: $login) {{ {year_fields} }} }}'
        years_data = graphql_request(years_query, {"login": username}, token)["user"]
        for yr in years:
            entry = years_data[f"y{yr}"]
            total_commits += int(entry["totalCommitContributions"])
            total_contributions += int(entry["contributionCalendar"]["totalContributions"])

    # Aggregate stars and languages across public repositories
    total_stars = sum(int(r["stargazerCount"]) for r in repos)
    lang_bytes: dict[str, int] = {}
    lang_colors: dict[str, str] = {}

    for repo in repos:
        if repo.get("isFork"):
            continue
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            size = int(edge["size"])
            if size <= 0:
                continue
            lang_bytes[name] = lang_bytes.get(name, 0) + size
            if name not in lang_colors:
                lang_colors[name] = edge["node"].get("color") or DEFAULT_LANG_COLOR

    total_bytes = sum(lang_bytes.values())
    sorted_langs = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)

    languages: list[LanguageSlice] = []
    if total_bytes > 0:
        if len(sorted_langs) <= 6:
            for name, size in sorted_langs:
                languages.append(
                    LanguageSlice(
                        name=name,
                        color=lang_colors[name],
                        size=size,
                        percent=size * 100.0 / total_bytes,
                    )
                )
        else:
            top_five = sorted_langs[:5]
            other_size = sum(size for _, size in sorted_langs[5:])
            for name, size in top_five:
                languages.append(
                    LanguageSlice(
                        name=name,
                        color=lang_colors[name],
                        size=size,
                        percent=size * 100.0 / total_bytes,
                    )
                )
            languages.append(
                LanguageSlice(
                    name="Other",
                    color=DEFAULT_LANG_COLOR,
                    size=other_size,
                    percent=other_size * 100.0 / total_bytes,
                )
            )

    return ProfileStats(
        username=username,
        since_year=since_year,
        total_stars=total_stars,
        total_commits=total_commits,
        total_contributions=total_contributions,
        public_repos=public_repos,
        prs_and_issues=prs_and_issues,
        followers=followers,
        languages=languages,
    )


def format_compact(value: int) -> str:
    if value >= 10_000:
        return f"{value / 1000:.1f}k"
    return f"{value:,}"


def render_banner_svg(mode: str) -> str:
    t = THEMES[mode]
    # Focus pills: (label, x, width, dot_color)
    pills = [
        ("Backend", 40, 88, t["accent_soft"]),
        ("AI Data Pipeline", 138, 134, t["accent_alt"]),
        ("AI Applications", 282, 132, t["accent_cyan"]),
        ("AI Evaluation", 424, 118, t["pr"]),
    ]

    pills_svg = []
    for label, px, pw, dot_c in pills:
        cx = px + 14
        tx = px + 24
        pills_svg.append(
            f'    <rect x="{px}" y="144" width="{pw}" height="26" rx="13" '
            f'fill="{t["tag_bg"]}" fill-opacity="0.92" stroke="{t["tag_border"]}" stroke-width="1"/>\n'
            f'    <circle cx="{cx}" cy="157" r="3" fill="{dot_c}"/>\n'
            f'    <text x="{tx}" y="161" fill="{t["tag_text"]}" font-family="{FONT_SANS}" '
            f'font-size="11.5" font-weight="500">{escape(label)}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="196" viewBox="0 0 860 196" fill="none" role="img" aria-label="Hi, I'm song (mujinsong)">
  <title>Hi, I'm song (mujinsong)</title>
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="860" y2="196" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{t["banner_bg_1"]}"/>
      <stop offset="55%" stop-color="{t["banner_bg_2"]}"/>
      <stop offset="100%" stop-color="{t["banner_bg_3"]}"/>
    </linearGradient>
    <radialGradient id="glowTopRight" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(755 34) rotate(135) scale(310 220)">
      <stop offset="0%" stop-color="{t["accent_soft"]}" stop-opacity="{t["glow_1_opacity"]}"/>
      <stop offset="100%" stop-color="{t["accent_soft"]}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="glowBottomLeft" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(115 186) rotate(-20) scale(260 140)">
      <stop offset="0%" stop-color="{t["accent_alt"]}" stop-opacity="{t["glow_2_opacity"]}"/>
      <stop offset="100%" stop-color="{t["accent_alt"]}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="accentLine" x1="40" y1="0" x2="210" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{t["accent"]}"/>
      <stop offset="100%" stop-color="{t["accent_cyan"]}" stop-opacity="0.2"/>
    </linearGradient>
    <pattern id="dots" x="0" y="0" width="22" height="22" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1" fill="{t["dot_color"]}" fill-opacity="{t["dot_opacity"]}"/>
    </pattern>
    <clipPath id="cardClip">
      <rect x="1" y="1" width="858" height="194" rx="16"/>
    </clipPath>
    <style>
      @keyframes pulseDot {{
        0%, 100% {{ opacity: 1; }}
        50% {{ opacity: 0.35; }}
      }}
      .pulse {{
        animation: pulseDot 3.2s ease-in-out infinite;
      }}
    </style>
  </defs>

  <g clip-path="url(#cardClip)">
    <rect x="1" y="1" width="858" height="194" rx="16" fill="url(#bg)"/>
    <rect x="1" y="1" width="858" height="194" fill="url(#dots)"/>
    <rect x="1" y="1" width="858" height="194" fill="url(#glowTopRight)"/>
    <rect x="1" y="1" width="858" height="194" fill="url(#glowBottomLeft)"/>

    <!-- Minimalist AI Data Pipeline & System Constellation (x: 615..826) -->
    <g>
      <!-- Subtle curved flow paths -->
      <path d="M636 52 C676 52, 686 98, 722 98" stroke="{t["graph_line"]}" stroke-opacity="{t["graph_line_opacity"]}" stroke-width="1.6" fill="none"/>
      <path d="M622 98 C662 98, 682 98, 722 98" stroke="{t["graph_line"]}" stroke-opacity="{t["graph_line_opacity"]}" stroke-width="1.6" fill="none"/>
      <path d="M636 144 C676 144, 686 98, 722 98" stroke="{t["graph_line"]}" stroke-opacity="{t["graph_line_opacity"]}" stroke-width="1.6" fill="none"/>
      <path d="M722 98 C758 98, 766 68, 804 68" stroke="{t["accent_cyan"]}" stroke-opacity="0.38" stroke-width="1.6" fill="none"/>
      <path d="M722 98 C758 98, 766 128, 804 128" stroke="{t["accent_soft"]}" stroke-opacity="0.38" stroke-width="1.6" fill="none"/>

      <!-- Outer ambient halo on hub -->
      <circle cx="722" cy="98" r="24" fill="{t["accent_soft"]}" fill-opacity="0.10" stroke="{t["accent"]}" stroke-opacity="0.24" stroke-width="1" stroke-dasharray="3 3"/>
      <circle cx="722" cy="98" r="12" fill="{t["graph_node_bg"]}" stroke="{t["accent"]}" stroke-width="1.8"/>
      <circle cx="722" cy="98" r="4.5" fill="{t["accent"]}"/>

      <!-- Input nodes -->
      <circle cx="636" cy="52" r="5" fill="{t["graph_node_bg"]}" stroke="{t["accent_soft"]}" stroke-width="1.6"/>
      <circle cx="622" cy="98" r="5" fill="{t["graph_node_bg"]}" stroke="{t["accent_alt"]}" stroke-width="1.6"/>
      <circle cx="636" cy="144" r="5" fill="{t["graph_node_bg"]}" stroke="{t["accent_soft"]}" stroke-width="1.6"/>

      <!-- Output nodes -->
      <circle cx="804" cy="68" r="6" fill="{t["graph_node_bg"]}" stroke="{t["accent_cyan"]}" stroke-width="1.8"/>
      <circle cx="804" cy="68" r="2.2" fill="{t["accent_cyan"]}"/>
      <circle cx="804" cy="128" r="6" fill="{t["graph_node_bg"]}" stroke="{t["pr"]}" stroke-width="1.8"/>
      <circle cx="804" cy="128" r="2.2" fill="{t["pr"]}"/>
    </g>

    <!-- Eyebrow Pill -->
    <rect x="40" y="24" width="188" height="24" rx="12" fill="{t["pill_bg"]}" fill-opacity="0.75" stroke="{t["pill_border"]}" stroke-width="1"/>
    <circle cx="55" cy="36" r="3.5" fill="{t["accent"]}" class="pulse"/>
    <text x="66" y="40" fill="{t["pill_text"]}" font-family="{FONT_MONO}" font-size="10.5" font-weight="600" letter-spacing="0.8">MUJINSONG · ENGINEER</text>

    <!-- Main Greeting -->
    <text x="40" y="94" fill="{t["text_primary"]}" font-family="{FONT_SANS}" font-size="33" font-weight="700" letter-spacing="-0.6">Hi, I&#39;m <tspan fill="{t["accent"]}">song</tspan></text>
    <rect x="40" y="104" width="140" height="2.5" rx="1.25" fill="url(#accentLine)"/>

    <!-- Bio Tagline -->
    <text x="40" y="128" fill="{t["text_secondary"]}" font-family="{FONT_SANS}" font-size="13.5" font-weight="400">The world opens itself before those with noble hearts</text>

    <!-- Focus Area Pills -->
{chr(10).join(pills_svg)}
  </g>

  <rect x="1" y="1" width="858" height="194" rx="16" stroke="{t["border"]}" stroke-width="1"/>
</svg>
"""


def render_stats_svg(stats: ProfileStats, mode: str) -> str:
    t = THEMES[mode]

    # 2x2 Metric Tiles inside Left Card (x: 1..421, inner padding 24 => x: 25..397)
    tiles = [
        {
            "x": 25,
            "y": 66,
            "label": "Total Stars",
            "value": format_compact(stats.total_stars),
            "color": t["star"],
            # Star outline/solid path (14x14)
            "icon": '<path d="M7 1.1l1.82 3.69 4.08.59-2.95 2.88.7 4.06L7 10.4 3.35 12.32l.7-4.06L1.1 5.38l4.08-.59L7 1.1z" fill="currentColor"/>',
        },
        {
            "x": 217,
            "y": 66,
            "label": "All-Time Commits",
            "value": format_compact(stats.total_commits),
            "color": t["commit"],
            # Git commit icon (14x14)
            "icon": '<circle cx="7" cy="7" r="2.6" stroke="currentColor" stroke-width="1.6" fill="none"/><line x1="1" y1="7" x2="4.4" y2="7" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><line x1="9.6" y1="7" x2="13" y2="7" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>',
        },
        {
            "x": 25,
            "y": 138,
            "label": "Public Repos",
            "value": format_compact(stats.public_repos),
            "color": t["repo"],
            # Repo book icon (14x14)
            "icon": '<path d="M2.5 2.2A1.2 1.2 0 0 1 3.7 1h7.8v10.2H3.7a1.2 1.2 0 0 0-1.2 1.2V2.2z" stroke="currentColor" stroke-width="1.4" fill="none"/><path d="M2.5 11.4A1.2 1.2 0 0 1 3.7 10.2h7.8V13H3.7a1.2 1.2 0 0 1-1.2-1.2v-.4z" stroke="currentColor" stroke-width="1.4" fill="none"/>',
        },
        {
            "x": 217,
            "y": 138,
            "label": "PRs &amp; Issues",
            "value": format_compact(stats.prs_and_issues),
            "color": t["pr"],
            # Pull request icon (14x14)
            "icon": '<circle cx="3.8" cy="3.2" r="1.7" stroke="currentColor" stroke-width="1.4" fill="none"/><circle cx="3.8" cy="10.8" r="1.7" stroke="currentColor" stroke-width="1.4" fill="none"/><circle cx="10.4" cy="10.8" r="1.7" stroke="currentColor" stroke-width="1.4" fill="none"/><line x1="3.8" y1="4.9" x2="3.8" y2="9.1" stroke="currentColor" stroke-width="1.4"/><path d="M10.4 9.1V5.6a2.2 2.2 0 0 0-2.2-2.2H6.8" stroke="currentColor" stroke-width="1.4" fill="none" stroke-linecap="round"/>',
        },
    ]

    tiles_svg = []
    for tile in tiles:
        tx = tile["x"]
        ty = tile["y"]
        icon_svg = tile["icon"].replace("currentColor", tile["color"])
        tiles_svg.append(
            f'    <rect x="{tx}" y="{ty}" width="180" height="60" rx="10" '
            f'fill="{t["tile_bg"]}" stroke="{t["tile_border"]}" stroke-width="1"/>\n'
            f'    <g transform="translate({tx + 14}, {ty + 11})">{icon_svg}</g>\n'
            f'    <text x="{tx + 34}" y="{ty + 22}" fill="{t["text_secondary"]}" font-family="{FONT_SANS}" '
            f'font-size="11.5" font-weight="500">{tile["label"]}</text>\n'
            f'    <text x="{tx + 14}" y="{ty + 48}" fill="{t["text_primary"]}" font-family="{FONT_SANS}" '
            f'font-size="22" font-weight="700" letter-spacing="-0.4">{escape(tile["value"])}</text>'
        )

    # Stacked language progress bar (x=463..835, width=372)
    bar_x = 463.0
    bar_y = 68
    bar_w = 372.0
    bar_h = 12
    gap = 2.0
    langs = stats.languages

    bar_segments_svg = []
    if langs:
        n = len(langs)
        usable_w = max(bar_w - gap * max(n - 1, 0), 1.0)
        # Ensure every visible slice gets at least 4px so tiny languages stay crisp
        raw_widths = [max(lang.percent / 100.0 * usable_w, 4.0) for lang in langs]
        scale = usable_w / sum(raw_widths)
        widths = [w * scale for w in raw_widths]

        cursor = bar_x
        for idx, (lang, seg_w) in enumerate(zip(langs, widths)):
            # Snap final segment to exact right edge to avoid sub-pixel gaps
            if idx == n - 1:
                seg_w = (bar_x + bar_w) - cursor
            bar_segments_svg.append(
                f'      <rect x="{cursor:.2f}" y="{bar_y}" width="{max(seg_w, 1.0):.2f}" '
                f'height="{bar_h}" fill="{escape(lang.color)}"/>'
            )
            cursor += seg_w + gap
    else:
        bar_segments_svg.append(
            f'      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" fill="{t["bar_bg"]}"/>'
        )

    # 2-column x 3-row legend inside Right Card (x: 463..835, y: 96..196)
    legend_svg = []
    for idx, lang in enumerate(langs[:6]):
        col = idx % 2
        row = idx // 2
        col_left = 463 if col == 0 else 661
        col_right = 637 if col == 0 else 835
        box_y = 96 + row * 36
        center_y = box_y + 14
        text_y = box_y + 18
        display_name = lang.name if len(lang.name) <= 13 else f"{lang.name[:12]}…"

        legend_svg.append(
            f'    <rect x="{col_left}" y="{box_y}" width="174" height="28" rx="8" '
            f'fill="{t["tile_bg"]}" stroke="{t["tile_border"]}" stroke-width="0.9"/>\n'
            f'    <circle cx="{col_left + 13}" cy="{center_y}" r="4.2" fill="{escape(lang.color)}"/>\n'
            f'    <text x="{col_left + 24}" y="{text_y}" fill="{t["text_primary"]}" font-family="{FONT_SANS}" '
            f'font-size="12" font-weight="500">{escape(display_name)}</text>\n'
            f'    <text x="{col_right - 10}" y="{text_y}" text-anchor="end" fill="{t["text_secondary"]}" '
            f'font-family="{FONT_MONO}" font-size="11.5" font-weight="500">{lang.percent:.1f}%</text>'
        )

    left_footer_right = f"{format_compact(stats.followers)} followers · {format_compact(stats.total_contributions)} contribs"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="860" height="236" viewBox="0 0 860 236" fill="none" role="img" aria-label="GitHub Overview and Top Languages for {escape(stats.username)}">
  <title>GitHub Overview and Top Languages for {escape(stats.username)}</title>
  <defs>
    <clipPath id="langBarClip">
      <rect x="{int(bar_x)}" y="{bar_y}" width="{int(bar_w)}" height="{bar_h}" rx="6"/>
    </clipPath>
  </defs>

  <!-- Left Bento Card: GitHub Overview -->
  <g>
    <rect x="1" y="1" width="420" height="234" rx="14" fill="{t["card_bg"]}" stroke="{t["border"]}" stroke-width="1"/>

    <!-- Header -->
    <g transform="translate(25, 20)">
      <path d="M1.5 8.5h2.7l1.8-5 2.7 9 2-4h3.8" stroke="{t["accent"]}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
    </g>
    <text x="48" y="33" fill="{t["text_primary"]}" font-family="{FONT_SANS}" font-size="14" font-weight="600">GitHub Overview</text>
    <rect x="313" y="17" width="84" height="22" rx="11" fill="{t["badge_bg"]}" stroke="{t["badge_border"]}" stroke-width="1"/>
    <text x="355" y="31.5" text-anchor="middle" fill="{t["badge_text"]}" font-family="{FONT_MONO}" font-size="10.5">Since {stats.since_year}</text>
    <line x1="25" y1="52" x2="397" y2="52" stroke="{t["divider"]}" stroke-width="1"/>

    <!-- Metric Tiles -->
{chr(10).join(tiles_svg)}

    <!-- Footer -->
    <text x="25" y="219" fill="{t["text_muted"]}" font-family="{FONT_MONO}" font-size="10.5">github.com/{escape(stats.username)}</text>
    <text x="397" y="219" text-anchor="end" fill="{t["text_muted"]}" font-family="{FONT_MONO}" font-size="10.5">{escape(left_footer_right)}</text>
  </g>

  <!-- Right Bento Card: Top Languages -->
  <g>
    <rect x="439" y="1" width="420" height="234" rx="14" fill="{t["card_bg"]}" stroke="{t["border"]}" stroke-width="1"/>

    <!-- Header -->
    <g transform="translate(463, 20)">
      <path d="M5 3.5L1.5 7.5 5 11.5M11 3.5l3.5 4L11 11.5M8.8 2.5L7.2 12.5" stroke="{t["accent"]}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
    </g>
    <text x="487" y="33" fill="{t["text_primary"]}" font-family="{FONT_SANS}" font-size="14" font-weight="600">Top Languages</text>
    <rect x="745" y="17" width="90" height="22" rx="11" fill="{t["badge_bg"]}" stroke="{t["badge_border"]}" stroke-width="1"/>
    <text x="790" y="31.5" text-anchor="middle" fill="{t["badge_text"]}" font-family="{FONT_MONO}" font-size="10.5">Public Code</text>
    <line x1="463" y1="52" x2="835" y2="52" stroke="{t["divider"]}" stroke-width="1"/>

    <!-- Stacked Progress Bar -->
    <g clip-path="url(#langBarClip)">
{chr(10).join(bar_segments_svg)}
    </g>

    <!-- Language Legend Grid -->
{chr(10).join(legend_svg)}

    <!-- Footer -->
    <text x="463" y="219" fill="{t["text_muted"]}" font-family="{FONT_MONO}" font-size="10.5">Weighted by repository bytes</text>
    <text x="835" y="219" text-anchor="end" fill="{t["text_muted"]}" font-family="{FONT_MONO}" font-size="10.5">Auto-synced</text>
  </g>
</svg>
"""


def main() -> int:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    token = get_token()
    stats = fetch_profile_stats(USERNAME, token)

    outputs = {
        ASSETS_DIR / "banner-light.svg": render_banner_svg("light"),
        ASSETS_DIR / "banner-dark.svg": render_banner_svg("dark"),
        ASSETS_DIR / "stats-light.svg": render_stats_svg(stats, "light"),
        ASSETS_DIR / "stats-dark.svg": render_stats_svg(stats, "dark"),
    }

    for path, content in outputs.items():
        path.write_text(content, encoding="utf-8")
        print(f"Generated {path.relative_to(REPO_ROOT)}")

    print(
        f"Stats summary for {stats.username}: "
        f"stars={stats.total_stars}, commits={stats.total_commits}, "
        f"repos={stats.public_repos}, prs_issues={stats.prs_and_issues}, "
        f"followers={stats.followers}, contribs={stats.total_contributions}"
    )
    print(
        "Languages: "
        + ", ".join(f"{l.name} {l.percent:.1f}%" for l in stats.languages)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
