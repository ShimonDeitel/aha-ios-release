"""Usage: fuzz.py [seed]. ORBIT=path picks another compiler binary.
   1) random int/float expressions must give the same answers as gcc
   2) so must random whole functions: loops, branches, early returns, arrays, struct
      fields, calls, and more variables than there are registers
   3) corrupted programs must never crash the compiler, with or without --force"""
import glob, os, random, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
rnd = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
d = tempfile.mkdtemp()
ORBIT = os.environ.get('ORBIT', './orbit')
IV, FV = ['a', 'b', 'c'], ['p', 'q']
def ie(n):
    if n == 0: return rnd.choice(IV + [str(rnd.choice([0, 1, 2, 7, 255, 65536, 3000000000, 9007199254740993]))])
    k = rnd.random()
    if k < .1: return f'(-{ie(n-1)})'.replace('--', '- -')
    if k < .15: return f'(!{ie(n-1)})'
    if k < .25: return f'({fe(n-1)} {rnd.choice(["<","<=",">",">=","==","!="])} {rnd.choice([fe,ie])(n-1)})'
    if k < .35: return f'({ie(n-1)} {rnd.choice(["/","%"])} {rnd.choice([1, 2, 3, 7, 8, 10, 1000, 4096, 1000003, rnd.randrange(1, 1 << rnd.randrange(1, 64))])})'
    if k < .42: return f'(@{ie(n-1)} {rnd.choice(["<<",">>"])} {rnd.randrange(20)})'   # @ = 64-bit cast in C
    op = rnd.choice(['+', '-', '*', '&', '|', '^', '<', '<=', '>', '>=', '==', '!=', '&&', '||'])
    l, r = ie(n-1), ie(n-1)
    return f'({l} {op} {r})' if rnd.random() < .7 or op in '&&||^' else f'(({l}) {op} {r})'
def fe(n):
    if n == 0: return rnd.choice(FV + ['0.5', '2.25', '10.0'])
    l, r = fe(n-1), rnd.choice([fe, fe, lambda _: rnd.choice(IV)])(n-1)
    if rnd.random() < .3: l, r = r, l
    return f'({l} {rnd.choice("+-*")} {r})'
orb, c = [], []
for i in range(3000):
    f = rnd.random() < .3
    e = fe(rnd.randrange(4)) if f else ie(rnd.randrange(5))
    ce = re.sub(r'(?<![\w.])\d+(?![\w.])', lambda m: m[0] + 'L', e).replace('@', '(long)')
    e = e.replace('@', '')
    orb.append(f'fn t{i}(a, b, c, p: float, q: float) {{ pt {"int((" + e + ") < 1000.0), " if f else ""}{e} }}\nt{i}(-3, 11, 123456, 1.5, -0.25)')
    fmt = 'printf("%d %.6f\\n", (int)((' + ce + ') < 1000.0), (double)(' + ce + '));' if f else 'printf("%ld\\n", (long)(' + ce + '));'
    c.append(f'static void t{i}(long a, long b, long c, double p, double q) {{ {fmt} }}')
open(d+'/t.orb', 'w').write('\n'.join(orb))
open(d+'/t.c', 'w').write('#include <stdio.h>\n' + '\n'.join(c) + '\nint main(void){' + ''.join(f't{i}(-3,11,123456,1.5,-0.25);' for i in range(3000)) + '}')
subprocess.run(['gcc', '-w', '-fwrapv', '-ffp-contract=off', d+'/t.c', '-o', d+'/t'], check=True)
want = subprocess.run([d+'/t'], capture_output=True, text=True).stdout.split('\n')
got = subprocess.run([ORBIT, 'run', d+'/t.orb'], capture_output=True, text=True)
have = got.stdout.split('\n')
bad = [i for i in range(len(want)) if i >= len(have) or want[i] != have[i]]
if bad or got.returncode:
    print(got.stderr[:500]); [print(orb[i], '\n want', want[i], 'got', have[i] if i < len(have) else None) for i in bad[:5]]
    print(f'fuzz FAILED: {len(bad)} mismatches'); sys.exit(1)

