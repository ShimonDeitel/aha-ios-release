"""Programs that rewrite themselves: tests for A1 to A7 of SELF_REWRITE.md, and for safe() and crash().
   Usage: rewrite.py [word...]   run only the tests whose name contains one of the words.
   ORBIT=path picks another compiler binary. Every program runs twice, live with `run`
   and as a binary from `build`, and must do exactly the same in both."""
import os, random, re, shutil, signal, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from tools import *

# ---------- A1: new source, computed at run time ----------
@test
def A1_computed_source():
    both('''
fn f(x) { ret x + 1 }
i = 2
while i < 6 { e = rewrite "fn f(x) { ret x * " + str(i) + " }"  pt e, f(10)  i = i + 1 }
op = "+" name = "f"                                  # every piece can be computed
if f(1) == 5 { op = "-" }
rewrite "fn " + name + "(x) { ret 100 " + op + " x }"
pt f(1)
rewrite "fn a(x) -> float { ret x * 0.5 }  fn b(s: str) -> str { ret s + s }  fn f(x) { pt a(x), b(\\"ab\\") ret 7 }"
pt f(3)''', '0 20\n0 30\n0 40\n0 50\n99\n1.500000 abab\n7')
@test
def A1_in_the_middle_of_its_own_execution():
    both('''
struct P { x: float, name: str }
fn step(n, w: float) {
  a = n * 2  b = w * 3.0  c = "text" + str(n)  p = P(w, c)  d = 4 e = 5 f = 6 g = 7
  rewrite "fn step(n, w: float) { ret n + " + str(n) + " }"
  pt a, b, c, p.x, p.name, d, e, f, g               # the old code goes on with all its variables
  ret a + step(1, 0.0)                              # and its next call reaches the new code
}
pt step(10, 1.5)
pt step(1, 0.0)
fn inner() { rewrite "fn outer(n) { ret n + 1000 }" ret 1 }
fn outer(n) { r = inner()  ret n + r }              # replaced by something it calls
pt outer(5), outer(5)
pt 1 + outer(1) * (3 + (rewrite "fn outer(n) { ret n }") + outer(4)) - outer(2)   # operands wait while it happens''',
'20 4.500000 text10 1.500000 text10 4 5 6 7\n31\n11\n6 1005\n7006')
@test
def A1_in_the_middle_of_an_expression():
    """values that are waiting for the other operand survive the compiler, in registers and on the stack"""
    both('''
fn g() { ret 0 }
fn f(a, b, w: float, v: float) {
  c = a + 1 d = b + 1 x = w + 1.0 y = v + 1.0 z = x + y
  pt (a + b) * (3 + (rewrite "fn g() { ret 1 }")), (w + v) * float(2 + (rewrite "fn g() { ret 2 }")), g()
  pt (a + b) * (3 + len(source("g"))), (w * v) + float(len(why())), (a - b) + save() * 0, (w - v) - float(codesize() * 0)
  pt (a + b) - ((a * b) - ((c + d) - ((c * d) - ((a + d) - ((b + c) - ((a - d) - (d - (rewrite "fn g() { ret 3 }")))))))), g()
  pt (w + v) - ((w * v) - ((x + y) - ((x * y) - ((w + y) - ((v + x) - ((w - y) - (y - float(rewrite "fn g() { ret 4 }")))))))), g()
  pt (a + b) * ((rewrite "fn g() { ret 5 }" try (c + d) * (1 + (rewrite "fn g() { ret 6 }")) == c + d && (x + y) * float(1 + (rewrite "fn g() { ret 7 }")) == x + y) + 3), g(), a, b, c, d, w, v, x, y, z
}
f(5, 7, 1.5, 2.25)''', '''36 7.500000 2
228 3.375000 -2 -0.750000
''' + str((lambda a, b, c, d: (a + b) - ((a * b) - ((c + d) - ((c * d) - ((a + d) - ((b + c) - ((a - d) - d)))))))(5, 7, 6, 8)) + ' 3\n%.6f 4\n' %
        (lambda w, v, x, y: (w + v) - ((w * v) - ((x + y) - ((x * y) - ((w + y) - ((v + x) - ((w - y) - y)))))))(1.5, 2.25, 2.5, 3.25) + '36 5 5 7 6 8 1.500000 2.250000 2.500000 3.250000 5.750000')
@test
def A1_from_the_top_level_code_of_a_rewrite():
    both('''
fn f() { ret 1 }  fn g() { ret 0 }
rewrite "pt f() rewrite \\"fn f() { ret 2 } pt f() + 10 rewrite \\\\\\"fn f() { ret 3 }\\\\\\" pt f() + 20\\" pt f() + 30 fn g() { ret f() + 40 }"
pt f(), g()''', '1\n12\n23\n33\n3 43')
@test
def A1_inside_a_loop():
    both('''
fn part(i) { ret 0 }
fn squares(n) {
  total = 0  i = 0
  while i < n { rewrite "fn part(i) { ret i * " + str(i) + " }"  total = total + part(i)  i = i + 1 }
  ret total
}
pt squares(100)
fn self(n) {                                        # rewrites itself again and again while its own loop runs
  t = 0  i = 0
  while i < n { rewrite "fn self(n) { ret " + str(i) + " }"  t = t + self(0)  i = i + 1 }
  ret t
}
pt self(100), self(0)''', f'{sum(i*i for i in range(100))}\n{sum(range(100))} 99')
@test
def A1_in_recursion():
    def deep(n): return 0 if n == 0 else deep(n-1)*2 + 1000 + n
    both('''
fn deep(n) {                                        # rewritten at the bottom; the frames above finish the old code
  if n == 0 { rewrite "fn deep(n) { ret 1000 + n }"  ret 0 }
  below = deep(n - 1)
  ret below * 2 + deep(n)
}
pt deep(6), deep(6)
fn level(n) {                                       # every level installs the next version and calls it
  k = 1
  if n == 0 { ret k }
  s = source("level")  at = find(s, "k = ") + 4
  rewrite cut(s, 0, at) + str(k + 1) + cut(s, find(s, "\\n", at), len(s))
  ret k * 100 + level(n - 1)
}
pt level(20)
pt level(0)''', f'{deep(6)} 1006\n{sum(k*100 for k in range(1, 21)) + 21}\n21')

# ---------- A2: reads its own source, version N makes version N+1 ----------
GENERATIONS = '''
fn f(x) { ret x * 3 + 0 }
fn next_version() -> str {                          # reads version N, returns the text of version N+1
  s = source("f")  at = find(s, "+ ") + 2
  ret cut(s, 0, at) + str(int(cut(s, at, len(s))) + 1) + " }"
}
n = %d  i = 1  good = 0  start = codesize()
while i <= n {
  if rewrite next_version() { pt "refused:", why() }
  if f(i) == i * 3 + i && f(0) == i { good = good + 1 }
  i = i + 1
}
pt good, source("f")
pt "code bytes per generation:", (codesize() - start) / n
'''
@test
def A2_thousands_of_generations():
    n = 20000; b = build(GENERATIONS % n)
    for how in ([ORBIT, 'run', b + '.orb'], [b]):
        out, err, code = sh(how); lines = out.split('\n')
        same(how, (lines[0], err, code), (f'{n} fn f(x) {{ ret x * 3 + {n} }}', '', 0))
        per = int(lines[1].split(': ')[1])
        if not 0 < per < 200: raise Fail(f'{per} bytes of code per generation')
@test
def A2_source_of_everything():
    src = '''# a comment
struct P { a, b: float }
fixed fn check() { ret one() == 1 }
fn one() { ret 1 }   # another
fn two(p: P) -> float { ret p.b }
$t: str
$u = 1.5
pt source("one") + "|" + source("two") + "|" + source("P") + "|" + source("check") + "|" + source("nothing") + "|"
all = source()
if rewrite "fn three() { ret 3 }  # added\\nfn one() {\\n  ret 1 + 0 }  struct Q { z }  $v: float" { pt why() }
pt source("one") + "|" + source("three") + "|" + source("Q") + "|"
pt cut(source(), 0, len(all) - 1) == cut(all, 0, len(all) - 1)
rewrite "fn one() { ret 1 }"
pt cut(source(), 0, len(all)) == all
pt cut(source(), len(all), len(source()) - 1)
'''
    both(src, '''fn one() { ret 1 }|fn two(p: P) -> float { ret p.b }|struct P { a, b: float }|fixed fn check() { ret one() == 1 }||
fn one() {
  ret 1 + 0 }|fn three() { ret 3 }|struct Q { z }|
0
1
struct Q { z }
$u: float
fn three() { ret 3 }
$v: float''')

# ---------- A3: all or nothing ----------
@test
def A3_every_name_is_found_however_many_there_are():
    """The compiler looks names up in a table that grows. Here it does so in the middle of rewrites that are refused, and all older names must still be there"""
    both("""fn all() { ret 0 } fn part() { ret 0 }
fn these(from, to) -> str { s = "" i = from while i < to { s = s + "fn f" + str(i) + "() { ret " + str(i) + " } const C" + str(i) + " = " + str(i) + " " i = i + 1 } ret s }
fn wrong(n) {                                          # how many of the first n functions and constants have another value, or are not found
  i = 0 bad = 0
  while i < n { s = "fn part() { ret 0" k = i while k < i + 60 { s = s + " + (f" + str(k) + "() != C" + str(k) + ") + (C" + str(k) + " != " + str(k) + ")" k = k + 1 } if rewrite s + " }" { bad = bad + 1 pt why() } bad = bad + part() i = i + 60 }
  ret bad
}
n = 0 bad = 0
while n < 9000 {
  s = these(n, n + 60) look = n < 700 || n > 7900 && n < 8300                  # 1/4 of 4096 and of 65536 places are used by then
  bad = bad + (4 != rewrite s + "fn last() { ret unknown }") if look { bad = bad + wrong(n) }
  bad = bad + (0 != rewrite s) n = n + 60 if look { bad = bad + wrong(n) }
}
bad = bad + wrong(n)
pt n, bad""", '9000 0')
    both("""# These names share places in the tables of both compilers, so that taking the functions away again matters for the constants.
fn all() { ret 0 }
fn list(a: str, from, to, b: str) -> str { r = "" while from < to { s = "" k = from from = from + 100 while k < from { s = s + a + str(k) + b k = k + 1 } r = r + s } ret r }
fn wrong(n) { bad = 0 i = 0 while i < n { bad = bad + (0 != rewrite "fn all() { ret 0" + list(" + const_", i, i + 100, "") + " }") + (all() != 0) i = i + 100 } ret bad }
fn refused(n, k) -> str {                              # k new functions, and none of them is known afterwards
  e = rewrite list("fn fn_", 0, k, "_new() { }") + "unknown()" i = 0 known = 0 while i < k { known = known + (4 != rewrite "fn_" + str(i) + "_new()") i = i + 1 }
  ret str(e) + " " + str(wrong(n)) + " " + str(known)
}
n = 0 while n < 8000 { if n == 500 { pt refused(n, 900) } if rewrite "const const_" + str(n) + " = 0" + list(", const_", n + 1, n + 101, " = 0") { pt why() } n = n + 100 }
pt refused(n, 9000)""", '4 0 0\n4 0 0')
@test
def A3_every_name_is_found_in_files_of_all_sizes():
    """functions and constants in any order, used before and after their definition, some in several ways"""
    rnd = random.Random(3)
    for n in 200, 520, 1100, 9000, 30000:
        what = [f'const K{i} = {i * 7}\n' for i in range(n)] + [f'fn f{i}(x) {{ ret x + K{(j := rnd.randrange(n))} - {j * 7} }}\n' if i % 3 else f'fn f{i}(x) {{ ret f{rnd.choice([1, 2, 4, 5])}(x) + {i} }}\n' for i in range(n)]
        rnd.shuffle(what); used = [rnd.randrange(n) for _ in range(300)]; what.insert(rnd.randrange(len(what)), 'pt ' + ' + '.join(f'f{i}(1)' for i in used) + '\n')
        want = sum(1 + (0 if i % 3 else i) for i in used); path = f'{folder()}/a.orb'; open(path, 'w').write(''.join(what))
        for more in [], ['--force']: same(f'{n} {more}', sh([ORBIT, 'run', *more, path]), (f'{want}\n', '', 0))
