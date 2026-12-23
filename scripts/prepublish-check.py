#!/usr/bin/env python3
"""Prepublish check over the files this package actually ships.

It reads the packed file list from `npm pack --dry-run` rather than walking the
working tree, so it inspects the artifact a customer receives. Anything it
reports is a release blocker; exit status is 0 only when every class is clean.

With `--tracked` it reads every file git tracks instead. The repository is as
public as the package, and the release scripts are not in the packed list.
"""
import hashlib
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from comments import comment_spans  # noqa: E402

CLASSES = [
    ('decorative emoji',
     r'[\U0001F300-\U0001FAFF\u2600-\u27bf\u2b00-\u2bff\ufe0f\u26a0\u2705\u274c]'),
    ('internal task id', r'\bT-\d{2,4}\b'),
    ('internal decision id', r'\bD-\d+\b|\bQ-\d+\b|\bMC-[A-Z0-9-]{4,}\b'),
    ('internal board reference',
     r'(?i)\bboard[ \t]+(?:(?:event|decision|ruling|finding)s?\b|#\d)'
     r'|\blead[ \t-]+(?:rul(?:ing|ed)|decision)s?\b'),
    # Read in comments only (see COMMENT_CLASSES).
    ('internal change number', r'(?<![&\w])#\d{3,5}\b|\bPR[ \t]*#\d+\b'),
    # Read in comments only. The second form is a stage number and its words; a
    # stage with a single letter, a session called S1 in prose, or the storage
    # service S3 is not one.
    ('internal step id',
     r'\b(?:(?:DU|FIX)-(?!(?:ME|IT|UP)\b)[A-Z0-9]+(?:-[A-Z0-9]+)*'
     r'|PARITY-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*'
     r'|S\d-(?!(?:labelled|compatible|bucket|backed|hosted|style)\b)'
     r'(?:[A-Za-z][A-Za-z0-9]{2,}|[A-Za-z0-9]{2}(?=-[A-Za-z0-9]))'
     r'(?:-[A-Za-z0-9]+)*)\b'),
    # OWNER- or any other upper-case words ending in a date.
    ('dated decision id', r'\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+-20\d{6}\b'),
    ('private repository name', r'\bTraceScout-[A-Z]\w*'),
    ('internal spec section', r'\bTEST_MATRIX\b|(?:PLAN|REV\d+)\s*§|§\s*[\dA-Z]'),
    # An automated reviewer or assistant named in shipped source is an
    # authorship sign and cites review threads a customer cannot see.
    ('review tool reference',
     r'\b(?:CodeRabbit|coderabbitai|Claude|Anthropic|ChatGPT|OpenAI|Codex'
     r'|Copilot)\b'),
    ('competitor name',
     r'\b(?:LogRocket|Datadog|Sentry|FullStory|Smartlook|Hotjar|Mixpanel'
     r'|Amplitude|Bugsnag|Crashlytics|Embrace|Instabug)\b'),
    # 10.0.x.x stays allowed: the Android emulator's host alias lives there.
    ('private address',
     r'\b10\.(?!0\.)\d+\.\d+\.\d+\b|\b192\.168\.\d+\.\d+\b'),
    ('internal host name', r'(?i)\bpve-\w+'),
    # The public contact, no-reply senders and reserved example domains pass. So
    # does a Kotlin qualified `this`, and a script file named in a stack line.
    ('email address',
     r'(?i)(?<![\w.%+-])'
     r'(?!support@tracescout\.com(?!\.?[\w-])|(?:this|super)@|no-?reply@)'
     r'[\w.%+-]+@'
     r'(?!(?:[\w-]+\.)*(?:example(?:\.(?:com|net|org))?|invalid|test|localhost'
     r'|noreply\.github\.com)(?!\.?[\w-]))'
     r'(?:[\w-]+\.)+(?!(?:js|mjs|cjs|jsx|ts|tsx)\b)[a-z]{2,}\b'),
    # Any machine-local home or service directory, whoever it belongs to.
    ('private filesystem path', r'/(?:root|(?:srv|home|Users)/[\w.-]+)/'),
    ('ingest credential', r'\btsk_[A-Za-z0-9_-]{8,}'),
    ('bearer or api key literal',
     r'(?i)(?:authorization|api[_-]?key|secret|password|token)\s*[:=]\s*'
     r'["\'][A-Za-z0-9_\-./+]{16,}["\']'),
    ('private evidence path', r'\bt\d{3,5}-work\b'),
]
# In source this comment walker reads, these are looked for in comments only: a
# hash and digits in code can be a colour or a selector. Any other file, and
# every file name, is read whole. JavaScript is among those: a quote inside a
# regular expression would hide the comment after it from the walker.
COMMENT_CLASSES = {'internal change number', 'internal step id'}
COMMENT_EXTS = ('kt', 'java', 'swift', 'm', 'h')
# Located, never repeated in the log.
SECRET_CLASSES = {'ingest credential', 'bearer or api key literal',
                  'internal host name', 'email address'}
