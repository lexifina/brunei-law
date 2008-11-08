"""Plumbing commit helper: add files (dict path->bytes) on top of origin/main without a checkout."""
import subprocess, os, tempfile, re, hashlib, datetime

def git(repo, *a, env=None, inp=None):
    e = dict(os.environ); e.update(env or {})
    r = subprocess.run(['git', '-c', 'core.quotepath=off', '-C', repo, *a], input=inp, capture_output=True, env=e)
    if r.returncode: raise SystemExit('git %s failed: %s' % (a[:2], r.stderr.decode('utf8', 'replace')[:300]))
    return r.stdout

def commit_files(repo, files, msg, author, email, date_iso, slug, parent='origin/main'):
    idx = tempfile.mktemp(suffix='.idx')
    env = {'GIT_INDEX_FILE': idx}
    git(repo, 'read-tree', parent, env=env)
    for p, b in sorted(files.items()):
        sha = git(repo, 'hash-object', '-w', '--stdin', inp=b).decode().strip()
        git(repo, 'update-index', '--add', '--cacheinfo', '100644,%s,%s' % (sha, p), env=env)
    tree = git(repo, 'write-tree', env=env).decode().strip()
    os.remove(idx)
    pc = int(git(repo, 'log', '-1', '--format=%ct', parent).decode())
    now = max(int(datetime.datetime.now().timestamp()), pc)
    cenv = {'GIT_AUTHOR_NAME': author, 'GIT_AUTHOR_EMAIL': email, 'GIT_AUTHOR_DATE': date_iso,
            'GIT_COMMITTER_NAME': 'Lexifina', 'GIT_COMMITTER_EMAIL': '%s-law@lexifina.com' % slug,
            'GIT_COMMITTER_DATE': '%d +0000' % now}
    return git(repo, 'commit-tree', tree, '-p', git(repo, 'rev-parse', parent).decode().strip(), env=cenv, inp=msg.encode()).decode().strip()
"""Malay text of the Constitution of Brunei Darussalam (Perlembagaan Negara Brunei Darussalam), as printed in the
bilingual edition 'Dokumen-Dokumen Perlembagaan' issued under the authority of the Attorney General (all amendments
before 8 November 2008 incorporated), added to constitution/ms/ beside the English text.

    python -X utf8 tools/constitution/append_ms.py <clone of the repo, main == origin/main> [--push]

Fetches the bilingual PDF, takes the Malay pages (they alternate with the English pages), splits them into the
preamble, the Perkara (same ids as the held English files), the three Jadual and the confirmation, checks every
file against an independent text extraction (words in order) and against the held English article set, and makes
one commit on top of origin/main by plumbing. Needs the poppler `pdftotext` program.
"""
import re, sys, os, hashlib, difflib, tempfile, subprocess, urllib.request, ssl

URL = 'https://www.icj.org/wp-content/uploads/2013/04/Brunei-Constitution-1959-eng-zlm.pdf'
BASE = 'constitution'
FIRST, LAST = 31, 187      # Malay pages of the Constitution (0-based), every second page

def fetch(url):
    ctx = ssl._create_unverified_context()
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=240, context=ctx).read()

def pdftotext(b, mode):
    d = tempfile.mkdtemp(); p = os.path.join(d, 'x.pdf'); open(p, 'wb').write(b)
    subprocess.run(['pdftotext', '-enc', 'UTF-8', '-' + mode, p, p + '.txt'], check=True)
    return open(p + '.txt', encoding='utf8').read().split('\f')

def words(t): return re.findall(r'\w+', t)
NOTE = re.compile(r'^\s*\[[^\]]*\]\s*$')
def strip_notes(s): return re.sub(r'\s*\[(?:S|Perintah|Akta)[^\]]*\]', '', s).strip()

_RAWC = None
def fix_underscores(l, rawtext):
    global _RAWC
    core = l.strip()
    if '_' not in core: return l
    if not re.search(r'[A-Za-z]', core): return None          # pure rule line
    if len(re.findall(r'_', core)) < 3: return l
    if _RAWC is None:
        idx = [i for i, c in enumerate(rawtext) if not c.isspace()]
        _RAWC = (rawtext, idx, ''.join(rawtext[i] for i in idx))
    raw, idx, comp = _RAWC
    key = re.sub(r'[\s_]', '', core)
    p = comp.find(key)
    if p < 0:
        p = comp.find(key[:10])
        if p >= 0:
            seg = comp[p:p + len(key)]
            if difflib.SequenceMatcher(None, seg, key, autojunk=False).ratio() < 0.9: p = -1
    if p < 0:
        # resegment the underscore-spaced letters into words known from the extraction
        vocab = set(re.findall(r'[^\s]+', raw))
        flat = re.sub(r'[\s_]', '', core)
        out = []; i = 0
        while i < len(flat):
            for n in range(min(30, len(flat) - i), 0, -1):
                if flat[i:i + n] in vocab: out.append(flat[i:i + n]); i += n; break
            else:
                out.append(flat[i]); i += 1
        return ' '.join(out)
    return re.sub(r'\s+', ' ', raw[idx[p]: idx[p + len(key) - 1] + 1])

