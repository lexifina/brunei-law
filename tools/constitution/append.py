"""Brings the Constitution of Brunei Darussalam in the brunei-law repository up to date, as two new commits on top of
main (append-only; the working tree is never checked out).

    python -X utf8 tools/constitution/append.py --repo DIR --src DIR [--date ISO] [--dry-run]
    python -X utf8 tools/constitution/append.py --history-2004 REPO_DIR SRC_DIR [--date EPOCH]
        (adds the Revised Edition 2004 as an earlier version, then the current text again; see history_2004)

What it does:

1. Reads from --src (downloads them from agc.gov.bn, the Attorney General's Chambers, when missing) and checks
   their sha256 (SOURCES below):
   - the Revised Edition 2022 of the Constitution (Laws of Brunei, Constitutional Matters I, B.L.R.O. 2/2022), the
     1959 Constitution as amended up to the Constitution of Brunei Darussalam (Amendment) Order, 2021 (S 22/2021,
     in force 4 September 2021);
   - the Constitution of Brunei Darussalam (Amendment) Order, 2024 (S 42/2024, made and in force 21 October 2024,
     Gazette of 26 October 2024), which amends Articles 2, 6, 7 and 8 (the Deputy Sultan, the new Interim Period,
     and the summoning of and presiding in the Privy Council).
2. Extracts the Revised Edition's text with `pdftotext` (poppler), drops the running page headers, and splits it into
   the repository's files: preamble.md (commencement, invocation and preamble), article-NNN.md (one per Article of
   the Arrangement of Articles, with the Part heading), schedule-1.md to schedule-3.md and confirmation.md. Clauses,
   paragraphs, definitions and the edition's notes ([S 22/2021], ...) are set as separate paragraphs. Check: the
   files, joined, equal the edition's text after whitespace normalisation.
3. Applies S 42/2024 to Articles 2, 6, 7 and 8. Its scanned Gazette text has OCR slips in the paragraph letters
   ("fa}" for "(a)"); the wording substituted below was checked against it word for word.
4. Commits, oldest first: the Revised Edition 2022 (as in force from 4 September 2021) and S 42/2024 (21 October
   2024, with this script and constitution/README.md). Authors are the instruments, with addresses that cannot
   exist; author dates are noon Brunei time (UTC+8) on the in-force day. Committer: Lexifina
   <brunei-law@lexifina.com> at --date (default now), one second apart. main is moved locally; nothing is pushed.

Only the Python standard library is used (plus git and pdftotext).
"""
import argparse
import datetime as dt
import hashlib
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ED_URL = 'https://www.agc.gov.bn/wp-content/uploads/2026/07/CONST.-I-2022-ED-CONSTITUTION-OF-BRUNEI-DARUSSALAM.pdf'
S42_URL = ('https://www.agc.gov.bn//wp-content/uploads/2026/07/S-42-2024-CONSTITUTION-OF-BRUNEI-DARUSALAM-'
           'AMENDMENT-ORDER-2024.pdf')
SOURCES = {'const-2022-ed.pdf': ED_URL, 's42-2024.pdf': S42_URL}
SHA256 = {'const-2022-ed.pdf': '8225b0c1829901f8448c6ef8732648dfa120f49bf6f33f62bb0f969c4bf4b748',
          's42-2024.pdf': '3f79c6eaddf7b6524d8df3bde8e790f429fad0c0775a47225b891c5102f80a60'}
SHA = {}
DIR = 'constitution'
COMMITTER = ('Lexifina', 'brunei-law@lexifina.com')
HEADER = re.compile(r'^(B\.L\.R\.O\. 2/2022|LAWS OF BRUNEI|Constitution of Brunei Darussalam|CONST\. I \d+|'
                    r'\d+ CONST\. I|Constitution|of Brunei Darussalam)$')
SPECIAL = ('No Article', 'No Articles', 'Repealed', '—')


def run(repo, *args, data=None, env=None):
    r = subprocess.run(['git', '-C', str(repo), *args], input=data, capture_output=True,
                       env={**os.environ, **(env or {})})
    if r.returncode:
        sys.exit(f'git {args[0]} failed: {r.stderr.decode(errors="replace")[:500]}')
    return r.stdout.decode('utf-8')


def norm(s):
    return re.sub(r'\s+', ' ', s).strip()


def pdf(path):
    return subprocess.run(['pdftotext', '-enc', 'UTF-8', str(path), '-'], capture_output=True,
                          check=True).stdout.decode('utf-8')


def put(repo, tree, parts, oid):
    """Returns a new tree with blob `oid` at path `parts` under `tree` (None removes it). Only the trees along the
    path are read and written, so a blob-less clone never has to fetch the repository's other files."""
    rows = {}
    if tree:
        for line in run(repo, 'ls-tree', '-z', tree).split('\0'):
            if line:
                meta, name = line.split('\t', 1)
                rows[name] = meta
    name = parts[0]
    if len(parts) == 1:
        if oid is None:
            if name not in rows:
                sys.exit(f'nothing to remove at {name}')
            del rows[name]
        else:
            rows[name] = f'100644 blob {oid}'
    else:
        sub = rows[name].split()[2] if name in rows else None
        new = put(repo, sub, parts[1:], oid)
        if new is None:
            rows.pop(name, None)
        else:
            rows[name] = f'040000 tree {new}'
    if not rows:
        return None
    data = ''.join(f'{meta}\t{n}\0' for n, meta in rows.items()).encode('utf-8')
    return run(repo, 'mktree', '-z', '--missing', data=data).strip()


