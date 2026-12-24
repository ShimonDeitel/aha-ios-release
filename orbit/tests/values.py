"""Strings, global variables and float literals. Usage: values.py [seed]; ORBIT=path picks another compiler.
   1) decimal numbers must become the same 64 bits as in Python, down to the last one
   2) random string operations must give what the same operations on Python bytes give
   3) global variables, and the messages for mistakes with strings and globals
   4) constants, characters, the command line"""
import os, random, shutil, struct, subprocess, sys, tempfile
from fractions import Fraction
from tools import output
rnd = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
ORBIT = os.path.abspath(os.environ.get('ORBIT', './orbit'))
d = tempfile.mkdtemp(); bad = 0
def orbit(src, *more):
    open(d+'/t.orb', 'wb').write(src if isinstance(src, bytes) else src.encode())
    r = output([ORBIT, 'run', *more, d+'/t.orb'], 60); return (r[0], r[1].decode(errors='replace')) if r else (b'', 'runs or prints without end')
def mistake(src, message, line=0):                             # in the last line unless `line` says where, and that must not depend on what comes after it
    want = f'orbit: line {line or 1 + src.count(chr(10))}: {message}\n' if message else ''; check(src, orbit(src)[1], want)
    if not (message or '').startswith('expected'): check(src + ' <and one more line>', orbit(src + '\nx9 = 1\n')[1], want)
def check(name, got, want):
    global bad
    if got == want: return
    bad += 1; print(f'FAIL {name}: got {got!r:.600} want {want!r:.600}')

# ---------- 1) decimal numbers ----------
def double(bits): return struct.unpack('<d', struct.pack('<Q', bits))[0]
def digits(f):                                                 # the exact decimal digits of a fraction with a power of two below
    e = 0
    while f.denominator != 1: f *= 10; e += 1
    s = str(f.numerator).rjust(e + 1, '0'); return s[:len(s)-e] + '.' + (s[len(s)-e:] or '0')
num = ['0.0', '1.0', '0.1', '123456789012345678901234567890.0', '1.7976931348623157e308', '1.7976931348623158e308', '1.7976931348623159e308', '1.0e309', '1.0e-400',
       '4.9e-324', '2.4703282292062327e-324', '2.4703282292062328e-324', '2.2250738585072011e-308', '2.2250738585072014e-308', '9007199254740993.0', '9007199254740992.5',
       '0.500000000000000166533453693773481063544750213623046875', '8.5', '08.5', '1.5E3', '1.5e+3', '1.0e22', '1.0e23', '0.' + '0'*400 + '1e400', '1' + '0'*400 + '.0e-400', '0.0e999999999', '1.' + '9'*1200]
for _ in range(1500):
    k = rnd.randrange(6)
    if k == 0: num.append(f'{rnd.randrange(10**rnd.randrange(1, 20))}.{rnd.randrange(10**rnd.randrange(1, 20))}')
    if k == 1: num.append(f'{rnd.randrange(10)}.{rnd.randrange(10**rnd.randrange(1, 30))}e{rnd.randrange(-345, 312)}')
    if k == 2: num.append(('%.17e' if rnd.random() < .5 else '%.16e') % double(rnd.randrange(0x7ff0000000000000)))
    if k == 3: num.append('%.20e' % double(rnd.randrange(1 << rnd.randrange(1, 53))))             # subnormal
    if k >= 4:                                                                                    # exactly between two doubles, or a hair beside it
        b = rnd.randrange(0x3000000000000000, 0x4800000000000000) if k == 4 else rnd.randrange(1 << 54)
        s = digits((Fraction(double(b)) + Fraction(double(b + 1))) / 2); w = rnd.randrange(3)
        num.append(s if w == 0 else s + '1' if w == 1 else s[:-1] + str(int(s[-1]) - 1) + '9' if s[-1] != '0' else s)
out, err = orbit('struct F { x: float }\n' + ''.join(f'pt peek(addr(F({s})))\n' for s in num))
got = out.split(); check('errors', err, ''); check('how many numbers', len(got), len(num))
for s, g in zip(num, got):
    want = struct.unpack('<q', struct.pack('<d', float(s)))[0]
    if int(g) != want: check(f'number {s[:80]}', float.hex(double(int(g))), float.hex(float(s)))