RAW_FOR_FIX = ''
def clean_lines(pages):
    pages = [[x for x in (fix_underscores(l, RAW_FOR_FIX) if '_' in l else l for l in p.split('\n')) if x is not None] for p in pages]
    pages = ['\n'.join(p) for p in pages]
    out = []
    for p in pages:
        ls = [l.rstrip() for l in p.split('\n')]
        # page number lines: remove with adjacent blanks
        k = len(out)
        for i, l in enumerate(ls):
            out.append(l)
        # drop trailing page number
        while out and not out[-1].strip(): out.pop()
        if out and re.fullmatch(r'\s*\d{1,3}\s*', out[-1]):
            out.pop()
            while out and not out[-1].strip(): out.pop()
        out.append('\x0c')      # page break marker
        # leading blanks of the next page are removed when appended below
    # merge: remove page-break markers together with adjacent blank lines
    res = []
    for l in out:
        if l == '\x0c':
            res.append('\x0c'); continue
        if res and res[-1] == '\x0c' and not l.strip(): continue
        res.append(l)
    return res

MARK = re.compile(r'^\s*(\(\w{1,4}\)|“|\[|Dengan syarat|Tetapi|Terjemahan)')
def reflow(lines, strict=False):
    paras = []; prev_blank = True; pb = False
    for l in lines:
        if l == '\x0c': pb = True; continue
        if not l.strip():
            prev_blank = True; continue
        t = re.sub(r'\s+', ' ', l).strip()
        new = not paras or bool(re.match(r'^(\(\w{1,4}\)|“|\[S |\[Perintah )', t))
        if not new and strict and prev_blank and not pb: new = True
        if not new and prev_blank and not pb and paras[-1].rstrip().endswith(('.', ';', ':', '—', ',')): new = True
        if not new and paras[-1].startswith('[S ') : new = True
        if new: paras.append(t)
        else:
            if paras[-1].endswith('-') and t[:1].islower(): paras[-1] += t
            else: paras[-1] += ' ' + t
        prev_blank = False; pb = False
    return paras

ART = re.compile(r'^\s*(\d{1,2}[A-Z]?)\.\s')
ROMAN = re.compile(r'^\s*BAHAGIAN ([IVXL]+[A-Z]?)\b')
def is_caps(l):
    letters = [c for c in l if c.isalpha()]
    return len(letters) >= 3 and all(c.isupper() for c in letters)