# ---------- 2) whole functions. Text is shared by both languages; @L = (long), s. = s-> in C ----------
class Gen:
    def __init__(g, k):
        g.k = k; g.calls = 0; g.loop = 0
        g.par = [(f'a{i}', rnd.random() < .3) for i in range(rnd.randrange(1, 5))]
        g.iv = [f'v{i}' for i in range(rnd.randrange(1, 9))]
        g.fv = [f'f{i}' for i in range(rnd.choice([0, 1, 2, 3, 4, 8, 10]))]
        g.ints = g.iv + [n for n, f in g.par if not f] + ['k0', 'k1']
        g.flts = g.fv + [n for n, f in g.par if f] + ['s.x', 's.y']
    def call(g, flt):
        c = [f for f in funcs[-3:] if f[1] == flt]
        if not c or g.loop or g.calls > 1: return None
        g.calls += 1; f = rnd.choice(c)
        return f[0] + '(' + ', '.join((g.f if x else g.i)(1) for x in f[2]) + ')'
    def i(g, n):
        r = rnd.random()
        if n <= 0:
            if r < .6: return rnd.choice(g.ints)
            if r < .7: return rnd.choice(['s.i', 's.j'])
            if r < .8: return f'm[{rnd.choice(g.ints)} & 7]' if r < .77 else f'm[{rnd.randrange(8)}]'
            return str(rnd.choice([0, 1, 2, 3, 8, 100, 127, 128, 2147483647, 2147483648, 4294967295, 1 << 40]))
        if r < .05: return f'(-({g.i(n-1)}))'
        if r < .10: return f'(!({g.i(n-1)}))'
        if r < .22: return f'({g.f(n-1)} {rnd.choice(["<","<=",">",">=","==","!="])} {rnd.choice([g.f, g.i])(n-1)})'
        if r < .32: return f'(({g.i(n-1)}) {rnd.choice("/%")} ((({g.i(n-1)}) & {rnd.choice([7, 1023, 0xffffffffff])}) | 1))'
        if r < .36: return f'(({g.i(n-1)}) {rnd.choice("/%")} {rnd.choice([1, 2, 10, 64, 60, rnd.randrange(1, 1 << rnd.randrange(1, 64))])})'
        if r < .40: return f'(@L({g.i(n-1)}) {rnd.choice(["<<", ">>"])} (({g.i(n-1)}) & 31))'
        if r < .45: return g.call(0) or g.i(n-1)
        if r < .50: return f'm[({g.i(n-1)}) & 7]'
        if r < .52:                                           # more waiting operands than scratch registers
            e = rnd.choice(g.ints)
            for _ in range(rnd.randrange(4, 12)): e = f'({rnd.choice(g.ints)} {rnd.choice("+-*&|^")} {e})'
            return e
        op = rnd.choice('+ - * & | ^ < <= > >= == != && ||'.split())
        e = f'{g.i(n-1)} {op} {g.i(n-1)}'                     # no parentheses: precedence must match C too
        return e if r < .75 else f'({e})'
    def f(g, n):
        r = rnd.random()
        if n <= 0: return rnd.choice(g.flts) if r < .8 else rnd.choice(['0.5', '3.0', '1000000.25'])
        if r < .06: return f'(-({g.f(n-1)}))'
        if r < .12: return g.call(1) or g.f(n-1)
        if r < .15:
            e = rnd.choice(g.flts)
            for _ in range(rnd.randrange(4, 12)): e = f'({rnd.choice(g.flts + g.ints[:1])} {rnd.choice("+-*")} {e})'
            return e
        l, q = g.f(n-1), (g.f if r < .7 else lambda n: f'({g.i(n)})')(n-1)
        if rnd.random() < .4: l, q = q, l
        return f'({l} {rnd.choice("+-*/")} {q})'
    def body(g, depth):
        out = []
        for _ in range(rnd.randrange(1, 5)):
            r = rnd.random()
            if r < .30: out.append(f'{rnd.choice(g.iv)} = {g.i(3)}')
            elif r < .42: out.append(f'{rnd.choice(g.flts)} = {rnd.choice([g.f, g.i])(2)}')
            elif r < .52: out.append(f'm[({g.i(1)}) & 7] = {g.i(rnd.randrange(3))}')
            elif r < .60: out.append(f's.{rnd.choice("ij")} = {g.i(rnd.randrange(3))}')
            elif r < .64: out.append('ret ' + (g.f if g.ret else g.i)(2))
            elif depth and r < .85:
                out += [f'if ({g.i(2)}) {{', g.body(depth-1), '}']
                while rnd.random() < .3: out[-1] = '} else'; out += [f'if ({g.i(2)}) {{', g.body(depth-1), '}']
                if rnd.random() < .5: out[-1] = '} else {'; out += [g.body(depth-1), '}']
            elif depth and g.loop < 2:
                k = f'k{g.loop}'; g.loop += 1
                out += [f'{k} = 0', f'while ({k} < {rnd.randrange(1, 6)} && ({g.i(1)} || {k} < 2)) {{', g.body(depth-1), f'{k} = {k} + 1', '}']
                g.loop -= 1
        return '\n'.join(out)
    def make(g):
        g.ret = rnd.random() < .4
        init = [f'{v} = {rnd.randrange(-50, 50)}' for v in g.iv] + [f'{v} = {rnd.randrange(100)}.5' for v in g.fv] + ['k0 = 0', 'k1 = 0', 'm = @M', 's = @S']
        rnd.shuffle(init)
        g.late = [f'z{i}' for i in range(rnd.randrange(3))] + [f'y{i}' for i in range(rnd.randrange(2))]
        for z in g.late:                                      # first set in a branch: must read as 0 if it is not taken
            init += [f'if ({g.i(1)}) {{', f'{z} = {g.i(1)}' if z[0] == 'z' else f'{z} = {g.f(1)}', '}']
            (g.ints if z[0] == 'z' else g.flts).append(z)
        t = '\n'.join(init) + '\n' + g.body(3) + '\n' + 'ret ' + (g.f if g.ret else g.i)(3)
        name = f'g{g.k}'
        funcs.append((name, g.ret, [f for _, f in g.par]))
        o = f'fn {name}({", ".join(n + (": float" if f else "") for n, f in g.par)}){" -> float" if g.ret else ""} {{\n' + \
            t.replace('@M', 'alloc(64)').replace('@S', 'S()').replace('@L', '') + '\n}'
        decl = 'long ' + ', '.join(g.iv + ['k0', 'k1']) + '; ' + (f'double {", ".join(g.fv)}; ' if g.fv else '') + 'long *m; struct S *s; ' + ''.join(f'{"long" if z[0] == "z" else "double"} {z} = 0; ' for z in g.late) + '\n'
        c = []
        for l in t.split('\n'):
            l = re.sub(r'(?<![\w.])\d+(?![\w.])', lambda x: x[0] + 'L', l).replace('@M', 'calloc(8,8)').replace('@S', 'calloc(1,sizeof(struct S))')
            l = re.sub(r'\bs\.', 's->', l.replace('@L', '(long)')).replace('ret ', 'return ')
            c.append(l if l.endswith('{') or l.endswith('else') or l == '}' else l + ';')
        return o, f'static {"double" if g.ret else "long"} {name}({", ".join(("double " if f else "long ") + n for n, f in g.par)}) {{\n{decl}' + '\n'.join(c) + '\n}'
