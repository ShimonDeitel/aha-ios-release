"""Tests of brain.orb. python3 tests/brain.py [part of a name...]; ORBIT=path picks the compiler.
The puzzles are made here, so they are none of those it has learned from. For each of them we know the rule, and the brain does not."""
import json, random, re
from tools import *
root = os.path.dirname(here); source = open(f'{root}/brain.orb').read(); brain = f'{top}/brain'
def built(name, text):
    open(f'{top}/{name}.orb', 'w').write(text); out, err, code = sh([ORBIT, 'build', f'{top}/{name}.orb', '-o', f'{top}/{name}'])
    if code: raise Fail(f'{name}: {err}')
    return f'{top}/{name}'
def ask(d, puzzles, *words, timeout=120):
    json.dump(puzzles, open(f'{d}/puzzles.json', 'w')); return sh([brain, 'puzzles.json', *map(str, words)], timeout, cwd=d)

# ---------- puzzles with a rule ----------
R = random.Random(int(os.environ.get('SEED', 1)))
def empty(w, h, c=0): return [[c] * w for _ in range(h)]
def noise(w, h, share, colours=(1, 2, 3, 4)): return [[R.choice(colours) if R.random() < share else 0 for _ in range(w)] for _ in range(h)]
def size(lo=5, hi=9): return R.randint(lo, hi), R.randint(lo, hi)
def box(g, x, y, w, h, c, full=True):
    for b in range(h):
        for a in range(w):
            if full or a in (0, w - 1) or b in (0, h - 1): g[y + b][x + a] = c
def turned(g): return [list(r) for r in zip(*g[::-1])]
def around(g, x, y): return [g[b][a] for a, b in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1), (x + 1, y + 1), (x - 1, y - 1), (x + 1, y - 1), (x - 1, y + 1)) if 0 <= a < len(g[0]) and 0 <= b < len(g)]
def mirror(): g = noise(*size(3, 7), .5); return g, [r[::-1] for r in g]
def quarter_turn(): g = noise(*size(3, 7), .5); return g, turned(g)
def crop():
    w, h = size(7, 10); g = empty(w, h); a, b = R.randint(2, 4), R.randint(2, 4); x, y = R.randint(1, w - a - 1), R.randint(1, h - b - 1); c = R.randint(1, 9); box(g, x, y, a, b, c); g[y][x + 1] = c % 9 + 1
    return g, [r[x:x + a] for r in g[y:y + b]]
def closed_rooms():
    g = empty(12, 12)
    for x, y in ((0, 0), (6, 0), (0, 6), (6, 6)): box(g, x, y, R.randint(3, 5), R.randint(3, 5), 3, False)
    o = [r[:] for r in g]
    for x, y in ((0, 0), (6, 0), (0, 6), (6, 6)):
        b = y + 1
        while g[b][x + 1] == 0:
            a = x + 1
            while g[b][a] == 0: o[b][a] = 4; a += 1
            b += 1
    return g, o
def other_colours(): g = noise(*size(4, 8), .8, (1, 2, 3, 5)); m = {0: 0, 1: 5, 2: 8, 3: 6, 5: 1}; return g, [[m[c] for c in r] for r in g]
def largest_thing():
    g = empty(12, 12); s = R.sample([(2, 2), (2, 3), (3, 4), (4, 4)], 3); c = R.sample(range(1, 10), 3); p = R.sample([(0, 0), (6, 0), (0, 6), (6, 6)], 3)
    for (w, h), k, (x, y) in zip(s, c, p): box(g, x + R.randint(0, 1), y + R.randint(0, 1), w, h, k)
    i = max(range(3), key=lambda i: s[i][0] * s[i][1]); return g, [[c[i]] * s[i][0] for _ in range(s[i][1])]
def falling(): g = noise(*size(), .3); cols = [[c for c in k if c] for k in zip(*g)]; h = len(g); return g, [list(r) for r in zip(*[[0] * (h - len(k)) + k for k in cols])]
def hidden():
    q = [[R.randint(1, 7) for _ in range(6)] for _ in range(6)]; g = [r + r[::-1] for r in q]; g = g + [r[:] for r in g[::-1]]; w, h = R.randint(2, 4), R.randint(2, 4); x, y = R.randint(0, 2), R.randint(7, 8)
    o = [r[x:x + w] for r in g[y:y + h]]; box(g, x, y, w, h, 9); return g, o
