#!/usr/bin/env python3
"""Prepublish check over the files this package actually ships.

It reads the packed file list from `npm pack --dry-run` rather than walking the
working tree, so it inspects the artifact a customer receives. Anything it
reports is a release blocker; exit status is 0 only when every class is clean.
"""
import hashlib
import json
import os
import re
import subprocess
import sys

CLASSES = [
    ('decorative emoji',
     r'[\U0001F300-\U0001FAFF☀-➿⬀-⯿️⚠✅❌]'),
    ('internal task id', r'\bT-\d{2,4}\b'),
    ('internal decision id', r'\bD-\d+\b|\bQ-\d+\b|\bMC-[A-Z0-9-]{4,}\b'),
    ('internal board reference',
     r'\bboard (?:event|decision|ruling)|\blead rulings?\b'),
    ('internal spec section', r'\bTEST_MATRIX\b|(?:PLAN|REV\d+)\s*§|§\s*[\dA-Z]'),
    ('maintainer name', r'\bHanan\b|\bHANAN\b'),
    ('private fixture app', r'\bNorthstar\b'),
    # An automated reviewer or assistant named in shipped source is an
    # authorship sign and cites review threads a customer cannot see.
    ('review tool reference',
     r'\b(?:CodeRabbit|coderabbitai|Claude|Anthropic|ChatGPT|OpenAI|Codex'
     r'|Copilot)\b'),
    ('competitor name',
     r'\b(?:LogRocket|Datadog|Sentry|FullStory|Smartlook|Hotjar|Mixpanel'
     r'|Amplitude|Bugsnag|Crashlytics|Embrace|Instabug)\b'),
    ('private host or address',
     r'cohenscloud\.com|\b10\.100\.\d+\.\d+\b|\b10\.200\.\d+\.\d+\b'
     r'|\b192\.168\.\d+\.\d+\b|pve-t560'),
    ('private filesystem path', r'/root/|/srv/repos/|/home/ci/|/Users/\w+/'),
    ('ingest credential', r'\btsk_[A-Za-z0-9_-]{8,}'),
    ('bearer or api key literal',
     r'(?i)(?:authorization|api[_-]?key|secret|password|token)\s*[:=]\s*'
     r'["\'][A-Za-z0-9_\-./+]{16,}["\']'),
    ('private evidence path', r'rn-uat-evidence|t\d{3}-work'),
]
# A literal a rule would otherwise flag, with the reason it is legitimate.
ALLOW = [
    # The MIT text names no one; the copyright line is required and intended.
    (r'Copyright \(c\) 20\d\d TraceScout', 'required copyright notice'),
    # A functional constant, not a credential: it is the sentinel the position
    # safety check compares against. Renaming it would change behaviour.
    (r'(?:TOKEN|Token)\s*=\s*"ts-position-safe"', 'functional sentinel constant'),
]

# Internal identifiers that must never ship, matched by sha256 so that this
# public script does not itself publish them. Each rule names the candidate
# tokens it extracts; a token is blocked when its digest is pinned here.
#   uuid:   a full UUID, compared lower-case (no short prefix is pinned: an
#           8-hex value has 2^32 candidates, so its digest would be reversible)
#   dotted: a reverse-DNS identifier and every dotted prefix of 4+ segments
#   phrase: every run of 2 or 3 consecutive capitalised words
DIGEST_CLASSES = [
    ('internal lab project id', 'uuid', {
        '47ab0f732f978edd2e04f20630b0fe00b261afb7ebbb6cf2c9fd9f2e2d0a22a9',
    }),
    ('internal lab bundle id', 'dotted', {
        '2000833e8500dad98c325e09d3c428daf42bb853229baa33a88c53b79e77f3a4',
    }),
    ('internal lab or process name', 'phrase', {
        '9ef86a7a6c8da64a1f59d262411473f8ac3df87f71b82df29f8c939ffb0a7873',
        '1a9a658b5d023f73ec331216cf4069a4eeb9e4e85c1ccc6587e3c4ab5455cb64',
    }),
]
_UUID = re.compile(r'(?i)(?<![0-9a-z])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}'
                   r'-[0-9a-f]{4}-[0-9a-f]{12}(?![0-9a-z])')
