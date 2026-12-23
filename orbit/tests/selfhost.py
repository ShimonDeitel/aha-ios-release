"""The compiler written in Orbit, orbit.orb: tests for B1 and B2 of SELF_REWRITE.md.
   Usage: selfhost.py [word...]   run only the tests whose name contains one of the words.
   ORBIT=path picks the compiler that builds the first one. run.sh runs all other tests with the result."""
import ast, glob, os, random, re, resource, struct, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
import tools
from tools import *
FIRST = tools.ORBIT; SOURCE = os.path.abspath(f'{here}/../orbit.orb'); text = open(SOURCE).read()
def compile_with(compiler, out, *more):
    same(f'{compiler} builds orbit.orb', sh([compiler, *more, 'build', SOURCE, '-o', out]), ('', '', 0)); return out
def data(path): return open(path, 'rb').read()
orbit1, orbit2, orbit3 = (f'{top}/orbit{i}' for i in (1, 2, 3))
compile_with(FIRST, orbit1); compile_with(orbit1, orbit2); compile_with(orbit2, orbit3)
tools.ORBIT = orbit2                                          # build() and both() use the compiler that has compiled itself

# ---------- B1: self-hosting ----------
@test
def B1_compiles_itself_to_the_same_bytes():
    same('orbit2 and orbit3', data(orbit2) == data(orbit3), True)
    same('size', 100000 < len(data(orbit2)) < 400000, True)
    d = folder()
    for i, c in enumerate((FIRST, orbit2)):                    # the compiler does not have to be a file: `run` starts it from its source
        same('live', data(compile_with(c, f'{d}/live{i}', 'run', SOURCE)) == data(orbit3), True)
@test
def B1_needs_nothing_but_itself():
    d, r = alone(orbit2); same('usage', (r[0], r[2]), ('', 2))
    shutil.copy(SOURCE, f'{d}/orbit.orb'); same('build', alone(orbit2, 'build', 'orbit.orb', '-o', 'new', keep=d)[1], ('', '', 0))
    same('files', (sorted(os.listdir(d)), data(f'{d}/new') == data(orbit3)), (['new', 'orbit.orb', 'prog'], True))

WORDS = '''fn if else while ret pt rewrite sys alloc peek8 poke8 peek poke struct float int str try within fixed const
函 若 否 当 返 印 改 系 内 取 存 读 写 型 浮 整 文 试 限 固 恒 长 段 寻 址 源 误 保 码 参 串 len cut find addr source why save codesize arg str_at
+ - * / % & | ^ < > <= >= == != && || << >> -> = ! ( ) { } [ ] , : . ; " ' \\ # $ $x $y a b c x y n s f g P S -- ** => := -> float) -> str { } $s: str $f: float
0 1 2 7 10 100 255 4096 0x7f 0x 08 017 1.5 0.25 1e5 3.0e400 1.0e-320 2147483647 2147483648 4294967296 9223372036854775807 18446744073709551615 18446744073709551616
"text" "a\\n\\x41" "" 'a' '\\n' '\\'' '\\x41' '' 'ab' \t \r \n é 世 \x80'''.replace('\n', ' \n ').split(' ')
TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|\w+|\s+|[^\w\s]')
def corpus():
    c = [open(f).read() for f in sorted(glob.glob(f'{here}/../examples/*.orb'))]
    for f in 'values', 'rewrite':                             # every program in the other tests
        for n in ast.walk(ast.parse(open(f'{here}/{f}.py').read())):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and 9 < len(n.value) < 6000 and re.search(r'\b(pt|fn|struct|const|rewrite)\b', n.value): c.append(n.value)
    return c + 2 * re.findall(r'(?m)^(?:fixed )?fn .*(?:\n(?! *(?:fn|fixed|const|struct|#)).*)*', text)
