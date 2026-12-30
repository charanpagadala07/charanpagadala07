#!/usr/bin/env python3
"""Regenerate assets/stats-light.svg and assets/stats-dark.svg from the GitHub API.

Uses only the Python standard library. Reads:
  GITHUB_TOKEN  token for the GitHub API (the workflow passes the built-in token)
  GH_USER       GitHub username (defaults to charanpagadala07)

All data is fetched before anything is written. If any API call fails, the
script exits with an error and leaves the existing files untouched.

  python scripts/generate_stats.py               # fetch real data and write files
  python scripts/generate_stats.py --placeholder # write the "waiting for first update" state
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from xml.sax.saxutils import escape

USER = os.environ.get("GH_USER", "charanpagadala07")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
README = os.path.join(ROOT, "README.md")

# Repositories shown under "Main projects", with the name to display.
MAIN_PROJECTS = [
    ("Arhataa.ai", "Arhataa.ai"),
    ("Arhata-backend", "Arhata-backend"),
    ("Fitness-Recommendation-Application", "Fitness Recommendation"),
    ("Gestura", "Gestura"),
    ("leetcode-practice", "leetcode-practice"),
]
TOP_LANGUAGES = 5

THEMES = {
    "light": "#1F2328",
    "dark": "#E6EDF3",
}
BLUE = "#2F81F7"
GREEN = "#1A9E75"
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"


# ---------------------------------------------------------------- API calls

def request(url, payload=None):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USER}-profile-stats",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    last_error = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as err:
            last_error = err
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GitHub API request failed: {url}: {last_error}")


def fetch_stats():
    user = request(f"https://api.github.com/users/{USER}")
    public_repos = int(user["public_repos"])

    repos, page = [], 1
    while True:
        batch = request(
            f"https://api.github.com/users/{USER}/repos?type=owner&per_page=100&page={page}"
        )
        if not isinstance(batch, list):
            raise RuntimeError("Unexpected response while listing repositories")
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    totals = {}
    for repo in repos:
        if repo.get("fork"):
            continue
        langs = request(repo["languages_url"])
        if not isinstance(langs, dict):
            raise RuntimeError(f"Unexpected languages response for {repo['name']}")
        for name, size in langs.items():
            totals[name] = totals.get(name, 0) + int(size)
    total_bytes = sum(totals.values())
    languages = []
    if total_bytes:
        ranked = sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_LANGUAGES]
        languages = [(name, round(size * 100 / total_bytes, 1)) for name, size in ranked]

    query = {
        "query": "query($login:String!){user(login:$login){contributionsCollection"
        "{contributionCalendar{totalContributions}}}}",
        "variables": {"login": USER},
    }
    result = request("https://api.github.com/graphql", query)
    if "errors" in result or not result.get("data", {}).get("user"):
        raise RuntimeError(f"GraphQL error: {result.get('errors')}")
    contributions = int(
        result["data"]["user"]["contributionsCollection"]["contributionCalendar"]["totalContributions"]
    )

    by_name = {r["name"]: r for r in repos}
    projects = []
    for repo_name, label in MAIN_PROJECTS:
        repo = by_name.get(repo_name)
        if not repo:
            print(f"warning: {repo_name} not found among public repos, skipping", file=sys.stderr)
            continue
        pushed = datetime.strptime(repo["pushed_at"], "%Y-%m-%dT%H:%M:%SZ")
        projects.append({
            "label": label,
            "language": repo.get("language") or "",
            "updated": pushed.strftime("%b %Y"),
        })

    return {
        "public_repos": public_repos,
        "contributions": contributions,
        "languages": languages,
        "projects": projects,
    }


# ---------------------------------------------------------------- SVG output

def style(text_color):
    return (
        "<style>"
        f"text{{font-family:{FONT};fill:{text_color}}}"
        ".b{font-weight:600}.m{fill-opacity:.68}"
        f".blue{{fill:{BLUE}}}.green{{fill:{GREEN}}}"
        ".f{animation:f .8s ease-out both}.d1{animation-delay:.15s}.d2{animation-delay:.3s}"
        "@keyframes f{from{opacity:0}to{opacity:1}}"
        "@media (prefers-reduced-motion:reduce){.f{animation:none}}"
        "</style>"
    )


def frame(width, height, title, desc, body, text_color):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="t d">'
        f'<title id="t">{escape(title)}</title><desc id="d">{escape(desc)}</desc>'
        f"{style(text_color)}"
        f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="12" fill="none" '
        f'stroke="{text_color}" stroke-opacity=".16"/>'
        f"{body}</svg>\n"
    )


def render_placeholder(text_color):
    body = (
        '<text x="28" y="44" font-size="19" class="b">GitHub activity</text>'
        '<text x="28" y="92" font-size="22" class="b blue">Waiting for first update</text>'
        '<text x="28" y="122" font-size="15" class="m">These stats are generated daily from the'
        '</text><text x="28" y="144" font-size="15" class="m">GitHub API by a GitHub Actions workflow.</text>'
    )
    return frame(600, 176, "GitHub activity: waiting for first update",
                 "Stats will appear after the update workflow runs for the first time.",
                 body, text_color)


def render_stats(stats, text_color):
    parts = ['<text x="28" y="44" font-size="19" class="b">GitHub activity</text>']

    parts.append('<g class="f">')
    for x, value, label in (
        (28, stats["public_repos"], "public repositories"),
        (236, stats["contributions"], "contributions in the last year"),
    ):
        parts.append(f'<text x="{x}" y="96" font-size="34" class="b blue">{value:,}</text>')
        parts.append(f'<text x="{x}" y="120" font-size="14" class="m">{label}</text>')
    parts.append("</g>")

    parts.append('<g class="f d1">')
    parts.append('<text x="28" y="166" font-size="15" class="b green">Top languages</text>')
    y = 196
    top = stats["languages"][0][1] if stats["languages"] else 1
    for name, pct in stats["languages"]:
        bar = max(4, round(96 * pct / top))
        parts.append(f'<text x="28" y="{y}" font-size="15">{escape(name[:14])}</text>')
        parts.append(f'<rect x="146" y="{y - 9}" width="96" height="8" rx="4" '
                     f'fill="{text_color}" fill-opacity=".1"/>')
        parts.append(f'<rect x="146" y="{y - 9}" width="{bar}" height="8" rx="4" fill="{BLUE}"/>')
        parts.append(f'<text x="296" y="{y}" font-size="14" text-anchor="end" class="m">{pct:g}%</text>')
        y += 30
    if not stats["languages"]:
        parts.append(f'<text x="28" y="{y}" font-size="14" class="m">No language data</text>')
    parts.append("</g>")

    parts.append('<g class="f d2">')
    parts.append('<text x="332" y="166" font-size="15" class="b green">Main projects</text>')
    y = 194
    for project in stats["projects"]:
        meta = " · ".join(p for p in (project["language"], "updated " + project["updated"]) if p)
        parts.append(f'<text x="332" y="{y}" font-size="15" class="b">{escape(project["label"])}</text>')
        parts.append(f'<text x="332" y="{y + 18}" font-size="13" class="m">{escape(meta)}</text>')
        y += 40
    parts.append("</g>")

    rows = max(len(stats["languages"]) * 30 + 196, len(stats["projects"]) * 40 + 194)
    height = rows + 4
    langs = ", ".join(f"{n} {p:g}%" for n, p in stats["languages"])
    desc = (f"{stats['public_repos']} public repositories, {stats['contributions']} contributions "
            f"in the last year. Top languages: {langs}. Main projects: "
            + ", ".join(p["label"] for p in stats["projects"]) + ".")
    return frame(600, height, "GitHub activity", desc, "".join(parts), text_color)


# ---------------------------------------------------------------- writing

def write_atomic(path, content):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(content)
    os.replace(tmp, path)


def readme_summary(stats):
    langs = ", ".join(f"{n} {p:g}%" for n, p in stats["languages"]) or "no data"
    return (f"Public repositories: {stats['public_repos']} · "
            f"Contributions in the last year: {stats['contributions']:,} · "
            f"Top languages: {langs}")


def update_readme(summary):
    if not os.path.exists(README):
        return
    with open(README, encoding="utf-8") as fh:
        text = fh.read()
    pattern = re.compile(r"(<!-- stats:start -->)(.*?)(<!-- stats:end -->)", re.S)
    if not pattern.search(text):
        return
    new = pattern.sub(lambda m: f"{m.group(1)}\n{summary}\n{m.group(3)}", text)
    if new != text:
        write_atomic(README, new)


def main():
    os.makedirs(ASSETS, exist_ok=True)
    if "--placeholder" in sys.argv:
        outputs = {t: render_placeholder(c) for t, c in THEMES.items()}
        summary = "Waiting for first update."
    else:
        try:
            stats = fetch_stats()
        except Exception as err:  # keep the last good files
            print(f"error: {err}\nExisting stats files were left unchanged.", file=sys.stderr)
            return 1
        outputs = {t: render_stats(stats, c) for t, c in THEMES.items()}
        summary = readme_summary(stats)
    for theme, svg in outputs.items():
        write_atomic(os.path.join(ASSETS, f"stats-{theme}.svg"), svg)
    update_readme(summary)
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())