for s in ['0', '7', '0x7b', '0xFFFFFFFFFFFFFFFF', '0173', '9223372036854775807', '18446744073709551615']:   # like in C
    v = int(s, 8) if s[0] == '0' and s.isdigit() else int(s, 0); v -= (v >> 63) << 64
    check(f'integer {s}', orbit(f'pt {s}')[0].decode(), f'{v}\n')

# ---------- 2) strings ----------
def quote(b): return b'"' + b''.join(b'\\' + bytes([c]) if c in b'"\\' else b'\\n' if c == 10 else bytes([c]) if 32 <= c < 127 and rnd.random() < .9 else b'\\x%02x' % c for c in b) + b'"'
def some(): return bytes(rnd.choice(b'aabbc"\\ \n\x00\xff\xe6') for _ in range(rnd.choice([0, 1, 2, 3, 5, 8, 9, 17, 40])))
def order(a, b): return (a > b) - (a < b)
prog, want = [b'''fn show(s: str) { i = 0 pt len(s) while i < len(s) { pt s[i] i = i + 1 } }
fn num(s: str) { ret int(s) }
fn sign(n) { if n < 0 { ret -1 } ret n > 0 }
'''], []
for i in range(1500):
    a, b, c = some(), some(), some(); f, t = rnd.randrange(-3, 45), rnd.randrange(-3, 45); k = rnd.randrange(7)
    if rnd.random() < .3: b = a + b if rnd.random() < .5 else a
    if k == 0: prog.append(b'show(%s + %s + %s)' % (quote(a), quote(b), quote(c))); r = a + b + c
    if k == 1: prog.append(b'x = %s show(cut(x, %d, %d))' % (quote(a), f, t)); r = a[max(f, 0):max(t, 0)]
    if k == 2: prog.append(b'x = %s y = %s pt x == y, x != y, x < y, x <= y, x > y, x >= y' % (quote(a), quote(b))); r = [' '.join(str(int(v)) for v in (a == b, a != b, a < b, a <= b, a > b, a >= b))]
    if k == 3:
        s = a + b + c; prog.append(b'pt find(%s, %s, %d), find(%s, %s)' % (quote(s), quote(b), f, quote(s), quote(c))); r = [f'{s.find(b, max(f, 0))} {s.find(c)}']
    if k == 4: n = rnd.randrange(-1 << 63, 1 << 63) >> rnd.randrange(64); prog.append(b'show(str(%d)) pt num(str(%d)) == %d' % (n, n, n)); r = str(n).encode()
    if k == 5: x = rnd.randrange(-10**9, 10**9) / 64; prog.append(b'show(str(%s))' % str(x).encode()); r = b'%f' % x
    if k == 6: s = rnd.choice([b'', b' ', b'\n\t ']) + str(rnd.randrange(-9999, 9999)).encode() + rnd.choice([b'', b'x', b' 5', b'\x00']); prog.append(b'pt num(%s)' % quote(s)); r = [str(int(s.strip(b'\n\t \x00x').split()[0]))]
    want += r if isinstance(r, list) else [str(len(r))] + [str(v) for v in r]
    if k == 4: want.append('1')
out, err = orbit(b'\n'.join(prog)); check('string errors', err, ''); got = out.decode().split('\n')[:-1]
if got != want:
    i = next((i for i, (g, w) in enumerate(zip(got, want)) if g != w), min(len(got), len(want))); check(f'string operations, line {i}', got[i:i+5], want[i:i+5])
check('a string printed as it is', orbit('pt "a\\"b\\\\c\\td\\x41\\x00z" + "é"')[0], b'a"b\\c\tdA\x00z\xc3\xa9\n')