def damaged(rnd, programs):
    t = TOKEN.findall(rnd.choice(programs))
    for _ in range(rnd.choice([0, 1, 1, 1, 2, 2, 3, 5, 9])):
        i, r = rnd.randrange(len(t) + 1), rnd.random()
        if r < .25: del t[i:i+rnd.choice([1, 1, 2, 3, 8])]
        elif r < .5: t[i:i] = [rnd.choice(' \n'), rnd.choice(WORDS), ' ']
        elif r < .7: t[i:i+1] = [rnd.choice(WORDS)]
        elif r < .8: t[i:i] = t[i:i+rnd.randrange(1, 40)]
        elif r < .9: o = TOKEN.findall(rnd.choice(programs)); j = rnd.randrange(len(o) + 1); t[i:i] = o[j:j+rnd.randrange(1, 60)]
        else: s = ''.join(t); j = rnd.randrange(len(s) + 1); t = TOKEN.findall(s[:j] + rnd.choice('"\'\\{}\n$#éß函') + s[j+rnd.randrange(2):])
    return ''.join(t)
def answers(seed):
    """what the first compiler says to a broken program and what this one says must be the same, with and without --force"""
    rnd, programs, d = random.Random(seed), corpus(), folder(); alike = [0]
    def one(k):
        path, r, code = f'{d}/{k}.orb', [], []; open(path, 'w', encoding='utf8').write(jobs[k][0])
        for c in FIRST, orbit2:
            out = f'{d}/{k}.out'; r.append(sh([c, 'build', *jobs[k][1], path, '-o', out], timeout=20) + (os.path.exists(out),)); code.append(data(out) if r[-1][3] else b'')
            if r[-1][3]: os.unlink(out)
        same(f'{" ".join(jobs[k][1])}\n{jobs[k][0]}\n', r[1], r[0]); alike[0] += code[0] == code[1] and code[0] != b''; os.unlink(path)
    jobs = [(damaged(rnd, programs), ['--force'] if rnd.random() < .4 else []) for _ in range(1500)]
    for k in range(len(jobs)): one(k)
    print(f'     seed {seed}: {len(jobs)} programs, {alike[0]} of them compiled to the same bytes by both', flush=True)   # nice to have: orbit.c may be ahead
for seed in range(1, 5):
    def f(seed=seed): answers(seed)
    f.__name__ = f'B1_same_answers_as_the_first_compiler_{seed}'; test(f)
def behaviour(seed):
    """programs that rewrite, try and save themselves do the same, live and built, whichever compiler made them"""
    import rewritefuzz; d = folder()
    for k in range(80):
        wrong, src, _ = rewritefuzz.check(seed * 1000000 + k, [FIRST, orbit2], d)
        if wrong: raise Fail(f'program {seed * 1000000 + k}\n{src}\n=== {wrong}')
for seed in range(1, 5):
    def f(seed=seed): behaviour(seed)
    f.__name__ = f'B1_same_behaviour_as_the_first_compiler_{seed}'; test(f)
