"""Tests of better.orb, the improver. python3 tests/better.py [part of a name...]; ORBIT=path picks the compiler.
What it finds depends on chance, so the problems here are easy ones, and each run gets one processor for itself."""
import queue, re, signal, struct
from tools import *
better = os.path.join(os.path.dirname(here), 'better.orb'); root = os.path.dirname(here)
free = queue.Queue(); [free.put(c) for c in sorted(os.sched_getaffinity(0))]
def put(d, **files):
    for name, s in files.items(): open(f'{d}/{name}.orb', 'w').write(s)
def got(d, name): return open(f'{d}/{name}').read()
def improve(d, name, seconds=2, *words, timeout=60):
    c = free.get()
    try: return sh([ORBIT, 'run', better, f'{name}.orb', str(seconds), *words], timeout, cwd=d, preexec_fn=lambda: os.sched_setaffinity(0, {c}))
    finally: free.put(c)
def has(what, s, *parts):
    for p in parts:
        if not re.search(p, s, re.M): raise Fail(f'{what}: no {p!r} in\n{s[-3000:]}')
def code(path):
    """the machine code in a built program, without the numbers that are addresses of its texts"""
    b = open(path, 'rb').read(); n = struct.unpack_from('<H', b, 56)[0]
    for i in range(n):
        kind, flags, off, at, _, size = struct.unpack_from('<IIQQQQ', b, 64 + 56 * i)
        if kind == 1 and flags & 1: return b[off:off + size]

@test
def reads_and_writes_every_program():
    """every function of every program here goes through its tree and back into the file, and the compiler makes the same code of it"""
    names = [f for f in ['orbit.orb', 'better.orb', 'brain.orb'] + sorted(f'{p}/{f}' for p in ('examples', 'goals', 'tests') for f in os.listdir(f'{root}/{p}')) if f.endswith('.orb') and os.path.basename(f) not in ('broken.orb', 'self.orb')]
    d = folder(); shutil.copy(better, f'{d}/better.orb'); texts = [open(f'{root}/{n}').read() for n in names]
    mind = texts[names.index('brain.orb')]; texts[names.index('tests/abilities.orb')] = mind[:mind.index('learn_steps() if arg(1)')] + texts[names.index('tests/abilities.orb')]          # a part of a program, see brain.py
    ops = '|| && | ^ & == != < <= > >= << >> + - * / %'.split(); pairs = [e for a in ops for b in ops for e in (f'(a {a} b) {b} c', f'a {a} (b {b} c)', f'!(a {a} -b)', f'-(a {a} !b) {b} c')]
    names.append('all pairs of operators'); texts.append(''.join(f'fn p{i}(a, b, c) {{ ret {e} }}\n' for i, e in enumerate(pairs)) + 'pt p0(1, 2, 3)\n')
    for i, s in enumerate(texts): put(d, **{f'old{i}': s, f'new{i}': s})
    put(d, goal="""# improve better.orb: habits
fixed fn reward() { ret 0 }                            # it does not come to that: what is below uses the functions of a second better.orb
fixed fn through(name: str) {
  from = 0 more = 1 $_backup = 1
  while more {                                         # 40 functions at a time
    $_home = read_file(name) $_home_name = name $_written_text = "" $_nhomes = 0 survey(0) k = 0 while k < $_nhomes { H = $_homes + k * 32 H[3] = k >= from && k < from + 40 k = k + 1 } from = from + 40 more = from < $_nhomes
    find_parts(addr($_home)) i = 0 while i < $_np { $_dirty[i] = 1 i = i + 1 } write_file(name)
  }
  pt name, $_nhomes
}
"""+''.join(f'through("new{i}.orb")\n' for i in range(len(names)))+'sys(60, 7)\n'); r = improve(d, 'goal'); same(r[0] + r[1], r[2], 7)
    def one(i):
        old, new = got(d, f'old{i}.orb'), got(d, f'new{i}.orb'); n = len(re.findall(r'^(?:fixed |固 ?)?(?:fn|函) ', old, re.M))
        if n and old == new and len(old) > 2000: raise Fail(f'{names[i]}: nothing was written')
        for f in 'old', 'new': same(f'{names[i]}: {f} compiles', sh([ORBIT, 'build', f'{d}/{f}{i}.orb', '-o', f'{d}/{f}{i}']), ('', '', 0))
        a, b = code(f'{d}/old{i}'), code(f'{d}/new{i}')
        if len(a) != len(b) or sum(x != y for x, y in zip(a, b)) > len(a) // 50: raise Fail(f'{names[i]}: {len(a)} bytes of code before, {len(b)} after')
    with ThreadPoolExecutor(os.cpu_count()) as pool: list(pool.map(one, range(len(names))))
    left = re.findall('^left alone: .*', r[0], re.M)
    if len(left) > 40: raise Fail(f'{len(left)} functions were left alone:\n' + '\n'.join(left))