def paragraphs(text):
    """Sets clauses, paragraphs, definitions, notes and footnotes of one Article as separate paragraphs."""
    t = re.sub(r'\s*(\[S \d+/\d{4}\](?:\s*\[S \d+/\d{4}\])*)\s*', r'\n\1\n', text)
    t = re.sub(r'(?<=[.;:—])\s+(?=\*?\(\d+[A-Z]?\) )', '\n', t)
    t = re.sub(r'(?<=[;:—])\s+(?=\*?\([a-z]{1,4}\) )', '\n', t)
    t = re.sub(r'(?<=; and)\s+(?=\*?\([a-z]{1,4}\) )', '\n', t)
    t = re.sub(r'(?<=; or)\s+(?=\*?\([a-z]{1,4}\) )', '\n', t)
    t = re.sub(r'(?<=[;—])\s+(?=“)', '\n', t)
    t = re.sub(r'(?<=\.)\s+(?=\*As )', '\n', t)
    return '\n\n'.join(p.strip() for p in t.split('\n') if p.strip())


def parse_edition(raw):
    lines = [l.strip() for l in raw.split('\n')]
    start = next(i for i, l in enumerate(lines) if l == 'CONSTITUTION OF BRUNEI DARUSSALAM' and
                 lines[i + 2].startswith('Commencement:'))
    arr = norm(' '.join(l for l in lines[:start] if not HEADER.match(l)))
    arr = arr[arr.index('ARRANGEMENT OF ARTICLES Article ') + 32:arr.index(' SCHEDULE 1 — ')]
    arr = re.sub(r' PART \d+[A-Z]? [A-Z ,’\']+?(?= PART | \d+[A-Z]?\. |$)', '', ' ' + arr)
    arts = re.findall(r'(\d+[A-Z]?)\. (.+?)(?= \d+[A-Z]?\. |$)', arr.strip())
    body = norm(' '.join(l for l in lines[start:] if l and not HEADER.match(l)))
    files, pos, parts = {}, 0, []
    cut = body.index(' PART 1 ')
    files['preamble.md'] = ('# Preamble', body[:cut])
    pos = cut + 1
    marks = []
    for num, head in arts:
        key = (re.escape(f'{num}. {head}') if head in SPECIAL else
               re.escape(head) + r' \*{0,3}' + re.escape(num) + r'\. ')  # stars mark the edition's footnotes
        m = re.compile(key).search(body, pos)
        if not m:
            sys.exit(f'Article {num} ({head}) not found in the edition')
        j = m.start()
        marks.append((num, head, j, j + len(num) + 2 if head in SPECIAL else m.end(), m.group(0)))
        pos = m.end()
    sched = body.index('SCHEDULE 1 FORMS', pos)
    part, seen = None, set()
    for k, (num, head, j, c, lead) in enumerate(marks):
        end = marks[k + 1][2] if k + 1 < len(marks) else sched
        seg = body[c:end].strip()
        m = re.search(r'\s?(PART \d+[A-Z]? [A-Z ,’\']+)$', seg)
        nxt = None
        if m:
            seg, nxt = seg[:m.start()].strip(), m.group(1).strip()
        if k == 0:
            part = body[body.index('PART 1 '):j].strip()
        name = f'article-{int(re.match(r"\d+", num).group()):03d}{num.lstrip("0123456789").lower()}.md'
        title = f'# Article {num}' + ('' if head in SPECIAL else f'. {head}')
        first = part not in seen
        seen.add(part)
        files[name] = dict(title=title, seg=seg, num=num, head=head, first=first, part=part, lead=lead)
        if nxt:
            part = nxt
    s = body[sched:]
    i2, i3, ic = s.index('SCHEDULE 2 (Article 24(1))'), s.index('SCHEDULE 3 (Article 84A(1))'), \
        s.index('Confirmation So be it.')
    files['schedule-1.md'] = ('# Schedule 1', s[:i2].strip())
    files['schedule-2.md'] = ('# Schedule 2', s[i2:i3].strip())
    files['schedule-3.md'] = ('# Schedule 3', s[i3:ic].strip())
    files['confirmation.md'] = ('# Confirmation', s[ic:].strip())
    return body, files


