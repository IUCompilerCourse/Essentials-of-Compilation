#!/usr/bin/env python3
"""Check the listings of book.tex that show compiler output against the
current compilers.

Each such listing is directly preceded by a line (or one per edition)

  % listing: EDITION COMPILER ARCH PROGRAM PASS OPTION ...

which is split into words like a shell command. EDITION is racket
(course-compiler) or python (python-compiler), COMPILER a compiler of its
run-tests (var, reg_int, cond, ... or var, reg, cond, ...), ARCH x86, riscv
or arm, and PASS the pass whose output is shown. PROGRAM is a .rkt or .py
file of the compiler checkout, such as tests/var_test_28.rkt, or the text of
a program, such as '(+ 52 (- 10))', in which \\n is a newline. The options
are those of run-tests (-o, --small-register-set, --no-move-biasing,
--spill-costs=tie|evict), --registers=R,... (a small register set of these
registers, Python only) and --input=N,... (the input of a program given by
its text), followed by these, applied in order:

  --function=F      the definition of the function F
  --blocks=L1,...   the blocks with these labels, in this order
  --lines=A[-B]     lines A to B (counting from 1)
  --drop=REGEX      without the lines whose text matches REGEX
  --layout[=WIDTH]  Racket S-expressions laid out in WIDTH columns (62)
  --dedent=N        each line moved N spaces left
  --indent=N        each line moved N spaces right
  --reindent=N      each line but labels indented by N spaces, tabs
                    after the indentation replaced by spaces (assembly)
  --unparen         Python statements without the parentheses that
                    Python does not need
  --rename=A:B,...  each name A (such as a register %rax) replaced by B,
                    for a listing written once for all architectures
  --tokens          the listing was laid out by hand: compare it up to
                    whitespace (and Python line continuations)

The listing must equal the result up to trailing whitespace, leading and
trailing blank lines, and runs of blank lines. With --update, the stale
listings are replaced, except those laid out by hand.
"""
import argparse, ast, difflib, os, re, shlex, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor

BOOK_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(BOOK_DIR, 'scripts')
ANNOTATION = re.compile(r'^\s*% listing: (.*)$')
COMPILER_OPTIONS = ('-o', '--small-register-set', '--no-move-biasing',
                    '--spill-costs=', '--registers=', '--input=')


class Listing:
    def __init__(self, line, spec, body):
        # line: the index of the line \begin{lstlisting}
        self.line, self.spec, self.body = line, spec, body
        edition, compiler, arch, program, self.pass_name, *options = shlex.split(spec)
        self.options = [o for o in options if not o.startswith(COMPILER_OPTIONS)]
        self.job = (edition, compiler, arch, program,
                    tuple(o for o in options if o.startswith(COMPILER_OPTIONS)))


def read_listings(lines):
    """The annotated listings. A listing that both editions share may have
    an annotation for each."""
    listings = []
    for i, l in enumerate(lines):
        m = ANNOTATION.match(l)
        if not m:
            continue
        b = i + 1
        while ANNOTATION.match(lines[b]):
            b += 1
        if not lines[b].lstrip().startswith('\\begin{lstlisting}'):
            sys.exit('book.tex:%d: no lstlisting after the annotation' % (i + 1))
        e = b + 1
        while not lines[e].lstrip().startswith('\\end{lstlisting}'):
            e += 1
        listings.append(Listing(b, m.group(1), lines[b + 1:e]))
    return listings


# Running the compilers