@test
def B1_a_program_can_use_the_names_of_the_compiler():
    b = both('''
const MAXFN = 3, STR = "s", TEXT_BASE = 1.5
struct Fn { name: str, next: Var }  struct Var { Fn: Fn }
fn next() { ret 5 }  fn die(a: str) -> str { ret a + "!" }  fn boot() { ret 6 }  fn rewrite_now(next) { ret next * 2 }  fn setup(a, b) { ret a - b }
$here = 7  $text: str = "t"  $nfn = 9  $ntext = 10  $lib = 11
climb = 8 pt rewrite "fn next() { ret 50 + boot() + $here } fn climb(a) { ret a + $nfn } fn use() { ret climb(rewrite_now(3)) } pt use(), setup(5, 3)", why(), next(), climb
v = Var(Fn("n", 0)) v.Fn.next = v pt v.Fn.next.Fn.name + die("x") + $text + STR, MAXFN, TEXT_BASE, $here + $nfn + $ntext + $lib
pt rewrite "core fn climb2(a) { ret a } core const MAXFN2 = MAXFN core fn fold(o: Op, x, y) { ret 0 }", why(), rewrite "fn next() { ret MAXFN * 2 + 1 }", next()
pt rewrite "fn next() { ret climb2(1) }", why()''', '''15 2
0  63 8
nx!ts 3 1.500000 37
0  0 7
4 line 1: function 'climb2' is never defined''')
@test
def B1_same_command_line():
    d = folder(); put = lambda n, s: open(f'{d}/{n}', 'w').write(s); os.mkdir(f'{d}/dir')
    put('ok.orb', 'pt arg(0), arg(1), arg(2), len(arg(3)), arg(-1)\n'); put('empty.orb', ''); put('bad.orb', 'x = y\npt 1\n'); put('nul.orb', 'pt 1\npt 2\0pt 3\n'); put('exit.orb', 'sys(60, 7)\n')
    put('in.orb', 'b = alloc(100) n = sys(0, 0, b, 100) pt str(b, n)\n'); put('-o', 'pt 1\n')
    for c in '''|run|build|run ok.orb|run ok.orb a b c|run ok.orb --force x|run --force ok.orb x|run --force|run --force --force ok.orb|build ok.orb|build ok.orb -o|build ok.orb -o OUT
        |build -o OUT ok.orb|build --force ok.orb -o OUT|build ok.orb -o OUT --force|build ok.orb -o OUT extra|build ok.orb -o OUT -o OUT|run -o OUT ok.orb|foo ok.orb|runx ok.orb|run missing.orb
        |run dir|run empty.orb|build empty.orb -o OUT|run bad.orb|run --force bad.orb|build bad.orb -o OUT|build --force bad.orb -o OUT|run nul.orb|run exit.orb|run in.orb|build ok.orb -o dir
        |build ok.orb -o no/dir|build ok.orb -o /dev/null|build ok.orb -o /dev/full|run ./-o|build ./-o -o OUT'''.split('|'):
        r = []
        for o in FIRST, orbit2:
            r.append(sh([o] + c.split(), cwd=d, input='typed\n')); out = f'{d}/OUT'; r[-1] += (os.path.exists(out) and oct(os.stat(out).st_mode),)
            if r[-1][3]: os.unlink(out)
        same(c, r[1], r[0])
@test
def B1_deep_nesting_on_any_stack():
    """it runs on the stack of its process: with a small one it must still say so instead of crashing"""
    d = folder(); start = 'struct S { a: S }\nfn f(a) { ret a }\nb = alloc(8)\n'
    for limit, fine in (8 << 20, 14000), (2 << 20, 3000), (300 << 10, 200):
        def small(): resource.setrlimit(resource.RLIMIT_STACK, (limit, limit))
        for a, m, z in ('x = ', '(', '1 )'), ('x = ', '- ', '1 '), ('x = ', '!', '1 '), ('', 'if 1 { ', ' }'), ('if 0 { }', ' else if 0 { }', ' '), ('x = ', 'f(', '1 )'), ('x = ', 'b[', '0 ]'), ('x = ', 'S(', '0 )'), ('x = ', 'poke(1, ', '0 )'), ('', 'while 0 { ', ' }'):
            for n, want in (fine, 0), (300000, 1):
                open(f'{d}/n.orb', 'w').write(start + a + m * n + z[:-1] + z[-1] * n)
                same(f'{m} {n} times, stack {limit}', sh([orbit2, 'build', f'{d}/n.orb', '-o', f'{d}/n'], preexec_fn=small)[1:], (('orbit: line 4: nested too deeply\n' if want else ''), want))