# ---------- 3) globals and mistakes ----------
check('sys: arguments left out are 0', orbit('fn junk(a, b, c, d, e, f, g) { ret (a+b)*((c+d)*((e+f)*((g+a)*((b+c)*((d+e)*((f+g)*(a+c))))))) }\njunk(1,2,3,4,5,6,7) pt sys(61, -1), sys(61, -1, 0), sys(61, -1, 0, 0), sys(9, 0, 4096, 3, 34) > 0'), (b'-10 -10 -10 1\n', ''))
check('globals', orbit('''
fn bump() { $n = $n + 1 $f = $f * 2 $s = $s + "." ret $n }
$f: float  $list: Node  $s: str  $never: str                 # declarations count from the start of the file
$f = 0.75
struct Node { v, next: Node }
fn add(v) { $list = Node(v, $list) }
bump() add(bump()) add(bump())
pt $n, $f, $s + "|" + $never + "|", $list.v, $list.next.v, len($never), $unset
$list.v = $list.v + 40  pt $list.v
'''), (b'3 6.000000 ...|| 3 2 0 0\n43\n', ''))
for src, message in {
    '$a = 1 $a = "x"': "'$a' holds integers since line 1; declare it first: $a: str",
    '$a = "x" $a = 1': "'$a' holds strings since line 1, not integers", '$a = 1 $a = 1.5': "'$a' holds integers since line 1; declare it first: $a: float",
    'fn f() -> str { ret $a } $a: str': None, 'fn f() { ret $a } $a: str': 'this is a string, not a number', '$a = 1.5 $a = "x"': "'$a' holds floats since line 1, not strings",
    '$a = 1\n$b = 2\n$a = "x"': "'$a' holds integers since line 1; declare it first: $a: str", '$a: str\n$b = 1\n$a: int': "'$a' holds strings since line 1; declare it before it is used",
    'struct P { a }\nx = 1\nstruct P { b }': "struct 'P' already exists with other fields", 'fn f() {\n  x = 1 ret x +\n    "a" }': "'+' needs a string on both sides; convert with str(x)", 'fn f(a) { ret a }\nx = f(1, 2)': "'f' takes 1 argument(s)",
    'fn f(x: float) { ret 1 }\nf(\n"a")': 'this is a string, not a number', 'pt 1\nx = nope(1)': "function 'nope' is never defined", 'pt 1\nret': 'ret outside a function', 'x = 5\nx.y = 1': "'.' needs a struct value", 'struct P { a }\nx = P(1, 2)': "'P' takes 0 or 1 values",
    'x = 1.5\nx = x % 2': "'%' needs integers", 'pt 1\nrewrite 5': 'rewrite needs a string of Orbit source',
    'pt "a" - "b"': "'-' needs numbers, not strings", 'pt "a" && 1': 'this is a string, not a number', 'x = "a" x = 5': 'this needs a string; convert with str(x)',
    'pt cut("abc", 1)': 'cut takes 3 argument(s)', 'pt len(5)': 'this needs a string; convert with str(x)', 'fn len(x) { }': "'len' is built in", 'pt f()\nfn f() { ret 1 }\nfn g() { }\nfn f() { ret 2 }': "'f' is already defined in line 2", 'if "a" { }': 'this is a string, not a number',
    's = "a\\\nb\n\\\\"\npt nowhere': "unknown variable 'nowhere'", 'fn f() { s = "\\\n{\n" ret \'"\'}\nconst A = 1\npt later() + "a"\nfn later() -> str { ret "b" }\nconst A = 2': "'A' has another value since line 4",
    '$s: str = "s"\npt $s\nconst C = len($s)': "'C' needs a value that is known when it is compiled", '$s: str = "s" $f: float fn f() -> str { ret $s }\npt f() + str(later($f)) + $later\nfn later(x: float) -> str { ret "l" } $later: str\nconst A = 1, B = later($f), C = $later.x': "'B' needs a value that is known when it is compiled",
    'rewrite 5': 'rewrite needs a string of Orbit source', 'pt "abc"["x"]': 'this is a string, not a number', '$x.y = 5': "'.' needs a struct value"}.items():
    mistake(src, message)