def run_jobs(edition, jobs, directory, workers):
    """{job: {pass: output}} of the jobs of one edition, in `workers`
    processes of the helper."""
    if edition == 'racket':
        subprocess.run(['raco', 'make', 'x86.rkt', 'riscv.rkt', 'arm.rkt'],
                       cwd=directory, check=True, timeout=600)
        command = ['racket', os.path.join(SCRIPTS, 'racket-passes.rkt')]
    else:
        command = [sys.executable, os.path.join(SCRIPTS, 'python-passes.py')]

    tmp = tempfile.mkdtemp()

    def program(k, text, options):
        """The file of a program given by its file name or by its text (and
        then its input, of --input=N,..., in a file next to it)."""
        if text.endswith(('.rkt', '.py')):
            return text
        root = os.path.join(tmp, 'program%d' % k)
        with open(root + '.in', 'w') as f:
            f.write(''.join(o[8:].replace(',', '\n') + '\n'
                            for o in options if o.startswith('--input=')))
        with open(root + ('.rkt' if edition == 'racket' else '.py'), 'w') as f:
            f.write(text.replace('\\n', '\n') + '\n')
        return f.name

    stdin = {j: ' '.join([j[1], j[2], program(k, j[3], j[4])]
                         + [o for o in j[4] if not o.startswith('--input=')]) + '\n'
             for k, j in enumerate(jobs)}

    def run(chunk):
        out = subprocess.run(command, cwd=directory, input=''.join(stdin[j] for j in chunk),
                             text=True, capture_output=True, timeout=1800)
        results = out.stdout.split('==== job\n')[1:]
        if len(results) != len(chunk):
            sys.exit('%s failed:\n%s' % (' '.join(command), out.stderr))
        return [dict(('error', h[6:]) if h.startswith('error ') else (h, text)
                     for h, text in re.findall(r'^==== (.*)\n((?:(?!==== ).*\n)*)', r, re.M))
                for r in results]

    chunks = [jobs[k::workers] for k in range(workers) if jobs[k::workers]]
    with ThreadPoolExecutor(len(chunks)) as pool:
        results = {j: r for c, rs in zip(chunks, pool.map(run, chunks))
                   for j, r in zip(c, rs)}
    shutil.rmtree(tmp)
    return results


# Selecting the part shown and laying it out

def tokenize(s):
    return re.findall(r'[()\[\]]|[^\s()\[\]]+', s)


def parse_sexps(text):
    """The S-expressions of text: an atom is a str, a list is a pair of its
    opening bracket and its elements."""
    stack = [('', [])]
    for t in tokenize(text):
        if t in '([':
            stack.append((t, []))
        elif t in ')]':
            o, kids = stack.pop()
            stack[-1][1].append((o, kids))
        else:
            stack[-1][1].append(t)
    return stack[0][1]


CLOSE = {'(': ')', '[': ']'}


def flat(e):
    return e if isinstance(e, str) else e[0] + ' '.join(map(flat, e[1])) + CLOSE[e[0]]


def head(e):
    return e[1][0] if not isinstance(e, str) and e[1] and isinstance(e[1][0], str) else None


def lay(e, col, width):
    """e laid out from column col (the first line is not indented): flat if
    it fits, except define, lambda:, let and begin, which always break."""
    if isinstance(e, str) or (head(e) not in ('define', 'lambda:', 'let', 'begin')
                              and col + len(flat(e)) <= width):
        return flat(e)
    o, kids = e
    c = CLOSE[o]
    h = head(e)
    ind = '\n' + ' ' * (col + 2)
    if h in ('define', 'lambda:'):
        return lay_header(e, col, width) + ind + lay(kids[-1], col + 2, width) + c
    if h == 'let':
        bo, [(po, [x, rhs])] = kids[1]
        pre = o + 'let ' + bo + po + x + ' '
        return (pre + lay(rhs, col + len(pre), width) + CLOSE[po] + CLOSE[bo]
                + ind + lay(kids[2], col + 2, width) + c)
    if h == 'begin':
        return o + 'begin' + ''.join(ind + lay(k, col + 2, width) for k in kids[1:]) + c
    # (op a1 a2 ...): a1 after op, the others aligned under a1
    op = lay(kids[0], col + 1, width)
    if '\n' in op:
        return o + op + ''.join('\n' + ' ' * (col + 1) + lay(k, col + 1, width)
                                for k in kids[1:]) + c
    if len(kids) == 1:
        return o + op + c
    a = col + 2 + len(op)
    return (o + op + ' ' + lay(kids[1], a, width)
            + ''.join('\n' + ' ' * a + lay(k, a, width) for k in kids[2:]) + c)


