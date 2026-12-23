"""1) random int/float expressions must give the same answers as gcc
   2) corrupted programs must never crash the compiler, with or without --force"""
import glob, os, random, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
rnd = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
d = tempfile.mkdtemp()
IV, FV = ['a', 'b', 'c'], ['p', 'q']
def ie(n):
    if n == 0: return rnd.choice(IV + [str(rnd.choice([0, 1, 2, 7, 255, 65536, 3000000000, 9007199254740993]))])
    k = rnd.random()
    if k < .1: return f'(-{ie(n-1)})'.replace('--', '- -')
    if k < .15: return f'(!{ie(n-1)})'
    if k < .25: return f'({fe(n-1)} {rnd.choice(["<","<=",">",">=","==","!="])} {rnd.choice([fe,ie])(n-1)})'
    if k < .35: return f'({ie(n-1)} {rnd.choice(["/","%"])} {rnd.choice([3, 7, 1000])})'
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
got = subprocess.run(['./orbit', 'run', d+'/t.orb'], capture_output=True, text=True)
have = got.stdout.split('\n')
bad = [i for i in range(len(want)) if i >= len(have) or want[i] != have[i]]
if bad or got.returncode:
    print(got.stderr[:500]); [print(orb[i], '\n want', want[i], 'got', have[i] if i < len(have) else None) for i in bad[:5]]
    print(f'fuzz FAILED: {len(bad)} mismatches'); sys.exit(1)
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
        try: r = subprocess.run(['./orbit', 'build', *fl, f, '-o', f + '.out'], capture_output=True, timeout=20).returncode
        except subprocess.TimeoutExpired: r = 'hang'
        if r not in ((0,) if fl else (0, 1)): return f'compiler exit {r} {fl} on:\n{s}'
    os.unlink(f); os.unlink(f + '.out')
with ThreadPoolExecutor(os.cpu_count()) as pool:
    for r in pool.map(check, [(i, mutate()) for i in range(3000)]):
        if r: print('fuzz FAILED:', r); os._exit(1)
print('fuzz ok')