mistake('$a = 1\n$a: str', "'$a' holds strings since line 2, not integers", 1); mistake('pt 1\nif "a" {\n}', 'this is a string, not a number', 2)
mistake('fn f(a) { ret 1 }\nx = f(1)\nfn f(a, b)\n{ ret 1 }', "'f' is already defined in line 1", 3)
# ---------- 4) constants, characters, the command line ----------
check('constants', orbit('''
pt SIZE, HALF, TEXT, LETTER, MORE, twice(SIZE)               # they count from the start of the file
const SIZE = 3 * (4 + 1), HALF = -0.5,
  TEXT = "a\\"b", LETTER = 'a' + 1, MORE = SIZE << 4 | 1, MASK = 0x80000000 - 1
fn twice(n) { SIZE2 = n & MASK ret SIZE2 * 2 }
fn hide(SIZE) { MASK = SIZE + 1 ret MASK }                   # a parameter or a variable of the same name hides them
const SIZE = 15                                              # saying the same again is fine
恒 NEG = -SIZE  const LESS = SIZE < 20, HALVED = SIZE >> 1, FLIP = HALF, BACK = -FLIP
pt NEG, len(TEXT), MASK, LESS, HALVED, BACK, hide(1), "abc"[1] == 'b', '\\n' + '\\\\' + '\\\'' + '\\x41' + '"', ' ', '#', '{'
s = "abc" pt str_at(addr(s)) == s, str_at(addr(s)) + "d", len(串(addr("")))
'''), (b'15 -0.500000 a"b 98 241 30\n-15 3 2147483647 1 7 0.500000 2 1 240 32 35 123\n1 abcd 0\n', ''))
for src, message in {
    'const A = 1.5 * 2.0': "'A' needs a value that is known when it is compiled", 'const A = "a" + "b"\nx = 1': "'A' needs a value that is known when it is compiled", 'const A = B\nx = 1': "unknown variable 'B'",
    'const A = 7 / 2\nx = 1': "'A' needs a value that is known when it is compiled", 'const A = f()\nfn f() { ret 1 }': "'A' needs a value that is known when it is compiled", 'const A = 1 const A = 2\nx = 1': "'A' has another value since line 1", 'const A = 1 const A = 1.0': "'A' has another value since line 1",
    'const A = "x" const A = "y"': "'A' has another value since line 1", 'const A = "x" const A = "x"': None, 'const 5 = 1': 'expected a name for the constant', 'const A = 5,': 'expected a name for the constant', 'const A 5': "expected '='",
    'fn f() { const A = 1 }': 'definitions go at the top level', "pt ''": "expected one character between quotes, like 'a'", "pt 'ab'": "expected one character between quotes, like 'a'", "pt 'é'": "expected one character between quotes, like 'a'", "pt '\\\n'": "expected one character between quotes, like 'a'",
    'pt arg()': 'arg takes 1 argument(s)', 'pt arg("a")': 'this is a string, not a number', 'pt str_at("a")': 'this is a string, not a number', 'fn arg(n) { }': "'arg' is built in"}.items():
    mistake(src, message, 1)
prog = 'i = 0 while arg(i) != "" { pt i, 参(i), len(arg(i)) i = i + 1 } pt arg(-1) + "|" + arg(9999999) + "|"\n'; open(d+'/t.orb', 'w').write(prog)
subprocess.run([ORBIT, 'build', d+'/t.orb', '-o', d+'/t'])
for name, how in ('run', [ORBIT, 'run', d+'/t.orb']), ('built', [d+'/t']):
    out = subprocess.run(how + ['a', '--force', 'x y', '-o', 'é', '', 'z'], capture_output=True).stdout.decode()
    check(f'arguments, {name}', out, f'0 {how[-1]} {len(how[-1])}\n1 a 1\n2 --force 7\n3 x y 3\n4 -o 2\n5 é 2\n||\n')
check('source() of a program that never rewrites', orbit('pt source()  # é\n'), ('pt source()  # é\n\n'.encode(), ''))
shutil.rmtree(d)
print('values ok' if not bad else f'values FAILED: {bad}'); sys.exit(bad > 0)