def render(files):
    """File texts, and the edition's text rebuilt from them (each Part heading once) for the check."""
    out, rebuilt = {}, []
    for name, v in files.items():
        if isinstance(v, dict):
            special = v['head'] in SPECIAL
            lead = (v['part'] + ' ') if v['first'] and v['part'] else ''
            rebuilt.append(lead + (f"{v['num']}. " if special else v['lead']) + v['seg'])
            text = v['seg'] if special else paragraphs(v['seg'])
            out[f'{DIR}/{name}'] = f"{v['title']}\n\n" + (f"{v['part']}\n\n" if v['part'] else '') + text + '\n'
        else:
            title, text = v
            rebuilt.append(text)
            out[f'{DIR}/{name}'] = f'{title}\n\n{text}\n'
    return out, norm(' '.join(rebuilt))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', required=True, type=Path)
    ap.add_argument('--src', required=True, type=Path)
    ap.add_argument('--date')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    a.src.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        p = a.src / name
        if not p.exists():
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}),
                                        timeout=180) as r:
                p.write_bytes(r.read())
        SHA[name] = hashlib.sha256(p.read_bytes()).hexdigest()
        if SHA256.get(name, SHA[name]) != SHA[name]:
            sys.exit(f'{name}: sha256 {SHA[name]} differs from {SHA256[name]}')
        print('sha256', name, SHA[name])
    body, files = parse_edition(pdf(a.src / 'const-2022-ed.pdf'))
    out, rebuilt = render(files)
    n_art = sum(1 for k in out if '/article-' in k)
    print(f'Revised Edition 2022: {n_art} Articles, {len(out)} files; text '
          f'{"equals" if rebuilt == body else "DIFFERS from"} the edition ({len(body)} characters)')
    if rebuilt != body:
        i = next(i for i, (x, y) in enumerate(zip(rebuilt, body)) if x != y)
        sys.exit(f'at {i}: ours {rebuilt[i-60:i+60]!r}\n edition {body[i-60:i+60]!r}')
    s42 = norm(pdf(a.src / 's42-2024.pdf'))
    s42 = re.sub(r'\b68[789]\b|BRUNEI DARUSSALAM GOVERNMENT GAZETTE|26th\. OCTOBER, 2024', ' ', s42)
    s42 = norm(re.sub(r'[f{(]([ab])[)}]', r'(\1)', s42.replace('“', '"').replace('”', '"').replace('—', '-')))
    if 'shall commence on the day it is made' not in s42 or '21st. day of October, 2024' not in s42:
        sys.exit('S 42/2024: commencement not found')
    new = dict(out)
    for f, old, rep in S42:
        path = f'{DIR}/{f}'
        if isinstance(old, tuple):  # from the first string through the second
            i = new[path].index(old[0])
            old = new[path][i:new[path].index(old[1], i) + len(old[1])]
        if new[path].count(old) != 1:
            sys.exit(f'S 42/2024: {f}: text to replace found {new[path].count(old)} times')
        new[path] = new[path].replace(old, rep)
        for piece in rep.split('\n\n'):  # every new paragraph is in the Order (bar its notes and clause labels)
            if piece.startswith('[S ') or piece == '':
                continue
            w = norm(re.sub(r'^\(\w+\) ', '', piece).replace('“', '"').replace('”', '"').replace('—', '-'))
            if w not in s42 and not any(w == norm(x) for x in KEPT):
                sys.exit(f'S 42/2024: {f}: not in the Order: {w[:120]}')
    print('S 42/2024: Articles 2, 6, 7, 8 amended; every new paragraph found in the Order')

    repo = a.repo
    parent = run(repo, 'rev-parse', 'HEAD').strip()
    oldfiles = [p for p in run(repo, 'ls-tree', '--name-only', parent, f'{DIR}/').splitlines()]
    gone = [p for p in oldfiles if p not in out and not p.endswith('README.md')]
    base = dt.datetime.fromisoformat(a.date) if a.date else dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    readme1, readme2 = readme(False), readme(True)
    commits = [
        dict(author=('Revised Edition 2022, Constitutional Matters I', 'revised-edition-2022@agc.gov.bn.invalid'),
             date='2021-09-04T12:00:00+08:00', files={**out, f'{DIR}/README.md': readme1}, remove=gone,
             msg='Constitution: Revised Edition 2022 (B.L.R.O. 2/2022), as amended to S 22/2021\n\n'
                 'The whole text replaced by the official Revised Edition 2022 of the Constitution of Brunei Darussalam\n'
                 '(Laws of Brunei, Constitutional Matters I), which carries every amendment up to the Constitution of\n'
                 'Brunei Darussalam (Amendment) Order, 2021 (S 22/2021, made and in force 4 September 2021): the 2011\n'
                 'Edition and S 22/2021 had not been applied to the 2008 reprint held here. One file per Article of the\n'
                 f'edition\'s Arrangement of Articles ({n_art}), with the preamble, three Schedules and the confirmation.\n\n'
                 'Law: Constitution of Brunei Darussalam, Revised Edition 2022 (B.L.R.O. 2/2022)\n'
                 'Kind: constitution\n'
                 'In-force: 2021-09-04\n'
                 'In-force-basis: the text as amended by S 22/2021, the last amendment the edition carries, which '
                 'commenced on the day it was made, 4 September 2021\n'
                 f'Source: {ED_URL}\n'),
        dict(author=('Constitution of Brunei Darussalam (Amendment) Order, 2024', 's-42-2024@agc.gov.bn.invalid'),
             date='2024-10-21T12:00:00+08:00',
             files={**{k: v for k, v in new.items() if new[k] != out[k]}, f'{DIR}/README.md': readme2,
                    'tools/constitution/append.py': Path(__file__).read_text(encoding='utf-8')}, remove=[],
             msg='Constitution: Articles 2, 6, 7 and 8 amended by the Constitution of Brunei Darussalam (Amendment)\n'
                 'Order, 2024 (S 42/2024)\n\n'
                 'Article 2: new definitions of "Deputy Sultan" (including, during the Interim Period, the persons\n'
                 'acting for His Majesty under section 12 of the Succession and Regency Proclamation, 1959) and of\n'
                 '"His Majesty"; "Interim Period" defined. Article 6(1A): the lawful Successor, the Deputy Sultan and the\n'
                 'Regent no longer excepted. Article 7: the Privy Council is summoned by His Majesty or, during the\n'
                 'Interim Period, the Deputy Sultan; new Clause (1A). Article 8: His Majesty presides (", so far as\n'
                 'practicable," deleted); during the Interim Period the Deputy Sultan presides. Made under Article 83(3)\n'
                 'on 21 October 2024 and in force that day; Gazette No. S 42 of 26 October 2024.\n\n'
                 'Law: Constitution of Brunei Darussalam (Amendment) Order, 2024 (S 42/2024)\n'
                 'Kind: constitution\n'
                 'Enacted: 2024-10-21\n'
                 'Published: 2024-10-26\n'
                 'In-force: 2024-10-21\n'
                 'In-force-basis: Article 1 of the Order: it commences on the day it is made\n'
                 f'Source: {S42_URL}\n'),
    ]
    tree = run(repo, 'rev-parse', f'{parent}^{{tree}}').strip()
    for i, c in enumerate(commits):
        for p in c['remove']:
            tree = put(repo, tree, p.split('/'), None)
        for p, text in c['files'].items():
            oid = run(repo, 'hash-object', '-w', '--stdin', data=text.encode('utf-8')).strip()
            tree = put(repo, tree, p.split('/'), oid)
        env = {'GIT_AUTHOR_NAME': c['author'][0], 'GIT_AUTHOR_EMAIL': c['author'][1], 'GIT_AUTHOR_DATE': c['date'],
               'GIT_COMMITTER_NAME': COMMITTER[0], 'GIT_COMMITTER_EMAIL': COMMITTER[1],
               'GIT_COMMITTER_DATE': (base + dt.timedelta(seconds=i)).isoformat()}
        parent = run(repo, '-c', f'user.name={COMMITTER[0]}', '-c', f'user.email={COMMITTER[1]}', 'commit-tree',
                     tree, '-p', parent, data=c['msg'].encode('utf-8'), env=env).strip()
        print(parent, c['date'][:10], c['msg'].split('\n')[0][:70])
    if not a.dry_run:
        run(repo, 'update-ref', 'refs/heads/main', parent)
        print('main ->', parent)