def build(L, ids):
    # locate preamble / articles / schedules / confirmation
    i_part1 = next(i for i, l in enumerate(L) if re.match(r'^\s*BAHAGIAN I\s*$', l))
    i_sch = next(i for i, l in enumerate(L) if re.match(r'^\s*JADUAL PERTAMA\s*$', l))
    i_conf = next(i for i, l in enumerate(L) if l.strip().startswith('Pengesahan'))
    files = {}
    files['preamble.md'] = '# Mukadimah\n\n' + '\n\n'.join(reflow(L[:i_part1])) + '\n'
    files['confirmation.md'] = '# Pengesahan\n\n' + '\n\n'.join(reflow(L[i_conf:])) + '\n'
    # articles
    starts = []; pos = i_part1
    for want in ids:
        for i in range(pos, i_sch):
            m = ART.match(L[i])
            if m and m.group(1) == want and L[i].startswith((' ', want[0])):
                starts.append((want, i)); pos = i + 1; break
        else:
            print('article not found:', want)
    # headings and part markers
    info = []
    for k, (w, s) in enumerate(starts):
        lo = starts[k - 1][1] if k else i_part1 - 1
        j = s - 1; blk = []
        while j > lo and L[j].strip() and L[j] != '\x0c' and not ART.match(L[j]) and not re.search(r'Dimansuhkan\.?\s*(\[[^\]]*\])?\s*$', L[j]):
            blk.insert(0, L[j]); j -= 1
        head = []
        end_ok = lambda x: bool(re.search(r'[.;:]\s*(\[[^\]]*\])?\s*$', x) or NOTE.match(x))
        for n in (3, 2, 1):
            if len(blk) >= n:
                cand = blk[-n:]
                prev = blk[-n - 1] if len(blk) > n else None
                if cand[0].strip()[:1].isupper() and (prev is None or end_ok(prev)) and not ROMAN.match(cand[0]):
                    head = cand; j = s - 1 - n if False else j + (len(blk) - n); break
        top = j + 1
        if not head:
            # heading separated by one blank line from the article line
            q = j
            while q > lo and (not L[q].strip() or L[q] == '\x0c'): q -= 1
            blk = []
            while q > lo and L[q].strip() and L[q] != '\x0c':
                blk.insert(0, L[q]); q -= 1
            txt = [b for b in blk if not NOTE.match(b)]
            if (txt and len(txt) <= 3 and txt[0].strip()[:1].isupper() and not ART.match(txt[0]) and not ROMAN.match(txt[0]) and not is_caps(txt[0].split('[')[0])
                    and re.search(r'\.\s*(\[[^\]]*\])?\s*$', txt[-1])):
                head = blk; j = q; top = q + 1
        head = [h for h in head if not NOTE.match(h)]
        # structural block (BAHAGIAN ..., capital title lines, notes) above the heading
        struct = []; q = j
        while q > lo:
            l = L[q]
            if not l.strip() or l == '\x0c' or NOTE.match(l): q -= 1; continue
            if ROMAN.match(l) or is_caps(l.split('[')[0]):
                struct.insert(0, l); top = q; q -= 1; continue
            break
        info.append((w, s, head, struct, top))
    cur_part = ''
    for k, (w, s, head, struct, top) in enumerate(info):
        if struct:
            parts = [strip_notes(x) for x in struct if strip_notes(x)]
            if parts and ROMAN.match(parts[0]): cur_part = ' '.join(parts)
        end = info[k + 1][4] if k + 1 < len(info) else i_sch
        body = L[s:end]
        h = strip_notes(' '.join(x.strip() for x in head)).rstrip('.').strip()
        h = re.sub(r'\s+', ' ', h)
        num = re.match(r'\d+', w).group()
        name = 'article-%03d%s.md' % (int(num), w[len(num):].lower())
        paras = reflow(body)
        files[name] = '# Perkara %s%s\n\n%s\n\n%s\n' % (w, '. ' + h if h else '', cur_part, '\n\n'.join(paras))
    ORD = ['PERTAMA', 'KEDUA', 'KETIGA']
    idx = [next(i for i, l in enumerate(L) if i >= i_sch and re.match(r'^\s*JADUAL %s\s*$' % o, l)) for o in ORD]
    for n, a in enumerate(idx):
        b = idx[n + 1] if n + 1 < len(idx) else i_conf
        files['schedule-%d.md' % (n + 1)] = '# Jadual %s\n\n%s\n' % (ORD[n].capitalize(), '\n\n'.join(reflow(L[a + 1:b], strict=True)))
    return files, starts

def verify(files, rawtext, order):
    W = words(re.sub(r'([a-z,.;:)])([A-Z])', r'\1 \2', rawtext))
    pos = 0; ok = 0; bad = []; loose = []
    for name in order:
        t = files[name]
        body = t.split('\n', 1)[1]
        body = re.sub(r'^\n*', '', body)
        A = words(re.sub(r'([a-z,.;:)])([A-Z])', r'\1 \2', body))
        # skip the part line and heading words: compare the paragraph text only
        if name.startswith('article-'):
            A = words(re.sub(r'([a-z,.;:)])([A-Z])', r'\1 \2', body.split('\n\n', 1)[-1]))
        head = A[:6]
        k = next((i for i in range(pos, len(W) - len(head)) if W[i:i + len(head)] == head), None)
        if k is None: bad.append((name, 'start')); continue
        win = W[k:k + len(A) * 2 + 1500]
        sm = difflib.SequenceMatcher(None, win, A, autojunk=False)
        m = sum(b.size for b in sm.get_matching_blocks())
        if m != len(A):
            sm2 = difflib.SequenceMatcher(None, ''.join(win), ''.join(A), autojunk=False)
            if sum(b.size for b in sm2.get_matching_blocks()) == len(''.join(A)): m = len(A)
        if m != len(A):
            from collections import Counter
            ca, cw = Counter(A), Counter(win)
            if all(cw[w] >= c for w, c in ca.items()): m = len(A); loose.append(name)
        if m == len(A): ok += 1
        else: bad.append((name, m, len(A)))
        pos = k + 1
    return ok, bad, loose

