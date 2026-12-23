"""The numbers in SELF_REWRITE.md: what it costs a program to rewrite, try and save itself.
   Usage: rewrite.py; takes 10 to 15 seconds. ORBIT=path picks another compiler binary."""
import os, shutil, subprocess, tempfile
ORBIT = os.path.abspath(os.environ.get('ORBIT', os.path.dirname(os.path.abspath(__file__)) + '/../orbit')); d = tempfile.mkdtemp()
NOW = 'fn now() { t = alloc(16) sys(228, 1, t) ret peek(t) * 1000000000 + peek(t + 8) }\n'
def run(src, built=False):
    open(d + '/a.orb', 'w').write(NOW + src)
    if built: subprocess.run([ORBIT, 'build', d + '/a.orb', '-o', d + '/a'], check=True)
    r = subprocess.run([d + '/a'] if built else [ORBIT, 'run', d + '/a.orb'], capture_output=True, text=True); print(r.stdout + r.stderr, end='', flush=True)
run('''fn f(x) { ret x }  n = 100000 t = now() i = 0
while i < n { rewrite "fn f(x) { ret x + " + str(i) + " }" i = i + 1 }
pt "one rewrite of a one-line function:", (now() - t) / n, "ns"''')
run('''fn f(x) { ret x }  n = 100000 t = now() i = 0 good = 0
while i < n { rewrite "fn f(x) { ret x + " + str(i) + " }" good = good + (safe(f(1), -1) == i + 1) + (undo() == 1) i = i + 1 }
pt "one version, called with safe() and taken back with undo():", (now() - t) / n, "ns,", good / 2, "of", n, "correct"''')
for n in 1000, 1000000: run('''fn f(x) { ret x * 3 + 0 }
fn next_version() -> str { s = source("f") at = find(s, "+ ") + 2 ret cut(s, 0, at) + str(int(cut(s, at, len(s))) + 1) + " }" }
fn resident() { fd = sys(2, "/proc/self/statm", 0) b = alloc(64) s = str(b, sys(0, fd, b, 63)) sys(3, fd) a = find(s, " ") + 1 ret int(cut(s, a, len(s))) * 4096 }
n = %d i = 1 good = 0 rewrite "fn f(x) { ret x * 3 + 0 }" code = codesize() mem = resident() t = now()
while i <= n { rewrite next_version() good = good + (f(i) == i * 3 + i) i = i + 1 }
pt n, "generations, each made from the text of the one before:", good, "correct,", (now() - t) / n, "ns each, code grew by", (codesize() - code) / n, "bytes each, all memory by", (resident() - mem) / n''' % n)
run('''s = source("core operators") n = 5000 t = now() i = 0          # empty in the compiler written in C
while i < n && len(s) { if rewrite "core " + s { pt why() } i = i + 1 }
if len(s) { pt "one rewrite of the compiler's table of operators:", (now() - t) / n / 1000, "us" }''')
run('''fn f(x) { ret x * 3 + 0 }  i = 0 e = 0
while e == 0 { i = i + 1 e = rewrite "fn f(x) { ret x * 3 + " + str(i) + " }" }
pt "code memory full after", i - 1, "rewrites: code", e, why() + ". The program goes on, f(1) is still", f(1)''')
for mb in 0, 100, 1000: run('''fn f(x) { ret x + 1 }
n = %d * 131072 a = alloc(n * 8 + 8) i = 0 while i < n { a[i] = i i = i + 512 }
fn best(want) { i = 0 b = 1 << 60 while i < 40 { t = now() rewrite_ok = 0 == rewrite "fn f(x) { ret x + 2 }" try f(1) == want t = now() - t if t < b { b = t } i = i + 1 } ret b / 1000 }
pt "a trial with %d MB of data in use:", best(3), "us if accepted,", best(4), "us if refused"''' % (mb, mb))
run('''fn v() { ret 0 }  i = 0 b = 1 << 60
while i < 50 { rewrite "fn v() { ret " + str(i) + " }" t = now() e = save() t = now() - t if t < b { b = t } if e { pt why() } i = i + 1 }
pt "a save of a built binary:", b / 1000, "us"
s = source("core hook") if len(s) {                              # empty in the compiler written in C
  rewrite "core " + s i = 0 b = 1 << 60
  while i < 20 { t = now() e = save() t = now() - t if t < b { b = t } if e { pt why() } i = i + 1 }
  pt "the same after a change of the compiler, with a test start of the new file:", b / 1000, "us"
}''', built=True)
shutil.rmtree(d)
