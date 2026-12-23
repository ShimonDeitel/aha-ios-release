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
"text" "a\\n\\x41" "" 'a' '\\n' '\\'' '\\x41' '' 'ab' 'a'} {'}' '{'} '"'} '\\'} '\\ '\\' '# \t \r \n é 世 \x80'''.replace('\n', ' \n ').split(' ')
WORDS += [f'const Q{i} = {v} const Q{i} = {v}' for i, v in enumerate(('str_at(5)', 'addr("a")', 'str_at(addr("a"))', '"a" + "b"', 'rewrite "fn f(x) { }"', '(rewrite "" try 1)', 'source()', "'}'", 'len("a")', 'peek(1)', 'arg(0)', 'f(1)', '- -1'))]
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
# the one thing that they cannot say in the same words
CORE_IN_C = 'this compiler is written in C, so a program cannot change it: use the one in orbit.orb'
CORE_IN_FILE = 'a program changes its compiler while it runs: give this definition to rewrite'
def answers(seed):
    """what the first compiler says to a broken program and what this one says must be the same, with and without --force"""
    rnd, programs, d = random.Random(seed), corpus(), folder(); alike = [0]
    def one(k):
        path, r, code = f'{d}/{k}.orb', [], []; open(path, 'w', encoding='utf8').write(jobs[k][0])
        for c in FIRST, orbit2:
            out = f'{d}/{k}.out'; said = sh([c, 'build', *jobs[k][1], path, '-o', out], timeout=20); r.append((said[0], said[1].replace(CORE_IN_C, CORE_IN_FILE), said[2], os.path.exists(out))); code.append(data(out) if r[-1][3] else b'')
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
def B2_tables_have_room_and_limits():
    both(LEARN + '''
fn f(x) { ret 0 }
fn many(n, a: str, b: str, c: str) -> str { s = "" i = 0 while i < n { s = s + a + str(i) + b + str(i) + c i = i + 1 } ret s }
k = source("core keywords") b = source("core functions") o = source("core operators")
fn words(k: str, n) -> str { ret before(k, "word(", many(n, "word(\\"w", "x\\", \\"w", "\\", K_PRINT) ")) }
fn functions(b: str, n) -> str { ret before(b, "built(", many(n, "built(\\"", "f\\", \\"f", "\\", 1, 1, INT, INT, INLINE, \\"\\\\x48\\\\xff\\\\xc0\\") ")) }
fn check(e) { w = why() pt e, cut(w, find(w, ":"), 50), source("core keywords") == $k, source("core functions") == $b, source("core operators") == $o, rewrite "fn f(x) { ret len(cut(\\"abcdef\\", 1, 3)) + x * 7 % 4 }", f(5) }
$k: str $b: str $o: str $k = k $b = b $o = o
pt rewrite words(k, 400), rewrite functions(b, 900), why()
$k = source("core keywords") $b = source("core functions") pt len($k) > 10000, len($b) > 50000
pt rewrite "fn f(x) { w7 5 w399x 6 ret f899(f1(x)) * 2 }", why(), f(1)
check(rewrite words(k, 1200))
rewrite "core " + b rewrite "core " + k $b = b $k = k
check(rewrite functions(b, 1200))
check(rewrite before(o, "op(", many(600, "op(\\"@\\", 1, \\"", "\\", \\"", "\\", 0, 0) ")))
check(rewrite before(o, "op(", "op(\\"<-\\", 1, \\"\\", \\"\\", 0, 0)"))
check(rewrite before(o, "op(", "op(\\"***\\", 1, \\"\\", \\"\\", 0, 0)"))
check(rewrite before(o, "op(", "op(\\"é\\", 1, \\"\\", \\"\\", 0, 0)"))
check(rewrite "core fn functions() { ret die(E_CHANGED, \\"not today\\") }")
check(rewrite before(o, "op(", "op(\\"@\\", 9, \\"\\\\x48\\\\x01\\\\xc8\\\\x48\\\\xd1\\\\xf8\\", \\"\\", 0, 0)")) $o = source("core operators")
pt rewrite "fn f(x) { ret x @ 9 * 2 }", why(), f(8)''', '''0 0 
1 1
0  5
6
6
5 : too many keywords 1 1 1 0 5
5 : too many built-in functions 1 1 1 0 5
5 : too many operators 1 1 1 0 5
1 : '<-' cannot be an operator: that is one c 1 1 1 0 5
1 : '***' cannot be an operator: that is one  1 1 1 0 5
1 : 'é' cannot be an operator: that is one c 1 1 1 0 5
3 : not today 1 1 1 0 5
0  1 1 0 0 5
0  13''')
@test
def B2_taking_something_out_of_the_language():
    of = lambda name: re.search(rf'(?m)^fn {name}\(\).*?\n}}', text, re.S)[0]; f = of('functions')
    last = (of('builtins') + f[:f.index('built("寻"')] + f[f.index('built("源"'):]).count('\n') + 1       # the refused text has that many lines
    both('''fn f() { ret len(cut("abcdef", 1, 3)) }
s = source("core functions") at = find(s, "built(\\"段\\"") end = find(s, "built(\\"寻\\"") k = source("core keywords") w = find(k, "word(\\"印\\"")
pt rewrite "core " + cut(s, 0, at) + cut(s, end, len(s)), why(), f()
pt rewrite "fn g() { ret cut(5) }", why()
pt rewrite "fn g() { ret find(\\"abc\\", \\"c\\") + len(source(\\"f\\")) }", why()
pt rewrite "fn cut(s: str) -> str { ret s + s } fn g() { ret len(cut(\\"abc\\")) } pt g()", why()
pt rewrite "core " + source("core functions"), why(), rewrite "pt cut(\\"xyz\\")", why()
pt rewrite "core " + cut(k, 0, w) + cut(k, find(k, "word(\\"改\\""), len(k)), rewrite "pt 5", why()
pt rewrite "core " + k, rewrite "pt 5", why()
b = source("core builtins") b = cut(b, 0, len(b) - 1) + " die(E_CHANGED, \\"not today\\") }"      # fails when it has already taken `find` away
pt rewrite "core " + b + " core " + cut(s, 0, end) + cut(s, find(s, "built(\\"源\\""), len(s)), why()
long = "# a comment\\n" while len(long) < 20000 { long = long + long }      # goes where the refused text was
pt rewrite long + "fn g() { ret find(\\"a source\\", \\"c\\") }", why(), rewrite "pt g(), find(\\"abc\\", \\"c\\")", why()''', '''0  2
4 line 1: function 'cut' is never defined
0 
6
0 
0  xyzxyz
0 
0 4 line 1: unknown variable 'pt'
0 5
0 
3 line LAST: not today
0  6 2
0 '''.replace('LAST', str(last)))
@test
def B2_the_index_of_the_library():
    """thousands of new functions and a string that looks like definitions; when there are more than fit, saving is refused"""
    b = build(LEARN + '''
fn starts() { ret 0 }
fn f() { ret 0 }
fn grow(from, to) { s = "" i = from while i < to { t = "" while i < to && len(t) < 3000 { t = t + ("core fn more" + str(i) + "() { ret " + str(i) + " } ") i = i + 1 } s = s + t } ret rewrite s }
runs = starts() pt runs
if runs == 0 {
  pt grow(0, 3000), rewrite before(source("core functions"), "built(", "built(\\"乙\\", \\"more\\", 0, 0, INT, 0, LIBRARY, \\"told\\")") + "\\ncore const NOTE = \\"\\nfn keywords( {\\nconst K_FN = 5\\n\\", LAST2 = 77  core fn told() { ret more2999() + NOTE[1] + LAST2 }", why()
}
pt rewrite "fn f() { ret more() + 乙() }", why(), f()
pt rewrite "fn starts() { ret " + str(runs + 1) + " }", save(), why()
if runs == 1 { pt grow(3000, 9000), f(), save(), why() }
''')
    same('first', sh([b]), ('0\n0 0 \n0  6356\n0 0 \n', '', 0))
    same('second', sh([b]), ('1\n0  6356\n0 0 \n0 6356 5 the saved program would not compile: line 2: too many definitions in the compiler\n', '', 0))
    same('third', sh([b]), ('2\n0  6356\n0 0 \n', '', 0))
@test
def B2_what_protects_the_program_cannot_be_changed():
    """Undoing a refused rewrite, trials and saving must work whatever the program has done to its compiler. So
       these functions are fixed, and so is everything they use, except where they call the compiler proper."""
    code = re.sub(r'#.*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])\'', lambda m: '' if m[0][0] == '#' else '0', text); body, fixed = {}, set()
    for m in re.finditer(r'(?m)^(fixed )?fn (\w+)\((?:.*\} *$|(?:.*\n)*?\})', code): body[m[2]] = m[0]; fixed |= {m[2]} if m[1] else set()
    same('found them', (sorted(body), {'rewrite_now', 'rollback', 'commit', 'trial_begin', 'trial_end', 'save_program'} <= fixed), (sorted(set(re.findall(r'(?m)^(?:fixed )?fn (\w+)', code))), True))
    for f in sorted(fixed):
        for g in re.findall(r'(?<![\w.$])(\w+)\(', body[f]):
            if g in body and g not in fixed | {'setup', 'builtins', 'hoist', 'unit', 'runtime', 'start_code', 'global', 'test_program', 'test_values'}: raise Fail(f'{f} is fixed and uses {g}, which is not')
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
def B2_only_the_check_can_say_yes():
    """a candidate does not pass by calling what reports the result, nor by calling any other function of the compiler instead of the right one"""
    both("""fn f(n) { ret n } fn g(n) -> str { ret "" }
fixed fn counts() { ret int("5") == 5 && sys(60, 3) }                                   # neither of these can ever say yes: at the end they leave the trial
fixed fn compiles() { ret (rewrite "fn g(n) -> str { ret str(f(n) + 1) }") == 0 && g(4) == "5" && sys(60, 3) }
fn num_does(what: str) { e = rewrite "core fn num(s: str) { " + what + " }" try counts() pt e, why() }
num_does("ret 5") num_does("report_back(0, V_PASSED, 0)") num_does("report_back(5, V_REFUSED, 0)") num_does("trial_verdict(0, 1)") num_does("trial_verdict(1, 0)") num_does("report_back(take_secret(), V_PASSED, 0)")
$n = alloc(80) $first: str
fn calls(slot: str) {                                                                    # instead of the right one, 8 * f
  s = source("core call_slot") at = find(s, "8 * f") e = rewrite "core " + cut(s, 0, at) + slot + cut(s, at + 5, len(s)) try compiles() within 100
  $n[e] = $n[e] + 1 if e < 6 || e > 8 { pt "slot", slot, e, why() }
}
calls("8 * f") pt why()
d = 0 - 320 while d < 320 { calls("8 * f + " + str(8 * d)) d = d + 1 }                   # each function that comes d places after the right one
k = 0 while k < 40 { calls(str(k) + " * f") k = k + 1 }
pt $n[6] + $n[7] + $n[8], $n[7] > 300, g(4) + "", rewrite "fn g(n) -> str { ret str(f(n) + 1) }", g(4)""", """7 the candidate ended the process with exit code 3
7 the candidate ended the process with exit code 0
7 the candidate ended the process with exit code 0
7 the candidate ended the process with exit code 0
7 the candidate ended the process with exit code 0
7 the candidate ended the process with exit code 0
the candidate ended the process with exit code 3
681 1  0 5""")
@test
def B2_no_call_by_mistake_gets_past_the_test_start():
    """A program has changed its compiler without trying it, and that now calls a wrong function: here each of its functions once, and those
       that write files with many arguments. What becomes of the running program is not defined, but its file is the old one or a good one"""
    first = build("""fn f() { ret 1 }
if arg(1) == "check" { a = rewrite "fn f() { ret 2 }" try f() == 2 pt a, f(), save() }
else { a = rewrite "fn f() { ret 3 }" try f() == 3 a = rewrite "core fn num(s: str) { " + arg(1) + " }" pt a a = int("5") }"""); old = data(first); calls = []
    for name, params, ret in re.findall(r'(?m)^(?:fixed )?fn (\w+)\(([^)]*)\)( -> \w+)?', text):
        types = [p.partition(': ')[2] for p in params.split(', ') if p]; sets = [[{'str': '""', 'float': '0.0'}.get(t, '0') for t in types]]
        if name in ('replace_file', 'write_elf', 'test_file', 'identify'):
            some = '0', '1', 'addr("junk")', '$here', 'CODE_BASE', '4'; sets += [[some[(i * 7 + k * (i // 6 + 1)) % 6] for k in range(len(types))] for i in range(36)] if types else []
        calls += [(f'x = {name}({", ".join(a)}) ret 0' if ret else f'ret {name}({", ".join(a)})') for a in sets]
    def run(call):
        d = folder(); copy(first, f'{d}/prog'); out = sh(['timeout', '-s', 'KILL', '5', './prog', call], cwd=d)[0]; same(f'{call}: adopted', out[:1], '0')
        if data(f'{d}/prog') != old:
            for i in range(2): same(f'{call}: use {i + 1} of the file', sh(['./prog', 'check'], cwd=d), ('0 2 0\n', '', 0))
        shutil.rmtree(d)
    with ThreadPoolExecutor(os.cpu_count()) as pool: list(pool.map(run, calls))
    same('calls', len(calls) > 400, True)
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
REPLACEABLE = [n for n in re.findall(r'(?m)^fn (\w+)\(', text) if n not in ('command_line', 'launch', 'later', 'stack_limit')]     # those are only for the compiler as a program
def damage_with(seed, code):
    """corefuzz.orb with this seed, for all functions that a program can replace"""
    code, n = re.subn(r'(?m)^\$seed = 1 .*$', f'$seed = {seed}', code); code, k = re.subn(r'(?m)^\$names = ".*$', '$names = "' + ' '.join(REPLACEABLE) + ' "', code)
    if (n, k) != (1, 1): raise Fail('corefuzz.orb has no place for the seed or the names')
    return code
for seed in range(1, 5):
    def f(seed=seed):
        b = build(damage_with(seed, DAMAGE)); out, err, code = sh([b] if seed % 2 else [orbit2, 'run', b + '.orb'], timeout=120)
        if code or err or not out.endswith('corefuzz ok\n'): raise Fail(f'seed {seed}: exit {code}\n{out[-1500:]}{err[-500:]}')
    f.__name__ = f'B2_random_damage_to_its_compiler_{seed}'; test(f)
@test
def B2_the_compiler_written_in_C_says_what_to_use():
    d = folder(); open(f'{d}/a.orb', 'w').write('pt rewrite "core fn next() { }", why()\n'); open(f'{d}/b.orb', 'w').write('core fn next() { }\n')
    if b'written in C' in data(FIRST): same('in C', (sh([FIRST, 'run', f'{d}/a.orb']), sh([FIRST, 'run', f'{d}/b.orb'])), ((f'3 line 1: {CORE_IN_C}\n', '', 0), ('', f'orbit: line 1: {CORE_IN_C}\n', 1)))
    same('in a file', sh([orbit2, 'run', f'{d}/b.orb']), ('', f'orbit: line 1: {CORE_IN_FILE}\n', 1))
# ---------- B2: whatever a program does to its compiler, the file it saves can go on ----------
GOES_ON = """fn starts() { ret 0 } fn f() { ret 0 }
fd = sys(2, "log", 0x441, 0644) sys(1, fd, "x", 1) sys(3, fd)   # every start leaves a mark
pt "start", starts()
if arg(1) == "check" {                                          # what a program needs to go on: rewrite, try, save, also with another change of its compiler
  a = rewrite "fn f() { ret 1 }" pt a, f()
  a = rewrite "fn f() { ret 2 }" try f() == 2 pt a, f()
  a = rewrite "fn f() { ret 3 }" try f() == 2 pt a, f()
  a = rewrite "fn starts() { ret " + str(starts() + 1) + " }" b = save() pt a, b, why()
  s = source("core keyword") a = rewrite "core " + cut(s, 0, len(s) - 1) + " }" b = save() pt a, b, why()
  a = rewrite "fn f() { ret half(9.0) } fn half(x: float) { ret int(x / 2.0) }" pt a, f()
} else if len(arg(1)) {                                         # a change of its compiler, without trying it. If that cannot be saved: undo it
  s = source("core " + arg(1)) at = find(s, arg(2)) t = arg(3)
  if len(arg(2)) { t = cut(s, 0, at) + t + cut(s, at + len(arg(2)), len(s)) }
  if at < 0 || !len(s) { pt "not found" sys(231, 1) }
  a = rewrite "fn starts() { ret 1 }" b = rewrite "core " + t c = save() pt a + b, c, why()
  if c && !len(arg(4)) { b = rewrite "core " + s c = save() pt b, c, why() }
}
"""
CHECKED = '0 1\n0 2\n6 2\n0 0 \n0 0 \n0 4\n'
def goes_on(d, what, starts=1):
    """the program in this folder starts, rewrites itself, tries, and saves, twice in a row"""
    for i in range(2): same(f'{what}: use {i + 1} of the saved file', sh(['./prog', 'check'], cwd=d), (f'start {starts + i}\n{CHECKED}', '', 0))
def change(first, *change, want):
    """one change of its compiler by a running program; the file must be the old one if it is refused, and good in any case. A ! behind the
       code: the running compiler can no longer make calls, so it cannot be changed back either. All depends on the file, which is still the old one"""
    d = folder(); copy(first, f'{d}/prog'); old = data(f'{d}/prog'); what = ' | '.join(change)
    if want.endswith('!'):
        out, err, code = sh(['./prog', *change, 'leave it'], cwd=d); same(f'{what}\n{out}{err}', (out[:12], out.count('\n'), err, code), (f'start 0\n0 {want[0]} ', 2, '', 0))
        same(f'{what}: files and starts', (left_running(d), sorted(os.listdir(d)), open(f'{d}/log').read(), data(f'{d}/prog') == old), ([], ['log', 'prog'], 'x', True)); goes_on(d, what, 0); return out.split('\n')[1]
    out, err, code = sh(['./prog', *change], cwd=d)
    lines = out.split('\n'); same(f'{what}\n{out}{err}', (lines[0], lines[1].split(' ')[:2], err, code, len(lines)), ('start 0', ['0', want], '', 0, 3 if want == '0' else 4))
    same(f'{what}: processes left', left_running(d), [])
    if want != '0': same(f'{what}: undone', lines[2], '0 0 ')
    same(f'{what}: files and starts', (sorted(os.listdir(d)), open(f'{d}/log').read(), data(f'{d}/prog') != old), (['log', 'prog'], 'x', True)); goes_on(d, what); return lines[1]
def changes(first, table):
    table = [[x.replace('\\|', '|') for x in l.split(' | ')] for l in table.strip('\n').split('\n')]
    with ThreadPoolExecutor(os.cpu_count()) as pool: return list(pool.map(lambda r: change(first, *r[1:], want=r[0]), table))
@test
def B2_a_compiler_that_would_lock_the_program_out_is_not_saved():
    """What save() has to answer | function | what is replaced in it, nothing for all of it | by what. The change is
       made without trying it, as a careless program would do. Most of these do no harm until the new file is started."""
    changes(build(GOES_ON), r"""
7 | boot |  | fn boot() { ret 1 }
7 | boot |  | fn boot() { ret peek(0) }
7 | boot |  | fn boot() { while 1 { } }
7 | boot |  | fn boot() { while 1 { pt "x" } }
7 | boot |  | fn boot() { sys(231, 0) }
7 | boot |  | fn boot() { sys(231, 3) }
7 | boot |  | fn boot() { sys(62, sys(110), 15) }
7 | boot |  | fn boot() { if !sys(56) { while 1 { } } sys(231, 3) }
7 | boot |  | fn boot() { pt "(orbit test passed)" sys(231, 0) }
7 | boot | sys(SYS_close, fd) } | sys(SYS_close, fd) } peek(0)
7 | boot | "/proc/self/exe" | "/etc/passwd"
7 | boot | origin(fd, name) | 
7 | boot | if !map(WORK, STACK_CAP, 3, FIXED \| NOREPLACE) { no_room() } | 
7 | boot | if !map(WORK | if map(WORK
0 | boot | + 16 | + 8
7 | start_code | if $carries && file { | if 0 {
7 | start_code | lib_slot("boot") | lib_slot("wake")
7 | start_code | has("test_start") | 0
7 | start_code | lib_slot("test_start"), 0) | lib_slot("test_start"), 0) emit("\x0f\x0b")
7 | start_code | if $carries { enter_unit() } else | 
7 | start_code | ret runs_at(start) | ret runs_at(start) + 1
7 | start_code | ret runs_at(start) | ret 0
7 | start_code | if $carries { hand_over(file) } | 
7 | start_code | hand_over(file) | hand_over(0)
7 | start_code | \x48\x89\x24\x25 | \x48\x89\x04\x25
5 | start_code | fn start_code(file) { | fn start_code(file) { die(E_LIMIT, "no")
7 | runtime | emit("\x48\x83\xec\x28 | emit("\xcc\x48\x83\xec\x28
7 | runtime | emit("\xc9\xc3") | emit("\xc3")
7 | runtime | \xff\xd1 | \xff\xd0
7 | runtime | e32(STACK_TOP) | e32(0)
7 | rewriting | hook("trial_end", 3) | movimm(0)
7 | rewriting | patch(jump("\x0f\x88"), check) | patch(jump("\x0f\x89"), check)
7 | rewriting | hook("rewrite_now", 1) | movimm(0)
7 | rewriting | hook("trial_verdict", 2) | 
7 | hook | + 8 * f) | + 8 * f + 8)
7 | hook | + 8 * f) | + 10 * f)
7! | call_slot | 8 * f | 10 * f
7! | call_slot | 8 * f | 8 * f + 8
9 | unit | fn unit(text) { | fn unit(text) { if $quiet && $first { report_back(0, V_PASSED, 0) }
9 | unit | fn unit(text) { | fn unit(text) { if $quiet && $first { report_back(5, V_REFUSED, 0) }
7 | function | F.defined = 1 | F.defined = 6
7 | enter_unit | \x74\x04 | \x75\x04
7 | system_call | while | while 0 &&
7 | literal_end | poke(at - 8, d - at) | poke(at - 8, d - at + 1)
7 | char_out | runs_at(at) | at
4 | keywords | "pt" | "print"
7 | functions | 1, 1, INT, STR, INLINE, "\x48 | 1, 1, INT, STR, INLINE, "\x90\x31\xc0\xc3\x48
7 | operators | \x48\x01\xc8 | \x48\x29\xc8
7 | operators | \x48\xd3\xf8 | \x48\xd3\xe8
7 | operators | \xf2\x0f\x59\xc1 | \xf2\x0f\x58\xc1
7 | unit | lib_slot("boot") if has("save_program") \|\| $altered { lib_slot("test_start") } | 
7 | unit | has("save_program") \|\| $altered | 0
7 | unit | $entry = runs_at($top_at) | $entry = runs_at($top_at) + 1
7 | hoist | pass < 3 | pass < 0
7 | hoist | $lib = 0 | $lib = 7
7 | in_library | if !$indexed { ret 0 } | ret 0
7 | source_of | $text + at, size) | $text + at, size - 1)
7 | argument | n = n + 1 | n = n + 3
4 | global | F.defined = GLOBAL | F.defined = 0
7 | test_values |  | fn test_values() { ret 0 }
7 | test_program |  | fn test_program() -> str { ret "" }
7 | test_program |  | fn test_program() -> str { ret "x = )" }
0 | test_program |  | fn test_program() -> str { ret "save()" }
""")
@test
def B2_a_test_start_says_what_went_wrong():
    first = build(GOES_ON); says = lambda *c: change(first, *c, want='7')[4:]; it = 'the new file failed its test start: '
    for boot, want in (('ret peek(0)', 'bad memory address (signal 11)'), ('while 1 { pt "x" }', 'too much output (signal 25)'), ('ret sys(83, "new", 0777)', 'a system call that is not allowed in a trial (signal 31)'),
                       ('sys(231, 3)', 'exit code 3'), ('pt "one" pt "two", 2 sys(231, 3)', 'exit code 3: two 2')): same(boot, says('boot', '', f'fn boot() {{ {boot} }}'), it + want)
    same('something else', says('boot', '"/proc/self/exe"', '"/etc/passwd"'), it + 'it would save itself as something else')
    m = re.fullmatch(re.escape(it) + r'still running after (\d+) ms', says('boot', '', 'fn boot() { while 1 { } }'))
    if not m or not 2000 <= int(m[1]) < 4000: raise Fail('no time limit, or a strange one')
@test
def B2_sound_changes_of_the_start_and_of_the_language_are_saved():
    """a start that does more, other machine code for starting and calling, and a language with another word for pt: then the test has to use that word as well"""
    changes(build(GOES_ON), r"""
0 | boot | sys(SYS_close, fd) } | sys(SYS_close, fd) } $extra = $extra + 1 } $extra: int fn unused() {
0 | start_code | \x48\x89\x24\x25 | \x90\x48\x89\x24\x25
0 | runtime | \xff\xd1 | \x90\xff\xd1\x90
0 | hook | \x48\x8b\x0c\x25 | \x90\x48\x8b\x0c\x25
0 | finish | emit("\xc9\xc3") | emit("\x90\xc9\xc3")
0 | hoist | pass < 3 | pass < 4
""")
    b = build("""fn starts() { ret 0 }
fn with(s: str, old: str, new: str) -> str { r = "" at = find(s, old) while at >= 0 { r = r + cut(s, 0, at) + new s = cut(s, at + len(old), len(s)) at = find(s, old) } ret r + s }
n = starts()  pt "start", n
k = "core " + with(source("core keywords"), "\\"pt\\"", "\\"print\\"") t = "core " + with(source("core test_values"), " pt ", " print ") + " core " + with(source("core test_program"), " pt ", " print ")
if n == 0 {
  e = rewrite "core " + with(source("core keywords"), "\\"pt\\"", "\\"pt\\", K_PRINT) word(\\"示\\", \\"print\\"") pt e, why()       # first both words, so that the program can say everything with the new one
  e = rewrite source("with") + " fn starts() { ret 1 }" pt e, save(), why()
} else if n == 1 {
  e = rewrite "fn starts() { ret 2 }" pt e e = rewrite k pt e, why() e = save() pt e, why()
} """)
    same('two words', sh([b]), ('start 0\n0 \n0 0 \n', '', 0)); out = sh([b])
    same('the old word is still in use', out[0].startswith('start 1\n0\n0 \n4 the saved program would not compile: line '), True)
@test
def B2_a_compiler_that_never_ends_cannot_stop_a_save():
    """it gets half a minute, and here two seconds. The file stays as it is, and undo() needs no compiler"""
    d = folder(); s = text.replace('const PATIENCE = 30 ', 'const PATIENCE = 2 '); same('found', s != text, True); open(f'{d}/quick.orb', 'w').write(s); same('compiler', sh([FIRST, 'build', f'{d}/quick.orb', '-o', f'{d}/quick']), ('', '', 0))
    open(f'{d}/p.orb', 'w').write("""fn f() { ret 1 }
pt f() a = rewrite "fn f() { ret " + str(f() + 1) + " }" b = rewrite "core fn statement() { while 1 { } }" old = arg(1) if len(old) { c = save() pt a, b, c, why(), f() } pt undo(), save(), why(), f()
"""); same('build', sh([f'{d}/quick', 'build', f'{d}/p.orb', '-o', f'{d}/p']), ('', '', 0)); before = data(f'{d}/p')
    same('first', sh([f'{d}/p', 'try']), ('1\n0 0 8 compiling the program to save it takes more than 2 s 2\n2 0  2\n', '', 0)); same('left', (left_running(d), sorted(os.listdir(d))), ([], ['p', 'p.orb', 'quick', 'quick.orb'])); same('saved', data(f'{d}/p') != before, True)
    same('second', sh([f'{d}/p']), ('2\n2 0  3\n', '', 0)); same('third', sh([f'{d}/p'])[0][:2], '3\n')
@test
def B2_the_test_start_is_there_when_it_is_needed():
    """a program that never saves has no use for it. But one that changes its compiler and saves a version that will not save again has to pass one"""
    size = [os.path.getsize(build(s)) for s in ('pt rewrite "fn f() { }"', 'pt rewrite "fn f() { }", save()')]; same('it takes room only then', 20000 < size[1] - size[0] < 60000, True)
    b = build("""fn starts() { ret 0 }
fn last() { s = source("core hook") e = rewrite "fn last() { ret 7 } fn starts() { ret 1 } core " + s + " " if e { ret e } ret save() }
if starts() { pt last(), rewrite "fn last() { ret 8 }", last(), len(source("core test_start")) } else { pt last(), why() }
"""); d = folder(); copy(b, f'{d}/prog'); r, calls = disturbed(d, 0, 'none', './prog'); same('the last save', (r, [c[:2] for c in calls].count((2, 'execve'))), (('0 \n', '', 0), 1))
    same('it goes on', sh([f'{d}/prog'])[0].split(' ')[:3], ['7', '0', '8']); same('a new version of it', sh([f'{d}/prog'])[2], 0)
@test
def B2_every_way_to_write_a_definition_survives_a_save():
    """comments with braces between the words, the one-letter forms, a tab, a definition behind another one, fixed: saved twice, and always the same text again"""
    b = build("""fn starts() { ret 0 }
if starts() == 0 {
  s = source("core num") t = source("core later")
  pt rewrite "core fn   # a { comment\\n  num" + cut(s, 6, len(s)), rewrite "core 函\tlater # another { comment\\n" + cut(t, 8, len(t)), rewrite "core 型  Sample # {\\n { a, b } core 固 fn  sample_sum(t: Sample) { ret t.a }"
}
if starts() < 3 { e = rewrite "fn starts() { ret " + str(starts() + 1) + " }" if e || save() { pt why() } }
pt source("core num"), source("core later"), source("core Sample"), source("core sample_sum"), rewrite "core fn sample_sum(t: Sample) { ret 1 }"
"""); out = [sh([b]) for _ in range(4)]; same('adopted', out[0][0][:6], '0 0 0\n'); same('texts', [o[0] for o in out[1:]], [out[0][0][6:]] * 3); same('ends', {o[1:] for o in out}, {('', 0)})
    b = build("""fn starts() { ret 0 }
if starts() == 0 { pt rewrite "core const   ODD_ONE  =   3 ,ODD_TWO=4,\\tODD_TEXT = \\"a,b\\" # , c\\n core const ODD_X = 'x'  core $odd_name  :  str core $odd: int" }
if starts() < 3 { e = rewrite "fn starts() { ret " + str(starts() + 1) + " }" if e || save() { pt why() } }
pt rewrite "core fn odd() { ret ODD_ONE + ODD_TWO + ODD_X + len(ODD_TEXT) + len($odd_name) + $odd }", why()
"""); same('constants and variables', [sh([b]) for _ in range(4)], [('0\n0 \n', '', 0)] + [('0 \n', '', 0)] * 3)
    for part in 'fn   # a { comment\n  num(s: str) {\n', '函\tlater # another { comment\n(nr, a, b, c, d, e) {\n', '型  Sample # {\n { a, b }', '固 fn  sample_sum(t: Sample) { ret t.a } 3\n': same(part, part in out[0][0], True)
@test
def B2_a_program_may_use_the_names_of_its_compiler():
    """The program's own names are not those of the compiler it carries, also not in the test start and in the small program that runs there"""
    def one(own):
        b = build(own + '\nfn starts() { ret 0 } s = source("core keyword") a = rewrite "fn starts() { ret 1 } core " + cut(s, 0, len(s) - 1) + "  }" c = save() pt starts(), a, c, why()\n')
        same(own, [sh([b]) for _ in range(2)], [('1 0 0 \n', '', 0)] * 2)
    own = [f'const {n} = 1' for n in ('p', 'to', 's', 'u', 'x', 'r', 't', 'f', 'n', 'most', 'TEST', 'OWN', 'T_ID')] + [f'fn {n}(a: str) -> str {{ ret a }}' for n in ('s', 'p', 'test_values', 'test_half', 'test_program', 'test_start', 'save_program', 'boot', 'has', 'unit', 'cat')]
    with ThreadPoolExecutor(os.cpu_count()) as pool: list(pool.map(one, own + ['struct p { q }', 'struct Test { q: float }', 'struct Fn { a }', '$p = 1', '$testing = 7', '$altered = 1', '$here: str']))
@test
def B2_a_refused_rewrite_is_undone_even_if_the_compiler_forgot_a_name():
    """here a new function is never entered into the table of names, so there is nothing to take away again"""
    b = build("""fn old(x) { ret x }
s = source("core fn_slot") at = find(s, "enter(f + 1)") pt rewrite "core " + cut(s, 0, at) + cut(s, at + 12, len(s))
pt rewrite "fn fresh(x) { ret x + }", rewrite "fn old(x) { ret x + }", old(5)
e = rewrite "fn old(x) { ret x + 1 }" pt e, old(5)
"""); same('it goes on', sh([b], timeout=20), ('0\n1 1 5\n0 6\n', '', 0))
def in_its_test_start(action):
    """a file that has forgotten about the test start runs as if it had been started normally. What it does then must be without effect"""
    first = build(f"""fn starts() {{ ret 0 }}
pt "start", starts(), arg(0) == "(orbit test start)" p = alloc(64) p[0] = addr("x") p[2] = 5 p[4] = 1
if arg(0) == "(orbit test start)" {{ x = {action} pt "it went on", x }}
if starts() == 0 {{ s = source("core start_code") t = "has(\\"test_start\\")" at = find(s, t) a = rewrite "fn starts() {{ ret 1 }} core " + cut(s, 0, at) + "0" + cut(s, at + len(t), len(s)) pt a, save(), why() a = rewrite "core " + s pt a, save(), why() }}""")
    d = folder(); copy(first, f'{d}/prog'); os.mkdir(f'{d}/dir'); open(f'{d}/file', 'w').write('text'); os.symlink('file', f'{d}/link')
    look = lambda: [(f, os.lstat(f'{d}/{f}').st_mode, os.lstat(f'{d}/{f}').st_mtime_ns, os.lstat(f'{d}/{f}').st_nlink) for f in sorted(os.listdir(d)) if f != 'prog']; was = look()
    out = sh(['./prog'], cwd=d); same(f'{action}: files', (look(), open(f'{d}/file').read()), (was, 'text')); same(f'{action}: processes left', left_running(d), []); same(f'{action}: next start', sh(['./prog'], cwd=d), ('start 1 0\n', '', 0)); return out
@test
def B2_a_file_that_ignores_the_test_can_do_no_harm():
    stopped = '0 7 the new file failed its test start: a system call that is not allowed in a trial (signal 31)'
    calls = """2, "new", 0x41, 0644 # 2, "file", 1 # 2, "file", 0x201 # 2, "file", 0x401 # 2, ".", 0x410002, 0600 # 85, "new", 0644 # 257, -100, "file", 1 # 437, -100, "file", p, 24 # 87, "file" # 263, -100, "file", 0
82, "file", "new" # 264, -100, "file", -100, "new" # 316, -100, "file", -100, "new", 0 # 83, "new", 0755 # 84, "dir" # 86, "file", "new" # 265, -100, "file", -100, "new", 0 # 88, "file", "new" # 133, "new", 010644, 0 # 76, "file", 0 # 77, 3, 0
90, "file", 0600 # 91, 3, 0600 # 92, "file", 1, 1 # 93, 3, 1, 1 # 132, "file", p # 235, "file", p # 280, -100, "file", p, 0 # 188, "file", "user.a", "b", 1, 0 # 41, 1, 1, 0 # 41, 2, 1, 0 # 42, 0, p, 16 # 62, sys(110), 15 # 62, -1, 9 # 200, sys(110), 15
109, 0, 0 # 112 # 101, 16, sys(110), 0, 0 # 56, 0 # 56, 0x11 # 56, 0x4000 # 57 # 58 # 435, p, 64 # 302, sys(110), 7, p, 0 # 302, sys(39), 7, p, 0 # 105, 0 # 161, "dir" # 165, "dir", "dir", "", 4096, 0 # 169, 0 # 157, 1 # 18, 3, p, 8, 0 # 20, 3, p, 1 # 40, 3, 3, 0, 1
72, 1, 4, 0 # 16, 0, 0x5401, p # 29, 0, 64, 01600 # 321, 0, p, 64 # 425, 8, p # 319, "a", 0 # 33, 0, 7 # 292, 0, 7, 0 # 1, 7, "x", 1""".replace('\n', ' # ').split(' # ')
    allowed = '56, 0', '157, 1', '33, 0, 7'                          # a child of its own, a wish when to die, another number for its output: no harm
    def one(c):
        out = in_its_test_start(f'sys({c})'); lines = out[0].split('\n'); same(f'sys({c})\n{out[0]}', (lines[0], lines[1] == stopped or c in allowed and lines[1][:3] == '0 7', lines[2:], out[1:]), ('start 0 0', True, ['0 0 ', ''], ('', 0)))
    with ThreadPoolExecutor(os.cpu_count()) as pool: list(pool.map(one, calls))
SOUND = 'hook', r'\x48\x8b\x0c\x25', r'\x90\x48\x8b\x0c\x25'
@test
def B2_test_starts_work_everywhere():
    """without /proc and /dev, without standard input and output, with 100 open files, when child processes are ignored, through a link, and with a long name"""
    first = build(GOES_ON); d, r = alone(first, *SOUND); same('alone', r, ('start 0\n0 0 \n', '', 0)); same('alone again', alone(first, 'check', keep=d)[1], (f'start 1\n{CHECKED}', '', 0)); same('files', sorted(os.listdir(d)), ['log', 'prog'])
    d, r = alone(first, 'boot', '', 'fn boot() { ret peek(0) }'); same('a broken one, alone', r, ('start 0\n0 7 the new file failed its test start: bad memory address (signal 11)\n0 0 \n', '', 0)); same('no other file', sorted(os.listdir(d)), ['log', 'prog'])      # without /proc it needs a name for its test
    args = ' '.join(f"'{a}'" for a in SOUND)
    for how in f'./prog {args} <&- >&- 2>&-', f'./prog {args} >/dev/full', f'env --ignore-signal=CHLD,PIPE ./prog {args} >/dev/null', f'for i in $(seq 100); do exec {{fd}}<prog; done; ./prog {args} >/dev/null', f'cd /; "$OLDPWD/link" {args} >/dev/null', f'ulimit -n 12; ./prog {args} >/dev/null':
        d = folder(); copy(first, f'{d}/prog'); os.symlink('prog', f'{d}/link'); r = sh(['bash', '-c', how], cwd=d); same(how, (r[1:], data(f'{d}/prog') != data(first)), (('', 0), True)); goes_on(d, how)
    d = folder(); copy(first, f'{d}/prog'); same('ignored child processes', sh(['env', '--ignore-signal=CHLD', './prog', 'boot', '', 'fn boot() { ret peek(0) }'], cwd=d), ('start 0\n0 7 the new file failed its test start: bad memory address (signal 11)\n0 0 \n', '', 0))
    d = folder() + '/' + '/'.join(['é "$x" \n' * 20] * 5); os.makedirs(d); copy(first, f'{d}/prog'); same('a long name', sh(['./prog', *SOUND], cwd=d), ('start 0\n0 0 \n', '', 0)); goes_on(d, 'a long name')
@test
def B2_a_test_start_can_be_interrupted_and_can_fail_anywhere():
    """Each system call of the save and of the test start is disturbed: the process is killed right before it, or all are, or the
       call fails. Then this program undoes the change of its compiler and saves again."""
    first = build(GOES_ON); versions = [contents(first)]; after = []
    for change in SOUND, ('boot', '', 'fn boot() { ret 1 }'): d = folder(); copy(first, f'{d}/prog'); sh(['./prog', *change], cwd=d); versions.append(contents(f'{d}/prog')); goes_on(d, change[0])
    def judge(k, who, name, how, r, d):
        now = intact(d, 'prog', versions, how in ('kill', 'all') and between(calls, k)); after.append(now)
        if how == 'all': return same('it is killed', r[2], 137)
        m = re.fullmatch(r'start 0\n0 (0 |[79] .+)\n(0 0 \n)?', r[0])
        if not m or r[1:] != ('', 0) or (m[1] == '0 ') != (not m[2]) or now != (2 if m[2] else 1): raise Fail('a strange answer')
    d = folder(); copy(first, f'{d}/prog'); r, calls = disturbed(d, 0, 'none', './prog', *SOUND); same('undisturbed', (r, intact(d, 'prog', versions)), (('start 0\n0 0 \n', '', 0), 1))
    _, n = every_call(first, ['./prog', *SOUND], judge, only=lambda who: who); had = [after.count(v) for v in range(3)]
    if n < 800 or len({c[0] for c in calls}) < 8 or min(had) < 20: raise Fail(f'the disturbances missed: {n}, {had}')
def damage_and_save(seed):
    """Random damage to one or two functions of the compiler, adopted without a trial, then save(). Many programs do
       not get that far, or go on with a compiler that does odd things: so each has a process name space of its own."""
    tail = '} else if len(arg(1)) {'; own = ['unshare', *([] if os.geteuid() == 0 else ['-r']), '-p', '-f', '--kill-child']
    if subprocess.run([*own, 'true'], capture_output=True).returncode: raise Fail('a process name space is not allowed here, so this could not be tested')
    first = build(damage_with(1, DAMAGE[DAMAGE.index('$seed ='):DAMAGE.index('struct P')] + DAMAGE[DAMAGE.index('$names ='):DAMAGE.index('fn fail(what')]) + GOES_ON[:GOES_ON.index(tail)] + tail + """
  $seed = int(arg(1)) k = rnd(3) / 2 + 1
  while k { e = 1 i = 0 while e && i < 200 { n = name() s = damage(source("core " + n)) e = rewrite "core " + s i = i + 1 } pt "adopted", n, s k = k - 1 }
  a = rewrite "fn starts() { ret 1 }" pt "saving" b = save() pt "saved", a, b, why()
}""")
    count = {'saved 0 0': 0, 'saved 0 7': 0, 'other': 0}; old = data(first)
    for k in range(seed * 1000, seed * 1000 + 100):
        d = folder(); copy(first, f'{d}/prog'); r = output([*own, './prog', str(k)], 8, cwd=d); out = r[0].decode('utf8', 'replace') if r else ''; now = data(f'{d}/prog'); m = re.search(r'\nsaved 0 [07]\b', out); m = m[0][1:] if m else 'other'; count[m] += 1
        try:
            same('files, starts, new file', (sorted(os.listdir(d)), open(f'{d}/log').read(), now != old), (['log', 'prog'], 'x', m == 'saved 0 0'))
            if now != old: goes_on(d, 'the saved program')
        except Fail as e: raise Fail(f'{e}\n--- seed {k}\n{out[-3000:]}')
        shutil.rmtree(d)
    if min(count.values()) < 3: raise Fail(f'the damage is too weak or too strong: {count}')
for seed in range(1, 5):
    def f(seed=seed): damage_and_save(seed)
    f.__name__ = f'B2_random_damage_then_save_{seed}'; test(f)
@test
def B2_no_false_alarms():
    """a compiler that wants a test start for every save, not only after a change of the compiler, gives the same results with random programs"""
    d = folder(); a = 'if $changed { $altered = 1 }'; same('one place', text.count(a), 1); open(f'{d}/always.orb', 'w').write(text.replace(a, 'if $image { $altered = 1 }')); import rewritefuzz
    for c, out in (orbit2, 'a1'), (f'{d}/a1', 'always'): same('build', sh([c, 'build', f'{d}/always.orb', '-o', f'{d}/{out}']), ('', '', 0))
    def one(seed):
        wrong, src, _ = rewritefuzz.check(seed, [orbit2, f'{d}/always'], folder())
        if wrong: raise Fail(f'program {seed}\n{src}\n=== {wrong}')
    with ThreadPoolExecutor(os.cpu_count()) as pool: list(pool.map(one, range(7000000, 7000120)))
    b = f'{folder()}/p'; open(b + '.orb', 'w').write('fn n() { ret 0 }\npt n(), rewrite "fn n() { ret 1 }", save(), why()'); same('build', sh([f'{d}/always', 'build', b + '.orb', '-o', b]), ('', '', 0))
    r, calls = disturbed(folder(), 0, 'none', b); same('this was a test start', (r, [c[:2] for c in calls].count((2, 'execve'))), (('0 0 0 \n', '', 0), 1))
run_tests('self-hosting tests')