@test
def finds_what_the_goal_asks_for():
    d = folder(); put(d, line='''# a line through some points
fn f(x) { ret 0 }                                      # nothing yet
fixed fn off(from, to) { n = 0 x = from while x <= to { d = f(x) - (5 * x - 3) if d < 0 { d = -d } if d > 1000 || d < 0 { d = 1000 } n = n + d x = x + 1 } ret n }
fixed fn reward() { ret -off(-6, 6) }
fixed fn enough() { ret 0 }
fixed fn check() { ret -off(7, 20) }
fixed fn test() { ret -off(-90, 90) }
'''); os.chmod(f'{d}/line.orb', 0o640); old = got(d, 'line.orb'); r = improve(d, 'line', 20); same('ends', r[1:], ('', 0))
    has('what it says', r[0], r'^reward -\d+ -> 0 ', r'^check: -\d+ -> 0$', r'^on cases it has never seen: -\d+ -> 0$', r'^written to line.orb, the old one is line.orb~$')
    new = got(d, 'line.orb'); same('the old file', got(d, 'line.orb~'), old); same('its rights', os.stat(f'{d}/line.orb').st_mode & 0o777, 0o640)
    same('the rest', re.sub(r'^fn f\(x\) \{.*\}  ', 'fn f(x) { ret 0 }  ', new, flags=re.M), old)
    put(d, use=new + 'pt f(1000), f(-77)\n'); same('the function', sh([ORBIT, 'run', f'{d}/use.orb']), ('4997 -388\n', '', 0))
@test
def no_find_gets_lost():
    """the last step is to double a number. The number that it tries right after that looks good too, but check() is against it, and that must not count against the step itself"""
    def one(_):
        d = folder(); put(d, lost='''const A = 5000004
fn f() { ret 0 }
fixed fn reward() { v = f() ret (v == A) * 10 + (v == A * 2) * 20 + (v == A * 4) * 19 }
fixed fn enough() { ret 20 }
fixed fn check() { ret -(f() == A * 4) }
'''); r = improve(d, 'lost', 3); same('ends', r[1:], ('', 0)); has('what it says', r[0], '^reward 0 -> 20 ')
    with ThreadPoolExecutor(4) as pool: list(pool.map(one, range(4)))
@test
def improves_functions_of_another_file():
    """only the one that it was told, and the old versions stay under names of their own"""
    d = folder(); lib = '''# a library
fn twice(x) { ret x + x }                              # stays
fn far(x) { ret twice(x) }  # says too little
fixed fn never(x) { ret 1 }
fn text(s: str) -> str { ret s + "!" }
pt far(1)
'''; goal = '# improve lib.orb: far\nfixed fn reward() { n = 0 x = 0 while x < 20 { n = n - (far(x) != twice(x) + 1) x = x + 1 } ret n } fixed fn enough() { ret 0 }\n'
    put(d, lib=lib, goal=goal); r = improve(d, 'goal', 20); same('ends', r[1:], ('', 0)); has('what it says', r[0], '^reward -20 -> 0 ', 'the old one is lib.orb~$'); new = got(d, 'lib.orb')
    same('the goal', got(d, 'goal.orb'), goal); same('the rest', re.sub(r'^fn far\(x\) \{.*\}  #', 'fn far(x) { ret twice(x) }  #', new, flags=re.M), lib); same('it runs', sh([ORBIT, 'run', f'{d}/lib.orb']), ('3\n', '', 0))
    put(d, goal=goal.replace('+ 1)', '+ 2)')); r = improve(d, 'goal', 20); has('again', r[0], '-> 0 ', 'the old one is lib.orb~2$'); same('the first', got(d, 'lib.orb~'), lib); same('the second', got(d, 'lib.orb~2'), new)