@test
def B1_deep_nesting_in_a_rewrite():
    both('''fn f() { ret 0 }
fn deep(n) -> str { a = "(" b = ")" while n > 1 { a = a + a b = b + b n = n / 2 } ret "fn f() { ret " + a + "7" + b + " }" }
pt rewrite deep(8192), why(), f(), rewrite deep(16384), why(), f(), rewrite deep(8192) try f() == 7 && (rewrite deep(16384)) == 5, why(), f()''', '0  7 5 line 1: nested too deeply 7 0  7')
@test
def B1_a_million_lines():
    """the same program as in bench.py; the limit is far above what it takes, about a third of a second"""
    d = folder(); open(f'{d}/big.orb', 'w').write('\n'.join(f'fn f{i}(a, b) {{\n  x = a * {i} + b\n  while x > {i} {{\n    x = x - (a + {i % 7 + 1})\n  }}\n  if x < 0 {{ ret 0 - x }}\n  y = x & 255\n  ret y + b\n}}\n' for i in range(100000)) + '\npt f7(3, 4)\n')
    t = time.time(); same('build', sh([orbit2, 'build', f'{d}/big.orb', '-o', f'{d}/big']), ('', '', 0)); t = time.time() - t
    if t > 5: raise Fail(f'took {t:.1f} s')