def lay_header(e, col, width):
    """The header of a define or lambda: (all but the body): flat if it
    fits, otherwise one parameter per line and the result type on a line of
    its own."""
    o, kids = e
    hdr = o + ' '.join(flat(k) for k in kids[:-1])
    if col + len(hdr) <= width:
        return hdr
    sig = kids[1]
    if kids[0] == 'define':
        so, (f, *ps) = sig
        pre = o + 'define ' + so + f + ' '
    else:
        so, ps = sig
        pre = o + 'lambda: ' + so
    params = ('\n' + ' ' * (col + len(pre))).join(flat(p) for p in ps) + CLOSE[so]
    rest = ' '.join(flat(k) for k in kids[2:-1])
    return pre + params + ('\n' + ' ' * (col + 3) + rest if rest else '')


NAME = re.compile(r'%\w+|[A-Za-z_]\w*(?:\.\w+)+')


def unparen(line):
    """A Python statement with only the parentheses that Python needs; the
    printer puts them around every operation. The names that are not
    Python names (tmp.0, %rax) are replaced while ast works on the line."""
    names = []

    def hide(m):
        names.append(m.group())
        return '_name%d_' % (len(names) - 1)
    code = NAME.sub(hide, line.strip())
    for suffix in ('', ' pass'):
        try:
            tree = ast.parse(code + suffix)
        except SyntaxError:
            continue
        code = ast.unparse(tree).split('\n')[0]
        return (line[:len(line) - len(line.lstrip())]
                + re.sub(r'_name(\d+)_', lambda m: names[int(m.group(1))], code))
    return line


def select(text, options):
    """The part of text that the options select, laid out as they say."""
    lines = text.rstrip('\n').split('\n')
    for o in options:
        name, _, arg = o.partition('=')
        if name == '--layout':
            sexps = [t for t in parse_sexps('\n'.join(lines))
                     if t not in ('program:', 'functions:')]
            lines = '\n\n'.join(lay(t, 0, int(arg or 62)) for t in sexps).split('\n')
        elif name == '--function':
            # (define (F ...) up to a line ")", or def F(...) up to the next def
            f = re.escape(arg)
            start = next(i for i, l in enumerate(lines)
                         if re.match(r'(\(define \(%s[ )]|\s*def %s\()' % (f, f), l))
            if lines[start].startswith('('):
                end = lines.index(')', start) + 1
            else:
                indent = re.match(r'\s*', lines[start]).group()
                end = next((i for i in range(start + 1, len(lines))
                            if re.match(indent + 'def ', lines[i])), len(lines))
            lines = lines[start:end]
        elif name == '--blocks':
            # A block is its label and the lines up to the next label,
            # except the directives (.globl, .align) that precede that label.
            blocks, block = {}, []
            for l in lines:
                m = re.match(r'(\S+):$', l)
                if m:
                    k = len(block)
                    while k and block[k - 1].strip().startswith('.'):
                        k -= 1
                    block[k:], block = [], block[k:]
                    blocks[m.group(1)] = block
                block.append(l)
            lines = [l for b in arg.split(',') for l in blocks[b]]
        elif name == '--lines':
            a, _, b = arg.partition('-')
            lines = lines[int(a) - 1:int(b or a)]
        elif name == '--drop':
            lines = [l for l in lines if not re.search(arg, l.strip())]
        elif name == '--dedent':
            n = int(arg)
            lines = [l[n:] if l[:n].strip() == '' else l for l in lines]
        elif name == '--indent':
            lines = [' ' * int(arg) + l if l else l for l in lines]
        elif name == '--reindent':
            lines = [l.strip() if l.endswith(':') or not l.strip()
                     else ' ' * int(arg) + l.strip().replace('\t', ' ') for l in lines]
        elif name == '--unparen':
            lines = [unparen(l) for l in lines]
        elif name == '--rename':
            for pair in arg.split(','):
                a, _, b = pair.partition(':')
                pat = re.compile(re.escape(a) + r'(?!\w)')
                lines = [pat.sub(lambda m: b, l) for l in lines]
        elif name != '--tokens':
            raise ValueError('unknown option ' + o)
    return normalize(lines)


