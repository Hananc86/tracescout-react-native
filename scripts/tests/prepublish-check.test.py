#!/usr/bin/env python3
"""Controls for the publish gate and the comment cleaner.

Pinned names are private, so these controls pin made-up ones and check that the
same code finds them. Paths and addresses are matched by shape and need no pin.
"""
import contextlib
import hashlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.dont_write_bytecode = True


def load(name):
    spec = importlib.util.spec_from_file_location(
        name.replace('-', '_'), os.path.join(SCRIPTS, name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gate = load('prepublish-check')
cleanup = load('cleanup')


def pin(token):
    return {hashlib.sha256(token.encode()).hexdigest()}


def found(kind, token, text):
    return [text[a:b] for a, b in gate.digest_hits(kind, pin(token), text)]


class PinnedNames(unittest.TestCase):
    def test_word(self):
        for text in ('ask Zebulon', "Zebulon's", 'ZEBULON', 'zebulon', 'by_zebulon_1',
                     'ZebulonRN', 'libZebulonKit'):
            self.assertEqual(len(found('word', 'zebulon', text)), 1, text)
        for text in ('Zebulonc86', 'Zebu lon', 'zebulons'):
            self.assertEqual(found('word', 'zebulon', text), [], text)

    def test_joined(self):
        for text in ('root@box-q7', 'box-q7.lan', 'my-box-q7-old', 'BOX-Q7'):
            self.assertEqual(len(found('joined', 'box-q7', text)), 1, text)
        self.assertEqual(found('joined', 'zeb.example', 'https://a.zeb.example/x'),
                         ['zeb.example'])
        self.assertEqual(found('joined', 'box-q7', 'box-q8 box q7'), [])

    def test_unknown_kind_is_refused(self):
        with self.assertRaises(ValueError):
            gate.digest_hits('wrod', pin('zebulon'), 'zebulon')


class TrackedGate(unittest.TestCase):
    def run_gate(self, body):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'notes.md'), 'w', encoding='utf-8') as fh:
                fh.write(body)
            subprocess.run(['git', 'init', '-q', d], check=True)
            subprocess.run(['git', '-C', d, 'add', 'notes.md'], check=True)
            r = subprocess.run(
                [sys.executable, os.path.join(SCRIPTS, 'prepublish-check.py'),
                 '--tracked', d], capture_output=True, text=True)
            self.assertIn('tracked files: 1', r.stdout)
            return r

    def test_clean_file_passes(self):
        r = self.run_gate('host alias 10.0.2.2, rootView/child, /usr/local/bin\n')
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_planted_values_fail(self):
        # Assembled here so that this file does not trip the gate itself.
        for cls, parts in (
                ('private filesystem path', ('see /', 'root/notes')),
                ('private filesystem path', ('see /srv', '/thing/notes')),
                ('private filesystem path', ('see /home', '/someone/notes')),
                ('private address', ('at 10', '.9.8.7')),
                ('internal task id', ('see T', '-1234'))):
            r = self.run_gate(''.join(parts) + '\n')
            self.assertEqual(r.returncode, 1, parts)
            self.assertIn(cls, r.stdout.splitlines()[-1])

    def run_named(self, name, body):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, name), 'w', encoding='utf-8') as fh:
                fh.write(body)
            subprocess.run(['git', 'init', '-q', d], check=True)
            subprocess.run(['git', '-C', d, 'add', '-A'], check=True)
            return subprocess.run(
                [sys.executable, os.path.join(SCRIPTS, 'prepublish-check.py'),
                 '--tracked', d], capture_output=True, text=True)

    def test_internal_references_in_source(self):
        n = '#'  # Kept apart from the digits so this file passes the gate.
        board, change, dated, repo = (
            'internal board reference', 'internal change number',
            'dated decision id', 'private repository name')
        for cls, line in (
                (board, '// Board' + ' decision, verbatim'),
                (board, '// Board' + ' ruling'),
                (board, '// BOARD' + ' event'),
                (board, '// see board' + ' #7'),
                (board, '// lead' + '-ruled last week'),
                (change, '/* settled by ' + n + '1234 */'),
                (change, '// since PR ' + n + '12'),
                (dated, '// OWNER' + '-KEEP-IT-SMALL-' + '20300102'),
                (dated, 'val rule = "KEEP' + '-IT-20300102"'),
                (repo, '// see TraceScout' + '-Example docs')):
            r = self.run_named('A.kt', line + '\n')
            self.assertEqual(r.returncode, 1, line)
            self.assertIn(cls + ' (1)', r.stdout.splitlines()[-1], line)
        for line in ('// a keyboard event, a dashboard decision',
                     '// boarding events; a misleading decision',
                     'val colour = "' + n + '1234"  // a colour',
                     '// step ' + n + '12, entity &' + n + '8217;',
                     '// an OWNER-BOUND record from 2030-01-02',
                     '// AES-256-GCM, tracescout-react-native, TraceScout'):
            r = self.run_named('A.kt', line + '\n')
            self.assertEqual(r.returncode, 0, line + r.stdout)

    def main_with_pin(self, d):
        out = io.StringIO()
        with mock.patch.object(gate, 'DIGEST_CLASSES',
                               [('made-up name', 'word', pin('zebulon'))]), \
                mock.patch.object(sys, 'argv', ['gate', '--tracked', d]), \
                contextlib.redirect_stdout(out):
            return gate.main(), out.getvalue()

    def check_lines(self, name, cls, bad, good):
        for line in bad:
            r = self.run_named(name, line + '\n')
            self.assertEqual(r.returncode, 1, line)
            self.assertIn(cls + ' (1)', r.stdout.splitlines()[-1], line)
        for line in good:
            r = self.run_named(name, line + '\n')
            self.assertEqual(r.returncode, 0, line + r.stdout)

    def test_step_ids(self):
        ids = ('DU' + '-XX-999', 'FIX' + '-ONE-THING', 'PARITY' + '-ONE-20-X',
               'PARITY' + '-thing-One-Two', 'S9' + '-one-small-thing',
               'S1' + '-start', 'S5' + '-WebThing-Two', 'S9' + '-CI-room')
        self.check_lines(
            'A.kt', 'internal step id', ['// see ' + i + ', done' for i in ids],
            ('// an OWNER-BOUND record, AES-256-GCM, F-23, SHA-256',
             '// stage S2-c, the S4-A run, an S1-labelled record, S3-compatible',
             '// parity-checked, a FIX, DU, PREFIX-ONE',
             '// an S3-bucket upload, S3-backed; FIX-ME, a FIX-UP',
             'val key = "' + ids[0] + '"  // a string is not a comment'))
        self.check_lines('notes.md', 'internal step id', ['See ' + ids[4]], ['See S2-c'])
        for i in (ids[0], ids[4]):
            r = self.run_named(i + '.txt', 'ok\n')
            self.assertEqual(r.returncode, 1, i)

    def test_host_names(self):
        self.check_lines(
            'A.kt', 'internal host name',
            ('// on pve' + '-zebra', 'val h = "PVE' + '-zebra.lan"'),
            ('// naive-zebra, a pve, improve-it',))
        for name in ('A.kt', 'pve' + '-zebra.kt'):
            r = self.run_named(name, '// on pve' + '-zebra\n')
            self.assertEqual(r.returncode, 1)
            self.assertNotIn('zebra', r.stdout + r.stderr)

    def test_email_addresses(self):
        at = '@'
        self.check_lines(
            'A.kt', 'email address',
            ['// ' + a for a in (
                'zebulon' + at + 'mail.zeb.dev', 'z.b+c' + at + 'zeb.io',
                'support' + at + 'tracescout.com.zeb.io', 'help' + at + 'tracescout.com',
                'z' + at + 'example.com.zeb.io', 'z' + at + 'notexample.com')],
            ('// Write to support' + at + 'tracescout.com.',
             '// noreply' + at + 'zeb.io, 1+z' + at + 'users.noreply.github.com',
             '// z' + at + 'example.com, z' + at + 'a.example, z' + at + 'x.example.org',
             '// z' + at + 'fixture.invalid, z' + at + 'example.test',
             'val a = this' + at + 'Module.lock',
             '// npm i thing' + at + '0.1.0-next.3, run' + at + 'bundle.js:1:2'))
        r = self.run_named('A.kt', '// zebulon' + at + 'zeb.io\n')
        self.assertNotIn('zebulon', r.stdout + r.stderr)

    def test_quote_in_a_regular_expression_hides_nothing(self):
        r = self.run_named('a.js', 'const q = /"/; // PR ' + '#' + '12\n')
        self.assertEqual(r.returncode, 1)
        self.assertIn('internal change number (1)', r.stdout.splitlines()[-1])

    def test_file_names_are_scanned(self):
        for name, cls in (('T' + '-1234.md', 'internal task id'),
                          ('OWNER' + '-RULE-20300102.md', 'dated decision id'),
                          ('PR' + '#12.kt', 'internal change number')):
            r = self.run_named(name, 'ok\n')
            self.assertEqual(r.returncode, 1, name)
            self.assertIn(cls + ' (1)', r.stdout.splitlines()[-1])
        self.assertEqual(self.run_named('T-notes-2030.md', 'ok\n').returncode, 0)

    def test_pinned_name_in_a_file_name_fails_and_is_not_shown(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, 'Zebulon.md'), 'w').close()
            subprocess.run(['git', 'init', '-q', d], check=True)
            subprocess.run(['git', '-C', d, 'add', '-A'], check=True)
            out = io.StringIO()
            with mock.patch.object(gate, 'DIGEST_CLASSES',
                                   [('made-up name', 'word', pin('zebulon'))]), \
                    mock.patch.object(sys, 'argv', ['gate', '--tracked', d]), \
                    contextlib.redirect_stdout(out):
                self.assertEqual(gate.main(), 1)
            self.assertIn('file name 1 of 1', out.getvalue())
            self.assertNotIn('Zebulon', out.getvalue())

    def test_planted_pinned_name_fails(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'notes.md'), 'w', encoding='utf-8') as fh:
                fh.write('ask Zebulon\n')
            subprocess.run(['git', 'init', '-q', d], check=True)
            subprocess.run(['git', '-C', d, 'add', 'notes.md'], check=True)
            out = io.StringIO()
            with mock.patch.object(gate, 'DIGEST_CLASSES',
                                   [('made-up name', 'word', pin('zebulon'))]), \
                    mock.patch.object(sys, 'argv', ['gate', '--tracked', d]), \
                    contextlib.redirect_stdout(out):
                self.assertEqual(gate.main(), 1)
            self.assertIn('made-up name (1)', out.getvalue().splitlines()[-1])
            self.assertNotIn('Zebulon', out.getvalue())
            os.rename(os.path.join(d, 'notes.md'), os.path.join(d, 'Zebulon.md'))
            subprocess.run(['git', '-C', d, 'add', '-A'], check=True)
            self.assertEqual(self.main_with_pin(d)[0], 1)
            self.assertNotIn('Zebulon', self.main_with_pin(d)[1])

    def test_credential_is_not_repeated(self):
        value = 'tsk' + '_' + 'a1b2c3d4e5f6'
        r = self.run_gate(value + '\n')
        self.assertEqual(r.returncode, 1)
        self.assertNotIn(value, r.stdout + r.stderr)

    def test_link_text_is_scanned_and_a_missing_file_is_not_a_pass(self):
        for target, expected in (('/home' + '/someone/x', 'private filesystem path'),
                                 (None, 'COULD_NOT_RUN')):
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, 'entry')
                if target:
                    os.symlink(target, path)
                else:
                    open(path, 'w').close()
                subprocess.run(['git', 'init', '-q', d], check=True)
                subprocess.run(['git', '-C', d, 'add', 'entry'], check=True)
                if not target:
                    os.remove(path)
                r = subprocess.run(
                    [sys.executable, os.path.join(SCRIPTS, 'prepublish-check.py'),
                     '--tracked', d], capture_output=True, text=True)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn(expected, r.stdout + r.stderr)

    def test_no_files_is_not_a_pass(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(['git', 'init', '-q', d], check=True)
            r = subprocess.run(
                [sys.executable, os.path.join(SCRIPTS, 'prepublish-check.py'),
                 '--tracked', d], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)


class Cleaner(unittest.TestCase):
    def test_pinned_name_is_replaced_whole(self):
        rule = cleanup.PinnedName('maintainer name')
        rule.digests = pin('zebulon')
        self.assertEqual(rule.subn('X', "Zebulon's and ZebulonRN, Zebulonc86"),
                         ("X's and X, Zebulonc86", 2))
        self.assertEqual(rule.subn('X', 'libZebulonKit by_zebulon_1'), ('X X', 2))

    def test_internal_references_are_rewritten(self):
        n = '#'
        for before, after in (
                ('// Board' + ' ruling ' + n + "1234's rule", "// A product decision's rule"),
                ('// (board' + ' ' + n + '1234). Next', '//. Next'),
                ('// chips (SDK PR ' + n + '12).', '// chips.'),
                ('// since PR ' + n + '123 it moves', '// since an earlier change it moves'),
                ('// `' + n + '123` made it', '// an earlier change made it'),
                ('// lead' + ' decision `A-B-' + '20300102`', '// a product decision'),
                ('// lead' + '-ruled', '// decided'),
                ('// Lead' + '-ruled', '// decided'),
                ('// Lead' + '-ruling', '// A product decision'),
                ('// lead' + '-decision', '// a product decision'),
                ('// bounded (DU' + '-XX-999).', '// bounded.'),
                ('// bounded (DU' + '-XX-999, S9' + '-one-thing).', '// bounded.'),
                ('// `PARITY' + '-a-B` moved it', '// an earlier change moved it'),
                ('// S2-c, an S1-labelled record', '// S2-c, an S1-labelled record'),
                ('// see TraceScout' + '-Example', '// see a companion repository'),
                ('// a keyboard event, OWNER-BOUND', '// a keyboard event, OWNER-BOUND')):
            self.assertEqual(cleanup.clean_comment(before)[0], after)

    def test_path_is_replaced(self):
        text, _ = cleanup.clean_comment('// kept in `/' + 'root/a/b.md` today')
        self.assertEqual(text, '// kept in an internal record today')


if __name__ == '__main__':
    unittest.main()