# ---------- B2: a running program changes the compiler it carries ----------
POWER = r'"\\x48\\x89\\xc2\\xb8\\x01\\x00\\x00\\x00\\x48\\x85\\xc9\\x7e\\x09\\x48\\x0f\\xaf\\xc2\\x48\\xff\\xc9\\x75\\xf7"'   # rax to the power of rcx
LEARN = '''
fn before(s: str, mark: str, new: str) -> str { at = find(s, mark) ret "core " + cut(s, 0, at) + new + "\\n  " + cut(s, at, len(s)) }
fn power() -> str { ret before(source("core operators"), "op(\\"*\\"", "op(\\"**\\", 11, \\"" + ''' + POWER + ''' + "\\", \\"\\", 0, 0)") }
'''
@test
def B2_a_new_operator():
    both(LEARN + '''
fn cube(x) { ret 0 }
use = "fn cube(x) { ret x ** 3 }  pt 2 ** 10, 3 * 2 ** 3 * 2, 7 ** 0, -2 ** 3, 10 - 2 ** 3 == 2"
pt rewrite use, why(), cube(5)                       # not yet
pt rewrite power(), why()
pt rewrite use, why(), cube(5)
pt rewrite "fn cube(x) { ret x ** 1.5 }", why(), cube(5)
pt rewrite "fn cube(x) { ret x ** }", why(), cube(5)
pt find(source("core operators"), "\\"**\\"") > 0, find(source(), "\\"**\\"")''', '''1 line 1: expected a value 0
0 
1024 48 1 -8 1
0  125
2 line 1: '**' needs integers 125
1 line 1: expected a value 125
1 -1''')
@test
def B2_a_new_keyword_in_both_spellings():
    both(LEARN + '''
fn f(n) { ret 0 }
k = before(source("core keywords"), "word(", "word(\\"除\\", \\"unless\\", K_UNLESS)")
s = before(source("core statement"), "if t ==", "if t == K_UNLESS { next() int_expr() emit(\\"\\\\x48\\\\x85\\\\xc0\\") no = jump(\\"\\\\x0f\\\\x85\\") block() ret label(no) }")
pt rewrite "core const K_UNLESS = 40 " + k + s, why()
pt rewrite "fn f(n) { unless n > 3 { ret n * 100 } 除 n > 10 { unless 0 { ret n } } ret -1 }", why(), f(2), f(7), f(70)
pt rewrite "fn unless(n) { }", why()''', '''0 
0  200 7 -1
1 line 1: expected function name''')
@test
def B2_new_built_in_functions_and_faster_code():
    """a function written as machine code, one in Orbit, and an optimization: / and % of constants are worked out by the compiler"""
    both(LEARN + '''
fn f(a, b) { ret 0 } fn g() { ret 0 } fn h() { ret 0 }
b = before(source("core functions"), "built(", "built(\\"\\", \\"max\\", 2, 2, INT, 0, INLINE, \\"\\\\x59\\\\x48\\\\x39\\\\xc1\\\\x48\\\\x0f\\\\x4f\\\\xc1\\") built(\\"倒\\", \\"reverse\\", 1, 1, STR, STR, LIBRARY, \\"backwards\\")")
pt rewrite b + " core fn backwards(s: str) -> str { r = \\"\\" i = len(s) while i { i = i - 1 r = r + cut(s, i, i + 1) } ret r }", why()
pt rewrite "fn f(a, b) { pt reverse(\\"live\\"), 倒(str(a)) ret max(a, b) * 2 }", why() x = f(123, 4) y = f(-5, -6) pt x, y
size = codesize() rewrite "fn g() { ret 1000 / 7 % 5 }" slow = codesize() - size
pt rewrite before(source("core fold"), "if c ==", "if (c == '/' || c == '%') && y > 0 { if c == '/' { $folded = x / y } else { $folded = x % y } ret 1 }"), why()
size = codesize() rewrite "fn h() { ret 1000 / 7 % 5 }" fast = codesize() - size
pt g(), h(), fast < slow''', '''0 
0 
evil 321
evil 5-
246 -10
0 
2 2 1''')
@test
def B2_refused_changes_leave_everything_as_it_was():
    both(LEARN + '''
fn f(x) { ret x * 2 + 1 }
fn probe() { ret 0 }
fn right() { e = rewrite "fn probe() { ret 2 + 3 * 4 - 7 / 2 }" r = probe() rewrite "fn probe() { ret 0 }" ret e == 0 && r == 11 && f(3) == 7 && probe() == 0 }
fn intact(e, size, ops: str) { w = why() pt e, w + " |", codesize() == size && source("core operators") == ops && right() }
fn attempt(s: str) { size = codesize() ops = source("core operators") intact(rewrite s, size, ops) }
fn careful(s: str) { size = codesize() ops = source("core operators") intact(rewrite s try right() within 200, size, ops) }
attempt("core fn operators() { op( }")
attempt("core fn fold(o: Op, x, y) { ret nowhere(x) }")
attempt("core fn fold(o: Op, x, y) { ret f(x) }")                   # the names of the program are not those of the compiler
attempt("core fn climb(a, b) { ret 0 }")
attempt("core fn fold(o: str, x, y) { ret 0 }")
attempt("core fn rewrite_now(s: str) { ret 0 }")
attempt("core fn len(s: str) { ret 0 }")
attempt("core const MAXVAR = 9999")
attempt("core struct Op { x }")
attempt("core $here: str")
attempt("core core fn fold(o: Op, x, y) { ret 0 }")
attempt("core 5") attempt("core pt 5") attempt("fn f(x) { core fn g() { } }")
attempt("core fn hook(name: str, nargs) { ret rewrite \\"\\" }")
attempt("core fn operators() { ret save() }")
attempt(power() + " fn f(x) { ret x ** ; }")                        # a good change in a unit that is wrong further on
attempt(power() + " fn f(x) { ret x + nowhere(1) }")
attempt(power() + " fn f(x) { ret x ** 2 }")                        # it takes effect behind the unit, not within
careful("core fn characters() { ret peek(0) }")
careful("core fn keywords() { while 1 { } }")
careful("core fn fold(o: Op, x, y) { $folded = 6 ret 1 }")
careful("core fn primary() { ret die(E_SYNTAX, \\"I am broken\\") }")
careful("core fn next() { ret 0 }")
careful("core fn setup() { ret sys(62, sys(110), 9) }")
careful("core fn climb(min) { ret climb(min) }")
careful("core fn e32(v) { $here = $here + 4 }")
pt rewrite power() try right() within 200, why(), rewrite "fn f(x) { ret x ** 5 }", why(), f(2)
''', '''1 line 1: expected a value | 1
4 line 1: function 'nowhere' is never defined | 1
4 line 1: function 'f' is never defined | 1
3 line 1: 'climb' has a different argument count elsewhere | 1
3 line 1: 'fold' was defined with other types | 1
3 line 1: 'rewrite_now' is fixed and cannot be replaced | 1
3 line 1: 'len' is built in | 1
3 line 1: 'MAXVAR' has another value since line LINE | 1
3 line 1: struct 'Op' already exists with other fields | 1
2 line 1: '$here' has another type | 1
1 line 1: expected a definition after core | 1
1 line 1: expected a definition after core | 1
1 line 1: expected a definition after core | 1
1 line 1: definitions go at the top level | 1
1 line 1: the compiler cannot do this to itself while it runs | 1
1 line 1: the compiler cannot do this to itself while it runs | 1
1 line AFTER: expected a value | 1
4 line AFTER: function 'nowhere' is never defined | 1
1 line AFTER: expected a value | 1
7 compiling the candidate crashed: bad memory address (signal 11) | 1
8 still running after 200 ms | 1
6 the check did not hold | 1
6 the check did not hold | 1
6 the check did not hold | 1
7 compiling the candidate crashed: a system call that is not allowed in a trial (signal 31) | 1
7 the candidate crashed: bad memory address (signal 11) | 1
6 the check did not hold | 1
0  0  32'''.replace('LINE', str(text[:text.index('MAXVAR = ')].count('\n') + 1)).replace('AFTER', str(re.search(r'(?m)^fn operators\(\).*?\n}', text, re.S)[0].count('\n') + 2)))
@test
def B2_what_protects_the_program_cannot_be_changed():
    """Undoing a refused rewrite, trials and saving must work whatever the program has done to its compiler. So
       these functions are fixed, and so is everything they use, except where they call the compiler proper."""
    code = re.sub(r'#.*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])\'', lambda m: '' if m[0][0] == '#' else '0', text); body, fixed = {}, set()
    for m in re.finditer(r'(?m)^(fixed )?fn (\w+)\((?:.*\} *$|(?:.*\n)*?\})', code): body[m[2]] = m[0]; fixed |= {m[2]} if m[1] else set()
    same('found them', (sorted(body), {'rewrite_now', 'rollback', 'commit', 'trial_begin', 'trial_end', 'save_program'} <= fixed), (sorted(set(re.findall(r'(?m)^(?:fixed )?fn (\w+)', code))), True))
    for f in sorted(fixed):
        for g in re.findall(r'(?<![\w.$])(\w+)\(', body[f]):
            if g in body and g not in fixed | {'setup', 'builtins', 'hoist', 'unit', 'runtime', 'start_code'}: raise Fail(f'{f} is fixed and uses {g}, which is not')
    n = len(fixed); names = '", "'.join(sorted(fixed))
    b = both('bad = 0\n' + ''.join(f's = source("core {f}") if len(s) < 9 || (rewrite "core " + cut(s, 6, len(s))) != 3 || find(why(), "is fixed and cannot be replaced") < 0 {{ pt "{f}", why() bad = bad + 1 }}\n' for f in sorted(fixed)) + 'pt bad', '0')