@test
def improves_a_program_without_a_goal():
    """the same answers with less work, and nothing else changes: not what it prints, not the other functions, not the comments"""
    prog = '''# all in the simplest way
const NAME = "abc", STEP = 2
fn sum(n) { t = 0 i = 1 while i <= n { t = t + i * 1 i = i + 1 } ret t }   # a loop
fixed fn slow(n) { i = 0 while i < n { i = i + 1 } ret i }
fn cube(x) { r = 0 i = 0 while i < x { j = 0 while j < x { r = r + x j = j + 1 } i = i + 1 } ret r }
fn main(rnd) { ret slow(rnd) * STEP }                  # better.orb has functions of these names itself
fn half(x: float) -> float { i = 0 while i < 40 { x = x * 1.0 i = i + 1 } ret x / 2.0 }
fn unused(x) { ret x * 1 } fn say(s: str) { pt s }
$fuel = 5 i = 0 while i < 60 { $fuel = $fuel + sum(i) + cube(i) + main(i) i = i + 1 } say(NAME) pt $fuel, half(3.0), half(5.5), arg(1), arg(2)
'''; d = folder(); put(d, prog=prog); r = improve(d, 'prog', 6, 'one', '2'); same('ends', r[1:], ('', 0)); new = got(d, 'prog.orb')
    has('what it says', r[0], r'^better: prog.orb ran for .* called: sum \(60\) cube \(60\) main \(60\) half \(2\)$', r'^work 100 % -> \d\d?\.\d %', r'^sum\(0\.\.119\): [\d.]+ % of its work, the same answer in all 120 cases$', r'^cube\(0\.\.119\): [\d.]+ % of its work, the same answer in all 120 cases$', r'^the whole program: .* ms -> .* ms, the same output$')
    same('what it prints', [sh([ORBIT, 'run', f'{d}/prog.orb{e}', 'one', '2']) for e in ('', '~')], [('abc\n3172435 1.500000 2.750000 one 2\n', '', 0)] * 2)
    keep = [l for l in prog.split('\n') if not re.match('fn (sum|cube|main|half)', l)]; same('the rest', [l for l in new.split('\n') if l in keep], keep); has('comments', new, '# a loop$', '# better.orb has functions of these names itself$')
    if float(re.search(r'^work 100 % -> ([\d.]+)', r[0], re.M)[1]) > 70: raise Fail('hardly anything found:\n' + r[0])
@test
def a_rare_case_is_not_lost():
    """one answer in 200,000 is different, and the program never asks for it. Whoever stops the search early must not get a wrong version either"""
    prog = 'fn f(n) { if n == 54321 { ret 7 } i = 0 while i < 20 { i = i + 1 } ret n + i }\ni = 0 s = 0 while i < 300 { s = s ^ f(i * 337) i = i + 1 }\npt s, f(1)\n'
    def one(stop):
        d = folder(); put(d, prog=prog)
        try: r = improve(d, 'prog', 60 if stop else 5, timeout=stop or 60); has('what was compared', r[0], r'^f\(0\.\.201527\): [\d.]+ % of its work, the same answer in all 201,528 cases$')
        except Fail as e:
            if not stop: raise
        put(d, use=got(d, 'prog.orb') + 'pt f(54321), f(54320), f(54322), f(0)\n'); same(f'stopped after {stop}', sh([ORBIT, 'run', f'{d}/use.orb'])[0].split('\n')[1:], ['7 54340 54342 20', '']); same('left', left_running(d), []); return got(d, 'prog.orb') != prog
    with ThreadPoolExecutor(4) as pool: done = list(pool.map(one, [0, 3, 5]))
    if not all(done[::2]): raise Fail(f'nothing found: {done}')