@test
def A3_every_part_of_the_compiler_is_found_however_many_names_there_are():
    """the same for programs that carry the compiler: while they are compiled and while they run, the table of names grows"""
    def prog(n, m): return ''.join(f'fn f{i}(a{i}, b{i}) {{ v{i} = a{i} + $g{i % 7} w{i} = b{i} ret v{i} * w{i} }}\n' for i in range(n)) + ''.join(f'const C{i} = {i}\n' for i in range(m)) + 's = 0\n' + ''.join(f's = s + f{i}({i % 5}, C{i % m})\n' for i in range(n)) + 'pt s, rewrite "fn f0(x, y) { ret C1 + 41 }", f0(1, 1), why()\n'
    def one(size):
        n, m = size; d = folder(); open(f'{d}/x.orb', 'w').write(prog(n, m)); same(f'{n} functions, {m} constants', sh([ORBIT, 'run', f'{d}/x.orb']), (f'{sum(i % 5 * (i % m) for i in range(n))} 0 42 \n', '', 0))
    with ThreadPoolExecutor(os.cpu_count()) as pool: list(pool.map(one, [(n, m) for n in range(5, 1300, 68) for m in (2, 60, 240)] + [(5000, 5000), (17000, 300)]))
    both("""
fn first(x) { ret x + 1 } fn last(x) { ret 0 } const ONE = 1
fn use(k) -> str { ret "s = \\"a,b\\" pt cut(s, find(s, \\",\\") + 1, len(s)) + str(" + str(k) + ") + str(float(" + str(k) + ") / 2), int(\\"12\\"), arg(1), len(source()) > 9" }
i = 0 bad = 0
while i < 20000 {
  n = str(i) e = rewrite "fn n" + n + "(x) { ret first(x) * " + n + " + ONE } const N" + n + " = " + n + " fn last(x) { ret n" + n + "(x) + N" + n + " + n" + str(i / 2) + "(1) }"
  if e { bad = bad + 1 } if last(2) != i * 3 + 1 + i + i / 2 * 2 + 1 { bad = bad + 1 } if i % 2500 == 77 { rewrite use(i) } i = i + 1
}
e = rewrite "pt n0(1), n19999(1), N19999" pt bad, e undo() undo() a = rewrite "pt n19999(1)" b = rewrite "pt n19998(1)" pt a, b""", ''.join(f'b{i}{i / 2:.6f} 12  1\n' for i in range(77, 20000, 2500)) + '1 39999 19999\n0 0\n39997\n4 0')
@test
def A3_refused_rewrites_change_nothing():
    cases = [   # (new source, code, message); f and g are fine in all of them, the mistake comes later
        ('fn h(x) { ret x + }', 1, "line 3: expected a value"),
        ('fn h(x) { ret (x }', 1, "line 3: expected ')'"),
        ('fn h(x) { ret x', 1, "line 3: missing '}'"),
        ('pt \\"never closed', 1, 'line 3: unterminated string'),
        ('fn h(x) { ret ~x }', 1, 'line 3: expected a value'),
        ('fn h(x) { ret x } }', 1, 'line 3: expected a value'),
        ('fn h(x) { ret x * 1.5 }', 2, 'line 3: this needs an integer, not a float; convert with int(x)'),
        ('fn h(x) { ret x + \\"a\\" }', 2, "line 3: '+' needs a string on both sides; convert with str(x)"),
        ('fn h(x) { ret f(\\"a\\") }', 2, 'line 3: this is a string, not a number'),
        ('fn h(x) { ret -\\"a\\" }', 2, 'line 3: this is a string, not a number'),
        ('fn h(x) { $n = \\"a\\" }', 2, "line 3: '$n' holds integers since line 1; declare it first: $n: str"),
        ('fn h(x) { ret f(1, 2) }', 2, "line 3: 'f' takes 1 argument(s)"),
        ('fn h(x, y) { ret x }', 3, "line 3: 'h' has a different argument count elsewhere"),
        ('fn h(x: float) { ret 1 }', 3, "line 3: 'h' was defined with other types"),
        ('fn h(x) -> float { ret 1.5 }', 3, "line 3: 'h' was defined with other types"),
        ('fn keep_out() { ret 1 }', 3, "line 3: 'keep_out' is fixed and cannot be replaced"),
        ('fn len(s: str) { ret 1 }', 3, "line 3: 'len' is built in"),
        ('struct P { a, b, c }', 3, "line 3: struct 'P' already exists with other fields"),
        ('fn h(x) { ret nowhere(x) }', 4, "line 3: function 'nowhere' is never defined"),
        ('fn h(x) { ret y }', 4, "line 3: unknown variable 'y'"),
        ('fn h(p: Nope) { ret 1 }', 4, "line 3: unknown type 'Nope'"),
        ('fn h(x) { p = P() ret p.zz }', 4, "line 3: 'P' has no field 'zz'")]
    src = '''$n = 5  struct P { a, b }
fn f(x) { ret x + 1 }  fn g(x) { ret x + 2 }  fn h(x) { ret x + 3 }  fixed fn keep_out() { ret 4 }
fn state() -> str { ret str(f(0)) + str(g(0)) + str(h(0)) + str(keep_out()) + str($n) + " " + str(codesize()) + source() }
fn attempt(what: str) {
  before = state()
  e = rewrite "fn f(x) { ret 100 }\\nfn g(x) { ret 200 } fn new() { ret 300 } $n2 = 6\\n" + what
  pt e, why()
  if state() != before { pt "SOMETHING CHANGED" }
}
''' + ''.join(f'attempt("{c[0]}")\n' for c in cases) + '''
pt f(0), g(0), h(0), keep_out(), rewrite "fn f(x) { ret 9 }", why() + "|", f(0)
pt rewrite "fn h(x) { ret new() }", why(), source("new") + "|"                     # a name from a refused unit is as good as never seen
pt rewrite "struct S { a: Nope }", why()  pt rewrite "fn h(s: S) { ret 1 }", why()
pt rewrite "$late = 1 fn new(a: float, b) -> float { ret a * b } fn h(x) { ret int(new(1.5, 4)) + $late } struct S { k: str }", why() + "|", h(0)
'''
    both(src, ''.join(f'{c[1]} {c[2]}\n' for c in cases) + '''1 2 3 4 0 | 9
4 line 1: function 'new' is never defined |
4 line 1: unknown type 'Nope'
4 line 1: unknown type 'S'
0 | 7''')
@test
def A3_why_names_the_line_of_the_mistake():
    """not the line of the next word, which has been read by then"""
    cases = [('fn f(a) {\n  x = 1\n  ret x +\n    "a"\n}\npt 1', "2 line 4: '+' needs a string on both sides; convert with str(x)"), ('x = f(1,\n  2)\ny = 1', "2 line 2: 'f' takes 1 argument(s)"), ('x = "a"\n\n\nx = 5\ny = 1', '2 line 4: this needs a string; convert with str(x)'),
        ('fn f(a,\n  b)\n{ ret 1 }', "3 line 2: 'f' has a different argument count elsewhere"), ('fn f(a: float)\n{ ret 1 }', "3 line 1: 'f' was defined with other types"), ('pt 1\nstruct P { b }\npt 2', "3 line 2: struct 'P' already exists with other fields"), ('const K = 5\nconst K = 6\npt K', "3 line 2: 'K' has another value since line 1"),
        ('$n = 2\n$n = "a"\npt 1', "2 line 2: '$n' holds integers since line 2; declare it first: $n: str"), ('$new = 2\n$old = 3\n$new = "a"\npt 1', "2 line 3: '$new' holds integers since line 1; declare it first: $new: str"), ('const C = 1\nconst D = f(1)\npt C', "2 line 2: 'D' needs a value that is known when it is compiled"),
        ('x = "a\\\nb\n"\ny = 1 + x\nz = 2', "2 line 4: '+' needs a string on both sides; convert with str(x)"), ('pt 1\nx = y\npt 2', "4 line 2: unknown variable 'y'"), ('pt 1\nnowhere(\n1\n)\npt 2', "4 line 2: function 'nowhere' is never defined"), ('x = (1 +\n2\n3)', "1 line 3: expected ')'")]
    q = lambda s: s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')
    both('struct P { a }\nfn f(a) { ret a } $n = 1\nfn attempt(s: str) { e = rewrite s pt e, why() }\n' + ''.join(f'attempt("{q(s)}")\n' for s, _ in cases), '\n'.join(w for _, w in cases))