_DOTTED = re.compile(r'\b[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*){3,}\b')
_WORD = re.compile(r'\b[A-Z][a-z]+\b')


def _candidates(kind, s):
    if kind == 'uuid':
        for m in _UUID.finditer(s):
            yield m, m.group(0).lower()
    elif kind == 'dotted':
        for m in _DOTTED.finditer(s):
            parts = m.group(0).split('.')
            for n in range(4, len(parts) + 1):
                yield m, '.'.join(parts[:n])
    else:
        words = list(_WORD.finditer(s))
        for i, w in enumerate(words):
            for n in (2, 3):
                run = words[i:i + n]
                if len(run) < n:
                    break
                if any(s[a.end():b.start()] != ' ' for a, b in zip(run, run[1:])):
                    break
                yield w, ' '.join(x.group(0) for x in run)


def digest_hits(kind, digests, s):
    seen = set()
    for m, tok in _candidates(kind, s):
        if m.start() in seen:
            continue
        if hashlib.sha256(tok.encode()).hexdigest() in digests:
            seen.add(m.start())
            yield m


def packed_files(pkg_dir):
    out = subprocess.run(['npm', 'pack', '--dry-run', '--json'],
                         cwd=pkg_dir, capture_output=True, text=True)
    if out.returncode != 0:
        print(out.stderr[-2000:], file=sys.stderr)
        raise SystemExit('COULD_NOT_RUN: npm pack --dry-run failed')
    data = json.loads(out.stdout)
    return [f['path'] for f in data[0]['files']]


def main():
    pkg = sys.argv[1] if len(sys.argv) > 1 else '.'
    files = packed_files(pkg)
    print(f'packed files: {len(files)}')
    allow = [(re.compile(p), why) for p, why in ALLOW]
    findings = []
    for name, pat in CLASSES:
        rx = re.compile(pat)
        hits = []
        for rel in files:
            p = os.path.join(pkg, rel)
            try:
                s = open(p, encoding='utf-8', errors='replace').read()
            except OSError:
                continue
            for m in rx.finditer(s):
                if any(a.search(s[max(0, m.start() - 60):m.end() + 60]) for a, _ in allow):
                    continue
                line = s.count('\n', 0, m.start()) + 1
                hits.append((rel, line, m.group(0)[:60]))
        status = 'clean' if not hits else f'{len(hits)} HITS'
        print(f'  {name:28s} {status}')
        for rel, line, txt in hits[:8]:
            print(f'      {rel}:{line}: {txt!r}')
        if len(hits) > 8:
            print(f'      ... and {len(hits) - 8} more')
        if hits:
            findings.append((name, len(hits)))
    for name, kind, digests in DIGEST_CLASSES:
        hits = []
        for rel in files:
            p = os.path.join(pkg, rel)
            try:
                s = open(p, encoding='utf-8', errors='replace').read()
            except OSError:
                continue
            for m in digest_hits(kind, digests, s):
                hits.append((rel, s.count('\n', 0, m.start()) + 1))
        print(f"  {name:28s} {'clean' if not hits else f'{len(hits)} HITS'}")
        for rel, line in hits[:8]:
            # The matched text is not echoed: printing it would publish it in
            # every CI log this gate runs in.
            print(f'      {rel}:{line}')
        if len(hits) > 8:
            print(f'      ... and {len(hits) - 8} more')
        if hits:
            findings.append((name, len(hits)))
    print()
    if findings:
        print('BLOCKED: ' + ', '.join(f'{n} ({c})' for n, c in findings))
        return 1
    print('OK: every class clean across the packed file list')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