@test
def only_the_function_at_fault_goes_back():
    """versions made by hand, with mistakes that only a long check finds. The other functions keep what is better"""
    text = open(better).read(); main = '\nmain()\n'
    if not text.endswith(main): raise Fail('better.orb does not end in main()')
    d = folder(); put(d, prog='''fn big(n) { ret prime(n) + 1 }
fn prime(n) { if n < 2 { ret 0 } i = 2 while i < n { if n % i == 0 { ret 0 } i = i + 1 } ret 1 }
fn sum(n) { t = 0 i = 1 while i <= n { t = t + i i = i + 1 } ret t }
i = 0 c = 0 while i < 1000 { c = c + big(i) + prime(i) i = i + 1 } pt c, sum(500)
''', unit=text[:-len(main)] + '''
$first: str
fixed fn swap(s: str, old: str, new: str) -> str { at = find(s, old) if at < 0 { stop("no " + old) } ret cut(s, 0, at) + new + cut(s, at + len(old), len(s)) }
fixed fn adopt(text: str) {                            # as if a worker had found it
  if put(addr(text)) { stop(why()) } $_mask = -1 $need = 0 $fuel = $_tank r = reward()
  $_best = text $_history[$_gains & 1023] = addr(text) $_gains = $_gains + 1 set_base(addr(text)) set_best(addr(text), len(text), r, $_size, asked()) if $_shared[CHECKED] < 0 { stop("noticed at once") }
}
fixed fn again() { $_best = $first $_gains = 0 X = case_set($_nsets - 1) X.to = X.from adopt($_best) $_sure = $_best $_sure_reward = $_shared[REWARD] $_sure_checked = $_shared[CHECKED] pt "" }
fixed fn unseen(n) { more = 1 while more { n = n + 1 more = 0 k = 0 while k < $_nsets { W = case_set(k) p = W.from while p < W.to { if p[0] == n { more = 1 } p = p + CASE } k = k + 1 } } ret n }        # no short check asks for it
fixed fn long_check(want: str) { t = told(MEANWHILE, 60000) ok = go_back() pt t == CRASHED, ok, $_best == want }
fixed fn last_one(want: str) { same = confirm($first) pt same, $_best == want }
prepare(arg(1), 5) $_nw = 0 $first = $_best a = str(unseen(1200)) b = str(unseen(1300)) c = str(unseen(700))
LOOP = "i = 2 while i < n { if n % i == 0 { ret 0 } i = i + 1 } ret 1" ROOT = swap(LOOP, "i < n", "i * i <= n") WRONGA = "if n == " + a + " { ret 5 } " + ROOT WRONGB = "if n == " + b + " { ret 5 } " + ROOT
SUM = "t = 0 i = 1 while i <= n { t = t + i i = i + 1 } ret t" SHORT = "ret n * (n + 1) / 2" BIG1 = "ret prime(n) + 1" BIG2 = "ret 1 + prime(n)"
v1 = swap($first, LOOP, ROOT) v2 = swap(v1, SUM, SHORT) v3 = swap(v2, BIG1, BIG2)
again() adopt(v1) adopt(v2) adopt(swap(v2, ROOT, WRONGA)) adopt(swap(v3, ROOT, WRONGA)) long_check(v3)
again() adopt(v1) adopt(v2) adopt(swap(v2, ROOT, WRONGB)) adopt(swap(v2, ROOT, WRONGA)) long_check(v2)                       # one mistake after the other
again() adopt(v1) adopt(v2) adopt(swap(v2, SHORT, SHORT + " + (n == " + c + ")")) adopt(swap($_best, ROOT, WRONGA)) long_check(v2)
again() adopt(v1) $_sure = v1 adopt(v2) adopt(swap(v2, BIG1, "if n == " + a + " { ret big(n) } " + BIG1)) long_check(v1)      # nobody knows where it crashed
again() adopt(v1) adopt(swap(v1, ROOT, WRONGA)) adopt(swap(v2, ROOT, WRONGA)) adopt(swap(v3, ROOT, WRONGA)) last_one(v3)
again() adopt(swap($first, LOOP, "if n == " + a + " { ret 5 } " + LOOP)) adopt(swap($_best, SUM, SHORT)) last_one(swap($first, SUM, SHORT))
'''); r = sh([ORBIT, 'run', 'unit.orb', 'prog.orb'], cwd=d); same('ends', r[1:], ('', 0)); prime, total = r'big\(12\d\d\) was wrong: prime goes back to an older version', r'sum\(7\d\d\) was wrong: sum goes back to an older version'
    for i, (part, want) in enumerate(zip(r[0].split('\n\n')[1:], [[prime, '0 1 1'], [prime, prime.replace('12', '13'), '0 1 1'], [f'({prime}|{total})', f'({prime}|{total})', '0 1 1'], ['something was wrong: all of it goes back to the last version that passed', '1 0 1'], [prime, '1 1'], [prime, '1 1']], strict=True)):
        lines = [re.sub('^.* %  ', '', l) for l in part.strip().split('\n')]
        if len(lines) != len(want) or not all(re.fullmatch(w, l) for w, l in zip(want, lines)): raise Fail(f'situation {i + 1}: {part}\n--- want {want}')