@test
def A3_no_function_is_defined_twice_in_one_text():
    """the second one would silently win; a later text may replace a function as often as it likes, and undo() goes back one text at a time"""
    both('''fn f() { ret 1 } fixed fn keep() { ret 7 }
fn attempt(s: str) { e = rewrite s pt e, why(), "|", f(), keep() }
attempt("fn f() { ret 2 }\\nfn g() { ret f() }\\nfn f() { ret 3 }") attempt("fn f() { ret 2 }") attempt("fn f() { ret 3 }")
attempt("fn g() { ret 1 }\\nx = g()\\n\\nfn g() { ret 2 }") attempt("fixed fn h() { ret 1 }\\nfixed fn h() { ret 1 }") attempt("fixed fn keep() { ret 8 }")
undo() pt f() undo() pt f()
''', '''3 line 3: 'f' is already defined in line 1 | 1 7
0  | 2 7
0  | 3 7
3 line 4: 'g' is already defined in line 1 | 3 7
3 line 2: 'h' is already defined in line 1 | 3 7
3 line 1: 'keep' is fixed and cannot be replaced | 3 7
2
1''')
@test
def A3_as_a_statement_it_complains_and_goes_on():
    both('fn f() { ret 1 }\nrewrite "fn f() { ret }"\npt f()', '1', 'orbit: rewrite refused: line 1: expected a value\n')
@test
def A3_absurd_input():
    """source that is enormous, bottomless or full of zero bytes is refused as well"""
    both('''
fn f() { ret 1 }
fn times(s: str, n) -> str { r = "" while n { if n & 1 { r = r + s } s = s + s n = n >> 1 } ret r }
fn attempt(s: str) { e = rewrite s  pt e, why(), f() }
attempt("fn f() { ret " + times("(", 3000000) + "1" + times(")", 3000000) + " }")
attempt("fn f() { ret " + times("-", 3000000) + "1 }")
attempt("fn f() { ret " + times("!", 3000000) + "1 }")
attempt("fn f() { " + times("if 1 { ", 1000000) + times("} ", 1000000) + "ret 2 }")
attempt("fn f() { if 0 { }" + times(" else if 0 { }", 1000000) + "ret 2 }")
attempt("fn f() { ret 1" + times(" + (2", 1000000) + times(")", 1000000) + " }")
attempt("fn f() { ret 2 }\\x00 fn g() { }")
attempt("fn f() { " + times("a = 1 ", 100000) + "ret 1 }")
i = 0 s = "" while i < 50 { s = s + "v" + str(i) + ", " i = i + 1 }
attempt("fn f(" + s + "b) { ret 1 }")
i = 0 s = "" while i < 300 { s = s + "v" + str(i) + " = 1 " i = i + 1 }
attempt("fn f() { " + s + "ret 2 }")
attempt("\\xff\\xfe\\x80")
attempt("")
attempt(times("fn f() { ret 1 }", 600000))
fn resident() { fd = sys(2, "/proc/self/statm", 0) b = alloc(64) s = str(b, sys(0, fd, b, 63)) sys(3, fd) a = find(s, " ") + 1 ret int(cut(s, a, len(s))) * 4096 }
s = "fn f() { ret }" + times(" ", 100000) i = 0 before = resident()
while i < 500 { if (rewrite s) != 1 { pt i, why() } i = i + 1 }                     # 50 MB of refused source, and none of it is kept
pt resident() - before < 5000000, f()
''', '''5 line 1: nested too deeply 1
5 line 1: nested too deeply 1
5 line 1: nested too deeply 1
5 line 1: nested too deeply 1
5 line 1: nested too deeply 1
5 line 1: nested too deeply 1
1 the source contains a zero byte 1
0  1
5 line 1: too many parameters 1
5 line 1: too many variables 1
1 line 1: unknown symbol 1
0  1
3 line 1: 'f' is already defined in line 1 1
1 1''')
@test
def A3_out_of_code_memory():
    """when the 512 MB for code are used up, rewrites are refused and the program goes on"""
    both('''
fn f() { ret 0 }
body = ",1" i = 0
while i < 16 { body = body + body i = i + 1 }
fn times(n) { }
i = 0 e = 0
while e == 0 { i = i + 1 e = rewrite "fn f() { ret " + str(i) + " pt 1" + body + " }" }
pt e, why(), f() == i - 1, i > 100, codesize() < 536870912
e = rewrite "fn f() { ret 5 pt 1" + body + " }" pt e, f() == i - 1''', '5 line 1: program too large 1 1 1\n5 1')
@test
def A3_out_of_code_memory_anywhere():
    """the last bytes run out in the middle of every kind of code: each time nothing but the message may remain"""
    parts = ['if x > 3 { ret x } else if x == 2 { ret 5 } else { x = x + 1 }', 'while x < 9 { x = x + 1 if x == 7 { ret 1 } }', 'y = float(x) * 2.5 if y < 0.5 || y > 9.0 && x { ret int(y) }', 's = str(x) + "a" + cut("hello", 1, 3) ret len(s)',
        'p = P(x, 1.5, "s") p.a = p.a + 1 p.x = p.x * 2.0 ret p.a + len(p.s)', 'm = alloc(80) m[x & 7] = x m[2] = m[1] + peek8(m) ret m[2]', 'ret g(x, g(1, g(x, 2))) + g(3, 4)', 'pt x, "text", 1.5', 'a = 1 b = 2 c = 3 d = 4 e = 5 f1 = 6 ret a * b + c * d - (e ^ f1) / 3',
        'e = rewrite "fn g(a, b) { ret 1 }" try g(1, 2) == 1 within 50 ret e', 'rewrite "fn g(a, b) { ret 2 }" ret 1', '$n = $n + 1 $t = $t + "x" ret $n', 'ret (x << 3 | x & 5) % 7 == 1', 'ret - - -x + !x']
    both('''struct P { a, x: float, s: str }
fn f(x) { ret 0 }  fn g(a, b) { ret a * 10 + b }  $n = 0  $t = "t"  $seed = 5
fn rnd(n) { $seed = ($seed * 1103515245 + 12345) & 2147483647  ret ($seed >> 8) % n }
fn part(i) -> str { ''' + ' '.join(f'if i == {i} {{ ret {chr(34)}{p.replace(chr(34), chr(92) + chr(34))}{chr(34)} }}' for i, p in enumerate(parts)) + ''' ret "" }
fn piece() -> str { s = "" n = rnd(9) while n > 0 { s = s + part(rnd(%d)) + "\\n" n = n - 1 } ret s }
fn grow(text: str) { e = 0 while !e { e = rewrite text } ret e }
s = "pt 1 " n = 1 while n < 65536 { s = s + s n = n * 2 }
while n > 256 { e = grow("fn big(x) { " + s + " }") if e != 5 { pt "not full:", e, why() } n = n / 2 s = cut(s, 0, n * 5) }   # until only two or three kilobytes are left
if rewrite "fn f(x) { ret x + 1 }" { pt "no room for f", why() }
i = 0 full = 0 fits = 0 bad = 0
while i < 6000 {
  size = codesize()
  e = rewrite "fn h(x) { " + piece() + " }  i = 0 while i < " + str(rnd(3) * 1000000000000) + " { i = i * 2 + 1 }  fn h2(x) { " + piece() + "}"
  if e == 0 { fits = fits + 1 } else if e == 5 { full = full + 1 } else { bad = bad + 1 pt e, why() }
  if e && codesize() != size || f(1) != 2 || g(1, 2) != 12 || $n || $t != "t" { bad = bad + 1 }
  i = i + 1
}
pt full > 5000, fits > 0, bad, find(why(), "program too large") > 0''' % len(parts), '1 1 0 1')
@test
def A3_force_skips_what_does_not_fit():
    d = folder(); open(f'{d}/a.orb', 'w').write('fn f(x) { ret x + 1 }\nfn g(x) { pt 1' + ',1' * 15500000 + ' }\ng(1) pt f(41)\n')
    same('run', sh([ORBIT, 'run', '--force', f'{d}/a.orb']), ('42\n', 'orbit: line 2: program too large\norbit: 1 problem(s) reported above; the rest was compiled\norbit: skipped a broken statement (line 2)\n', 0))
@test
def A3_force_a_skipped_statement_leaves_nothing_behind():
    """The compiler remembers what its last instruction did, and where that ended. After a skipped statement the next code can end in
       just the same place: so here are skipped statements of all lengths. The terms to fill them take 3 and 4 bytes"""
    exprs = {'g(v) - g(w)': '6', 'g(v) * g(w)': '55', 'g(v) < g(w)': '0', '!g(v)': '0', '-g(v)': '-11', 'h(x) - h(y)': '4.000000', '-h(x)': '-2.500000', 'h(x) < h(y)': '0', 'g(v) + w': '16'}
    for end in '-5', 'v', '300', '(v < w)', '1.5', 'x', '(x < y)', '-1.5':
        f = '.' in end or 'x' in end; first, a, b = ('b = x', ' + y', ' * 0.5') if f else ('c = v', ' + w', ' + 5'); d = folder()
        skipped = [first + a * i + b * j + f' + ({end} + ~' for i in range(4) for j in range(60)]
        open(f'{d}/a.orb', 'w').write('fn g(x) { ret x } fn h(x: float) -> float { ret x }\nfn f(v, w, x: float, y: float) { c = 0 b = 0.0\n' + '\n'.join(f'{s}\npt {e}' for e in exprs for s in skipped) + '\n}\nf(11, 5, 2.5, -1.5)\n')
        out, err, code = sh([ORBIT, 'run', '--force', f'{d}/a.orb']); same(f'skipped after ({end}', (code, err.count('skipped a broken statement')), (0, len(exprs) * len(skipped)))
        got = out.split('\n')[:-1]; same(f'after ({end}', {(e, g) for e, g in zip([e for e in exprs for _ in skipped], got)}, set(exprs.items())); same('lines', len(got), len(exprs) * len(skipped))
@test
def A3_force_and_a_broken_constant_that_calls_the_compiler():
    """the code for that call is written, then dropped with the constant: nothing may go on using it"""
    d = folder(); open(f'{d}/a.orb', 'w').write('''fn a() { ret 1 }
fn b() { ret 2 }
fn c() { ret later(3) }
const X = rewrite "fn a() { ret 2 }"
fn later(x) { ret x * 2 }
e = rewrite "fn a() { ret 5 }"
pt e, a(), b(), c()
''')
    said = "orbit: line 4: 'X' needs a value that is known when it is compiled\norbit: 1 problem(s) reported above; the rest was compiled\n"
    same('build', sh([ORBIT, 'build', '--force', f'{d}/a.orb', '-o', f'{d}/a']), ('', said, 0))
    skipped = 'orbit: skipped a broken statement (line 4)\n'
    same('run', sh([ORBIT, 'run', '--force', f'{d}/a.orb']), ('0 5 2 6\n', said + skipped, 0)); same('built', sh([f'{d}/a']), ('0 5 2 6\n', skipped, 0))
