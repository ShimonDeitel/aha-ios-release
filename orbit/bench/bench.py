"""Same five programs in Orbit, C, Rust, Go, Java, Node and Python.
   Prints the best of 3 runs in milliseconds, start-up included (1 run for Python),
   and stops if any two languages disagree on an answer."""
import os, shutil, subprocess, sys, tempfile, time
here = os.path.dirname(os.path.abspath(__file__)); d = tempfile.mkdtemp()
P = {}
P['fib'] = dict(
orb='''函 fib(n) { 若 n < 2 { 返 n } 返 fib(n-1) + fib(n-2) }
印 fib(35)''',
c='''long fib(long n) { return n < 2 ? n : fib(n-1) + fib(n-2); }
int main(void) { printf("%ld\\n", fib(35)); }''',
rs='''fn fib(n: i64) -> i64 { if n < 2 { n } else { fib(n-1) + fib(n-2) } }
fn main() { println!("{}", fib(35)); }''',
go='''func fib(n int64) int64 { if n < 2 { return n }; return fib(n-1) + fib(n-2) }
func main() { fmt.Println(fib(35)) }''',
java='''static long fib(long n) { return n < 2 ? n : fib(n-1) + fib(n-2); }
public static void main(String[] a) { System.out.println(fib(35)); }''',
js='''function fib(n) { return n < 2 ? n : fib(n-1) + fib(n-2) }
console.log(fib(35))''',
py='''def fib(n): return n if n < 2 else fib(n-1) + fib(n-2)
print(fib(35))''')
P['sieve'] = dict(
orb='''函 primes(n) {
  a = 内(n * 8)  count = 0  i = 2
  当 i < n {
    若 a[i] == 0 { count = count + 1  j = i * i  当 j < n { a[j] = 1  j = j + i } }
    i = i + 1
  }
  返 count
}
印 primes(5000000)''',
c='''int main(void) { long n = 5000000, count = 0, *a = calloc(n, 8);
for (long i = 2; i < n; i++) if (!a[i]) { count++; for (long j = i*i; j < n; j += i) a[j] = 1; }
printf("%ld\\n", count); }''',
rs='''fn main() { let n = 5000000usize; let mut a = vec![0i64; n]; let mut count = 0; let mut i = 2;
while i < n { if a[i] == 0 { count += 1; let mut j = i*i; while j < n { a[j] = 1; j += i; } } i += 1; }
println!("{}", count); }''',
go='''func main() { n := 5000000; a := make([]int64, n); count := 0
for i := 2; i < n; i++ { if a[i] == 0 { count++; for j := i*i; j < n; j += i { a[j] = 1 } } }
fmt.Println(count) }''',
java='''public static void main(String[] x) { int n = 5000000, count = 0; long[] a = new long[n];
for (int i = 2; i < n; i++) if (a[i] == 0) { count++; for (long j = (long)i*i; j < n; j += i) a[(int)j] = 1; }
System.out.println(count); }''',
js='''const n = 5000000, a = new Float64Array(n); let count = 0
for (let i = 2; i < n; i++) if (a[i] === 0) { count++; for (let j = i*i; j < n; j += i) a[j] = 1 }
console.log(count)''',
py='''def main():
    n = 5000000; a = [0]*n; count = 0
    for i in range(2, n):
        if a[i] == 0:
            count += 1
            for j in range(i*i, n, i): a[j] = 1
    print(count)
main()''')
P['collatz'] = dict(
orb='''函 longest(n) {
  best = 0  at = 0  i = 1
  当 i < n {
    x = i  steps = 0
    当 x != 1 { 若 x % 2 { x = 3 * x + 1 } 否 { x = x / 2 }  steps = steps + 1 }
    若 steps > best { best = steps  at = i }
    i = i + 1
  }
  返 at
}
印 longest(300000)''',
c='''int main(void) { long best = 0, at = 0;
for (long i = 1; i < 300000; i++) { long x = i, s = 0; while (x != 1) { x = x % 2 ? 3*x + 1 : x / 2; s++; } if (s > best) { best = s; at = i; } }
printf("%ld\\n", at); }''',
rs='''fn main() { let (mut best, mut at) = (0i64, 0i64);
for i in 1..300000i64 { let (mut x, mut s) = (i, 0i64); while x != 1 { x = if x % 2 != 0 { 3*x + 1 } else { x / 2 }; s += 1; } if s > best { best = s; at = i; } }
println!("{}", at); }''',
go='''func main() { var best, at int64
for i := int64(1); i < 300000; i++ { x, s := i, int64(0); for x != 1 { if x%2 != 0 { x = 3*x + 1 } else { x = x / 2 }; s++ }; if s > best { best = s; at = i } }
fmt.Println(at) }''',
java='''public static void main(String[] a) { long best = 0, at = 0;
for (long i = 1; i < 300000; i++) { long x = i, s = 0; while (x != 1) { x = x % 2 != 0 ? 3*x + 1 : x / 2; s++; } if (s > best) { best = s; at = i; } }
System.out.println(at); }''',
js='''let best = 0, at = 0
for (let i = 1; i < 300000; i++) { let x = i, s = 0; while (x !== 1) { x = x % 2 ? 3*x + 1 : x / 2; s++ } if (s > best) { best = s; at = i } }
console.log(at)''',
py='''def main():
    best = at = 0
    for i in range(1, 300000):
        x = i; s = 0
        while x != 1:
            x = 3*x + 1 if x % 2 else x // 2
            s += 1
        if s > best: best = s; at = i
    print(at)
main()''')
P['mandelbrot'] = dict(
orb='''函 mandel(n, limit) {
  total = 0  py = 0
  当 py < n {
    px = 0
    当 px < n {
      cx = 3.0 * px / n - 2.0  cy = 2.0 * py / n - 1.0
      x = 0.0  y = 0.0  k = 0
      当 k < limit && x*x + y*y <= 4.0 { t = x*x - y*y + cx  y = 2.0*x*y + cy  x = t  k = k + 1 }
      total = total + k  px = px + 1
    }
    py = py + 1
  }
  返 total
}
印 mandel(400, 200)''',
c='''int main(void) { long n = 400, total = 0;
for (long py = 0; py < n; py++) for (long px = 0; px < n; px++) { double cx = 3.0*px/n - 2.0, cy = 2.0*py/n - 1.0, x = 0, y = 0; long k = 0;
while (k < 200 && x*x + y*y <= 4.0) { double t = x*x - y*y + cx; y = 2.0*x*y + cy; x = t; k++; } total += k; }
printf("%ld\\n", total); }''',
rs='''fn main() { let n = 400i64; let mut total = 0i64;
for py in 0..n { for px in 0..n { let cx = 3.0*px as f64/n as f64 - 2.0; let cy = 2.0*py as f64/n as f64 - 1.0; let (mut x, mut y, mut k) = (0f64, 0f64, 0i64);
while k < 200 && x*x + y*y <= 4.0 { let t = x*x - y*y + cx; y = 2.0*x*y + cy; x = t; k += 1; } total += k; } }
println!("{}", total); }''',
go='''func main() { n := 400; total := 0
for py := 0; py < n; py++ { for px := 0; px < n; px++ { cx := 3.0*float64(px)/float64(n) - 2.0; cy := 2.0*float64(py)/float64(n) - 1.0; x, y, k := 0.0, 0.0, 0
for k < 200 && x*x + y*y <= 4.0 { t := x*x - y*y + cx; y = 2.0*x*y + cy; x = t; k++ }; total += k } }
fmt.Println(total) }''',
java='''public static void main(String[] a) { int n = 400; long total = 0;
for (int py = 0; py < n; py++) for (int px = 0; px < n; px++) { double cx = 3.0*px/n - 2.0, cy = 2.0*py/n - 1.0, x = 0, y = 0; int k = 0;
while (k < 200 && x*x + y*y <= 4.0) { double t = x*x - y*y + cx; y = 2.0*x*y + cy; x = t; k++; } total += k; }
System.out.println(total); }''',
js='''const n = 400; let total = 0
for (let py = 0; py < n; py++) for (let px = 0; px < n; px++) { const cx = 3.0*px/n - 2.0, cy = 2.0*py/n - 1.0; let x = 0, y = 0, k = 0
while (k < 200 && x*x + y*y <= 4.0) { const t = x*x - y*y + cx; y = 2.0*x*y + cy; x = t; k++ } total += k }
console.log(total)''',
py='''def main():
    n = 400; total = 0
    for py in range(n):
        for px in range(n):
            cx = 3.0*px/n - 2.0; cy = 2.0*py/n - 1.0; x = y = 0.0; k = 0
            while k < 200 and x*x + y*y <= 4.0:
                t = x*x - y*y + cx; y = 2.0*x*y + cy; x = t; k += 1
            total += k
    print(total)
main()''')
P['particles'] = dict(
orb='''型 P { x: float, v: float, next: P }
函 step(p: P, dt: float) {
  当 p { p.v = p.v - p.x * dt  p.x = p.x + p.v * dt  p = p.next }
}
head = P()  head = 0  i = 1
当 i <= 1000 { head = P(i, 0, head)  i = i + 1 }
i = 0
当 i < 5000 { step(head, 0.001)  i = i + 1 }
s = 0.0
当 head { s = s + head.x  head = head.next }
印 整(s * 1000)''',
c='''typedef struct P { double x, v; struct P *next; } P;
int main(void) { P *head = 0; for (long i = 1; i <= 1000; i++) { P *p = malloc(sizeof *p); p->x = i; p->v = 0; p->next = head; head = p; }
for (int i = 0; i < 5000; i++) for (P *p = head; p; p = p->next) { p->v = p->v - p->x * 0.001; p->x = p->x + p->v * 0.001; }
double s = 0; for (P *p = head; p; p = p->next) s += p->x; printf("%ld\\n", (long)(s * 1000)); }''',
rs='''struct P { x: f64, v: f64, next: Option<Box<P>> }
fn main() { let mut head: Option<Box<P>> = None; for i in 1..=1000 { head = Some(Box::new(P { x: i as f64, v: 0.0, next: head.take() })); }
for _ in 0..5000 { let mut c = head.as_deref_mut(); while let Some(p) = c { p.v = p.v - p.x * 0.001; p.x = p.x + p.v * 0.001; c = p.next.as_deref_mut(); } }
let mut s = 0.0; let mut c = head.as_deref(); while let Some(p) = c { s += p.x; c = p.next.as_deref(); } println!("{}", (s * 1000.0) as i64); }''',
go='''type P struct { x, v float64; next *P }
func main() { var head *P; for i := 1; i <= 1000; i++ { head = &P{float64(i), 0, head} }
for i := 0; i < 5000; i++ { for p := head; p != nil; p = p.next { p.v = p.v - p.x*0.001; p.x = p.x + p.v*0.001 } }
s := 0.0; for p := head; p != nil; p = p.next { s += p.x }; fmt.Println(int64(s * 1000)) }''',
java='''static class P { double x, v; P next; }
public static void main(String[] a) { P head = null; for (int i = 1; i <= 1000; i++) { P p = new P(); p.x = i; p.next = head; head = p; }
for (int i = 0; i < 5000; i++) for (P p = head; p != null; p = p.next) { p.v = p.v - p.x * 0.001; p.x = p.x + p.v * 0.001; }
double s = 0; for (P p = head; p != null; p = p.next) s += p.x; System.out.println((long)(s * 1000)); }''',
js='''let head = null; for (let i = 1; i <= 1000; i++) head = { x: i + 0.0, v: 0.0, next: head }
for (let i = 0; i < 5000; i++) for (let p = head; p; p = p.next) { p.v = p.v - p.x * 0.001; p.x = p.x + p.v * 0.001 }
let s = 0; for (let p = head; p; p = p.next) s += p.x; console.log(Math.trunc(s * 1000))''',
py='''class P:
    __slots__ = 'x', 'v', 'next'
    def __init__(p, x, n): p.x = x; p.v = 0.0; p.next = n
def main():
    head = None
    for i in range(1, 1001): head = P(float(i), head)
    for _ in range(5000):
        p = head
        while p: p.v = p.v - p.x * 0.001; p.x = p.x + p.v * 0.001; p = p.next
    s = 0.0; p = head
    while p: s += p.x; p = p.next
    print(int(s * 1000))
main()''')
def sh(cmd, **k):
    t = time.perf_counter(); r = subprocess.run(cmd, capture_output=True, text=True, **k); t = (time.perf_counter() - t) * 1000
    if r.returncode: sys.exit(f'{cmd} failed: {r.stderr[:800]}')
    return t, r.stdout.strip()