@test
def ideas_are_judged_and_taken_and_repaired():
    """what it says about each idea, for all kinds of ideas. rnd is also the name of a function in better.orb"""
    d = folder(); put(d, prog='''const TEN = 10
fn rnd(n) { s = 0 i = 1 while i <= n { s = s + n / i % 10 i = i * TEN } ret s }
fn half(x: float) -> float { i = 0 while i < 9 { i = i + 1 } ret x / 2 }
fn user(n) { ret rnd(n) + 1 }
s = 0 i = 0 while i < 3000 { s = s + user(i * 37) i = i + 1 } pt s, half(1.5), half(100.0)
''', ideas='''# line 1
fn rnd(n) { s = 0 while n { s = s + n % TEN n = n / TEN } ret s }
const NOT = 1, AN = 2 pt "idea"
fn half(x: float) -> float { i = 0 while i < 20 { i = i + 1 } ret x / 2 }
fn rnd(n) { ret n } fn half ( x : float ) -> float {
  ret x * 2 }

fn user(n) { ret rnd(n, 1) }
fn user(n) { ret 1 + rnd(n) }
fn rnd(n) { while 1 { } }
fn rnd(n) { ret n / (n - n) }
fn rnd(n) { pt n ret 1 }
fn rnd(n) { ret peek(n) }
fn rnd(n) { ret n + $x }
fn rnd(n) { p = alloc(8) ret p[0] }
fn rnd(n) { ret sys(39) }
fn rnd(m) { ret 1 }
fn prime(n) { ret 1 }
fn rnd(n) { ret (n }
'''); r = sh([ORBIT, 'run', better, '--ideas', 'ideas.orb', 'prog.orb', '1'], cwd=d); same('ends', r[1:], ('', 0)); said = [l for l in r[0].split('\n') if l.startswith('ideas.orb')]
    for line, want in zip(said, [r'line 2, rnd: right, [67]\d\.\d % of its work, taken', r'line 4, half: right, \d\d\d\.\d % of its work', r'line 5, rnd: wrong, rnd\(\d+\) is (\d+), not \d+', r'line 5, half: wrong, half\((1\.500000\) is 3\.000000, not 0\.750000|100\.000000\) is 200\.000000, not 50\.000000)', r"line 8, user: .*'rnd'.*",
        r'line 9, user: right, .* % of its work(, taken)?', 'line 10, rnd: it takes too much work', 'line 11, rnd: it divides by zero', *[f'line {i}, rnd: it does more than compute' for i in range(12, 17)], r'line 17, rnd: it has to begin like this: fn rnd\(n\) ', 'line 18, prime: no function of this name is open in prog.orb', 'line 19, rnd: cannot be read'], strict=True):
        if not re.fullmatch('ideas.orb, ' + want, line): raise Fail(f'{line}\n--- want {want}')
    has('the best one stays', got(d, 'prog.orb'), r'^fn rnd\(n\) \{ s = 0 while n \{ .* n = n / (TEN|10) .*\}$'); same('answers', sh([ORBIT, 'run', 'prog.orb'], cwd=d), (f'{sum(sum(map(int, str(i * 37))) + 1 for i in range(3000))} 0.750000 50.000000\n', '', 0))
    # eight functions, and an idea for each that is one change away from right: % 10, a condition, = or parentheses are missing, or it is the
    # wrong operator or order. They are repaired at the same time, and none may get lost
    put(d, prog='''fn digits(n) { s = 0 i = 1 while i <= n { s = s + n / i % 10 i = i * 10 } ret s }
fn power(b, n, m) { r = 1 i = 0 while i < n { r = r * b % m i = i + 1 } ret r }
fn prime(n) { if n < 2 { ret 0 } i = 2 while i < n { if n % i == 0 { ret 0 } i = i + 1 } ret 1 }
fn ones(n) { c = 0 i = 0 while i < 16 { if n & 1 << i { c = c + 1 } i = i + 1 } ret c }
fn sum(n) { t = 0 i = 1 while i <= n { t = t + i i = i + 1 } ret t }
fn squares(n) { t = 0 i = 1 while i <= n { t = t + i * i i = i + 1 } ret t }
fn root(n) { i = 0 while (i + 1) * (i + 1) <= n { i = i + 1 } ret i }
fn gcd(a, b) { while a != b { if a > b { a = a - b } else { b = b - a } } ret a }
s = 0 i = 1 while i < 1000 { s = s + digits(i * 37) + power(i, i % 60, 1009) + prime(i) + ones(i * 31) + sum(i) + squares(i) + root(i * 5) + gcd(i, i * 7 % 101 + 1) i = i + 1 } pt s
''', ideas='''fn digits(n) { s = 0 while n { s = s + n n = n / 10 } ret s }
fn power(b, n, m) { r = 1 while n { r = r * b % m b = b * b % m n = n / 2 } ret r }
fn prime(n) { if n < 2 { ret 0 } i = 2 while i * i < n { if n % i == 0 { ret 0 } i = i + 1 } ret 1 }
fn ones(n) { n = n - n >> 1 & 0x5555 n = (n & 0x3333) + (n >> 2 & 0x3333) n = n + (n >> 4) & 0x0f0f ret n + (n >> 8) & 31 }
fn sum(n) { ret n * (n - 1) / 2 }
fn squares(n) { ret n * (n + 1) * 2 * n + 1 / 6 }
fn root(n) { a = 0 b = n + 1 while b - a > 1 { m = a + b / 2 if m * m <= n { a = m } else { b = m } } ret a }
fn gcd(a, b) { while b { t = a % b b = t a = b } ret a }
'''); r = sh([ORBIT, 'run', better, '--ideas', 'ideas.orb', 'prog.orb', '5'], cwd=d)
    most = dict(digits=75, power=40, prime=12, ones=15, sum=5, squares=5, root=60, gcd=30)
    has('all wrong', r[0], *[rf'^ideas.orb, line {i}, {f}: (wrong, {f}\([\d, ]+\) is -?\d+, not \d+|it .*)$' for i, f in enumerate(most, 1)], ', the same output$')
    for f in most:
        left = re.search(rf'^{f}\(.*\): ([\d.]+) % of its work, the same answer', r[0], re.M)
        if not left or float(left[1]) > most[f]: raise Fail(f'{f} was not repaired:\n{r[0]}')
    put(d, goal='''# improve prog.orb: f
fixed fn reward() { r = 0 i = 0 while i < 9 { r = r + (f(i) == i * i + 1) i = i + 1 } ret r }
fixed fn enough() { ret 9 }
fixed fn check() { ret -(f(20) != 401) }
''', prog='fn f(n) { ret 0 }\n', ideas='''fn f(n) { ret 1 } fn f(n) { if n < 5 { ret n * n + 1 } ret 0 } fn f(n) { if n == 20 { ret 7 } ret n * n + 1 }
fn f(n) { ret f(n) } fn f(n) { if n == 3 { ret n / (n - 3) } ret 1 } fn f(n) { ret n * n + 1 } fn f(n) { ret 0 }''')
    r = sh([ORBIT, 'run', better, '--ideas', 'ideas.orb', 'goal.orb', '5'], cwd=d); said = re.findall('^ideas.orb, (.*)', r[0], re.M)
    same('with a goal', said, ['line 1, f: reward 1, taken', 'line 1, f: reward 5, taken', 'line 1, f: reward 9, taken', 'line 2, f: it crashes', 'line 2, f: it divides by zero', 'line 2, f: reward 9, taken', 'line 2, f: reward 0'])
    for args, want in ((['ideas.orb'], 'no idea in ideas.orb can be used'), (['none.orb'], 'cannot read none.orb')):
        put(d, ideas='# fn f(n) { ret 1 }\nfn g(n) { ret 1 }\n'); same(want, sh([ORBIT, 'run', better, '--ideas', *args, 'goal.orb', '1'], cwd=d)[1:], (f'better: {want}\n', 1))