@test
def A3_constants_are_values_that_are_known():
    """No code is needed for some values that nobody knows yet, like an address. Every constant is given twice, because the second value is compared with the first."""
    unknown = ['str_at(5)', 'str_at(addr("ab") + 1)', 'str(str_at(5))', 'str_at(5) + "a"', 'addr("ab")', '-addr("ab")', '(addr("ab"))', 'addr(5)', 'len("ab")', 'str(5)', 'int("5")', 'float(5)', 'int(1.5)', 'peek(K)', 'alloc(8)', 'arg(0)', 'source()', 'source("f")',
               'f(1)', '$n', 'find("ab", "b")', 'cut("ab", 0, 1)', 'T + T', 'T < T', 'rewrite T', '(rewrite T try 1)', 'save()', 'why()', 'codesize()', 'sys(39)', 'P()', 'P(1)', '5 / 2', '1 && 1', '!0', '1.5 + 1.5']
    known = [('5', '5'), ("'a'", '97'), ('"ab"', 'ab'), ('1.5', '1.500000'), ('-1.5', '-1.500000'), ('- - 5', '5'), ('K', '5'), ('T', 'text'), ('H', '0.500000'), ('-H', '-0.500000'), ('(5)', '5'), ('int(5)', '5'), ('float(H)', '0.500000'), ('str("ab")', 'ab'), ('str(T)', 'text'),
             ('K * 2 + 1', '11'), ('(K < 6)', '1'), ('""', ''), ('0x7fffffffffffffff', '9223372036854775807')]
    q = lambda s: s.replace('"', '\\"')
    both('''struct P { a }  $n = 5  const K = 5, T = "text", H = 0.5
fn f(x) { ret x }
fn attempt(s: str) { size = codesize() all = source() e = rewrite "const C = " + s + " const C = " + s m = why() pt e, m, codesize() == size && source() == all }
''' + ''.join(f'attempt("{q(s)}")\n' for s in unknown) + ''.join(f'pt rewrite "const C{i} = {q(s)}, C{i} = {q(s)}", why(), rewrite "pt C{i} const C{i} = {q(s)}"\n' for i, (s, _) in enumerate(known)),
        "2 line 1: 'C' needs a value that is known when it is compiled 1\n" * len(unknown) + ''.join(f'0  {v}\n0\n' for _, v in known))
@test
def A3_a_text_ends_where_it_ends():
    """what was in memory before must not matter: every beginning of a text gets the same answer, whatever was refused just before"""
    both(r'''
fn f(x) { ret 0 }
t = "fn f(x) { s = \"a\\x41\\\"b\" c = 'a' + '\\'' + '\\x41' + '\\\\' y = 1.5e+3 z = 0x7f if x >= 1 && c != 5 { $g = c } 返 x << 2 } # note\n const A = 'b', B = \"\\n\" struct S { a: str } 函 g() -> str { ret \"\" }"
fn times(s: str) -> str { while len(s) < 1000 { s = s + s } ret s }
fn answer(s: str, junk: str) -> str { if rewrite junk { $refused = $refused + 1 } e = rewrite s try 0 within 9999 ret str(e) + why() }
i = 0 bad = 0 kinds = 0 last = "" quotes = times("'") mixed = times("a'") slashes = "'" + times("\\") digits = "1.5e" + times("4") + "'" strings = times("\"' ")
while i <= len(t) {
  s = cut(t, 0, i) a = answer(s, "") if a != last { kinds = kinds + 1 last = a }        # an empty text is accepted, so behind it the memory is fresh
  if answer(s, quotes) != a || answer(s, mixed) != a || answer(s, slashes) != a || answer(s, digits) != a || answer(s, strings) != a { bad = bad + 1 pt "depends on what was there before:", s }
  i = i + 1
}
pt a, bad, kinds > 50, $refused == 5 * i''', '6the check did not hold 0 1 1')
FILL = '''
fn f(x) { ret x }  $b: int = alloc(1 << 20)  $n: int  $e: int  $i: int
fn w(s: str) { i = 0 while i < len(s) { poke8($b + $n, s[i]) $n = $n + 1 i = i + 1 } }
fn many(what: str, from, n, rest: str) -> str { $n = 0 i = from while i < from + n { w(what) w(str(i)) w(rest) i = i + 1 } ret str($b, $n) }
fn check(e) { m = why() if m[0] == 'l' { m = cut(m, find(m, ":") + 2, 99) } pt e, m, rewrite "fn f(x) { ret x + 1 }", f(1), rewrite "fn f(x) { ret x }", f(1) }
fn fill(what: str, n, rest: str) { $i = 0 $e = 0 while !$e { $e = rewrite many(what, $i * n, n, rest) $i = $i + 1 } check($e) }
'''
@test
def A3_too_many_functions():
    both(FILL + 'fill("fn a", 4096, "() {}\\n") pt $i * 4096 > 500000', '5 too many functions 0 2 0 1\n1')
@test
def A3_too_much_of_everything_else():
    """constants, structs, strings, source text: what does not fit is refused, and the program goes on"""
    both(FILL + '''fill("const C", 1024, " = 5\\n") pt $i * 1024 > 60000
fill("struct S", 128, " { a }\\n") pt $i * 128 > 4000
s = "0123456789abcdef" while len(s) < 1 << 25 { s = s + s }
while len(s) > 16 { $e = 0 while !$e { $e = rewrite "fn g() -> str { ret \\\\"" + s + "\\\\" }" } s = cut(s, 0, len(s) / 2) } check($e)
s = " " while len(s) < 1 << 26 { s = s + s }
while len(s) { $e = 0 while !$e { $e = rewrite s } s = cut(s, 0, len(s) / 2) } check($e)'''.replace('\\\\', '\\'), '''5 too many constants 0 2 0 1
1
5 too many structs 0 2 0 1
1
5 program too large 0 2 0 1
5 the source is too large 5 1 5 1''')
@test
def A3_a_refused_rewrite_uses_nothing_up():
    """its names are free again, and it takes no room in any table, however often it is repeated"""
    both(r'''pt rewrite "struct Q { a } const K = 1 $g: str fn q() { ret 1 } x = )", rewrite "struct Q { a, b } const K = \"k\" $g: float fn q(x: Q) -> str { $g = 1.5 ret K + str(x.b) + str($g) }"
rewrite "pt q(Q(1, 2))"
fn many(a: str, from, to, b: str) -> str { r = "" while from < to { s = "" k = from from = from + 100 while k < from { s = s + a + str(k) + b k = k + 1 } r = r + s } ret r }
fn often(a: str, n, b: str) {                          # three times refused, each time with other names, and then it is right
  i = 0 e = 0 while i < 3 { e = e + rewrite many(a, i * n, i * n + n, b) + "x = )" i = i + 1 } pt e, rewrite many(a, i * n, i * n + n, b)
}
often("struct S", 3000, " { a }\n") often("const C", 30000, " = 5\n")
fn first() -> str { ret "" } fn next() -> str { ret "" }
e = rewrite "fn first() -> str { ret \"first\" } x = )" + "fn next() -> str { ret \"next\" }" i = 0 while i < 9 { e = e + rewrite "x = \"0123456789 0123456789 0123456789\" x = )" i = i + 1 }
pt e, rewrite "fn first() -> str { ret \"first\" }", rewrite "x = \"0123456789 0123456789 0123456789\" x = )", rewrite "fn next() -> str { ret \"next\" }", addr(next()) - addr(first())''', '''1 0
k21.500000
3 0
3 0
10 0 1 0 16''')          # 5 bytes of text, a zero byte and the length of the next one: nothing of what was refused is between them
FUZZ = open(f'{here}/selffuzz.orb').read()
def fuzz(seed):
    if FUZZ.count('$seed = 1 ') != 1: raise Fail('no place for the seed')
    b = build(FUZZ.replace('$seed = 1 ', f'$seed = {seed} '))
    out, err, code = sh([b] if seed % 2 else [ORBIT, 'run', b + '.orb'], timeout=120)
    if code or err or not out.endswith('selffuzz ok\n'): raise Fail(f'seed {seed}: exit {code}\n{out[-1500:]}{err[-500:]}')
for seed in range(1, 5):
    def one(seed=seed): fuzz(seed)
    one.__name__ = f'A3_A4_random_damage_to_its_own_source_{seed}'; test(one)

@test
def A3_with_force_a_rewrite_is_still_all_or_nothing():
    """--force skips broken statements of the file, never those of a rewrite"""
    d = folder(); open(f'{d}/a.orb', 'w').write('fn f() { ret 1 }\nx = = 5\npt rewrite "fn f() { ret 2 x = = 5 }", why(), f()\npt rewrite "fn f() { ret 3 }", f(), save()\n')
    for name, how in ('run', [ORBIT, 'run', '--force', f'{d}/a.orb']), ('built', [f'{d}/a']):
        if name == 'built': sh([ORBIT, 'build', '--force', f'{d}/a.orb', '-o', f'{d}/a'])
        out, err, code = sh(how); same(name, (out, code), (f'1 line 1: expected a value {1 if name == "run" else 3}\n0 3 0\n', 0))
        same(name, err.split('\n')[-2], 'orbit: skipped a broken statement (line 2)')

@test
def A3_a_struct_skipped_by_force_stays_as_it_is():
    d = folder(); open(f'{d}/a.orb', 'w').write('''struct X { a, b: Nope }
before = source("X")
pt rewrite "struct X { z } fn g() { ret + }", source("X") == before
pt rewrite "struct X { z }", source("X") == before, rewrite "fn g(x: X) { ret 5 }", rewrite "fn h(x: X) { ret x.z }", why()
''')
    same('run', sh([ORBIT, 'run', '--force', f'{d}/a.orb'])[0], "3 1\n3 1 0 4 line 1: 'X' has no field 'z'\n")

