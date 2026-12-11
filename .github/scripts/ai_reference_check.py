#!/usr/bin/env python3
"""Fail when published pages or metadata mention AI.

Scans text a visitor, search engine, or social preview can receive:
HTML (including titles, meta, alt text, and JSON-LD), CSS, SVG,
Markdown, sitemap/robots, and other text files that ship with the site.
Skips .github (this check and its allowlist) and binary assets.
Does not flag words that merely contain the letters "ai"
(campaign, email, said, faith, training, available, details).

Allowlist: .github/ai-allowlist.txt
One exact phrase per line. A hit is ignored when it sits inside that
phrase. A line that is only a banned term is rejected.

Usage: python3 .github/scripts/ai_reference_check.py [--root .]
"""

import argparse
import os
import re
import sys

SKIP_DIRS = {".git", ".github", ".vercel", "node_modules", "fonts"}
SCAN_EXTS = {
    ".html", ".htm", ".md", ".mdx", ".txt", ".xml",
    ".css", ".svg", ".json", ".yml", ".yaml",
}
CRAWLER_NAMES = {"llms.txt", "llms-full.txt", "llms.md", "llms-full.md"}

# Order matters only for messages: first match at a span wins.
TERMS = (
    ("A.I.", re.compile(r"\bA\.I\.(?!\w)|\bA\.I(?![.\w])", re.I)),
    ("artificial intelligence", re.compile(r"\bartificial\s+intelligence\b", re.I)),
    ("machine learning", re.compile(r"\bmachine\s+learning\b", re.I)),
    ("ChatGPT", re.compile(r"\bchat[\s-]?gpt\b", re.I)),
    ("GPT", re.compile(r"\bGPT(?:-\d+)?\b", re.I)),
    ("chatbot", re.compile(r"\bchatbots?\b", re.I)),
    ("Grok", re.compile(r"\bGrok\w*", re.I)),
    ("Claude", re.compile(r"\bClaudes?\b", re.I)),
    ("LLM", re.compile(r"\bLLMs?\b", re.I)),
    ("OpenAI", re.compile(r"\bOpenAI\b", re.I)),
    ("generative", re.compile(r"\bgenerative\b", re.I)),
    ("AI", re.compile(r"\bAI\b", re.I)),
)


def find_hits(text):
    """Return (start, end, label, matched_text) for every AI reference."""
    occupied = []
    hits = []
    for label, pattern in TERMS:
        for match in pattern.finditer(text):
            span = match.span()
            if any(not (span[1] <= s or span[0] >= e) for s, e in occupied):
                continue
            occupied.append(span)
            hits.append((span[0], span[1], label, match.group(0)))
    hits.sort()
    return hits