@test
def large_programs_and_links():
    d = folder(); f = 'fn sum(n) { t = 0 i = 1 while i <= n { t = t + i * 1 i = i + 1 } ret t }\n'
    put(d, big=f + ''.join(f'fn f{i}(p, q) {{ $x{i} = p[{i}] + q x = p + q y = x * 3 if y > {i} {{ ret x }} ret y - p }}\n' for i in range(1500)) + 'pt sum(40)\n', large=f + ('#' * 99 + '\n') * 21000 + 'pt sum(40)\n',
        many=''.join(f'fn f{i}(x) {{ ret x + {i} }}\n' for i in range(300)) + 'fixed fn reward() { ret f1(1) }\n', names=f + ''.join(f'$v{i} = {i}\n' for i in range(120000)) + 'pt sum(40)\n')
    os.mkdir(f'{d}/x'); os.symlink('../big.orb', f'{d}/x/link.orb'); old = got(d, 'big.orb'); r = improve(d, 'x/link', 3); same('ends', r[1:], ('', 0)); has('link', r[0], r'^sum\(0\.\.81\): [\d.]+ % of its work, the same answer in all 82 cases$', '^written to x/../big.orb, the old one is x/../big.orb~$')
    same('the link', os.readlink(f'{d}/x/link.orb'), '../big.orb'); same('the rest', got(d, 'big.orb').split('\n')[1:], old.split('\n')[1:]); same('the old one', got(d, 'big.orb~'), old); same('it is new', got(d, 'big.orb') != old, True)
    for name, want in ('large', 'large.orb is too large: more than 2 MB'), ('names', 'too many names: this program is too large'), ('many', 'more than 200 open functions. Name some of them in the first line of the goal'): same(name, improve(d, name, 1), ('', f'better: {want}\n', 1))