def readme(amended):
    return (
        '# Constitution of Brunei Darussalam\n\n'
        'The Constitution of 29 September 1959 as in force today: the Revised Edition 2022 (Laws of Brunei, '
        'Constitutional Matters I, B.L.R.O. 2/2022), which carries the amendments up to the Constitution of Brunei '
        'Darussalam (Amendment) Order, 2021 (S 22/2021, in force 4 September 2021)'
        + (', as amended by the Constitution of Brunei Darussalam (Amendment) Order, 2024 (S 42/2024, in force '
           '21 October 2024: Articles 2, 6, 7 and 8)' if amended else '') + '.\n\n'
        'One file per Article of the edition\'s Arrangement of Articles (`article-001.md`, `article-003a.md`, ...), '
        'with its Part heading, plus `preamble.md` (commencement, invocation and preamble), `schedule-1.md` to '
        '`schedule-3.md` and `confirmation.md`. Notes such as `[S 22/2021]` are the edition\'s own references to the '
        'amending instruments' + (' (`[S 42/2024]` marks the 2024 Order\'s changes)' if amended else '') +
        '; text marked `*` is footnoted in the edition.\n\n'
        'Official text from the Attorney General\'s Chambers (agc.gov.bn), retrieved 2026-12-10:\n\n'
        f'- Revised Edition 2022: <{ED_URL}>, sha256 `{SHA["const-2022-ed.pdf"]}`\n'
        + (f'- S 42/2024 (Gazette of 26 October 2024): <{S42_URL}>, sha256 `{SHA["s42-2024.pdf"]}`\n'
           if amended else '') +
        '\nRebuilt by `tools/constitution/append.py`.\n')


S42_DEPUTY_OLD = ('“Deputy Sultan” means the person appointed by His Majesty the Sultan and Yang Di-Pertuan under '
                  'section 17 of the Succession and Regency Proclamation, 1959;\n\n[S 22/2021]')