@test
def B2_every_other_function_can_be_replaced():
    """the running compiler compiles all of its own functions, twice, and afterwards still compiles everything"""
    names = [m for m in re.findall(r'(?m)^fn (\w+)\(', text) if m != 'command_line']
    both('fn f(x) { ret 0 }\nbad = 0 round = 0\nwhile round < 2 {\n' + ''.join(f'if rewrite "core " + source("core {n}") {{ pt "{n}", why() bad = bad + 1 }}\n' for n in names) + '''round = round + 1 }
pt bad, rewrite "struct P { a, x: float, s: str } const K = 3 fn f(x) { p = P(x, 1.5, \\"abc\\") t = 0 while x > 0 { if x % 2 && x != 5 { t = t + x * K } x = x - 1 } ret t + int(p.x * 2.0) + len(p.s + str(p.a)) + int(\\"12\\") }", why(), f(10)''', f'0 0  {(1+3+7+9)*3 + 3 + 5 + 12}')
@test
def B2_a_thousand_versions_of_the_compiler():
    """every version gives ** another meaning, and the program uses each one"""
    both(LEARN + '''
fn f(x) { ret 0 }
rewrite power() s = source("core operators") at = find(s, "op(\\"**\\"") end = find(s, "\\n", at) i = 1 bad = 0 size = codesize()
while i <= 1000 {
  e = rewrite "core " + cut(s, 0, at) + "op(\\"**\\", 11, \\"\\\\x48\\\\x0f\\\\xaf\\\\xc1\\\\x48\\\\x69\\\\xc0" + "\\\\x" + hex(i & 255) + "\\\\x" + hex(i >> 8) + "\\\\x00\\\\x00\\", \\"\\", 0, 0)" + cut(s, end, len(s))   # imul rax,rcx; imul rax,rax,i
  if e || (rewrite "fn f(x) { ret x ** 3 }") || f(5) != 15 * i { bad = bad + 1 }
  i = i + 1
}
fn hex(n) -> str { ret cut("0123456789abcdef", n / 16, n / 16 + 1) + cut("0123456789abcdef", n % 16, n % 16 + 1) }
pt i, bad, f(1), (codesize() - size) / 1000 < 4000, len(source("core operators")) < 6000''', '1001 0 3000 1 1')
@test
def B2_the_saved_program_keeps_its_compiler():
    src = LEARN + '''
fn starts() { ret 0 }
fn cube(x) { ret 0 }
runs = starts() pt runs, find(source("core operators"), "\\"**\\"") > 0
if runs == 0 { pt rewrite "core fn extra() { } core const EXTRA = 1, MORE = ',' core struct Extra { a, b: Extra } core $extra: float " + power(), why() }
pt rewrite "fn cube(x) { ret x ** " + str(3 + runs) + " }", why(), cube(5)
pt len(source("core extra")), len(source("core Extra")), rewrite "core fn extra() { $extra = 1.5 e = Extra(EXTRA + MORE, 0) ret e.a }", why()
pt rewrite "fn starts() { ret " + str(runs + 1) + " }", save(), why()
'''
    b = build(src); last = '0 0 \n'
    same('first', sh([b]), ('0 0\n0 \n0  125\n14 28 0 \n' + last, '', 0))
    for i in range(1, 4): same('next', sh([b]), (f'{i} 1\n0  {5**(3+i)}\n62 28 0 \n' + last, '', 0))
    d, r = alone(b); same('alone', r, ('4 1\n0  78125\n62 28 0 \n' + last, '', 0)); same('files', os.listdir(d), ['prog'])
    r = sh([orbit2, 'run', b + '.orb']); same('source file', (r[0].split('\n')[-2], r[2]), ('0 9 a program that has changed its compiler can only be saved as a built one', 0)); same('left alone', open(b + '.orb').read(), src)