# ---------- A4: try before adopting ----------
HOSTILE = [   # (new f, code, message)
    ('ret x + x', 6, 'the check did not hold'),
    ('ret peek(0)', 7, 'the candidate crashed: bad memory address (signal 11)'),
    ('poke(99, 1) ret x * x', 7, 'the candidate crashed: bad memory address (signal 11)'),
    ('ret x / (x - x)', 7, 'the candidate crashed: division by zero or overflow (signal 8)'),
    ('ret x % (x - x)', 7, 'the candidate crashed: division by zero or overflow (signal 8)'),
    ('while 1 { } ret 0', 8, 'still running after 100 ms'),
    ('t = alloc(16) t[0] = 1000 while 1 { sys(35, t, 0) } ret 0', 8, 'still running after 100 ms'),
    ('ret f(x) + 1', 7, 'the candidate crashed: bad memory address (signal 11)'),
    ('while 1 { a = alloc(50000000) } ret 0', 7, 'the candidate ended the process with exit code 70 (out of memory)'),
    ('sys(60, 0) ret x * x', 7, 'the candidate ended the process with exit code 0'),
    ('sys(231, 3) ret x * x', 7, 'the candidate ended the process with exit code 3'),
    ('sys(62, $me, 9) ret x * x', 7, NOT := 'the candidate crashed: a system call that is not allowed in a trial (signal 31)'),
    ('sys(62, 0 - 1, 9) ret x * x', 7, NOT), ('sys(200, sys(39), 9) ret x * x', 7, NOT),
    ('sys(87, \\"FILE\\") ret x * x', 7, NOT), ('sys(82, \\"FILE\\", \\"FILE2\\") ret x * x', 7, NOT),
    ('sys(2, \\"FILE\\", 1) ret x * x', 7, NOT), ('sys(2, \\"FILE\\", 577, 438) ret x * x', 7, NOT), ('sys(2, \\"FILE\\", 512) ret x * x', 7, NOT),
    ('sys(257, 0 - 100, \\"FILE\\", 2) ret x * x', 7, NOT), ('sys(76, \\"FILE\\", 0) ret x * x', 7, NOT), ('sys(1, 3, \\"x\\", 1) ret x * x', 7, NOT),
    ('while 1 { sys(57) } ret 0', 7, NOT), ('sys(59, \\"/bin/true\\", 0, 0) ret x * x', 7, NOT), ('sys(41, 2, 1, 0) ret x * x', 7, NOT),
    ('sys(101, 16, $me, 0, 0) ret x * x', 7, NOT), ('sys(1073741863) ret x * x', 7, NOT),
    ('$data[3] = 0 i = 3 while i < 60 { poke(1073741824 + i * 8, 0) i = i + 1 } ret g(x)', 7, 'the candidate crashed: bad memory address (signal 11)')]   # wrecks the call table
@test
def A4_hostile_candidates():
    """wrong, crashing, endless and hostile candidates are refused, and the running program is untouched"""
    d = folder(); f = f'{d}/file'; open(f, 'w').write('precious contents')
    src = '''
fn f(x) { ret x * x }
fn g(x) { ret x * 3 }
fixed fn check() { ret f(0) == 0 && f(3) == 9 && f(1 - 5) == 16 }
$me = sys(39)  $data = alloc(8000) i = 0 while i < 1000 { $data[i] = i * 7 i = i + 1 }
fd = sys(2, "FILE", 0) buf = alloc(16) sys(0, fd, buf, 4)        # an open file, at position 4
fn state() -> str {
  t = 0 i = 0 while i < 1000 { t = t * 31 + $data[i] i = i + 1 }
  ret str(t) + " " + str(f(12)) + " " + str(g(5)) + " " + str(codesize()) + source()
}
fn attempt(body: str) {
  before = state()
  ms = 9999  if find(body, "while 1 { }") >= 0 || find(body, "sys(35") >= 0 { ms = 100 }     # only these two run into it
  e = rewrite "fn f(x) { " + body + " }" try check() within ms
  pt e, why()
  if state() != before { pt "SOMETHING CHANGED" }
}
''' + ''.join(f'attempt("{c[0]}")\n' for c in HOSTILE) + '''
sys(0, fd, buf, 4) pt str(buf, 4), sys(8, fd, 0, 1), sys(39) == sys(39)
e = rewrite "fn f(x) { y = x ret y * y }" try check() within 9999  pt e, why() + "|", f(12), source("f")
'''
    want = ''.join(f'{c[1]} {c[2]}\n' for c in HOSTILE) + 'ious 8 1\n0 | 144 fn f(x) { y = x ret y * y }'
    both(src.replace('FILE', f), want)
    same('file', (open(f).read(), sorted(os.listdir(d))), ('precious contents', ['file']))
@test
def A4_a_candidate_cannot_forge_the_verdict():
    """it finds the page the answer comes back through and writes "passed" (3) there, then dies or gives a wrong answer"""
    both('''
fn f(x) { ret x }
fn page() {                                          # address of the shared page, from /proc/self/maps
  fd = sys(2, "/proc/self/maps") b = alloc(100000) n = 0 k = 1
  while k > 0 { k = sys(0, fd, b + n, 4000) n = n + k }
  m = str(b, n) i = find(m, "s 00000000 00:") v = 0
  while i > 0 && m[i - 1] != 10 { i = i - 1 }
  while m[i] != 45 { c = m[i] v = v * 16 + c - 48 - 39 * (c >= 97) i = i + 1 }
  ret v
}
fn attempt(body: str) { e = rewrite "fn f(x) { " + body + " }" try f(2) == 4 within 9999  pt e, why(), f(2) }
attempt("ret peek(page()) & 255")                    # it can be found and read: 2, being tried
attempt("poke(page(), 3) ret 1")
attempt("poke(page(), 3) sys(60, 0)")
attempt("poke8(page(), 3) while 1 { }")''', '''6 the check did not hold 2
''' + '7 the candidate crashed: bad memory address (signal 11) 2\n' * 3)
@test
def A4_output_of_a_trial_is_not_shown():
    both('''
fn f(x) { ret 1 }
e = rewrite "fn f(x) { pt \\"noise\\" sys(1, 2, \\"noise\\", 5) ret 2 }" try f(0) == 2
pt e, "quiet so far"  f(0)
e = rewrite "fn f(x) { ret 3 }  pt \\"top level\\"" try f(0) == 3       # runs in the trial and once for real
pt e, f(0)''', '0 quiet so far\nnoise\ntop level\n0 3', 'noise')
@test
def A4_the_check_can_use_everything_in_scope():
    both('''
struct Case { x, want }
fn f(x) { ret 0 }  fn helper(x) { ret 0 }
fn all(cases, n) { i = 0 while i < n { if f(cases[i * 2]) != cases[i * 2 + 1] { ret 0 } i = i + 1 } ret 1 }
fn improve(text: str, limit) {
  cases = alloc(48) cases[0] = 2 cases[1] = 5 cases[2] = 3 cases[3] = 10 cases[4] = 10 cases[5] = 101
  local = 41
  ret (rewrite text try all(cases, 3) && local == 41 && (rewrite "fn helper(x) { ret 7 }") == 0 && helper(0) == 7 within limit * 2) * 100 + local
}
pt improve("fn f(x) { ret x * x }", 5000), improve("fn f(x) { ret x * x + 1 }", 5000), f(20), helper(0)
e = rewrite "fn f(x) { ret 1 }" try (rewrite "fn f(x) { ret 2 }" try 1) == 9 && why() == "a trial cannot start another trial" && f(0) == 1
pt e, f(0)
e = rewrite "fn f(x) { ret 3 }" try save() == 9 && why() == "a trial cannot save"
pt e, f(0)''', '641 41 401 0\n0 1\n0 3')
@test
def A4_the_time_limit_is_worked_out_before_the_trial():
    both('''
fn f() { ret 1 }  fn limit() { $n = $n + 1 pt "limit", $n rewrite "fn f() { ret 10 }" ret 5000 }
e = rewrite "fn g() { ret f() }" try $n == 1 && f() == 10 within limit()
pt e, why() + "|", $n, f()''', 'limit 1\n0 | 1 10')
@test
def A4_a_program_that_has_forked_can_try_in_every_process():
    """four processes run trials at the same time and must not mix up their answers"""
    both('''
fn f() { ret 0 }
rewrite "fn f() { ret 0 }" try 1                                   # from here on there is something they could share by mistake
me = 0 while me < 4 && sys(57) != 0 { me = me + 1 }                 # fork: 0 to 3 are the children
if me == 4 { n = 0 bad = 0 st = alloc(8) while sys(61, 0 - 1, st, 0, 0) > 0 { n = n + 1 bad = bad + peek(st) } pt n, "processes, wrong answers:", bad >> 8 sys(60, 0) }
i = 0 bad = 0
while i < 150 {
  e = rewrite "fn f() { ret " + str(me) + " }" try (i + me) % 4 == 0 && f() == me within 9999
  if e != 6 * ((i + me) % 4 != 0) || f() != me && i > 3 { bad = 1 }
  i = i + 1
}
sys(60, bad)''', '4 processes, wrong answers: 0')
@test
def A4_leaves_no_processes_behind():
    b = build('''
fn f() { ret 1 }  i = 0
while i < 30 { e = rewrite "fn f() { while 1 { } ret 1 }" try f() within 1  if e != 8 { pt e, why() } i = i + 1 }
pt sys(61, 0 - 1, 0, 1, 0)''')                                        # wait for any child: there is none
    same('children', sh([b]), ('-10\n', '', 0))
    p = subprocess.Popen([build('fn f() { ret 1 }  pt "go"  rewrite "fn f() { while 1 { } ret 1 }" try f() within 60000')], stdout=subprocess.PIPE)
    p.stdout.readline(); time.sleep(.2); kids = lambda pid: open(f'/proc/{pid}/task/{pid}/children').read().split()
    k = kids(p.pid); p.kill(); p.wait(); time.sleep(.2)            # the program is killed while a trial runs
    try: state = re.search(r'State:\s+(\w)', open(f'/proc/{k[0]}/status').read())[1]
    except FileNotFoundError: state = 'gone'
    if state not in ('Z', 'gone'): raise Fail(f'trial {k} outlived its program: {state}')   # Z: dead, process 1 has not collected it yet

# ---------- A5: without a compiler on the machine ----------
@test
def A5_alone_in_an_empty_file_system():
    _, r = alone(build(GENERATIONS % 3000)); same('generations', (r[0].split('\n')[0], r[1], r[2]), ('3000 fn f(x) { ret x * 3 + 3000 }', '', 0))
    b = build('''
fn f(x) { ret x }
fixed fn check() { ret f(7) == 49 }
fn attempt(body: str, ms) { e = rewrite "fn f(x) { " + body + " }" try check() within ms  pt e, why() }
attempt("ret x +", 9999) attempt("ret x + 1", 9999) attempt("ret peek(0)", 9999) attempt("while 1 { } ret 0", 100) attempt("while 1 { alloc(50000000) } ret 0", 9999) attempt("ret x * x", 9999)
pt f(9), source("f"), sys(2, "/proc/self/exe", 0), save(), why()''')
    d, r = alone(b)
    same('trials', r, ('1 line 1: expected a value\n6 the check did not hold\n7 the candidate crashed: bad memory address (signal 11)\n'
        '8 still running after 100 ms\n7 the candidate ended the process with exit code 70 (out of memory)\n0 \n81 fn f(x) { ret x * x } -2 0 \n', '', 0))
    same('files', os.listdir(d), ['prog'])
@test
def A5_the_compiler_is_only_carried_when_needed():
    small, big = (os.path.getsize(build(s)) for s in ('pt "hello" + str(5)', 'pt "hello" rewrite "fn f() { }"'))
    if small > 16384 or big > 300000: raise Fail(f'{small} and {big} bytes')