S42 = [
    ('article-002.md', S42_DEPUTY_OLD,
     '“Deputy Sultan” means —\n\n'
     '(a) the person appointed by His Majesty the Sultan and Yang Di-Pertuan under section 17 of the Succession and '
     'Regency Proclamation, 1959; or\n\n'
     '(b) during the Interim Period, the persons performing for and on behalf of His Majesty the Sultan and Yang '
     'Di-Pertuan under section 12 of the Succession and Regency Proclamation, 1959;\n\n[S 42/2024]'),
    ('article-002.md', ('“His Majesty” or “His Majesty the Sultan and Yang Di-Pertuan” means —',
                        'that Deputy in relation to that permitted or authorised act;\n\n[S 22/2021]'),
     '“His Majesty” or “His Majesty the Sultan and Yang Di-Pertuan” means a Sultan whose accession to the throne has '
     'been proclaimed whether or not he has been crowned as His Majesty the Sultan and Yang Di-Pertuan of Brunei '
     'Darussalam, irrespective of whether a declaration has been made and confirmed under section 12 of the '
     'Succession and Regency Proclamation, 1959 that he is, by reason of his incapacity to make decisions, incapable '
     'for the time being of performing the State functions;\n\n[S 42/2024]'),
    ('article-002.md', 'or otherwise conveys or purports to convey information;\n\n',
     'or otherwise conveys or purports to convey information;\n\n'
     '“Interim Period” means the period between the time of the confirmation under subsection (1) of section 12 of '
     'the Succession and Regency Proclamation, 1959 by the Council of Succession and the lawful Successor declared '
     'under subsection (2) of section 3 of the Succession and Regency Proclamation, 1959 that His Majesty the Sultan '
     'and Yang Di-Pertuan is incapable for the time being of performing the State functions and the time of the '
     'declaration under subsection (1) or (2A) of section 12 of the Succession and Regency Proclamation, 1959, '
     'whichever is the earlier, that His Majesty the Sultan and Yang Di-Pertuan has the capacity to make '
     'decisions;\n\n[S 42/2024]\n\n'),
    ('article-006.md', 'Save for His Majesty the Sultan and Yang Di-Pertuan, the lawful Successor declared under '
     'subsection (2) of section 3 of the Succession and Regency Proclamation, 1959, the Deputy Sultan and the Regent, '
     'any Member', 'Save for His Majesty the Sultan and Yang Di-Pertuan, any Member'),
    ('article-006.md', '[S 22/2021]\n\n(2) Minutes', '[S 22/2021]\n\n[S 42/2024]\n\n(2) Minutes'),
    ('article-007.md', ('(1) The Privy Council shall not be summoned except by the authority',
                        'by the senior male Regent.\n\n[S 22/2021]'),
     '(1) The Privy Council shall not be summoned except —\n\n'
     '(a) by the authority of His Majesty the Sultan and Yang Di-Pertuan; or\n\n'
     '(b) during the Interim Period, by the Deputy Sultan.\n\n'
     '(1A) For the avoidance of doubt, the Privy Council shall not be summoned by the Deputy Sultan appointed under '
     'section 17 of the Succession and Regency Proclamation, 1959.\n\n[S 42/2024]'),
    ('article-008.md', '(1) His Majesty the Sultan and Yang Di-Pertuan shall, so far as practicable, preside at '
     'meetings of the Privy Council.', '(1) His Majesty the Sultan and Yang Di-Pertuan shall preside at meetings of '
     'the Privy Council.\n\n[S 42/2024]'),
    ('article-008.md', ('(2) In the absence of His Majesty',
                        'referred to in paragraph (c) of Clause (2) of Article 5.\n\n[S 22/2021]'),
     '(2) In the event that His Majesty the Sultan and Yang Di-Pertuan is declared and confirmed to be, by reason of '
     'his incapacity to make decisions, incapable for the time being of performing the State functions under '
     'subsection (1) of section 12 of the Succession and Regency Proclamation, 1959, the person who shall preside '
     'shall be the Deputy Sultan defined as such during the Interim Period.\n\n[S 42/2024]'),
]
# Unchanged wording that a replacement repeats around the Order's own words:
KEPT = ['Save for His Majesty the Sultan and Yang Di-Pertuan, any Member', 'Minutes',
        'or otherwise conveys or purports to convey information;',
        'His Majesty the Sultan and Yang Di-Pertuan shall preside at meetings of the Privy Council.']