# A literal a rule would otherwise flag, with the reason it is legitimate.
ALLOW = [
    # The MIT text names no one; the copyright line is required and intended.
    (r'Copyright \(c\) 20\d\d TraceScout', 'required copyright notice'),
    # A functional constant, not a credential: it is the sentinel the position
    # safety check compares against. Renaming it would change behaviour.
    (r'(?:TOKEN|Token)\s*=\s*"ts-position-safe"', 'functional sentinel constant'),
]
# With `--tracked` only: a file that has to spell the vocabulary it handles.
TRACKED_ALLOW = {
    ('scripts/prepublish-check.py', 'review tool reference'),
    ('scripts/prepublish-check.py', 'competitor name'),
    ('scripts/tests/pr3-swift-probe.py', 'decorative emoji'),
}

# Internal identifiers that must never ship, matched by sha256 so that this
# public script does not itself publish them. Each rule names the candidate
# tokens it extracts; a token is blocked when its digest is pinned here.
#   uuid:   a full UUID, compared lower-case (no short prefix is pinned: an
#           8-hex value has 2^32 candidates, so its digest would be reversible)
#   dotted: a reverse-DNS identifier and every dotted prefix of 4+ segments
#   phrase: every run of 2 or 3 consecutive capitalised words
#   word:   a run of letters, and each capitalised part of one, lower-case
#   joined: every run of 2+ segments joined by "-" or ".", lower-case
DIGEST_CLASSES = [
    ('maintainer name', 'word', {
        '9f04291f95d0c13c2fc3ae51f1a89df40cb0f64596ac932d007fe93c428305fc',
    }),
    ('private fixture app', 'word', {
        '634c994592e182e3666815b60e7cec0eece3c758f4026146d0ed6762c4a6abc0',
    }),
    ('private host', 'joined', {
        '54cf73222c91ba6154a9ca4404d6cd8cc7361f5742988c5f594430e9dceeac8d',
        '3a57390cf656d01e344aa822c51724646555067cefea98ebf740ddf56fab3598',
    }),
    ('private evidence name', 'joined', {
        'db83d7650a7661f95819a568c26d0d837a6c86ee96c2caf791705ff4aa38a5df',
    }),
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
_LETTERS = re.compile(r'[A-Za-z]+')
_PART = re.compile(r'[A-Z][a-z]+')
_JOINED = re.compile(r'[A-Za-z0-9]+(?:[-.][A-Za-z0-9]+)+')
_SEGMENT = re.compile(r'[A-Za-z0-9]+')


def _candidates(kind, s):
    """Yield (start, end, token) for everything `kind` extracts from `s`."""
    if kind == 'uuid':
        for m in _UUID.finditer(s):
            yield m.start(), m.end(), m.group(0).lower()
    elif kind == 'dotted':
        for m in _DOTTED.finditer(s):
            parts = m.group(0).split('.')
            for n in range(4, len(parts) + 1):
                yield m.start(), m.end(), '.'.join(parts[:n])
    elif kind == 'word':
        for rx in (_LETTERS, _PART):
            for m in rx.finditer(s):
                yield m.start(), m.end(), m.group(0).lower()
    elif kind == 'joined':
        for m in _JOINED.finditer(s):
            segs = list(_SEGMENT.finditer(s, m.start(), m.end()))
            for i, a in enumerate(segs):
                # Pinned names have at most three segments.
                for b in segs[i + 1:i + 3]:
                    yield a.start(), b.end(), s[a.start():b.end()].lower()
    elif kind == 'phrase':
        words = list(_WORD.finditer(s))
        for i, w in enumerate(words):
            for n in (2, 3):
                run = words[i:i + n]
                if len(run) < n:
                    break
                if any(s[a.end():b.start()] != ' ' for a, b in zip(run, run[1:])):
                    break
                yield w.start(), run[-1].end(), ' '.join(x.group(0) for x in run)
    else:
        raise ValueError(f'unknown digest kind: {kind}')


def digest_hits(kind, digests, s):
    """The (start, end) span of every pinned token in `s`, in order."""
    known, spans = {}, {}
    for start, end, tok in _candidates(kind, s):
        if tok not in known:
            known[tok] = hashlib.sha256(tok.encode()).hexdigest() in digests
        if known[tok]:
            spans.setdefault(start, end)
    return sorted(spans.items())


def packed_files(pkg_dir):
    out = subprocess.run(['npm', 'pack', '--dry-run', '--json'],
                         cwd=pkg_dir, capture_output=True, text=True)
    if out.returncode != 0:
        print(out.stderr[-2000:], file=sys.stderr)
        raise SystemExit('COULD_NOT_RUN: npm pack --dry-run failed')
    data = json.loads(out.stdout)
    return [f['path'] for f in data[0]['files']]


def tracked_files(repo_dir):
    out = subprocess.run(['git', '-c', f'safe.directory={os.path.abspath(repo_dir)}',
                          'ls-files', '-z'],
                         cwd=repo_dir, capture_output=True, text=True)
    files = [f for f in out.stdout.split('\0') if f]
    if out.returncode != 0 or not files:
        print(out.stderr[-2000:], file=sys.stderr)
        raise SystemExit('COULD_NOT_RUN: git ls-files listed nothing')
    return files


def read_text(pkg_dir, rel):
    path = os.path.join(pkg_dir, rel)
    try:
        # A link publishes its own text, not the file it points at.
        if os.path.islink(path):
            return os.readlink(path)
        with open(path, encoding='utf-8', errors='replace') as fh:
            return fh.read()
    except OSError as e:
        # A file that was not read was not checked.
        raise SystemExit(f'COULD_NOT_RUN: cannot read {rel}: {e.strerror}')


def comments_only(rel, text):
    """`text` with everything outside a comment blanked, offsets preserved."""
    ext = rel.rsplit('.', 1)[-1]
    if ext not in COMMENT_EXTS:
        return text
    out, last = [], 0
    for a, b in comment_spans(text, ext):
        out += [re.sub(r'[^\n]', ' ', text[last:a]), text[a:b]]
        last = b
    return ''.join(out) + re.sub(r'[^\n]', ' ', text[last:])


def path_labels(files):
    """How each file is named in the report: by position if its name is private."""
    secret = [re.compile(p) for n, p in CLASSES if n in SECRET_CLASSES]
    return {rel: f'file {i} of {len(files)} (name not shown)'
            if any(rx.search(rel) for rx in secret)
            or any(digest_hits(k, d, rel) for _, k, d in DIGEST_CLASSES) else rel
            for i, rel in enumerate(files, 1)}


def main():
    args = sys.argv[1:]
    tracked = '--tracked' in args
    args = [a for a in args if a != '--tracked']
    if len(args) > 1 or any(a.startswith('-') for a in args):
        raise SystemExit('usage: prepublish-check.py [--tracked] [directory]')
    pkg = args[0] if args else '.'
    files = tracked_files(pkg) if tracked else packed_files(pkg)
    scope = 'tracked' if tracked else 'packed'
    print(f'{scope} files: {len(files)}')
    texts = {rel: read_text(pkg, rel) for rel in files}
    comments = {rel: comments_only(rel, s) for rel, s in texts.items()}
    labels = path_labels(files)
    # A file name is as public as its content. It is reported by its position
    # in the list, so that a pinned name is not repeated in the log.
    names = [(f'file name {i} of {len(files)}', rel) for i, rel in enumerate(files, 1)]
    allow = [(re.compile(p), why) for p, why in ALLOW]
    findings = []
    for name, pat in CLASSES:
        rx = re.compile(pat)
        hits = []
        read = comments if name in COMMENT_CLASSES else texts
        for rel, s in list(read.items()) + names:
            if tracked and (rel, name) in TRACKED_ALLOW:
                continue
            for m in rx.finditer(s):
                if any(a.search(s[max(0, m.start() - 60):m.end() + 60]) for a, _ in allow):
                    continue
                line = s.count('\n', 0, m.start()) + 1
                shown = '(not shown)' if name in SECRET_CLASSES else repr(m.group(0)[:60])
                hits.append((labels.get(rel, rel), line, shown))
        status = 'clean' if not hits else f'{len(hits)} HITS'
        print(f'  {name:28s} {status}')
        for rel, line, txt in hits[:8]:
            print(f'      {rel}:{line}: {txt}')
        if len(hits) > 8:
            print(f'      ... and {len(hits) - 8} more')
        if hits:
            findings.append((name, len(hits)))
    for name, kind, digests in DIGEST_CLASSES:
        hits = []
        for rel, s in list(texts.items()) + names:
            for start, _ in digest_hits(kind, digests, s):
                hits.append((labels.get(rel, rel), s.count('\n', 0, start) + 1))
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
    print(f'OK: every class clean across the {scope} file list')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