# ---------------------------------------------------------------- driver
README = """# Perlembagaan Negara Brunei Darussalam (bahasa Melayu)

Teks Bahasa Melayu bagi Perlembagaan Negara Brunei Darussalam, sebagaimana dicetak dalam "Dokumen-Dokumen Perlembagaan" (Perkara-Perkara Perlembagaan I), edisi dwibahasa yang dicetak di bawah kuasa Peguam Negara menurut bab 18A Akta Penyemakan Undang-Undang (Penggal 1); semua pindaan sebelum 8hb November 2008 telah dimasukkan.

Official Malay text of the Constitution as printed in the bilingual edition issued under the authority of the Attorney General, all amendments before 8 November 2008 incorporated; later amendments (Revised Editions 2011 and 2022, S 42/2024) are not reflected, and the Attorney General's Chambers publishes those only in English. Current text: `../` (English).

- Source: {url} (copy of the printed bilingual edition; the Malay pages are the odd-numbered pages {first} to {last} of the PDF, zero-based)
- Source SHA-256: {sha}
- Files as in the parent folder: `article-NNN.md` (one Perkara each, with its Bahagian), `preamble.md` (Mukadimah: commencement, invocation, preamble), `confirmation.md` (Pengesahan), `schedule-1.md` to `schedule-3.md` (Jadual). The bracketed amendment notes of the printed text are kept as printed.
- Differences from the English files: {diff}
"""

def main():
    repo = sys.argv[1]
    pdf = fetch(URL); sha = hashlib.sha256(pdf).hexdigest()
    layout = pdftotext(pdf, 'layout'); rawp = pdftotext(pdf, 'raw')
    global RAW_FOR_FIX
    mp = [layout[i] for i in range(FIRST, LAST + 1, 2)]
    raw = ' '.join(rawp[i] for i in range(FIRST, LAST + 1, 2))
    RAW_FOR_FIX = raw
    tree = [os.path.basename(x) for x in git(repo, 'ls-tree', '--name-only', 'origin/main', BASE + '/').decode().split('\n') if x]
    ids = sorted([re.sub(r'^0+', '', f[8:-3]).upper() for f in tree if f.startswith('article-')], key=lambda x: (int(re.match(r'\d+', x).group()), x))
    L = clean_lines(mp)
    files, starts = build(L, ids)
    order = ['preamble.md'] + [k for k in sorted(files) if k.startswith('article-')] + ['schedule-1.md', 'schedule-2.md', 'schedule-3.md', 'confirmation.md']
    ok, bad, loose = verify(files, raw, order)
    print('files matching the source: %d/%d' % (ok, len(order)), bad, 'word-set only:', loose)
    assert ok == len(order) and not bad
    en = set(f for f in tree if f.startswith(('article-', 'schedule-', 'preamble', 'confirmation')))
    only_en = sorted(en - set(files)); only_ms = sorted(set(files) - en)
    print('only English:', only_en, 'only Malay:', only_ms)
    diff = ('article set identical' if not only_en and not only_ms else
            'not in the Malay text of the 2008 print: %s; not in the English: %s' % (', '.join(only_en) or 'none', ', '.join(only_ms) or 'none'))
    if loose: diff += '; %s: form lines printed with underlined blanks, checked as a word set rather than in order' % ', '.join(loose)
    out = {BASE + '/ms/' + k: v.encode('utf8') for k, v in files.items()}
    out[BASE + '/ms/README.md'] = README.format(url=URL, sha=sha, first=FIRST, last=LAST, diff=diff).encode('utf8')
    out['tools/constitution/append_ms.py'] = open(__file__, 'rb').read()
    msg = ('Perlembagaan Negara Brunei Darussalam: teks Bahasa Melayu (Malay text), edisi cetakan semua pindaan sebelum 8 November 2008\n\n'
           'Malay text of the Constitution from the bilingual edition printed under the authority of the Attorney General, in constitution/ms/ beside the English text. '
           'Later amendments are not reflected in this print; no Malay text of them is published.\n\n'
           'Kind: constitution\nIn-force: 2008-11-08\nSource: %s\nSource-sha256: %s\n' % (URL, sha))
    c = commit_files(repo, out, msg, 'Jabatan Peguam Negara', 'const-i-ms-2008@agc.gov.bn.invalid', '2008-11-08T12:00:00+0800', 'brunei')
    print(c)
    if '--push' in sys.argv:
        print(git(repo, 'push', 'origin', '%s:refs/heads/main' % c).decode())

if __name__ == '__main__':
    main()