# ---------------------------------------------------------------------------------------------------------------
# Instruments the Constitution names (Art. 2 definitions and interpretation rule, Part II, Art. 83(3) orders)
#
#     python -X utf8 tools/constitution/append.py --named-instruments DIR
#
# DIR holds, for each key of NAMED, the PDF's text layer as <key>.txt (written with any PDF text extractor, page by
# page; e.g. `pdftotext <key>.pdf <key>.txt`). The PDFs are the official editions from agc.gov.bn (NAMED[*]['url'],
# sha256 below). Each becomes one file in the repository's layout for its kind (STRUCTURE.md: laws/cap-NNN-<name>/
# for Acts, laws/<name>-<year>/ for instruments with no chapter number): a short header naming the edition, its
# in-force day and source, then the publisher's text layer as found (no OCR by Lexifina; S 15/2006's text layer
# is the publisher's own OCR of the Gazette scan). The script checks that every non-empty line of the text layer
# is in the file, in order, and prints "N/N". Commit each instrument on its own, oldest first, author the
# instrument, author date noon Brunei time on the in-force day given here.
# ---------------------------------------------------------------------------------------------------------------
AGC = 'https://www.agc.gov.bn/wp-content/uploads/2026/07/'
NAMED = {
    'cap137': dict(title='Brunei Investment Agency Act (Chapter 137)', path='laws/cap-137-brunei-investment-agency/brunei-investment-agency-act.md',
                   url=AGC + 'CAP-137-2019-ED-BRUNEI-INVESTMENT-AGENCY-ACT.pdf', edition='Revised Edition 2019 (B.L.R.O. 1/2019)',
                   sha='131eeaa0760cbafb661d97c58f16e30eb375536bbc88ee0d039f0542e60485b7', day='2019-11-11',
                   basis='B.L.R.O. 1/2019 (S 34/2019), which brought this Revised Edition into the Laws, commences on the day it is made: made 2019-11-11',
                   basis_url=AGC + 'S-34-2019-LAW-REVISION-ORDER-NO.-1-OF-2019.pdf', later=''),
    'cap4': dict(title='Interpretation and General Clauses Act (Chapter 4)', path='laws/cap-004-interpretation-and-general-clauses/interpretation-and-general-clauses-act.md',
                 url=AGC + 'CAP-4-2022-ED-INTERPRETATION-AND-GENERAL-CLAUSES-ACT.pdf', edition='Revised Edition 2022 (B.L.R.O. 1/2022)',
                 sha='9341eb84e2befc6d5bf0e797e611dc30303917ac497466af21e6c988b5eaa4ef', day='2022-06-07',
                 basis='B.L.R.O. 1/2022 (S 9/2022), which brought this Revised Edition into the Laws, commences on the day it is made: made 2022-06-07',
                 basis_url=AGC + 'S-9-2022-LAW-REVISION-ORDER-NO.-1-OF-2022.pdf', later=''),
    'cap5': dict(title='Supreme Court Act (Chapter 5)', path='laws/cap-005-supreme-court/supreme-court-act.md',
                 url=AGC + 'CAP-5-2022-ED-SUPREME-COURT-ACT.pdf', edition='Revised Edition 2022 (B.L.R.O. 1/2022)',
                 sha='755dbab224f81c2ff803737223e77a308ccd3ac81b789c3a45fb3dedbab95a8a', day='2022-06-07',
                 basis='B.L.R.O. 1/2022 (S 9/2022), which brought this Revised Edition into the Laws, commences on the day it is made: made 2022-06-07',
                 basis_url=AGC + 'S-9-2022-LAW-REVISION-ORDER-NO.-1-OF-2022.pdf',
                 later='Supreme Court Act (Amendment) Order, 2023 (S 16/2023)'),
    'const2': dict(title='Succession and Regency Proclamation, 1959 (Constitutional Matters II)', path='laws/succession-and-regency-proclamation-1959/succession-and-regency-proclamation.md',
                   url=AGC + 'CONST.-II-2012-ED-SUCCESSION-AND-REGENCY-PROCLAMATION-1959.pdf', edition='Revised Edition 2022 (B.L.R.O. 2/2022)',
                   sha='c683b7f8c4e615aefa02476f2f689bce7eb319b1765b790ff6033b57cfb78ee9', day='2022-08-03',
                   basis='B.L.R.O. 2/2022 (S 11/2022), which brought this Revised Edition into the Laws, commences on the day it is made: made 2022-08-03',
                   basis_url=AGC + 'S-11-2022-LAW-REVISION-ORDER-NO.-2-OF-2022.pdf',
                   later='Succession and Regency (Amendment) Proclamation, 2024 (S 43/2024) and 2025 (S 24/2025)'),
    'cap77': dict(title='Religious Council and Kadis Courts Act (Chapter 77)', path='laws/cap-077-religious-council-and-kadis-courts/religious-council-and-kadis-courts-act.md',
                  url=AGC + 'CAP-77-2022-ED-RELIGIOUS-AND-KADIS-COURTS-ACT.pdf', edition='Revised Edition 2022 (B.L.R.O. 4/2022)',
                  sha='22cf87406f1a72ea4ed0a3343c61d4f3a4fbbee75675a2db256c26f99022afc9', day='2022-08-24',
                  basis='B.L.R.O. 4/2022 (S 14/2022), which brought this Revised Edition into the Laws, commences on the day it is made: made 2022-08-24',
                  basis_url=AGC + 'S-14-2022-LAW-REVISION-ORDER-NO.-4-OF-2022.pdf',
                  later='Religious Council and Kadis Courts Act (Amendment) Order, 2026 (S 2/2026)'),
    'cap184': dict(title='Syariah Courts Act (Chapter 184)', path='laws/cap-184-syariah-courts/syariah-courts-act.md',
                   url=AGC + 'CAP-184-2022-ED-SYARIAH-COURTS-ACT.pdf', edition='Revised Edition 2022 (B.L.R.O. 4/2022)',
                   sha='8a5b9f3382502c00c18909b94d83ad62934530486bec6ed8eef6271bd83bc584', day='2022-08-24',
                   basis='B.L.R.O. 4/2022 (S 14/2022), which brought this Revised Edition into the Laws, commences on the day it is made: made 2022-08-24',
                   basis_url=AGC + 'S-14-2022-LAW-REVISION-ORDER-NO.-4-OF-2022.pdf', later=''),
    's15': dict(title='Constitution of Brunei Darussalam (Suspension) Order, 2006 (S 15/2006)', path='laws/constitution-of-brunei-darussalam-suspension-order-2006/constitution-of-brunei-darussalam-suspension-order-2006.md',
                url=AGC + 'S-15-2006-E.pdf', edition='as published in the Gazette of 22 February 2006 (S 15/2006; made 21 February 2006 under Article 83(3))',
                sha='018296cb303bf1fade5138c17de80757220f0b77cc63a960f823e8d14f7b5354', day='2006-02-22',
                basis='no commencement clause; published in the Gazette 2006-02-22 (Interpretation and General Clauses Act, s. 16(1): subsidiary legislation comes into operation on the date of its publication)',
                basis_url=AGC + 'S-15-2006-E.pdf', later=''),
}


def named_instruments(src):
    root = Path(__file__).resolve().parents[2]
    for key, m in NAMED.items():
        raw = (Path(src) / (key + '.txt')).read_text(encoding='utf-8').replace('\r\n', '\n')
        lines = [ln.rstrip() for ln in raw.split('\n')]
        body = '\n'.join(lines).strip('\n')
        head = ['# ' + m['title'], '', 'Text: %s, in force from %s' % (m['edition'], m['day']),
                'Source: %s (Attorney General\'s Chambers, sha256 %s)' % (m['url'], m['sha']),
                'Text layer: the publisher\'s text layer, as found in the PDF (no OCR by Lexifina)']
        if m['later']:
            head.append('Not in this edition: %s' % m['later'])
        text = '\n'.join(head) + '\n\n' + body + '\n'
        want = [ln.strip() for ln in lines if ln.strip()]
        pos = ok = 0
        for ln in want:
            i = text.find(ln, pos)
            if i >= 0:
                ok += 1
                pos = i + len(ln)
        print('%s: %d/%d lines' % (key, ok, len(want)))
        if ok != len(want):
            sys.exit(1)
        out = root / m['path']
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding='utf-8', newline='\n')