@test
def A5_programs_that_need_a_second_pass():
    """something is used before its definition says that it is a string, so the first pass over the file ends with a mistake"""
    both('''fn f() { ret 1 }
pt why() + ".", rewrite "fn f() { ret 2 }"
s = later() + "b"
pt s, f(), rewrite "fn f() { ret 4 }", f()
fn later() -> str { ret "a" }''', '. 0\nab 2 0 4')
@test
def A5_which_braces_the_first_of_two_passes_counts():
    """it steps over the bodies of functions to find what is defined behind them; braces in characters, strings and comments are none"""
    for c in "'a'", "'{'", "'}'", r"'\''", "'\"'", "'#'", r"'\\'", r"'\x7b'", r"'\{'", 'len("{")', r'len("\"}\\")', '1 # }\n':
        want = len(eval(c[4:-1])) if c[0] == 'l' else 1 if c[0] == '1' else ord(eval(c.replace(r'\{', '{'))); q = c.replace('\\', '\\\\').replace('"', '\\"')
        for brace in '}', ' }': both(f"""fn f() {{ ret {c}{brace}
pt later() + str(f()), rewrite "fn f() {{ ret 1 + {q}{brace} fn g(x: S) {{ ret len(new() + x.a) }} struct S {{ a: str }} fn new() -> str {{ ret \\"ab\\" }}", why(), f()
fn later() -> str {{ ret "got " }}""", f'got {want} 0  {want + 1}')
@test
def A5_constants_leave_no_traces_in_a_second_pass():
    """the first of two passes works out constants before it knows any names, and more than once"""
    both("""pt later() + "b", X, D
const X = 5, C = X + 1, D = C
$s: str = "s"  fn later() -> str { ret $s }  fn f() { ret 1 }""", 'b 5 6')
    for broken in 'rewrite "fn f() { ret 2 }"', '$s', 'len($s)', 'later()', 'later(1, 2)', 'why() + $t', 'source()', 'arg(0)', '(rewrite "" try f() == 1)':
        d = folder(); open(f'{d}/a.orb', 'w').write(f'$s: str = "s"\nconst X = {broken}\npt later() + $s\nfn later() -> str {{ ret "a" }}\nfn f() {{ ret 1 }}\npt rewrite "fn f() {{ ret 7 }}", f(), $s\n')
        problems = "orbit: line 2: 'X' needs a value that is known when it is compiled\n"; skipped = 'orbit: skipped a broken statement (line 2)\n'
        if broken == 'later(1, 2)': problems = "orbit: line 2: 'later' takes 0 argument(s)\n"
        if broken == 'why() + $t': problems = "orbit: line 2: '+' needs a string on both sides; convert with str(x)\n"
        same(broken, sh([ORBIT, 'run', f'{d}/a.orb']), ('', problems, 1)); said = problems + 'orbit: 1 problem(s) reported above; the rest was compiled\n'
        same(broken, sh([ORBIT, 'build', '--force', f'{d}/a.orb', '-o', f'{d}/a']), ('', said, 0))
        same(broken, sh([ORBIT, 'run', '--force', f'{d}/a.orb']), ('as\n0 7 s\n', said + skipped, 0)); same(broken, sh([f'{d}/a']), ('as\n0 7 s\n', skipped, 0))
@test
def A5_when_force_skips_the_first_rewrite():
    d = folder(); open(f'{d}/a.orb', 'w').write('''fn f() { ret 1 }
x = (rewrite "fn f() { ret 2 }") + "a"
fn g() { ret rewrite "fn f() { ret 3 }" + 1 }
fn h() { ret rewrite "fn f() { ret 4 }" }
pt h(), f(), rewrite "fn f() { ret 5 }", f()''')
    sh([ORBIT, 'build', '--force', f'{d}/a.orb', '-o', f'{d}/a'])
    for how in [ORBIT, 'run', '--force', f'{d}/a.orb'], [f'{d}/a']: r = sh(how); same(how[0], (r[0], r[2]), ('0 4 0 5\n', 0))
# ---------- A7: undo() takes back what rewrite did ----------
@test
def A7_undo_step_by_step():
    both("""
fn f(x) { ret x + 1 }
pt "nothing to undo:", undo() size = codesize()
rewrite "fn f(x) { ret x + 2 } fn h(x) { ret f(x) * 2 } $new: str const C = 5" pt "new:", f(1), "undo:", undo(), "old:", f(1), "again:", undo(), "same size:", codesize() == size
pt "h is gone:", rewrite "fn k() { ret h(1) }", why()
pt "a refused one leaves nothing to undo:", rewrite "fn f(x) { ret 7 }", rewrite "fn f(x) { ret 'ab' }", undo(), f(1)
i = 1 while i < 6 { rewrite "fn f(x) { ret x * " + str(i) + " } fn n" + str(i) + "() { ret f(10) }" i = i + 1 }
n = undo() while n { pt n, f(10) n = undo() } pt "back at the start:", f(10), codesize() == size
rewrite "fn f(x) { ret x * 2 }" rewrite "$g = 77 struct P { a, b } fn p() { q = P(3, 4) ret q.b } fn f(x) { ret p() }" pt f(0), $g, undo(), f(4), $g, undo(), f(4)
s = source() rewrite "fn f(x) { ret 21 }" t = source() pt "source():", s == t, undo(), source() == s, f(1)
$text = "old" rewrite "fn f(x) { ret 1 } $text = \\"kept\\" $n = 5" pt "values stay:", undo(), $text, "a new name is free again:", rewrite "$n = \\"a string\\"", undo()""",
"""nothing to undo: 0
new: 3 undo: 1 old: 2 again: 0 same size: 1
h is gone: 4 line 1: function 'h' is never defined
a refused one leaves nothing to undo: 0 1 1 2
5 40
4 30
3 20
2 10
1 11
back at the start: 11 1
4 77 2 8 77 1 5
source(): 0 1 1 2
values stay: 1 kept a new name is free again: 0 1""")
@test
def A7_not_while_it_runs():
    """what still runs cannot be taken back: neither a function nor the top-level code of the new source"""
    both("""
fn f(x) { ret x + 1 }
rewrite "fn f(x) { u = undo() ret 100 + u }" pt f(1), undo(), f(1)
pt "top level:" rewrite "fn f(x) { ret 9 } pt undo(), f(1)" pt undo(), f(1)
rewrite "fn f(x) { ret 1 + (rewrite \\"fn f(x) { ret 50 }\\") }" pt f(1), f(1), undo(), f(1), undo(), f(1)
fn g(n) { if n { ret g(n - 1) } ret undo() } rewrite "fn f(x) { ret g(5) }" pt "deep in a call:", f(1), undo(), undo(), undo(), f(1)""", '100 1 2\ntop level:\n0 9\n1 2\n1 50 2 1 2 1\ndeep in a call: 0 3 2 1 2')
@test
def A7_what_is_over_does_not_matter():
    """calls that have returned leave their addresses on the stack, and later functions with many variables have these among theirs"""
    both("""
fn f(n) { if n { ret f(n - 1) + 1 } ret 0 } fn plain() { ret undo() }
""" + '\n'.join(f'fn wide{k}(x) {{ if x {{ {" ".join(f"v{i} = x" for i in range(k))} ret v{k - 1} }} ret undo() }}' for k in range(1, 60)) + """
rewrite "fn f(n) { if n { ret 1 + f(n - 1) } ret 0 }" pt f(40), plain() n = 0 k = 0
""" + '\n'.join(f'rewrite "fn f(n) {{ if n {{ ret 1 + f(n - 1) }} ret 0 }}" n = n + f(40) k = k + wide{k}(0)' for k in range(1, 60)) + """
pt n, k, undo()""", '40 1\n2360 59 0')
@test
def A7_in_a_trial():
    both("""
fn f(x) { ret x + 1 }
pt rewrite "fn f(x) { ret 11 }" try undo() == 0 && f(1) == 11, why(), f(1), undo(), f(1)
rewrite "fn f(x) { ret 1 }" rewrite "fn f(x) { ret 2 }"
pt rewrite "fn f(x) { ret 3 }" try undo() == 0 && (rewrite "fn f(x) { ret 4 }") == 0 && (rewrite "fn f(x) { ret 5 }") == 0 && undo() == 2 && f(1) == 4 && undo() == 1 && f(1) == 3 && undo() == 0, why(), f(1), undo(), f(1), undo(), f(1)
pt rewrite "fn f(x) { ret 6 }" try undo() == 1, why(), f(1), undo(), f(1)""", '0  11 1 2\n0  3 3 2 2 1\n6 the check did not hold 1 1 2')
@test
def A7_undo_costs_nothing():
    """200,000 versions leave no code behind, and 300,000 at once are no problem: then the oldest can no longer be taken back"""
    both("""
fn f(x) { ret x + 1 } fn now() { t = alloc(16) sys(228, 1, t) ret peek(t) * 1000000000 + peek(t + 8) }
size = codesize() t = now() i = 0 bad = 0
while i < 200000 { rewrite "fn f(x) { ret x * 3 + 5 }" if f(i) != i * 3 + 5 || undo() != 1 || f(i) != i + 1 { bad = bad + 1 } i = i + 1 }
pt bad, codesize() == size, "less than 20 us each:", (now() - t) / 200000 < 20000
i = 0 while i < 300000 { rewrite "fn f(x) { ret " + str(i) + " }" i = i + 1 }
n = undo() bad = 0 k = n while k > 1 { i = i - 1 if f(0) != i - 1 { bad = bad + 1 } k = undo() } pt n > 100000, n < 300000, bad, k, f(0) > 0""", '0 1 less than 20 us each: 1\n1 1 0 1 1')
@test
def A7_saves_what_is_left():
    b = build("""fn f() { ret 1 } fn g() { ret 1 }
pt f(), g() rewrite "fn f() { ret f0() } fn f0() { ret 2 }" rewrite "fn g() { ret 5 }" pt undo(), save(), why(), f(), g(), undo(), f()""")
    same('first', sh([b]), ('1 1\n2 0  2 1 1 1\n', '', 0)); same('second', sh([b]), ('2 1\n2 0  2 1 1 2\n', '', 0))