def normalize(lines):
    """Without trailing whitespace, leading and trailing blank lines, and
    blank lines that follow a blank line."""
    lines = [l.rstrip() for l in lines]
    lines = [l for i, l in enumerate(lines) if l or (i > 0 and lines[i - 1])]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def squash(lines):
    """The text of lines without whitespace and Python line continuations."""
    return ''.join(''.join(l.rstrip('\\') for l in lines).split())


def expected(listing, outputs):
    out = outputs[listing.job]
    if 'error' in out:
        return None, 'error: ' + out['error']
    if listing.pass_name not in out:
        return None, 'no pass %s (passes: %s)' % (listing.pass_name, ', '.join(out))
    try:
        return select(out[listing.pass_name], listing.options), None
    except (ValueError, KeyError, StopIteration, IndexError) as e:
        return None, 'cannot select %s: %r' % (' '.join(listing.options), e)


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--update', action='store_true',
                   help='replace the stale listings in book.tex')
    p.add_argument('--only', metavar='PATTERN',
                   help='check only the listings whose annotation matches PATTERN')
    parent = os.path.dirname(BOOK_DIR)
    p.add_argument('--racket-compiler', metavar='DIR',
                   default=os.environ.get('RACKET_COMPILER',
                                          os.path.join(parent, 'course-compiler')),
                   help='course-compiler checkout, next to public-student-support-code')
    p.add_argument('--python-compiler', metavar='DIR',
                   default=os.environ.get('PYTHON_COMPILER',
                                          os.path.join(parent, 'python-compiler')),
                   help='python-compiler checkout, next to python-student-support-code')
    p.add_argument('--book', default=os.path.join(BOOK_DIR, 'book.tex'))
    args = p.parse_args()

    lines = open(args.book).read().split('\n')
    listings = [l for l in read_listings(lines)
                if not args.only or re.search(args.only, l.spec)]
    workers = max(1, (os.cpu_count() or 2) // 2)
    directories = {'racket': args.racket_compiler, 'python': args.python_compiler}
    outputs = {}
    for edition, directory in directories.items():
        jobs = sorted({l.job for l in listings if l.job[0] == edition})
        if jobs:
            outputs.update(run_jobs(edition, jobs, directory, workers))

    stale = []
    for l in listings:
        want, error = expected(l, outputs)
        have = normalize(l.body)
        if want == have or (want and '--tokens' in l.options and squash(want) == squash(have)):
            continue
        stale.append((l, want))
        print('book.tex:%d: %% listing: %s' % (l.line + 1, l.spec))
        if error:
            print('  ' + error)
            continue
        sys.stdout.writelines(difflib.unified_diff(
            [x + '\n' for x in have], [x + '\n' for x in want], 'book', 'compiler'))
    print('%d listings, %d stale' % (len(listings), len(stale)))
    if args.update:
        # A listing laid out by hand (--tokens) is left for a person to update.
        update = {l.line: (l, want) for l, want in stale
                  if want and '--tokens' not in l.options}
        for i in sorted(update, reverse=True):
            l, want = update[i]
            lines[i + 1:i + 1 + len(l.body)] = want
        open(args.book, 'w').write('\n'.join(lines))
    sys.exit(1 if stale else 0)


if __name__ == '__main__':
    main()