def joined():
    w, h = R.randint(8, 12), R.randint(6, 9); g = empty(w, h); o = empty(w, h)
    for i, y in enumerate(R.sample(range(h), 4)):
        a, b = sorted(R.sample(range(w), 2)) if i else (1, w - 2); c, e = R.choice(((2, 2), (3, 3), (2, 3))) if i else (2, 2); g[y][a], g[y][b] = c, e; o[y][a], o[y][b] = c, e
        if c == e: o[y][a:b + 1] = [c] * (b - a + 1)
    return g, o
def as_in_the_example():
    n = R.randint(1, 3); g = empty(3, 3)
    for i in R.sample(range(9), n): g[i // 3][i % 3] = 1
    return g, {1: [[2, 0, 0], [0, 2, 0], [0, 0, 2]], 2: [[3, 3, 3], [0, 0, 0], [3, 3, 3]], 3: [[0, 4, 0], [4, 4, 4], [0, 4, 0]]}[n]
def two_conditions(): g = noise(*size(5, 10), .6, (3, 6)); return g, [[4 if c == 6 and x % 2 else c for x, c in enumerate(r)] for r in g]
def line_around(): g = noise(*size(7, 10), .06, (5,)); g[3][3] = 5; return g, [[c or (1 if 5 in around(g, x, y) else 0) for x, c in enumerate(r)] for y, r in enumerate(g)]
def both_halves(): h = R.randint(3, 5); w = R.randint(3, 5); a, b = noise(w, h, .6, (1,)), noise(w, h, .6, (2,)); return [p + [5] + q for p, q in zip(a, b)], [[8 if c and e else 0 for c, e in zip(p, q)] for p, q in zip(a, b)]
def tile():
    w, h = R.randint(2, 3), R.randint(2, 3); t = [R.sample(range(1, 10), w) for _ in range(h)]; t[1] = t[0][1:] + t[0][:1]          # a tile that does not repeat anything itself
    a, b = R.randint(2, 4), R.randint(2, 4); return [r * a for r in t] * b, t
RULES = [mirror, quarter_turn, crop, closed_rooms, other_colours, largest_thing, falling, hidden, joined, as_in_the_example, two_conditions, line_around, both_halves, tile]
def fair(rule, shown, asked):
    """the examples must show what the questions are about"""
    if len({str(i) for i, _ in shown + asked}) < len(shown + asked): return False
    for side in (len, lambda o: len(o[0])):                          # an answer that was always 2 high is not suddenly 3 high
        sizes = {side(o) for _, o in shown}
        if len(sizes) == 1 and {side(o) for _, o in asked} != sizes: return False
    return rule is not as_in_the_example or {str(o) for _, o in asked} <= {str(o) for _, o in shown}
def puzzle(rule, examples=4, questions=2, solved=True):
    pairs = []
    while not pairs or not fair(rule, pairs[:examples], pairs[examples:]): pairs = [rule() for _ in range(examples + questions)]
    p = [{'input': i, 'output': o} for i, o in pairs]
    return {'train': p[:examples], 'test': p[examples:] if solved else [{'input': q['input']} for q in p[examples:]]}, [q['output'] for q in p[examples:]]

def many(f): return 6 if f is as_in_the_example else 4
SEEN = {f.__name__: puzzle(f, many(f))[0] for f in RULES}                                       # made here, one after the other: the same SEED gives the same puzzles
OPEN = {f.__name__: puzzle(f, many(f), 1 + i % 3, False) for i, f in enumerate(RULES)}
ONE = {f.__name__: puzzle(f)[0] for f in (hidden, largest_thing, both_halves, joined, tile)}; TWO = {f.__name__: puzzle(f)[0] for f in (mirror, crop, two_conditions)}
SINGLE = puzzle(mirror)[0]; NORULE = {}; TWOSMALL = json.dumps({'own': {f.__name__: puzzle(f, 2, 1)[0] for f in (mirror, crop)}})
for i in range(24):
    a = lambda: noise(*R.choice([(1, 1), (30, 30), (1, 30), (30, 1), size(1, 30), size(1, 5)]), R.choice([0, .05, .5, 1]), range(1, 1 + R.randint(1, 9))); n = R.choice([1, 2, 3, 15]); k = 16 - n if i % 3 == 0 else 1
    NORULE[f'p{i}'] = {'train': [{'input': a(), 'output': a()} for _ in range(n)], 'test': [{'input': a()} for _ in range(k)]}

@test
def finds_rules_it_was_never_told():
    """every puzzle here has another rule, and it has to get all of them right, and say how"""
    d = folder(); out, err, code = ask(d, {'own': SEEN}, 'seconds=3', 'tell=3')
    wrong = [l[:300] for l in out.splitlines()[:-1] if not re.match(r'\w+: right.*, \d+ bits: .*the picture', l)]
    if code or wrong or f'{len(RULES)} right (100.0 %)' not in out: raise Fail(f'exit {code}\n' + '\n'.join(wrong) + '\n' + out[-300:] + err)

@test
def answers_without_knowing_the_solution():
    """the file has no solutions; what it writes down is marked here"""
    d = folder(); made = OPEN
    out, err, code = ask(d, {'own': {k: v[0] for k, v in made.items()}}, 'seconds=3', 'answers=a.json'); a = json.load(open(f'{d}/a.json'))
    if code or 'does not have all solutions' not in out or list(a) != list(made): raise Fail(f'exit {code}: {out} {err} {list(a)}')
    wrong = [k for k, (_, o) in made.items() if len(a[k]) != len(o) or not all(s in (x['attempt_1'], x['attempt_2']) for s, x in zip(o, a[k]))]
    if wrong: raise Fail(f'wrong: {wrong}')

@test
def shows_one_puzzle():
    d = folder(); p = SINGLE; out, err, code = ask(d, p, 'seconds=1')
    want = 'answer 1, right: the picture > mirror left-right\n' + ''.join(''.join('  ' + ' '.join(map(str, r)) + ' \n' for r in q['output']) + '\n' for q in p['test'])
    if code or not out.startswith(want): raise Fail(f'exit {code}\n{out}\n{want}')

@test
def does_what_the_manual_says():
    out, err, code = sh([brain, f'{root}/examples/puzzle.json']); said = ''.join('    ' + l.rstrip() + '\n' for l in out.split('\n\n')[0].splitlines())
    if code or said not in open(f'{root}/README.md').read(): raise Fail(f'exit {code}: README.md does not have\n{said}{err}')

@test
def learns_and_does_not_forget():
    """after learning the right answers come up after less than half as many thoughts, and learning from other puzzles does not cost what it knew"""
    d = folder(); one, two = ONE, TWO
    out, err, code = ask(d, {'own': one}, 'seconds=3', 'memory=m', 'learn=1'); n = [int(x) for x in re.findall(r'within (\d+) thoughts', out)]; m = open(f'{d}/m').read()
    if code or len(n) != 2 or n[1] * 2 > n[0] or sorted(l.split('\t')[0] for l in m.splitlines()) != sorted(one): raise Fail(f'exit {code}: {out}{err}{m}')
    out, err, code = ask(d, {'own': two}, 'seconds=3', 'memory=m', 'learn=1'); later = open(f'{d}/m').read()
    if code or not later.startswith(m) or len(later.splitlines()) != len(one) + len(two): raise Fail(f'exit {code}: {out}{err}{later}')
    open(f'{d}/m', 'a').write('\n\t\nx\nx\t9\tstart\tcrop\nx\t0\tstart\nx\t0\tstart\tno such step\t\t\n' + 'y' * 5000 + '\t1\tstart\tcrop\n')      # lines that make no sense are skipped
    out, err, code = ask(d, {'own': two}, 'seconds=3', 'memory=m')
    if code or f'{len(two)} right' not in out: raise Fail(f'exit {code}: {out}{err}')

@test
def every_ability_copes_with_every_picture():
    """see abilities.orb"""
    p = built('abilities', source[:source.index('learn_steps() if arg(1)')] + open(f'{here}/abilities.orb').read()); out, err, code = sh([p, '2000'], 300)
    if code or not out.endswith(' 0 wrong\n'): raise Fail(f'exit {code}: {out[-3000:]}{err}')

@test
def copes_with_puzzles_that_have_no_rule():
    """pictures of all sizes full of chance, up to the largest that are allowed: it may be wrong, but it has to come to an end"""
    d = folder(); ps = NORULE
    out, err, code = ask(d, {'own': ps}, 'seconds=1', 'answers=a.json', timeout=120); a = json.load(open(f'{d}/a.json'))
    if code or 'not finished' in out or [len(v) for v in a.values()] != [len(v['test']) for v in ps.values()]: raise Fail(f'exit {code}: {out}{err}')

@test
def says_what_is_wrong_with_a_file():
    d = folder(); p = SINGLE; bad = lambda **k: {**p, **k}; g = p['train'][0]['input']; cases = [
        (bad(train=[]), 'a file has up to'), (bad(test=[]), 'a file has up to'), (bad(train=[{'input': g}]), 'every example needs'), (bad(train=[{'output': g}]), 'a puzzle has up to 16 pairs'), (bad(test=p['test'] * 8), 'a puzzle has up to 16 pairs'),
        (bad(test=[{'input': empty(31, 3)}]), 'up to 30 by 30'), (bad(test=[{'input': empty(3, 31)}]), 'up to 30 by 30'), (bad(test=[{'input': []}]), 'up to 30 by 30'), (bad(test=[{'input': [[]]}]), 'up to 30 by 30'), (bad(test=[{'input': [[-1]]}]), 'up to 30 by 30'),
        (bad(test=[{'input': [[1, 2], [3]]}]), 'same length'), (bad(test=[{'input': [[1, 2], [10, 1]]}]), 'same length'), ([p], 'not a file of puzzles'), ({}, 'not a file of puzzles'), ({'a': {'b': 3}}, 'not a file of puzzles')]
    for q, why in cases:
        out, err, code = ask(d, q, 'seconds=0.1')
        if code != 1 or why not in out: raise Fail(f'{str(q)[-200:]}: exit {code}: {out[:300]}{err[:300]}')
    for words, why in ((['nobody'], 'there is no puzzle nobody'), (['part=2/2'], 'part=0/2'), (['part=0/0'], 'part=0/2'), (['hurry=1'], 'there is no option'), (['workers=0'], 'workers')):
        out, err, code = ask(d, {'own': {'a': p, 'b': p}}, *words)
        if code != 1 or why not in out: raise Fail(f'{words}: exit {code}: {out[:300]}{err[:300]}')
    out, err, code = sh([brain, 'nothing.json'], cwd=d)
    if code != 1 or 'cannot read nothing.json' not in out: raise Fail(out)

@test
def survives_damaged_files():
    """300 files with something deleted, doubled or changed at random"""
    d = folder(); whole = TWOSMALL
    def one(i):
        r = random.Random(i); s = whole
        for _ in range(r.randint(1, 3)): a = r.randrange(len(s)); b = a + r.choice([1, 1, 2, 10, 100, len(s)]); s = r.choice([s[:a] + s[b:], s[:b] + s[a:b] + s[b:], s[:a] + r.choice('[]{}",: 0123456789xé\0') + s[a + 1:]]) or '{'
        open(f'{d}/{i}.json', 'w').write(s); out, err, code = sh([brain, f'{i}.json', 'seconds=0.02', 'workers=1', 'memory=' + str(i - 1) + '.json'], 60, cwd=d)
        if code not in (0, 1) or 'not finished' in out: return f'{i}.json: exit {code}: {out[:300]}{err[:300]}'
    with ThreadPoolExecutor(os.cpu_count()) as pool: bad = [r for r in pool.map(one, range(300)) if r]
    if bad: raise Fail('\n'.join(bad[:5]))

built('brain', source); run_tests('brain tests')