# --- History: the Revised Edition 2004 --------------------------------------------------------------------------
# python -X utf8 tools/constitution/append.py --history-2004 REPO_DIR SRC_DIR [--date EPOCH]
#
# Adds two commits on top of main (append-only; nothing is checked out, nothing pushed):
# 1. the Constitution as in the Revised Edition 2004 (B.L.R.O. 5/2004, dated 29 September 2004), as amended up to
#    S 69/04. The Attorney General's Chambers' PDF of that edition is a scan with a rough text layer, so the files are
#    the 8 November 2008 reprint already held here (commit HIST_BASE) with the two 2006 amendments taken out, as
#    the edition shows them: S 14/06 (Article 3A(3): the Yang Di-Pertua Adat Istiadat no longer heads and presides
#    in the Adat Istiadat Council) and S 15/06 (its markers, and the reprint's notes on the 2006 Suspension Order in
#    Articles 6, 8A and 9). Check: every other word of each file is in the edition's text layer in order (page headers,
#    margin marks and the layer's OCR slips aside), and the 2004 wording of Article 3A(3) is there.
# 2. the current text again (main's constitution/ unchanged), so main ends on the text in force today.
HIST_BASE = '221aa362214dc12f512e56786f7d65019e121f99'
ED2004 = ('https://www.agc.gov.bn/wp-content/uploads/2026/07/CONST.-I-2004-ED-CONSTITUTION-OF-BRUNEI-DARUSSALAM.pdf',
          '1218d40d04cd51c02ffc0099bc06463d2aeda0906dffdd2a98ac86004f4ffbda')
OLD_3A = ('(3) The Yang Di-Pertua Adat Istiadat shall be the Head of the Adat Istiadat Council who shall preside in the '
          'Adat Istiadat Council and who shall hold office during His Majesty the Sultan and Yang Di-Pertuan’s pleasure.')


def edition_2004(files):
    """Return the 2004 text of the three files the 2006 amendments changed."""
    out = {}
    t = files['article-003a.md']
    new = '(3) The Yang Di-Pertua Adat Istiadat shall hold office during His Majesty the Sultan and Yang Di-Pertuan’s pleasure.'
    assert t.count(new) == 1 and t.count('\n[S 14/06]\n') == 1
    out['article-003a.md'] = t.replace(new, OLD_3A).replace('\n[S 14/06]\n', '\n')
    for name in ('article-006.md', 'article-008a.md', 'article-009.md'):
        t = files[name]
        n = t.count('; S 15/06]') + t.count('\n*As at the time of this Reprint')
        t = t.replace('; S 15/06]', ']')
        t = re.sub(r' ?\*Article 8A was not in operation at the date of this Reprint\.[^\n]*', '', t)
        t = re.sub(r'\n\*{1,2}As at the time of this Reprint,[^\n]*\n', '\n', t)
        t = re.sub(r'\n\*\*\*Clauses \(2\), \(4\) and \(5\) of Article 9 were not in operation[^\n]*\n?', '\n', t)
        t = re.sub(r'\*{1,3}(?=\()', '', t)
        assert n and 'Reprint' not in t and '*' not in t, name
        out[name] = re.sub(r'\n{3,}', '\n\n', t)
    return out


