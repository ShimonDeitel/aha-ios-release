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
def spots(lo, hi, gap): r = [R.randint(lo, lo + 1)]; [r.append(r[-1] + R.randint(gap, gap + 1)) for _ in range(9)]; return [x for x in r if x <= hi]
def zigzag():
    w, h = size(7, 11); g = empty(w, h); o = empty(w, h)
    for x in spots(1, w - 2, 4):
        c = g[0][x] = R.randint(1, 9)
        for y in range(h):
            for a in ((x,) if y % 2 == 0 else (x - 1, x + 1)): o[y][a] = c
    return g, o
def alternating():
    w, h = size(8, 12); g = empty(w, h); o = empty(w, h)
    for y in R.sample(range(h), 3):
        x = R.randint(0, w // 2); c = g[y][x] = R.choice((1, 2, 3, 4, 8))
        for a in range(x, w): o[y][a] = c if (a - x) % 2 == 0 else 5
    return g, o
def around_the_corner():
    w, h = size(6, 9); g = empty(w, h); o = empty(w, h); c = 0; rays = dict(zip(sorted(R.sample(range(1, h - 1), 2)), R.sample(range(1, 10), 2)))
    for y in range(h):
        if y in rays: x = R.randint(0, w - 3); c = g[y][x] = rays[y]; o[y][x:] = [c] * (w - x)
        else: o[y][w - 1] = c
    return g, o
def on_top(): w, h = size(5, 9); g = noise(w, h, .12, (2, 3)); g[1][1] = 2; m = [r[::-1] for r in g]; return g, [[a or b for a, b in zip(p, q)] for p, q in zip(g, m)]
def to_two_walls():
    """red things go to one wall, blue ones to the other, and the walls are on other sides each time"""
    w, h = R.randint(11, 14), R.randint(10, 13); g = empty(w, h); o = empty(w, h); g[0] = o[0] = [8] * w; g[h - 1] = o[h - 1] = [3] * w
    for i, x in enumerate(spots(0, w - 2, 3)):
        c = (1, 2)[i] if i < 2 else R.choice((1, 2)); a, b = R.randint(1, 2), R.randint(1, 2); y = R.randint(3, h - b - 3); box(g, x, y, a, b, c); box(o, x, 1 if c == 2 else h - 1 - b, a, b, c)
    for _ in range(R.randint(0, 3)): g, o = turned(g), turned(o)
    return g, o
def flowers():
    """what is around a cell depends on its colour, and reaches two cells far"""
    g = empty(15, 15); o = empty(15, 15); c = [1, 2, 6] + [R.choice((1, 2, 6)) for _ in range(6)]
    for i, p in enumerate(R.sample(range(9), R.randint(4, 7))):
        x, y = p % 3 * 5 + 2, p // 3 * 5 + 2; g[y][x] = c[i]
        for b in range(-2, 3):
            for a in range(-2, 3): o[y + b][x + a] = {1: 7 if a * b == 0 else 0, 2: 4 if abs(a) == abs(b) else 0}.get(c[i], 0)
        o[y][x] = c[i]
    return g, o
def each_shape_its_colour():
    """all have four cells in a box of three by two"""
    g = empty(12, 12); o = empty(12, 12); s = {1: ('110', '011'), 2: ('111', '010'), 3: ('011', '110'), 4: ('100', '111')}; k = [1, 2, 3, 4]; R.shuffle(k)
    for i, c in enumerate(k):
        x, y = i % 2 * 6 + R.randint(0, 2), i // 2 * 6 + R.randint(0, 3)
        for b, r in enumerate(s[c]):
            for a, v in enumerate(r):
                if v == '1': g[y + b][x + a] = 5; o[y + b][x + a] = c
    return g, o
def water():
    """blue spreads over the empty cells between the walls, green does not"""
    w, h = size(8, 13); g = [[5 if R.random() < .3 else 3 if R.random() < .12 else 0 for _ in range(w)] for _ in range(h)]; x, y = R.randint(1, w - 2), R.randint(1, h - 2); g[y][x] = 1; g[y][x + 1] = 0; o = [r[:] for r in g]; wet = [(x, y)]
    for x, y in wet:
        for a, b in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= a < w and 0 <= b < h and o[b][a] == 0: o[b][a] = 1; wet.append((a, b))
    return g, o
def path_with_a_corner():
    """from red across to the column of green, and then to green"""
    w, h = size(8, 13); g = empty(w, h); x, u = R.sample(range(w), 2); y, v = R.sample(range(h), 2); o = empty(w, h)
    for a in range(min(x, u), max(x, u) + 1): o[y][a] = 8
    for b in range(min(y, v), max(y, v) + 1): o[b][u] = 8
    for p in (g, o): p[y][x] = 2; p[v][u] = 3
    return g, o
def incomplete_copies():
    """one thing is complete; elsewhere there are only its marks, turned in any way, and sometimes twice as large"""
    t = [[1, 4, 4, 4], [0, 4, 0, 3], [2, 4, 4, 0]]; g = empty(20, 20); o = empty(20, 20); free = [(0, 0), (10, 0), (0, 10), (10, 10)]; R.shuffle(free)
    for k, (x, y) in enumerate(free[:R.randint(3, 4)]):
        q = t; s = 1
        if k:
            for _ in range(R.randrange(4)): q = turned(q)
            if R.random() < .5: q = [r[::-1] for r in q]
            s = R.randint(1, 2)
        x += R.randint(0, 1); y += R.randint(0, 1)
        for b in range(len(q) * s):
            for a in range(len(q[0]) * s):
                c = q[b // s][a // s]
                if c: o[y + b][x + a] = c; g[y + b][x + a] = c if not k or c != 4 else 0
    return g, o
def out_of_the_opening():
    w, h = size(5, 6); g = empty(14, 14); x, y = R.randint(2, 6), R.randint(2, 6); box(g, x, y, w, h, 5, False); o = [r[:] for r in g]; box(o, x + 1, y + 1, w - 2, h - 2, 8); side = R.randrange(4)
    a, b, p, q = ((x + R.randint(1, w - 2), y, 0, -1), (x + R.randint(1, w - 2), y + h - 1, 0, 1), (x, y + R.randint(1, h - 2), -1, 0), (x + w - 1, y + R.randint(1, h - 2), 1, 0))[side]; g[b][a] = 0
    while 0 <= a < 14 and 0 <= b < 14: o[b][a] = 8; a += p; b += q
    return g, o
def laid_in_order():
    """four quarters on top of each other, always in the same order"""
    w, h = size(3, 4); f = [noise(w, h, .5, (c,)) for c in (1, 2, 3, 4)]; g = [a + b for a, b in zip(f[0], f[1])] + [a + b for a, b in zip(f[2], f[3])]
    return g, [[f[2][y][x] or f[0][y][x] or f[3][y][x] or f[1][y][x] for x in range(w)] for y in range(h)]
def folded(): g = noise(*size(3, 6), .6); return g, g + g[-2::-1]
def at_the_line():
    n, h = size(3, 5); g = noise(n, h + 3, .3); return [r + [5] + [0] * n for r in g], [r + [5] + r[::-1] for r in g]
RULES = [mirror, quarter_turn, crop, closed_rooms, other_colours, largest_thing, falling, hidden, joined, as_in_the_example, two_conditions, line_around, both_halves, tile, zigzag, alternating, around_the_corner, on_top, to_two_walls, flowers, each_shape_its_colour, water, path_with_a_corner, incomplete_copies, out_of_the_opening, laid_in_order, folded, at_the_line]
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
    """every puzzle here has another rule, and it has to find them and say how. One may go wrong: now and then the examples fit another rule as well"""
    d = folder(); out, err, code = ask(d, {'own': SEEN}, 'seconds=3', 'tell=3')
    wrong = [l[:300] for l in out.splitlines()[:-1] if not re.match(r'\w+: right.*, \d+ bits: .*the picture', l)]
    if code or len(wrong) > 1 or f'{len(RULES)} puzzles, {len(RULES) - len(wrong)} right' not in out: raise Fail(f'exit {code}\n' + '\n'.join(wrong) + '\n' + out[-300:] + err)

@test
def answers_without_knowing_the_solution():
    """the file has no solutions; what it writes down is marked here"""
    d = folder(); made = OPEN
    out, err, code = ask(d, {'own': {k: v[0] for k, v in made.items()}}, 'seconds=3', 'answers=a.json'); a = json.load(open(f'{d}/a.json'))
    if code or 'does not have all solutions' not in out or list(a) != list(made): raise Fail(f'exit {code}: {out} {err} {list(a)}')
    wrong = [k for k, (_, o) in made.items() if len(a[k]) != len(o) or not all(s in (x['attempt_1'], x['attempt_2']) for s, x in zip(o, a[k]))]
    if len(wrong) > 1: raise Fail(f'wrong: {wrong}')

@test
def shows_one_puzzle():
    d = folder(); p = SINGLE; out, err, code = ask(d, p, 'seconds=1')
    want = 'answer 1, right (sure): the picture > mirror left-right\n' + ''.join(''.join('  ' + ' '.join(map(str, r)) + ' \n' for r in q['output']) + '\n' for q in p['test'])
    if code or not out.startswith(want): raise Fail(f'exit {code}\n{out}\n{want}')

@test
def does_what_the_manual_says():
    out, err, code = sh([brain, f'{root}/examples/puzzle.json', f'memory={root}/brain.mem']); said = ''.join('    ' + l.rstrip() + '\n' for l in out.split('\n\n')[0].splitlines())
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