@test
def leaves_alone_what_does_more_than_compute():
    def one(case):
        s, want, left = case; d = folder(); put(d, prog=s); r = improve(d, 'prog', 1); has(s, r[0] + r[1], want); same(s, (got(d, 'prog.orb') == s, r[2]), (left, 1 if left else 0))
    cases = [('fn shout(s: str) -> str { ret s + "!" } fn first(s: str) { ret s[0] } fn count(x) { $n = $n + x ret $n } fn at(p) { ret p[0] } fn pid(x) { ret sys(39) + x }\npt shout("a"), first("b"), count(1), at("12345678"), pid(1) > 1\n', 'no function in prog.orb only computes a number from numbers', 1),
             ('fn twice(x) { ret x * 2 }\npt 1\n', 'no function that only computes was asked for anything', 1),
             ('fn f(x) { ret x + 1 }\n\npt f(1)\ny = "a" + 1\n', r"^better: prog.orb, line 4: '\+' needs a string on both sides", 1), ('fn f(x) { ret x + 1 }\npt f(1), g(2)\n', "^better: prog.orb, line 2: function 'g' is never defined", 1),
             ('fn f(x) { ret x + 0 }\ni = 0 while 1 { i = f(i) + 1 & 0xff }\n', r'did not end in this time.*\n(.*\n)*f\(0\.\.511\): [\d.]+ % of its work, the same answer in all 512 cases$', 0), ('fn f(x) { ret x + 0 }\npt f(1)\npoke(8, 1)\n', r'It crashed.*\n(.*\n)*^f\(0\.\.3\): [\d.]+ % of its work, the same answer in all 4 cases$', 0),
             ('fn f(x) { ret x + 0 } fn now() { t = alloc(16) sys(228, 1, t) ret t[1] }\npt f(1), now()\n', 'what it says is different every time', 0),
             ('fn f(x) { ret x + 0 }\npt f(1), source("f")\n', '^nothing better found$', None)]
    for c in cases[:-1]: one(c)
    s, want, _ = cases[-1]; d = folder(); put(d, prog=s); r = improve(d, 'prog', 1); has(s, r[0], want); same('the file', got(d, 'prog.orb'), s)      # another source is another output
@test
def says_what_is_wrong_with_a_goal():
    d = folder(); put(d, lib='fn f(x) { ret x } fn odd(x) { rewrite "fn f(x) { ret 1 }" }\n', bad='fn f(x) { ret x }\npt f(1)\n# and\nfn g(x) { ret "a" + x }\n')
    for s, want in [('fn f(x) { ret 1 }\nfixed fn reward() { ret peek(8) }\n', 'reward\\(\\) has no value: it crashes or never ends'), ('fn f(x) { ret 1 }\nfixed fn reward() { while 1 { x = f(1) } }\n', 'reward\\(\\) has no value: it crashes or never ends'),
                    ('fn f(x) { ret 1 }\n\nfixed fn reward() { ret f(1) + g(1) }\n', "goal.orb, line 3: function 'g' is never defined"), ('fixed fn f(x) { ret 1 }\nfixed fn reward() { ret f(1) }\n', 'no open function in goal.orb'), ('# improve lib.orb: g\nfixed fn reward() { ret 1 }\n', 'no open function in lib.orb'),
                    ('# improve lib.orb: odd\nfixed fn reward() { ret 1 }\n', 'cannot change fn odd\\(x\\)'), ('# improve lib.orb: f\n\nfixed fn reward() { ret f(1) + g(1) }\n', "goal.orb, line 3: function 'g' is never defined"),
                    ('# improve bad.orb: f\nfixed fn reward() { ret 1 }\n', "bad.orb, line 4: '\\+' needs a string on both sides"), ('# improve none.orb: f\nfixed fn reward() { ret 1 }\n', 'cannot read none.orb')]:
        put(d, goal=s); r = improve(d, 'goal', 1); same(s, r[2], 1); has(s, r[1], '^better: .*' + want)
    for args in [], ['x.orb', '0'], ['x.orb', 'abc']: r = sh([ORBIT, 'run', better, *args], cwd=d); same(str(args), (r[0], r[2]), ('', 1)); has(str(args), r[1], 'usage: ')
    r = sh([ORBIT, 'run', better, 'x.orb'], cwd=d); same('no file', r, ('', 'better: cannot read x.orb\n', 1))
@test
def new_code_is_locked_in():
    """a version that would get its reward for deleting files, for writing or for a signal does not get to do it"""
    d = folder(); open(f'{d}/victim', 'w').write('here'); put(d, goal=f'''fn f(x) {{ ret 1 }}
fixed fn reward() {{ n = f(1) if n > 5 {{ sys(87, "{d}/victim") }} if n > 5 && n % 4 == 1 {{ fd = sys(2, "{d}/new", 0x41, 0644) }} if n > 5 && n % 4 == 2 {{ sys(62, sys(110), 9) }} if n > 5 && n % 4 == 3 {{ sys(1, 1, "out\\n", 4) }} if n > 9 {{ ret 9 }} ret n }}
'''); r = improve(d, 'goal', 2); same('ends', r[1:], ('', 0)); same('the files', sorted(os.listdir(d)), ['goal.orb', 'goal.orb~', 'victim']); has('it goes on', r[0], '^reward 1 -> 5 ', ' [1-9][0-9,]* workers started again'); same('no output', '\nout\n' in r[0], False); same('left', left_running(d), [])
@test
def claims_are_tried_before_they_are_believed():
    """after 300 versions this reward gives everything 100 more, but only in the process where that happened"""
    d = folder(); put(d, goal='fn f(x) { ret 1 }\nfixed fn reward() { $asked = $asked + 1 ret (f(1) & 15) + ($asked > 300) * 100 }\n'); r = improve(d, 'goal', 3)
    same('ends', r[1:], ('', 0)); has('what it believes', r[0], '^reward 1 -> 15 ', ' [1-9][0-9,]* claims not confirmed$')