# ---------- safe(VALUE, OTHER) and crash() ----------
CRASHES = """struct P { a, b: float, s: str }
fn bad(x) { ret peek(x) } fn div(a, b) { ret a / b } fn ok(x) { ret x + 1 } fn deep(x) { ret deep(x + 1) + 1 }
"""
@test
def safe_gives_the_other_value():
    both(CRASHES + """
pt safe(ok(1), 7), crash(), safe(bad(5), 7), crash(), safe(div(1, 0), 8), crash(), safe(ok(2), 9), crash()
pt "nested:", safe(safe(bad(3), 1) + safe(div(5, 0), 20) + bad(4), 300), crash(), safe(1 + safe(bad(1), 2), 9), crash()
pt "types:", safe(1.5 / float(ok(1)), 0.0), safe(float(bad(8)), 2.25), safe("a" + str(ok(1)), "b"), safe(str_at(5) + "x", "none")
fn make(x) -> P { ret P(bad(x), 1.0, "s") } p = safe(make(3), P(4, 5.5, "t")) pt p.a, p.b, p.s
pt "stack:", safe(deep(0), -1), crash(), safe(deep(0), -2), safe(ok(5), 0)
$g = 0 fn half() { $g = $g + 1 $g = $g + bad(2) ret 1 } pt "what it changed stays:", safe(half(), 0), $g
pt "conditions:", safe(bad(1), 1) && 1, !safe(bad(1), 1), safe(bad(1), 3) == 3, safe(bad(1), 0) || 5 > 3
if safe(bad(1), 0) { pt "wrong" } else { pt "right" } while safe(bad(1), 0) { pt "wrong" }
fn other() { pt "only then" ret 5 } pt safe(ok(1), other()), safe(bad(1), other())
""", """2 0 7 11 8 8 3 0
nested: 300 11 3 11
types: 0.750000 2.250000 a2 none
4 5.500000 t
stack: -1 11 -2 6
what it changed stays: 0 1
conditions: 1 0 1 1
right
2 only then
5""")
@test
def safe_keeps_the_registers():
    """variables in registers, values that wait on the stack, and those of the caller are as before, whatever the crashed code had in there"""
    both(CRASHES + """
fn mix(a, b, c, d, e, f, g) -> float { x = 1.5 y = 2.5 z = a * 100 r = z + safe(bad(a), b) * 10 + c ret float(r) + x + y + float(d + e + f + g + z) }
fn clobber(n) { a = n b = n c = n d = n e = n x = 9.5 y = 8.5 z = 7.5 u = 6.5 v = 5.5 w = 4.5 if n > 3 { ret peek(n) } ret clobber(n + 1) + a + b + c + d + e + int(x + y + z + u + v + w) }
fn keeps(n) { a = 1 b = 2 c = 3 d = 4 e = 5 f = 6 x = 0.5 y = 1.5 z = 2.5 u = 3.5 v = 4.5 w = 5.5 q = 6.5 i = 0 r = 0 while i < n { r = r + safe(clobber(0), 1) i = i + 1 } pt a, b, c, d, e, f, x, y, z, u, v, w, q, i, r }
pt mix(1, 2, 3, 4, 5, 6, 7) keeps(3)
fn uses_less(n) { a = n ret safe(clobber(0), 5) + a } fn caller() { a = 1 b = 2 c = 3 d = 4 e = 5 x = 0.5 y = 1.5 r = uses_less(10) pt a, b, c, d, e, x, y, r } caller()
fn times(n) { wrong = 0 i = 0 while i < n { if safe(bad(i & 255), i) != i { wrong = wrong + 1 } i = i + 1 } ret wrong } pt times(200000)
""", """249.000000
1 2 3 4 5 6 0.500000 1.500000 2.500000 3.500000 4.500000 5.500000 6.500000 3 3
1 2 3 4 5 0.500000 1.500000 15
0""")
@test
def safe_and_rewrites():
    both(CRASHES + """
pt "in a trial:", rewrite "fn ok(x) { ret peek(x) }" try safe(ok(1), 44) == 44 && crash() == 11, why(), safe(ok(1), 45)
pt "a trial that crashes:", safe(rewrite "fn ok(x) { ret 5 }" try bad(1) == 1, 99), why(), crash()
rewrite "fn ok(x) { ret safe(div(x, 0), 6) }" pt "in a rewrite:", ok(1), crash(), undo(), safe(ok(1), 46), undo()
pt "new top-level code crashes:", safe(rewrite "fn ok(x) { ret x + 2 } peek(9)", 77), crash(), ok(1), undo(), ok(1)
fn halfway(n) { while n { rewrite "fn ok(x) { ret " + str(n * 100) + " }" n = n - 1 } ret peek(0) }
rewrite "fn ok(x) { ret 7 }" rewrite "fn ok(x) { ret 8 }" d = undo() rewrite "fn ok(x) { ret 8 }"
pt "it crashed halfway:", safe(halfway(5), -crash()), ok(0) n = undo() while n > d { n = undo() } pt "back:", n, ok(0), undo(), ok(0)
""", """in a trial: 0  45
a trial that crashes: 7 the candidate crashed: bad memory address (signal 11) 0
in a rewrite: 6 8 2 46 1
new top-level code crashes: 77 11 3 1 2
it crashed halfway: -11 100
back: 2 7 1 1""")
    b = build('fn bad(x) { ret peek(x) } fn f(x) { ret 1 }\npt f(1) if f(1) == 1 { pt rewrite "fn f(x) { ret safe(bad(x), 40) + 2 }", f(1), save(), why() }')
    same('first', sh([b]), ('1\n0 42 0 \n', '', 0)); same('saved', sh([b]), ('42\n', '', 0))
@test
def safe_leaves_other_signals_alone():
    """a crash outside of it ends the program as always, and so does a signal that somebody sends while it is at work"""
    for code, want in ((f'pt safe(sys(62, sys(39), 11), 9) pt "never"', -11), ('bad(2) pt "never"', -11), ('pt div(5, 0)', -8), ('pt deep(0)', -11), ('sys(62, sys(39), 15) sys(35, "\\x05\\0\\0\\0\\0\\0\\0\\0\\0\\0\\0\\0\\0\\0\\0\\0")', -15)):
        src = CRASHES + 'pt safe(bad(1), 5)\n' + code; b = build(src)
        for how, cmd in (('built', [b]), ('live', [ORBIT, 'run', b + '.orb'])): r = sh(cmd); same(f'{how}: {code}', (r[0][:2], r[1], r[2]), ('5\n', '', want))
@test
def safe_used_wrongly():
    for src, want in (('pt safe("a", 1)', 'this needs a string; convert with str(x)'), ('pt safe(1, 2.5)', 'this needs an integer, not a float; convert with int(x)'), ('pt safe(1)', 'safe takes 2 argument(s)'),
                      ('pt safe(1, 2, 3)', "expected ')'"), ('pt safe()', 'expected a value'), ('fn safe(x) { ret x } pt safe(4)', "'safe' is built in"), ('const X = safe(1, 2) pt X', "'X' needs a value that is known when it is compiled")):
        d = folder(); open(f'{d}/x.orb', 'w').write(src); same(src, sh([ORBIT, 'run', f'{d}/x.orb']), ('', f'orbit: line 1: {want}\n', 1))

# ---------- A6: saving ----------
@test
def A4_disturbed_at_every_system_call():
    """whatever fails or is killed in a trial: nothing gets out of it, the program goes on, what it is told is true, and the next
       trial works. The tracer makes every call slow, so the time limits are long"""
    b = build('''fn v() { ret 0 }
fn outside() { fd = sys(2, "made", 0x41, 0644) ret 2 }
e = rewrite "fn v() { pt \\"inside\\" ret 1 }" try v() == 1 within 60000
e2 = rewrite "fn v() { pt \\"inside\\" ret outside() }" try v() == 2 within 60000
e3 = rewrite "fn v() { pt \\"inside\\" ret 3 }" try v() == 3 within 60000
pt e, e2, e3, source("v")
'''); told = []
    def judge(k, who, name, how, r, d):
        same('files', os.listdir(d), ['prog'])
        if how == 'kill' and not who: return same('exit code', r[2], 137)
        if not who and (r[2] == 70 or r[2] == 1 and r[1] and not r[0] or name in ('write', '25')): return                      # it ends because there is no memory, or its own printing failed
        m = re.fullmatch(r'(\d) (\d) (\d) fn v\(\) \{ (.*) \}\n', r[0]); told.append(m and m[1] + m[2] + m[3])
        if not m or r[1:] != ('', 0) or sum(a != b for a, b in zip(told[-1], '070')) > 1 or not set(told[-1]) <= set('079') or m[2] == '0' or m[4] != ('pt "inside" ret 3' if m[3] == '0' else 'pt "inside" ret 1' if m[1] == '0' else 'ret 0'): raise Fail('a strange answer')
    calls, n = every_call(b, ['./prog'], judge, ways=('kill',))
    if n < 150 or {c[0] for c in calls} != {0, 1, 2, 3} or not {'070', '770', '077'} <= set(told): raise Fail(f'the disturbances missed: {n}, {set(told)}')
COUNTER = '''# counts its own starts
fn starts() { ret 0 }
n = starts() + 1
e = rewrite "fn starts() { ret " + str(n) + " }"
pt n, e, save(), why()
'''
@test
def A6_the_next_start_begins_from_the_saved_version():
    b = build(COUNTER)
    for i in range(1, 6): same('built', sh([b]), (f'{i} 0 0 \n', '', 0))
    for i in range(1, 6): same('source', sh([ORBIT, 'run', b + '.orb']), (f'{i} 0 0 \n', '', 0))
    same('source file', open(b + '.orb').read(), COUNTER.replace('ret 0 }', 'ret 5 }'))
    same('saved binary is what build makes of the saved source', open(b, 'rb').read() == open(build(COUNTER.replace('ret 0 }', 'ret 5 }')), 'rb').read(), True)
    d, r = alone(b); same('alone', r, ('6 0 0 \n', '', 0)); same('alone again', alone(b, keep=d)[1], ('7 0 0 \n', '', 0))
    same('files', sorted(os.listdir(os.path.dirname(b))), ['prog', 'prog.orb'])
@test
def A6_saves_everything_a_program_consists_of():
    src = '''struct P { a }
fn use(p: P) { ret p.a }
$note = "first"
fn note() -> str { $note = "x" + $note ret $note }
runs = starts()
if runs == 0 {
  if rewrite "struct Q { s: str, next: Q }  $q: Q  $rate: float  $k = 5
    fn push(s: str) { $q = Q(s, $q) }  fn first() -> str { ret $q.s }
    fn rate() -> float { ret $rate + 0.25 }  fn note() -> str { ret $note + first() }" { pt why() }
  if rewrite "fn use(p: P) { push(\\"n\\" + str(p.a)) $rate = 2.0 ret rate() * 4 == 9 }" { pt why() }
}
fn starts() { ret 0 }
rewrite "fn starts() { ret " + str(runs + 1) + " }"
pt runs, use(P(6)), note(), save(), why()
'''
    b = build(src)
    for i in range(4):
        for how in ([b], [ORBIT, 'run', b + '.orb']): same(how, sh(how), (f'{i} 1 firstn6 0 \n', '', 0))
    text = open(b + '.orb').read(); same('type of $note declared once', text.count('$note: str'), 1)