LANG = {   # name: (key, compile command or None, run command)
 'Orbit':       ('orb',  lambda f: [here + '/../orbit', 'build', f'{f}.orb', '-o', f'{f}_orb'], lambda f: [f'{f}_orb']),
 'C -O2':       ('c',    lambda f: ['gcc', '-O2', '-w', f'{f}.c', '-o', f'{f}_c'], lambda f: [f'{f}_c']),
 'C -O0':       ('c',    lambda f: ['gcc', '-O0', '-w', f'{f}.c', '-o', f'{f}_c0'], lambda f: [f'{f}_c0']),
 'Rust -O':     ('rs',   lambda f: ['rustc', '-O', '--crate-name', 'b', f'{f}.rs', '-o', f'{f}_rs'], lambda f: [f'{f}_rs']),
 'Go':          ('go',   lambda f: ['go', 'build', '-o', f'{f}_go', f'{f}.go'], lambda f: [f'{f}_go']),
 'Java':        ('java', lambda f: ['javac', '-d', f'{f}_j', f'{f}.java'], lambda f: ['java', '-cp', f'{f}_j', 'B']),
 'Node':        ('js',   None, lambda f: ['node', f'{f}.js']),
 'Python':      ('py',   None, lambda f: ['python3', f'{f}.py']),
}
WRAP = {'c': '#include <stdio.h>\n#include <stdlib.h>\n%s', 'go': 'package main\nimport "fmt"\n%s', 'java': 'class B {\n%s\n}'}
only = sys.argv[1:]
rows, comp = {}, {}
for lang, (key, build, run) in LANG.items():
    if only and lang.split()[0] not in only: continue
    for name, src in P.items():
        f = f'{d}/{name}'; open(f'{f}.{key}', 'w').write(WRAP.get(key, '%s').replace('%s', src[key]))
        if build: comp.setdefault(lang, []).append(min(sh(build(f))[0] for _ in range(1 if key in ('go', 'java', 'rs') else 3)))
        res = [sh(run(f)) for _ in range(1 if key == 'py' else 3)]
        rows.setdefault(name, {})[lang] = min(t for t, _ in res)
        src.setdefault('out', res[0][1])
        if any(o != src['out'] for _, o in res): sys.exit(f'{lang} {name}: got {res[0][1]}, others got {src["out"]}')
langs = list(next(iter(rows.values())))
print(f'{"run, ms":12}' + ''.join(f'{l:>9}' for l in langs))
for n, r in rows.items(): print(f'{n:12}' + ''.join(f'{r[l]:9.0f}' if r[l] >= 10 else f'{r[l]:9.1f}' for l in langs))
print(f'{"compile, ms":12}' + ''.join(f'{sum(comp[l])/len(comp[l]):9.1f}' if l in comp else f'{"-":>9}' for l in langs))
shutil.rmtree(d)