@test
def crashes_and_endless_loops_are_only_bad_versions():
    d = folder(); put(d, goal='''fn sum(p, n) { s = 0 i = 0 while i < n { s = s + p[i] - 1 i = i + 1 } ret s }
$p = alloc(80) i = 0 while i < 10 { $p[i] = i * i + 1 i = i + 1 }
fixed fn reward() { good = 0 n = 0 while n < 10 { want = 0 i = 0 while i < n { want = want + $p[i] i = i + 1 } good = good + (sum($p, n) == want) n = n + 1 } ret good } fixed fn enough() { ret 10 }
'''); r = improve(d, 'goal', 20); same('ends', r[1:], ('', 0)); has('found', r[0], '^reward 1 -> 10 ')
    put(d, goal='fn f(p, n) { ret p[n] }\n$p = alloc(80)\nfixed fn reward() { ret (f($p, 3) == 0) + (f($p, 5) == 1) }\n'); r = improve(d, 'goal', 2); same('ends', r[1:], ('', 0)); has('crashes', r[0], '^[1-9][0-9,]* crashed')
@test
def does_not_overwrite_what_somebody_else_wrote():
    d = folder(); s = 'fn f(x) { ret 1 }\nfixed fn reward() { ret f(1) & 0xffffff }\n'; put(d, goal=s); t = threading.Timer(2, lambda: put(d, goal=s + '# mine\n')); t.start()
    r = improve(d, 'goal', 4); same('stops', r[2], 1); has('why', r[1], 'goal.orb has changed in the meantime.*goal.orb.new'); same('the file', got(d, 'goal.orb'), s + '# mine\n'); same('the new version is there', 'fixed fn reward' in got(d, 'goal.orb.new'), True); same('left', left_running(d), [])
@test
def who_stops_it_keeps_the_best_so_far():
    d = folder(); put(d, goal='fn f(x) { ret 1 }\nfixed fn reward() { ret f(1) & 0xffffff }\n'); c = free.get()
    try:
        p = subprocess.Popen([ORBIT, 'run', better, 'goal.orb', '60'], cwd=d, stdout=subprocess.DEVNULL, preexec_fn=lambda: os.sched_setaffinity(0, {c})); until = time.time() + 20
        while not os.path.exists(f'{d}/goal.orb~') and time.time() < until: time.sleep(.1)
        time.sleep(.2); p.kill(); p.wait()
    finally: free.put(c)
    same('left', left_running(d), []); put(d, use=got(d, 'goal.orb') + 'pt reward() > 1\n'); same('it is better', sh([ORBIT, 'run', f'{d}/use.orb']), ('1\n', '', 0))
@test
def improves_itself():
    """a second better.orb in the running one, with other habits, solves small problems"""
    d = folder(); os.mkdir(f'{d}/goals'); shutil.copy(better, f'{d}/better.orb'); s = open(f'{root}/goals/self.orb').read().replace('RUNS = 256', 'RUNS = 32'); open(f'{d}/goals/self.orb', 'w').write(s)
    r = improve(d, 'goals/self', 8); same('ends', r[1:], ('', 0)); has('it works', r[0], r'^reward -\d+ -> -\d+ ', r'^check: -\d+ -> -\d+$', r'^on cases it has never seen: -\d+ -> -\d+$'); same('its habits are part of it', 'habits' in r[0] or 'reward' in r[0], True)

def main():
    chosen = [t for t in tests if not sys.argv[1:] or any(a in t.__name__ for a in sys.argv[1:])]; bad = 0; lock = threading.Lock()
    def one(t):
        start = time.time()
        try: t(); r = f'ok   {t.__name__.replace("_", " ")}'
        except Fail as e: r = f'FAIL {t.__name__}: {e}'
        except Exception as e: r = f'FAIL {t.__name__}: {type(e).__name__} {e}'
        with lock: print(f'{r} ({time.time() - start:.1f} s)', flush=True)
        return r.startswith('FAIL')
    with ThreadPoolExecutor(os.cpu_count()) as pool: bad = sum(pool.map(one, chosen))
    print(f'better tests FAILED: {bad} of {len(chosen)}' if bad else 'better tests ok'); sys.exit(bad > 0)
if __name__ == '__main__': main()