DAMAGE = open(f'{here}/corefuzz.orb').read()
for seed in range(1, 5):
    def f(seed=seed):
        if DAMAGE.count('$seed = 1 ') != 1: raise Fail('no place for the seed')
        b = build(DAMAGE.replace('$seed = 1 ', f'$seed = {seed} ')); out, err, code = sh([b] if seed % 2 else [orbit2, 'run', b + '.orb'], timeout=120)
        if code or err or not out.endswith('corefuzz ok\n'): raise Fail(f'seed {seed}: exit {code}\n{out[-1500:]}{err[-500:]}')
    f.__name__ = f'B2_random_damage_to_its_compiler_{seed}'; test(f)
@test
def B2_the_compiler_written_in_C_says_what_to_use():
    d = folder(); open(f'{d}/a.orb', 'w').write('pt rewrite "core fn next() { }", why()\n'); open(f'{d}/b.orb', 'w').write('core fn next() { }\n')
    want = "this compiler is written in C, so a program cannot change it: use the one in orbit.orb"
    if b'written in C' in data(FIRST): same('in C', (sh([FIRST, 'run', f'{d}/a.orb']), sh([FIRST, 'run', f'{d}/b.orb'])), ((f'3 line 1: {want}\n', '', 0), ('', f'orbit: line 1: {want}\n', 1)))
    same('in a file', sh([orbit2, 'run', f'{d}/b.orb']), ('', 'orbit: line 1: a program changes its compiler while it runs: give this definition to rewrite\n', 1))
run_tests('self-hosting tests')