def load_allowlist(path):
    phrases, errors = [], []
    if not os.path.isfile(path):
        return phrases, errors
    with open(path, encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            phrase = line.strip()
            if not phrase or phrase.startswith("#"):
                continue
            hits = find_hits(phrase)
            compact = re.sub(r"\W+", "", phrase).lower()
            # Owner exception: Grokipedia profile links stay. Bare "Grok" does not.
            owner_ok = compact == "grokipedia"
            if (
                not owner_ok
                and hits
                and any(re.sub(r"\W+", "", hit[3]).lower() == compact for hit in hits)
            ):
                errors.append(
                    f"ai-allowlist.txt:{lineno}: {phrase!r} is only a banned term; "
                    "write the surrounding false-positive phrase"
                )
                continue
            phrases.append(phrase)
    return phrases, errors


def allow_spans(text, phrases):
    spans = []
    lower = text.lower()
    for phrase in phrases:
        needle = phrase.lower()
        start = 0
        while True:
            found = lower.find(needle, start)
            if found < 0:
                break
            spans.append((found, found + len(needle)))
            start = found + len(needle)
    return spans


def covered(start, end, spans):
    return any(s <= start and end <= e for s, e in spans)


def iter_published(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            path = os.path.join(dirpath, name)
            yield path, name


def line_of(text, index):
    return text.count("\n", 0, index) + 1


def check(root):
    root = os.path.abspath(root)
    allow_path = os.path.join(root, ".github", "ai-allowlist.txt")
    phrases, errors = load_allowlist(allow_path)
    notes = []
    files = 0

    for path, name in iter_published(root):
        rel = os.path.relpath(path, root)
        if name.lower() in CRAWLER_NAMES:
            errors.append(f"{rel}: AI crawler file is not allowed on this site")
            continue
        if os.path.splitext(name)[1].lower() not in SCAN_EXTS:
            continue
        files += 1
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except UnicodeDecodeError:
            errors.append(f"{rel}: published text file is not valid UTF-8")
            continue
        spans = allow_spans(text, phrases)
        for start, end, label, matched in find_hits(text):
            line = line_of(text, start)
            if covered(start, end, spans):
                notes.append(f"{rel}:{line}: allowlisted {matched!r} ({label})")
                continue
            errors.append(f"{rel}:{line}: {matched!r} ({label})")

    return files, errors, notes


def self_test():
    """Keep the patterns from drifting into substring false positives."""
    must_hit = (
        "AI-first ministry",
        "AI-powered tools",
        "AI-driven path",
        "powered by AI",
        "artificial intelligence",
        "https://grokipedia.com/page/karl-hargestam",
        "A.I. tools",
        "A.I tools",
        "ChatGPT",
        "GPT-4",
        "machine learning",
        "a chatbot",
        "chatbots",
        "generative",
        "an LLM",
        "LLMs",
        "Claude",
        "OpenAI",
    )
    must_miss = (
        "Joshua Campaign",
        "available",
        "email",
        "details",
        "training",
        "said",
        "faith",
        "Arial, sans-serif",
        "a.icon:before",
        ".ai1ec-single",
        "mission intelligence and dispatches",
        "Helimission",
        "campaign",
    )
    problems = []
    for sample in must_hit:
        if not find_hits(sample):
            problems.append(f"self-test missed {sample!r}")
    for sample in must_miss:
        hits = find_hits(sample)
        if hits:
            problems.append(f"self-test false positive {sample!r} -> {hits[0][3]!r}")
    policy = "No references to AI on this site (owner's rule)."
    hits = find_hits(policy)
    spans = allow_spans(policy, [policy])
    if not hits or not all(covered(h[0], h[1], spans) for h in hits):
        problems.append("self-test: policy sentence was not allowlisted")
    if not load_allowlist_rejects_bare_term():
        problems.append("self-test: bare allowlist term was accepted")
    profile = "https://grokipedia.com/page/karl-hargestam"
    profile_hits = find_hits(profile)
    profile_spans = allow_spans(profile, ["grokipedia"])
    if not profile_hits or not all(covered(h[0], h[1], profile_spans) for h in profile_hits):
        problems.append("self-test: Grokipedia profile URL was not allowlisted")
    grok_only = "We use Grok."
    grok_hits = find_hits(grok_only)
    grok_spans = allow_spans(grok_only, ["grokipedia"])
    if not grok_hits or any(covered(h[0], h[1], grok_spans) for h in grok_hits):
        problems.append("self-test: grokipedia allowlist hid a bare Grok mention")
    return problems


def load_allowlist_rejects_bare_term():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "ai-allowlist.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("AI\ngrok\ngrokipedia\n# comment\n\nNo references to AI on this site (owner's rule).\n")
        phrases, errors = load_allowlist(path)
    return (
        phrases == ["grokipedia", "No references to AI on this site (owner's rule)."]
        and len(errors) == 2
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    args = ap.parse_args()

    problems = self_test()
    if problems:
        for problem in problems:
            print(f"error: {problem}")
        sys.exit(1)

    files, errors, notes = check(args.root)
    for note in notes:
        print(f"note: {note}")
    for error in errors:
        print(f"error: {error}")
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::error::{error}")
    print(f"\nChecked {files} published file(s): {len(errors)} AI reference(s).")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