N, funcs, orb, c = 500, [], ['struct S { i, j, x: float, y: float }\nw = S()'], []
runs_o, runs_c = [], []
for k in range(N):
    o, cc = Gen(k).make(); orb.append(o); c.append(cc)
    name, ret, par = funcs[-1]
    for _ in range(3):
        a = ', '.join(rnd.choice(['0.25', '-7.5', '100.0'] if f else ['0', '1', '-9', '77777', '-5000000000']) for f in par)
        # floats are compared bit for bit, except that every NaN counts as the same
        runs_o.append(f'w.x = {name}({a}) if w.x == w.x {{ pt peek(w + 16) }} else {{ pt 0 }}' if ret else f'pt {name}({a})')
        runs_c.append(f'pf({name}({a}));' if ret else f'pi({name}({a}));')
open(d+'/p.orb', 'w').write('\n'.join(orb + runs_o))
open(d+'/p.c', 'w').write('#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\nstruct S { long i, j; double x, y; };\n'
    'static void pi(long v) { printf("%ld\\n", v); }\nstatic void pf(double v) { long b; memcpy(&b, &v, 8); pi(v == v ? b : 0); }\n'
    + '\n'.join(c) + '\nint main(void) {\n' + '\n'.join(runs_c) + '\n}')
subprocess.run(['gcc', '-w', '-fwrapv', '-ffp-contract=off', d+'/p.c', '-o', d+'/p'], check=True)
want = subprocess.run([d+'/p'], capture_output=True, text=True, check=True).stdout.split('\n')
subprocess.run([ORBIT, 'build', d+'/p.orb', '-o', d+'/pb'])
for how in ([ORBIT, 'run', d+'/p.orb'], [ORBIT, 'run', '--force', d+'/p.orb'], [d+'/pb']):
    try: got = subprocess.run(how, capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired: print('files in', d); print(f'fuzz FAILED: {how} never finished'); sys.exit(1)
    have = got.stdout.split('\n')
    bad = [i for i in range(len(want)) if i >= len(have) or want[i] != have[i]]
    if bad or got.returncode or got.stderr:
        i = bad[0] if bad else 0
        print(got.stderr[:500], orb[1 + i // 3], '\n', runs_o[i], '\n want', want[i], 'got', have[i] if i < len(have) else None, '\n files in', d)
        print(f'fuzz FAILED: {how[1:]} exit {got.returncode}, {len(bad)} of {len(want)} results differ'); sys.exit(1)

# ---------- 3) corrupted source ----------
srcs = [open(f).read() for f in glob.glob('examples/*.orb') if 'rewrite' not in f]
def mutate():
    s = rnd.choice(srcs)
    for _ in range(rnd.randrange(1, 6)):
        a = rnd.randrange(len(s)); b = min(len(s), a + rnd.randrange(1, 8)); k = rnd.random()
        s = s[:a] + s[b:] if k < .5 else s[:a] + rnd.choice('(){}[]"=.,+x5函若') + s[a:] if k < .8 else s[:a] + s[a:b]*2 + s[b:]
        s = s or 'x'
    return s
def check(job):
    i, s = job; f = f'{d}/m{i}'
    open(f, 'w').write(s)
    for fl in ([], ['--force']):
        try: r = subprocess.run([ORBIT, 'build', *fl, f, '-o', f + '.out'], capture_output=True, timeout=20).returncode
        except subprocess.TimeoutExpired: r = 'hang'
        if r not in ((0,) if fl else (0, 1)): return f'compiler exit {r} {fl} on:\n{s}'
    os.unlink(f); os.unlink(f + '.out')
with ThreadPoolExecutor(os.cpu_count()) as pool:
    for r in pool.map(check, [(i, mutate()) for i in range(3000)]):
        if r: print('fuzz FAILED:', r); os._exit(1)
shutil.rmtree(d)
print('fuzz ok')
