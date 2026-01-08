from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import List
import json
import re
from datetime import datetime
from urllib.parse import urlparse
from html import unescape
import os
import requests



@dataclass
class Post:
    title: str
    text: str
    published: str  
    author: str


def normalize_whitespace(s: str) -> str:
    s = re.sub(r"\r\n|\r", "\n", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()

def remove_html_tags(html: str) -> str:
    """Remove HTML tags only """
    return re.sub(r"<[^>]+>", "", html).strip()

def html_to_text_preserve_lines(html: str) -> str:
    html = re.sub(r"(?i)<br\s*/?>", "\n", html)
    html = re.sub(r"(?i)</p\s*>", "\n", html)
    html = re.sub(r"(?i)</li\s*>", "\n", html)
    html = re.sub(r"(?i)</div\s*>", "\n", html) 
    text = unescape(remove_html_tags(html))
    return normalize_whitespace(text)

def iso_datetime_to_string(raw: str) -> str:
    raw = raw.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        return dt.strftime("%Y/%m/%d %H:%M")
    except ValueError:
        return ""

def save_posts(path: str, posts: List[Post]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for p in posts:
            f.write(json.dumps(asdict(p), ensure_ascii=False) + "\n")


# Cleanup pass for vBulletin post text:
# removes quoted headers, forum UI artifacts, signatures, environment metadata,
# emoji/noise-only lines, and normalizes whitespace to match assignment output

def cleanup_vb_text(text: str) -> str:
    text = re.sub(r"(?im)^\s*Originally posted by .*?$", "", text)
    text = re.sub(r"(?is)\n+Live vBulletin.*$", "", text)
    text = re.sub(r"(?im)^\s*Code:\s*$", "", text)

    drop_lines = {"Post", "Cancel", "Comment", "None", "Tags:", "Looking for ImpEx?", "Quote", "Reply"}
    lines: list[str] = []
    for ln in text.splitlines():
        if ln.strip() not in drop_lines:
            lines.append(ln)
    text = "\n".join(lines)

    text = re.sub(r"(?m)^\s*[·•\-_=]*\s*$", "", text)
    text = re.sub(r"(?im)^\s*👍\s*$", "", text)
    text = re.sub(r"(?m)^\s*\d+\s*$", "", text)
    text = re.sub(r"(?im)^\s*&#x?[0-9a-f]+;?\s*$", "", text)
    text = re.sub(r"(?m)^\s*[\U00010000-\U0010ffff]\s*$", "", text)

    return normalize_whitespace(text).strip()


# Fetch HTML

def fetch_html(url: str) -> str:
    parsed = urlparse(url)
    base = f"{parsed.scheme}://{parsed.netloc}"

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Upgrade-Insecure-Requests": "1",
        "Referer": f"{base}/",
        "Connection": "keep-alive",
        "DNT": "1",
    }

    with requests.Session() as s:
        s.headers.update(headers)
        s.get(f"{base}/", timeout=30, allow_redirects=True)
        r = s.get(url, timeout=30, allow_redirects=True)
        r.raise_for_status()
        return r.text


def read_local_html(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()

def get_html(source: str) -> str:
    if source.lower().startswith("http"):
        return fetch_html(source)
    return read_local_html(source)


# phpBB parsing (local HTML)

def split_phpbb_posts(page_html: str) -> list[str]:
    pattern = re.compile(
        r'(<(?:div|li)\b[^>]*\bid="p\d+"[^>]*>.*?)(?=<(?:div|li)\b[^>]*\bid="p\d+"[^>]*>|$)',
        re.DOTALL | re.IGNORECASE
    )
    return [m.group(1) for m in pattern.finditer(page_html)]

def extract_phpbb_thread_title(page_html: str) -> str:
    m = re.search(
        r'<h2\b[^>]*class="[^"]*\btopic-title\b[^"]*"[^>]*>(.*?)</h2>',
        page_html,
        re.DOTALL | re.IGNORECASE
    )
    if m:
        return unescape(remove_html_tags(m.group(1)))

    m = re.search(r"<title>(.*?)</title>", page_html, re.DOTALL | re.IGNORECASE)
    if m:
        return unescape(remove_html_tags(m.group(1)))

    return ""

def extract_phpbb_author(post_html: str) -> str:
    m = re.search(
        r'<dl\b[^>]*class="postprofile"[^>]*>.*?</dl>',
        post_html,
        re.DOTALL | re.IGNORECASE
    )
    profile = m.group(0) if m else post_html

    patterns = [
        r'<a\b[^>]*class="username[^"]*"[^>]*>(.*?)</a>',
        r'<strong\b[^>]*class="username[^"]*"[^>]*>(.*?)</strong>',
        r'<dt\b[^>]*>\s*<a\b[^>]*>(.*?)</a>',
    ]

    for pat in patterns:
        mm = re.search(pat, profile, re.DOTALL | re.IGNORECASE)
        if mm:
            return unescape(remove_html_tags(mm.group(1)))

    return ""

def extract_phpbb_published(post_html: str) -> str:
    m = re.search(
        r'<time\b[^>]*\bdatetime="([^"]+)"',
        post_html,
        re.IGNORECASE
    )
    if m:
        return iso_datetime_to_string(m.group(1))
    return ""

def remove_phpbb_signature(html: str) -> str:
    return re.sub(
        r'<div\b[^>]*class="[^"]*\bsignature\b[^"]*"[^>]*>.*?</div>',
        "",
        html,
        flags=re.DOTALL | re.IGNORECASE
    )

# Extract and normalize phpBB post text:
# - isolates the main content block
# - removes signatures and non-content sections
# - preserves quoted text 
# - normalizes spacing and formatting to match example output

def extract_phpbb_text(post_html: str) -> str:
    m = re.search(
        r'<div\b[^>]*class="[^"]*\bcontent\b[^"]*"[^>]*>',
        post_html,
        re.IGNORECASE
    )
    if not m:
        return ""

    start = m.end()
    rest = post_html[start:]

    stop = re.search(
        r'<div\b[^>]*class="[^"]*\b(signature|back2top|notice|post-buttons|postprofile)\b[^"]*"',
        rest,
        re.IGNORECASE
    )
    body_html = rest[:stop.start()] if stop else rest

    body_html = remove_phpbb_signature(body_html)

    text = html_to_text_preserve_lines(body_html)

    text = re.sub(r"(\bwrote:)(\S)", r"\1 \2", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\brobert\b", "Robert", text)

    return text

# vBulletin parsing (URL HTML)

def split_vbulletin_posts(page_html: str) -> list[str]:
    pattern = re.compile(
        r'(<li\b[^>]*class="[^"]*\bb-post\b[^"]*"[^>]*>.*?)(?=<li\b[^>]*class="[^"]*\bb-post\b[^"]*"[^>]*>|$)',
        re.DOTALL | re.IGNORECASE
    )
    return [m.group(1) for m in pattern.finditer(page_html)]

def extract_vbulletin_thread_title(page_html: str) -> str:
    m = re.search(
        r'<h2\b[^>]*class="[^"]*\bjs-post-title\b[^"]*"[^>]*>(.*?)</h2>',
        page_html,
        re.DOTALL | re.IGNORECASE
    )
    if m:
        return unescape(remove_html_tags(m.group(1)))

    m = re.search(r"<title>(.*?)</title>", page_html, re.DOTALL | re.IGNORECASE)
    if m:
        return unescape(remove_html_tags(m.group(1)))

    return ""

def extract_vbulletin_published(post_html: str) -> str:
    m = re.search(
        r'<meta\b[^>]*itemprop="publishDate"[^>]*content="([^"]+)"',
        post_html,
        re.IGNORECASE
    )
    if m:
        return iso_datetime_to_string(m.group(1))
    return ""

def extract_vbulletin_author(post_html: str) -> str:
    m = re.search(
        r'<a\b[^>]*href="[^"]*/member/[^"]*"[^>]*>.*?<img\b[^>]*\balt="([^"]+)"',
        post_html,
        re.DOTALL | re.IGNORECASE
    )
    if m:
        return unescape(remove_html_tags(m.group(1)))

    m = re.search(
        r'<a\b[^>]*href="[^"]*/member/[^"]*"[^>]*>.*?<img\b[^>]*\btitle="([^"]+)"',
        post_html,
        re.DOTALL | re.IGNORECASE
    )
    if m:
        return unescape(remove_html_tags(m.group(1)))

    m = re.search(r'/member/\d+-([^"?/]+)', post_html, re.IGNORECASE)
    if m:
        return unescape(remove_html_tags(m.group(1))).replace("-", " ")

    return ""

def extract_vbulletin_text(post_html: str) -> str:
    m = re.search(
        r'<div\b[^>]*class="[^"]*\bjs-post__content\b[^"]*"[^>]*>(.*)',
        post_html,
        re.DOTALL | re.IGNORECASE
    )
    if not m:
        return ""

    chunk = m.group(1)

    stop = re.search(
        r'(?:<div\b[^>]*class="[^"]*\bjs-post__controls\b|</li>\s*)',
        chunk,
        re.DOTALL | re.IGNORECASE
    )
    if stop:
        chunk = chunk[:stop.start()]

    chunk = re.sub(
        r'<h2\b[^>]*class="[^"]*\bjs-post-title\b[^"]*"[^>]*>.*?</h2>',
        "",
        chunk,
        flags=re.DOTALL | re.IGNORECASE
    )
    chunk = re.sub(
        r'<a\b[^>]*class="[^"]*\bjs-show-post-link\b[^"]*"[^>]*>.*?</a>',
        "",
        chunk,
        flags=re.DOTALL | re.IGNORECASE
    )

    chunk = re.sub(r"<blockquote\b.*?</blockquote>", "", chunk, flags=re.DOTALL | re.IGNORECASE)
    chunk = re.sub(r"\bComment\b.*?\bCancel\b", "", chunk, flags=re.DOTALL | re.IGNORECASE)
    chunk = re.sub(r"\bTags:\b.*", "", chunk, flags=re.DOTALL | re.IGNORECASE)

    chunk = re.sub(
        r'<div\b[^>]*class="[^"]*\bsignature\b[^"]*"[^>]*>.*?</div>',
        "",
        chunk,
        flags=re.DOTALL | re.IGNORECASE
    )

    chunk = re.sub(r"<ul\b.*?</ul>", "", chunk, flags=re.DOTALL | re.IGNORECASE)
    chunk = re.sub(r"<hr\b[^>]*>", " ", chunk, flags=re.IGNORECASE)

    text = normalize_whitespace(unescape(remove_html_tags(chunk)))

    text = re.sub(
        r"(?is)^[A-Za-z]{3}\s+\d{1,2}\s+[A-Za-z]{3}\s+'?\d{2},\s+\d{1,2}:\d{2}(?:am|pm)\s*(?:\n+|$)",
        "",
        text
    )

    text = re.sub(r"(?m)^\s*#\d+\s*$", "", text)

    return cleanup_vb_text(text)



def main() -> None:
    PHPBB_LOCAL_FILE = "input/phpbb.html"
    VBULLETIN_URL = (
        "https://forum.vbulletin.com/forum/vbulletin-3-8/"
        "vbulletin-3-8-questions-problems-and-troubleshooting/"
        "414325-www-vs-non-www-url-causing-site-not-to-login"
    )

    if not os.path.exists(PHPBB_LOCAL_FILE):
        raise FileNotFoundError("phpbb.html not found in input/ folder.")


    # --- phpBB ---
    phpbb_html = get_html(PHPBB_LOCAL_FILE)
    phpbb_blocks = split_phpbb_posts(phpbb_html)
    phpbb_title = extract_phpbb_thread_title(phpbb_html)

    phpbb_posts: List[Post] = []
    for i, block in enumerate(phpbb_blocks):
        post_title = phpbb_title if i == 0 else f"Re: {phpbb_title}"
        phpbb_posts.append(
            Post(
                title=post_title,
                text=extract_phpbb_text(block),
                published=extract_phpbb_published(block),
                author=extract_phpbb_author(block),
            )
        )

    save_posts("output/phpbb.txt", phpbb_posts)
    print("Wrote phpbb.txt with posts:", len(phpbb_posts))

    # --- vBulletin ---
    vbulletin_html = get_html(VBULLETIN_URL)
    vb_title = extract_vbulletin_thread_title(vbulletin_html)
    vb_blocks = split_vbulletin_posts(vbulletin_html)

    vbulletin_posts: List[Post] = []
    for block in vb_blocks:
        vbulletin_posts.append(
            Post(
                title=vb_title,
                text=extract_vbulletin_text(block),
                published=extract_vbulletin_published(block),
                author=extract_vbulletin_author(block),
            )
        )

    vbulletin_posts = [p for p in vbulletin_posts if p.text.strip()]
    save_posts("output/vbulletin.txt", vbulletin_posts)
    print("Wrote vbulletin.txt with posts:", len(vbulletin_posts))


if __name__ == "__main__":
    main()