@test
def A6_saves_what_build_makes_of_the_source():
    """byte for byte, whatever the program did before: rewrites of many lines, refused ones, trials"""
    b = build('''fn f(a) { ret a }  fn g(s: str) -> str { ret s }


e = rewrite "\\n\\n\\nfn f(a) {\\n  ret g(\\"x\\") +\\n1 }"
e2 = rewrite "fn f(a) {\\n  ret a + 1 }\\n\\n\\nfn h(x: float) -> float { ret x * 2.5 }\\n\\n"
e3 = (rewrite "fn g(s: str) -> str {\\n\\n\\n ret s + s }" try len(g("ab")) == 4)
if arg(1) == "source" { pt source() } else { pt e, e2, e3, save(), why() }
'''); src = sh([b, 'source'])[0]; same('the program', sh([b]), ('2 0 0 0 \n', '', 0)); same('build', sh([ORBIT, 'run', '--force', '/dev/null'])[2], 0)
    open(f'{b}2.orb', 'w').write(src[:-1]); same('build', sh([ORBIT, 'build', f'{b}2.orb', '-o', f'{b}2']), ('', '', 0)); same('the same file', contents(b) == contents(f'{b}2'), True)
@test
def A6_refuses_to_overwrite_what_it_did_not_load():
    b = build(COUNTER.replace('pt n', 'pt "ready" t = alloc(8) sys(0, 0, t, 1) pt n'))
    for how, path in (([b], b), ([ORBIT, 'run', b + '.orb'], b + '.orb')):
        p = subprocess.Popen(how, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True); p.stdout.readline()
        os.unlink(path); open(path, 'w').write('edited by someone else')
        same('answer', p.communicate('x')[0], '1 0 9 the file has changed since this program started\n')
        same('file', open(path).read(), 'edited by someone else')
@test
def A6_keeps_name_mode_and_links():
    b = build(COUNTER); os.chmod(b, 0o741); os.symlink(b, b + '-link')
    same('through a link', sh([b + '-link'], cwd='/'), ('1 0 0 \n', '', 0)); same('again', sh(['./prog'], cwd=os.path.dirname(b)), ('2 0 0 \n', '', 0))
    same('mode and link', (oct(os.stat(b).st_mode & 0o7777), os.path.islink(b + '-link')), ('0o741', True))
@test
def A6_first_used_by_a_rewrite():
    """nothing in the program asks for its source or saves it: that comes with a new version, whose top-level code does it at once"""
    src = 'fn f() { ret 1 }\npt rewrite "fn f() { ret f0() + 1 } fn f0() { ret 5 } pt save(), why(), len(source())", why(), f()\n'
    b = build(src); new = 'fn f() { ret f0() + 1 }\n' + src.split('\n')[1] + '\nfn f0() { ret 5 }\n'; want = (f'0  {len(new)}\n0  6\n', '', 0)
    for i in range(3):
        same('orbit run', sh([ORBIT, 'run', b + '.orb']), want); same('built binary', sh([b]), want)
        same('source file', open(b + '.orb').read(), new); same('text in the binary', new.encode() in open(b, 'rb').read(), True)
@test
def A6_twice_in_one_run():
    b = build(COUNTER + 'rewrite "fn starts() { ret 50 }" pt save()\n')
    same('first', sh([b])[0], '1 0 0 \n0\n'); same('second', sh([b])[0], '51 0 0 \n0\n')
@test
def A6_can_be_started_while_another_copy_saves():
    b = build(COUNTER); path = os.path.dirname(b); busy = 0; answers = set()
    for i in range(40):
        ps = []
        while len(ps) < 4:
            try: ps.append(subprocess.Popen([b], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
            except OSError as e: busy += 1; time.sleep(.001)       # "Text file busy": somebody has it open for writing
            if busy > 20: break
        for p in ps: out, err = p.communicate(timeout=60); answers.add((err, p.returncode, out.split(' ', 2)[2]))
    same('failed starts', busy, 0); same('files', sorted(os.listdir(path)), ['prog', 'prog.orb'])
    if not answers <= {('', 0, '0 \n'), ('', 0, '9 the file has changed since this program started\n')}: raise Fail(str(answers))
    if not 41 <= int(sh([b])[0].split()[0]) <= 161: raise Fail('lost count')
def stages(src=COUNTER):
    return build(src), build(src.replace('ret 0 }', 'ret 1 }'))
def saves_disturbed(cmd, first, second, file):
    """COUNTER, disturbed at each system call of its own and of the process that saves it"""
    versions = [contents(first), contents(second)]; after = []
    def judge(k, who, name, how, r, d):
        now = intact(d, file, versions, how in ('kill', 'all') and between(calls, k)); m = re.fullmatch(r'1 (\d) (\d) (.*)\n', r[0]); after.append(now)
        if how == 'all' or how == 'kill' and not who: same('exit code', r[2], 137)
        elif not who and (name == 'write' or name == '25'): pass                                                   # its own printing failed, or orbit.orb could not move the program to its place (mremap)
        elif not who and not r[0] and (r[2] == 70 or r[2] == 1 and r[1]): same('the file', now, 0)                  # it ends at once: no memory, or the source cannot be read
        else:
            if not m or r[1:] != ('', 0): raise Fail('no answer')
            e, s, why = int(m[1]), int(m[2]), m[3]
            if s not in (0, 9) or (s == 0) != (why == '') or e not in ((0,) if who else (0, 9)) or e and s and name == 'mmap': raise Fail('a strange answer')
            if not s and now != (not e): raise Fail('save() says 0, but the file is not the current version')
            if s and now and k < rename: raise Fail('save() says 9, but the file is the new one')                    # after that call it can be
        same('the next start', sh(cmd, cwd=d), (f'{now + 1} 0 0 \n', '', 0))
    d = folder(); copy(first, f'{d}/{file}'); r, calls = disturbed(d, 0, 'none', *cmd); same('undisturbed', r, ('1 0 0 \n', '', 0)); rename = [c[:2] for c in calls].index((1, 'rename')) + 1
    _, n = every_call(first, cmd, judge, file)
    if n < 150 or {c[0] for c in calls} != {0, 1} or not 5 < sum(after) < n - 5: raise Fail(f'the disturbances missed: {n}, {sum(after)} new files')
@test
def A6_disturbed_at_every_system_call():
    """the process is killed right before the call, or all are, or the call fails"""
    saves_disturbed(['./prog'], *stages(), 'prog')
@test
def A6_disturbed_at_every_system_call_live():
    """the same for `orbit run`, which saves source text"""
    first, second = stages(); saves_disturbed([ORBIT, 'run', 'prog.orb'], first + '.orb', second + '.orb', 'prog.orb')
@test
def A6_goes_on_saving_after_an_interrupted_save():
    """the process that saves is disturbed at each of its calls; after that the program saves again"""
    b = build('fn v() { ret 0 }\nrewrite "fn v() { ret " + str(v() + 1) + " }" e = save() m = why() e2 = save() pt v(), e, m, e2, why()\n'); told = []
    def judge(k, who, name, how, r, d):
        if not re.fullmatch('1 (0 |9 .+) 0 \n', r[0]) or r[1:] != ('', 0): raise Fail('no such answer')
        told.append(r[0][2]); same('the next start', (sh(['./prog'], cwd=d), contents(f'{d}/prog').count(b'fn v() { ret 2 }')), (('2 0  0 \n', '', 0), 1))
    every_call(b, ['./prog'], judge, only=lambda who: who == 1, ways=('kill',))
    if told.count('9') < 40 or told.count('0') < 3: raise Fail(f'the disturbances missed: {told}')
@test
def A6_is_on_disk_before_it_replaces_the_old_file():
    first, _ = stages(); d = folder(); copy(first, f'{d}/prog'); saver = [c for c in disturbed(d, 0, 'none', './prog')[1] if c[0] == 1]; names = [c[1] for c in saver]
    i = names.index('rename'); disk = [n for n in names if n in ('write', 'fsync', 'linkat', 'rename')]; j = disk.index('rename'); same('order', (disk[j-2:j+2], disk.count('fsync'), disk.count('rename')), (['fsync', 'linkat', 'rename', 'fsync'], 2, 1))
    wrote = {c[2][0] for c in saver if c[1] == 'write'}; same('the same file', (len(wrote), {c[2][0] for c in saver[:i] if c[1] in ('fsync', 'linkat')}), (1, wrote))
def kill_at_random(seed):
    """saves as fast as it can and is killed at some moment, many times over"""
    rnd = random.Random(seed); src = 'fn v() { ret 0 }\nn = v()\nwhile 1 { n = n + 1 rewrite "fn v() { ret " + str(n) + " }" if save() { pt why() } }\n'
    b = build(src); path = b + '.orb' if seed % 2 else b; how = [ORBIT, 'run', path] if seed % 2 else [path]; seen = -1; i = 0; end = time.time() + 60
    while i < 60 or seen < 20 and time.time() < end:           # a busy machine saves fewer versions in the same time
        i += 1
        p = subprocess.Popen(how, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); time.sleep(rnd.uniform(.001, .06))
        p.kill(); out = p.communicate()[0]; same('output', out, '')
        for f in [f for f in os.listdir(os.path.dirname(path)) if f.endswith('.tmp')]:   # complete, or it would not start
            f = f'{os.path.dirname(path)}/{f}'; same('left over copy', version(f, seed) > 0, True); os.unlink(f)
        v = version(path, seed)
        if v < seen: raise Fail(f'went back from version {seen} to {v}')
        seen = v
    if seen < 20: raise Fail(f'only {seen} versions were saved')
def version(path, seed):
    if seed % 2:
        m = re.fullmatch(r'fn v\(\) \{ ret (\d+) \}\nn = v\(\)\nwhile 1 \{ .* \}\n', open(path).read())
        if not m: raise Fail('broken source file')
        return int(m[1])
    data = open(path, 'rb').read(); m = re.search(rb'fn v\(\) \{ ret (\d+) \}\nn = v', data)
    if not m or data != known(int(m[1])): raise Fail('broken binary')
    return int(m[1])
def known(n):
    return open(build('fn v() { ret %d }\nn = v()\nwhile 1 { n = n + 1 rewrite "fn v() { ret " + str(n) + " }" if save() { pt why() } }\n' % n), 'rb').read()
for seed in range(1, 5):
    def one(seed=seed): kill_at_random(seed)
    one.__name__ = f'A6_killed_at_random_moments_{seed}'; test(one)

run_tests('rewrite tests')