def history_2004(repo, src, date=None):
    pdfp = Path(src) / 'CONST.-I-2004-ED-CONSTITUTION-OF-BRUNEI-DARUSSALAM.pdf'
    if not pdfp.exists():
        pdfp.write_bytes(urllib.request.urlopen(urllib.request.Request(ED2004[0], headers={'User-Agent': 'Mozilla/5.0'}), timeout=120).read())
    assert hashlib.sha256(pdfp.read_bytes()).hexdigest() == ED2004[1], 'source changed'
    g = lambda *a, **k: subprocess.run(['git', '-C', repo, *a], check=True, capture_output=True, **k).stdout.decode('utf-8')
    names = [l for l in g('ls-tree', '--name-only', HIST_BASE, 'constitution/').split('\n') if l and not l.endswith('README.md')]
    files = {n.split('/')[1]: g('show', f'{HIST_BASE}:{n}') for n in names}
    files.update(edition_2004(files))
    # check against the edition's text layer
    layer = subprocess.run(['pdftotext', '-layout', str(pdfp), '-'], check=True, capture_output=True).stdout.decode('utf-8', 'replace')
    w = lambda s: re.findall(r'[a-z0-9]+', s.lower().replace('’', "'"))
    lw = w(re.sub(r'(\d+)[1l](0\d|8\d)\b', r'\1/\2', layer.replace('ofthe', 'of the')))
    import difflib
    tot = hit = 0
    for n, t in sorted(files.items()):
        body = re.sub(r'(?m)^(# .*|Part .*)$', '', t)
        fw = w(body)
        sm = difflib.SequenceMatcher(None, fw, lw, autojunk=False)
        found = sum(b.size for b in sm.get_matching_blocks())
        tot += len(fw); hit += found
    print(f'words of the 2004 files found in the edition text layer: {hit}/{tot}')
    assert ' '.join(w(OLD_3A)) in ' '.join(lw).replace('shall be the head', 'shall be the head')
    base = g('rev-parse', 'origin/main').strip()
    floor = int(g('log', '-1', '--format=%ct', base))
    now = max(int(date or dt.datetime.now(dt.timezone.utc).timestamp()), floor + 1)
    idx = str(Path(repo) / '.git' / 'hist-index')
    env = dict(os.environ, GIT_INDEX_FILE=idx)
    g('read-tree', base, env=env)
    g('rm', '--cached', '-r', '-q', 'constitution', env=env)
    g('update-index', '--add', '--cacheinfo', '100644,' + g('rev-parse', f'{base}:constitution/README.md').strip() + ',constitution/README.md', env=env)
    for n, t in files.items():
        oid = g('hash-object', '-w', '--stdin', input=t.encode('utf-8')).strip()
        g('update-index', '--add', '--cacheinfo', f'100644,{oid},constitution/{n}', env=env)
    tree = g('write-tree', env=env).strip()
    msg = ('Constitution: Revised Edition 2004 (B.L.R.O. 5/2004), as amended to S 69/04\n\n'
           'The Constitution of Brunei Darussalam as in the Revised Edition 2004 (Laws of Brunei, Constitutional\n'
           'Matters I), dated 29 September 2004: the 8 November 2008 reprint held here without the two 2006\n'
           'amendments, as the edition shows: Article 3A(3) in its 2004 wording (before S 14/06), and Articles 6, 8A\n'
           'and 9 without the S 15/06 markers and the reprint\'s notes on the Constitution of Brunei Darussalam (Suspension)\n'
           'Order, 2006. Checked word by word against the edition\'s official PDF (text layer).\n\n'
           'Law: Constitution of Brunei Darussalam, Revised Edition 2004 (B.L.R.O. 5/2004)\n'
           'Kind: constitution\nIn-force: 2004-09-29\n'
           'In-force-basis: the date the edition prints, "Revised Edition 2004 (29th September 2004)"\n'
           'Date-basis: edition\n'
           f'Source: {ED2004[0]}\nSource-sha256: {ED2004[1]}\n')
    env1 = dict(os.environ, GIT_AUTHOR_NAME='Constitution of Brunei Darussalam, Revised Edition 2004',
                GIT_AUTHOR_EMAIL='revised-edition-2004@agc.gov.bn.invalid', GIT_AUTHOR_DATE='2004-09-29T12:00:00+08:00',
                GIT_COMMITTER_NAME='Lexifina', GIT_COMMITTER_EMAIL='brunei-law@lexifina.com', GIT_COMMITTER_DATE=f'{now} +0000')
    c1 = g('commit-tree', tree, '-p', base, '-F', '-', input=msg.encode('utf-8'), env=env1).strip()
    os.remove(idx)
    g('read-tree', base, env=env)
    readme = g('show', f'{base}:constitution/README.md').rstrip('\n') + (
        '\n\nEarlier version added to the history: the Revised Edition 2004 (in force as printed on 29 September 2004), '
        f'from <{ED2004[0]}>, sha256 `{ED2004[1]}`; '
        'it is the 2008 reprint without the 2006 amendments (S 14/06, S 15/06). The 1959 original and the 1984 edition '
        'are not included: the 1959 Gazette text is not published online, and the 1984 edition prints no date.\n')
    oid = g('hash-object', '-w', '--stdin', input=readme.encode('utf-8')).strip()
    g('update-index', '--cacheinfo', f'100644,{oid},constitution/README.md', env=env)
    oid = g('hash-object', '-w', str(Path(__file__).resolve())).strip()
    g('update-index', '--cacheinfo', f'100644,{oid},tools/constitution/append.py', env=env)
    tree2 = g('write-tree', env=env).strip()
    os.remove(idx)
    msg2 = ('Constitution: current text again (as amended by S 42/2024)\n\n'
            'Restores the text in force today after the Revised Edition 2004 version added before it; the Articles\n'
            'are identical to the previous main. constitution/README.md notes the added version, and\n'
            'tools/constitution/append.py --history-2004 recreates both commits.\n\n'
            'Law: Constitution of Brunei Darussalam (Amendment) Order, 2024 (S 42/2024)\n'
            'Kind: constitution\nIn-force: 2024-10-21\n'
            'Source: https://www.agc.gov.bn//wp-content/uploads/2026/07/S-42-2024-CONSTITUTION-OF-BRUNEI-DARUSALAM-AMENDMENT-ORDER-2024.pdf\n')
    env2 = dict(env1, GIT_AUTHOR_NAME='Constitution of Brunei Darussalam (Amendment) Order, 2024',
                GIT_AUTHOR_EMAIL='s-42-2024@agc.gov.bn.invalid', GIT_AUTHOR_DATE='2024-10-21T12:00:00+08:00',
                GIT_COMMITTER_DATE=f'{now + 1} +0000')
    c2 = g('commit-tree', tree2, '-p', c1, '-F', '-', input=msg2.encode('utf-8'), env=env2).strip()
    g('update-ref', 'refs/heads/hist2004', c2)
    print(c1, c2)


if __name__ == '__main__' and '--history-2004' in sys.argv:
    i = sys.argv.index('--history-2004')
    history_2004(sys.argv[i + 1], sys.argv[i + 2], sys.argv[sys.argv.index('--date') + 1] if '--date' in sys.argv else None)
    sys.exit(0)


if __name__ == '__main__' and '--named-instruments' in sys.argv:
    named_instruments(sys.argv[sys.argv.index('--named-instruments') + 1])
elif __name__ == '__main__':
    main()
