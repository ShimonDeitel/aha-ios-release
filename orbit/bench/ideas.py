"""Ideas with one mistake each: does better.orb repair them? python3 bench/ideas.py [seconds for each, 3 [mistakes in each, 1]]

Each program has a slow function f. The idea is a quicker way to write it, with one mistake of the kind that
people and AIs make: < for <=, the wrong variable, a statement or a pair of parentheses missing. It counts as
repaired if f is as quick in the end as with the idea without the mistake, and the program still prints the same.
This is no blind test: the search learned to put a condition around a statement and to move parentheses because
some of these could not be repaired. Takes a minute and a half on 4 processors.
"""
import itertools, os, queue, random, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); orbit = os.environ.get('ORBIT', root + '/orbit'); seconds = sys.argv[1] if len(sys.argv) > 1 else '3'; many = int(sys.argv[2]) if len(sys.argv) > 2 else 1
PROGRAMS = {                                           # name: the program, the idea, its mistakes as (right, wrong)
    'digits': ('''fn f(n) { s = 0 i = 1 while i <= n { s = s + n / i % 10 i = i * 10 } ret s }
s = 0 i = 0 while i < 3000 { s = s + f(i * 37) i = i + 1 } pt s''',
        'fn f(n) { s = 0 while n { s = s + n % 10 n = n / 10 } ret s }',
        [('while n ', 'while n > 10 '), ('n % 10', 'n % 9'), ('s = s + n % 10', 's = n % 10'), (' n = n / 10', ''), ('s = 0', 's = 1')]),
    'power': ('''fn f(b, n, m) { r = 1 i = 0 while i < n { r = r * b % m i = i + 1 } ret r }
s = 0 i = 0 while i < 300 { s = s + f(i, i % 60, 1009) i = i + 1 } pt s''',
        'fn f(b, n, m) { r = 1 while n { if n & 1 { r = r * b % m } b = b * b % m n = n / 2 } ret r }',
        [('r * b % m', 'r * b'), ('b * b % m', 'b * b'), ('r = 1', 'r = 0'), ('n = n / 2', 'n = n - 1'), ('b * b', 'b * 2'), ('if n & 1 { r = r * b % m }', 'r = r * b % m'), ('n & 1', 'n % 1')]),
    'prime': ('''fn f(n) { if n < 2 { ret 0 } i = 2 while i < n { if n % i == 0 { ret 0 } i = i + 1 } ret 1 }
s = 0 i = 0 while i < 2000 { s = s + f(i) i = i + 1 } pt s''',
        'fn f(n) { if n < 2 { ret 0 } i = 2 while i * i <= n { if n % i == 0 { ret 0 } i = i + 1 } ret 1 }',
        [('i * i <=', 'i * i <'), ('i = 2', 'i = 1'), ('if n < 2 { ret 0 } ', ''), ('{ ret 0 } i = i + 1', '{ ret 1 } i = i + 1'), ('i + 1', 'i + 2')]),
    'gcd': ('''fn f(a, b) { i = a if b < a { i = b } if a == 0 { ret b } if b == 0 { ret a } while a % i || b % i { i = i - 1 } ret i }
s = 0 i = 1 while i < 60 { j = 1 while j < 60 { s = s + f(i, j) j = j + 1 } i = i + 1 } pt s''',
        'fn f(a, b) { while b { t = a % b a = b b = t } ret a }',
        [('ret a', 'ret b'), ('a % b', 'a / b'), ('a = b b = t', 'b = t a = b'), ('while b', 'while a'), (' a = b', '')]),
    'sum': ('''fn f(n) { s = 0 i = 1 while i <= n { s = s + i i = i + 1 } ret s }
s = 0 i = 0 while i < 600 { s = s + f(i) i = i + 1 } pt s''',
        'fn f(n) { ret n * (n + 1) / 2 }',
        [('n + 1', 'n - 1'), ('(n + 1)', 'n'), (' / 2', ''), ('n * ', ''), ('/ 2', '/ 3'), ('(n + 1)', 'n + 1'), ('n * (n + 1) / 2', 'n * (n + 1 / 2)')]),
    'isqrt': ('''fn f(n) { i = 0 while (i + 1) * (i + 1) <= n { i = i + 1 } ret i }
s = 0 i = 0 while i < 600 { s = s + f(i * 37) i = i + 1 } pt s''',
        'fn f(n) { if n < 2 { ret n } x = n y = n / 2 while y < x { x = y y = (x + n / x) / 2 } ret x }',
        [('if n < 2 { ret n } ', ''), ('y < x', 'y > x'), ('ret x }', 'ret y }'), (') / 2', ')'), ('x = y y', 'y')]),
    'bits set': ('''fn f(n) { c = 0 i = 0 while i < 40 { c = c + (n >> i & 1) i = i + 1 } ret c }
s = 0 i = 0 while i < 900 { s = s + f(i * 97) i = i + 1 } pt s''',
        'fn f(n) { c = 0 while n { c = c + 1 n = n & n - 1 } ret c }',
        [('n - 1', 'n + 1'), ('c = 0', 'c = 1'), ('n & n', 'n | n'), ('c + 1', 'c + n')]),
    'fib': ('''fn f(n) { if n < 2 { ret n } ret f(n - 1) + f(n - 2) }
s = 0 i = 0 while i < 18 { s = s + f(i) i = i + 1 } pt s''',
        'fn f(n) { a = 0 b = 1 while n { t = a + b a = b b = t n = n - 1 } ret a }',
        [('ret a', 'ret b'), ('a = 0', 'a = 1'), ('while n ', 'while n > 1 '), ('a + b', 'a - b')]),
    'divisors': ('''fn f(n) { c = 0 i = 1 while i <= n { if n % i == 0 { c = c + 1 } i = i + 1 } ret c }
s = 0 i = 1 while i < 700 { s = s + f(i) i = i + 1 } pt s''',
        'fn f(n) { c = 0 i = 1 while i * i <= n { if n % i == 0 { c = c + 2 if i * i == n { c = c - 1 } } i = i + 1 } ret c }',
        [('i * i <=', 'i * i <'), ('c + 2', 'c + 1'), (' if i * i == n { c = c - 1 }', ''), ('i = 1', 'i = 2'), ('n % i == 0', 'n % i'), ('c - 1', 'c + 1')]),
    'squares': ('''fn f(n) { s = 0 i = 1 while i <= n { s = s + i * i i = i + 1 } ret s }
s = 0 i = 0 while i < 500 { s = s + f(i) i = i + 1 } pt s''',
        'fn f(n) { ret n * (n + 1) * (2 * n + 1) / 6 }',
        [('2 * n + 1', '2 * n - 1'), ('/ 6', '/ 3'), ('(n + 1)', 'n'), ('2 * n', 'n'), ('* (2 * n + 1)', '+ (2 * n + 1)'), ('n * (n + 1) *', 'n * n + 1 *'), ('(2 * n + 1)', '2 * n + 1')]),
    'modsum': ('''fn f(n, k) { s = 0 i = 0 while i < n { s = s + i % k i = i + 1 } ret s }
s = 0 i = 0 while i < 600 { s = s + f(i, i % 17 + 1) i = i + 1 } pt s''',
        'fn f(n, k) { if n == 0 { ret 0 } q = n / k r = n % k ret q * (k * (k - 1) / 2) + r * (r - 1) / 2 }',
        [('r * (r - 1)', 'r * (r + 1)'), ('q = n / k', 'q = n % k'), ('k * (k - 1) / 2', 'k * (k - 1)'), ('r * (r - 1) / 2', 'r * (k - 1) / 2'), ('q * (k', 'q + (k'), ('if n == 0 { ret 0 } ', '')]),
    'binom': ('''fn f(n, k) { if k == 0 || k == n { ret 1 } ret f(n - 1, k - 1) + f(n - 1, k) }
s = 0 n = 1 while n < 13 { k = 0 while k <= n { s = s + f(n, k) k = k + 1 } n = n + 1 } pt s''',
        'fn f(n, k) { r = 1 i = 1 while i <= k { r = r * (n - k + i) / i i = i + 1 } ret r }',
        [('i <= k', 'i < k'), ('n - k + i', 'n - k'), ('/ i', '/ k'), ('r = 1', 'r = 0'), ('i = 1', 'i = 0'), ('r * (n - k + i) / i', 'r * (n - k + i)')]),
    'multiples': ('''fn f(n) { s = 0 i = 0 while i < n { if i % 3 == 0 || i % 5 == 0 { s = s + i } i = i + 1 } ret s }
s = 0 i = 0 while i < 600 { s = s + f(i) i = i + 1 } pt s''',
        'fn f(n) { n = n - 1 a = n / 3 b = n / 5 c = n / 15 ret 3 * a * (a + 1) / 2 + 5 * b * (b + 1) / 2 - 15 * c * (c + 1) / 2 }',
        [('n = n - 1 ', ''), ('- 15 *', '+ 15 *'), ('n / 15', 'n / 8'), ('5 * b', 'b'), ('b = n / 5', 'b = a / 5')]),
    'power of 2': ('''fn f(n) { r = 0 i = 1 while i <= n { p = 1 while p < i { p = p * 2 } if p == i { r = i } i = i + 1 } ret r }
s = 0 i = 0 while i < 300 { s = s + f(i) i = i + 1 } pt s''',
        'fn f(n) { if n < 1 { ret 0 } p = 1 while p * 2 <= n { p = p * 2 } ret p }',
        [('p * 2 <=', 'p * 2 <'), ('if n < 1 { ret 0 } ', ''), ('ret p }', 'ret p * 2 }'), ('p = p * 2', 'p = p + 2')]),
    'root by halves': ('''fn f(n) { i = 0 while (i + 1) * (i + 1) <= n { i = i + 1 } ret i }
s = 0 i = 0 while i < 900 { s = s + f(i * 53) i = i + 1 } pt s''',
        'fn f(n) { a = 0 b = n + 1 while b - a > 1 { m = (a + b) / 2 if m * m <= n { a = m } else { b = m } } ret a }',
        [('(a + b) / 2', 'a + b / 2')]),
    'power, other way': ('''fn f(b, n, m) { r = 1 i = 0 while i < n { r = r * b % m i = i + 1 } ret r }
s = 0 i = 0 while i < 300 { s = s + f(i, i % 60, 1009) i = i + 1 } pt s''',
        'fn f(b, n, m) { r = 1 while n { if (n & 1) == 0 { b = b * b % m n = n / 2 } else { r = r * b % m n = n - 1 } } ret r }',
        [('(n & 1) == 0', 'n & 1 == 0'), ('r = r * b % m', 'r = r * (b % m)')]),
    'leap years': ('''fn f(n) { c = 0 y = 1 while y <= n { if y % 4 == 0 && (y % 100 != 0 || y % 400 == 0) { c = c + 1 } y = y + 1 } ret c }
s = 0 i = 0 while i < 300 { s = s + f(i * 7) i = i + 1 } pt s''',
        'fn f(n) { ret n / 4 - n / 100 + n / 400 }',
        [('n / 4 - n / 100 + n / 400', 'n / 4 - (n / 100 + n / 400)')]),
    'pages': ('''fn f(n, k) { c = 0 while n > 0 { n = n - k c = c + 1 } ret c }
s = 0 i = 0 while i < 600 { s = s + f(i, i % 13 + 1) i = i + 1 } pt s''',
        'fn f(n, k) { if n == 0 { ret 0 } ret (n + k - 1) / k }',
        [('(n + k - 1) / k', 'n + k - 1 / k'), ('(n + k - 1) / k', 'n + (k - 1) / k')]),
    'series': ('''fn f(a, d, n) { s = 0 while n > 0 { s = s + a a = a + d n = n - 1 } ret s }
s = 0 i = 0 while i < 500 { s = s + f(i % 11, i % 7, i) i = i + 1 } pt s''',
        'fn f(a, d, n) { ret n * (2 * a + (n - 1) * d) / 2 }',
        [('(n - 1) * d', 'n - 1 * d'), ('n * (2 * a + (n - 1) * d) / 2', 'n * 2 * a + (n - 1) * d / 2')]),
    'digit root': ('''fn f(n) { while n > 9 { s = 0 while n { s = s + n % 10 n = n / 10 } n = s } ret n }
s = 0 i = 0 while i < 2000 { s = s + f(i * 37) i = i + 1 } pt s''',
        'fn f(n) { if n == 0 { ret 0 } ret 1 + (n - 1) % 9 }',
        [('(n - 1) % 9', 'n - 1 % 9')]),
    'bits set, in parallel': ('''fn f(n) { c = 0 i = 0 while i < 16 { if n & 1 << i { c = c + 1 } i = i + 1 } ret c }
s = 0 i = 0 while i < 2000 { s = s + f(i * 31) i = i + 1 } pt s''',
        'fn f(n) { n = n - (n >> 1 & 0x5555) n = (n & 0x3333) + (n >> 2 & 0x3333) n = n + (n >> 4) & 0x0f0f ret n + (n >> 8) & 31 }',
        [('n - (n >> 1 & 0x5555)', 'n - n >> 1 & 0x5555'), ('(n & 0x3333) + (n >> 2 & 0x3333)', 'n & 0x3333 + (n >> 2 & 0x3333)'), ('n + (n >> 4) &', 'n + n >> 4 &')]),
}
free = queue.Queue(); [free.put(c) for c in sorted(os.sched_getaffinity(0))]
def run(args, cwd): return subprocess.run([orbit, 'run', *args], cwd=cwd, capture_output=True, text=True, timeout=120).stdout
def left(job):                                         # what better.orb says about the idea, and how much of the work is left in the end
    name, idea = job
    with tempfile.TemporaryDirectory() as d:
        for file, text in (('slow.orb', PROGRAMS[name][0]), ('ideas.orb', idea)):
            with open(f'{d}/{file}', 'w') as f: f.write(text + '\n')
        c = free.get(); before = run(['slow.orb'], d)
        try: out = subprocess.run([orbit, 'run', root + '/better.orb', '--ideas', 'ideas.orb', 'slow.orb', seconds], cwd=d, capture_output=True, text=True, timeout=120, preexec_fn=lambda: os.sched_setaffinity(0, {c})).stdout
        finally: free.put(c)
        if run(['slow.orb'], d) != before: sys.exit(f'{name}: it prints something else now!\n{idea}\n{out}')
    return re.search('^ideas.orb, line 1, f: (.*)', out, re.M)[1], float(re.search(r'^work 100 % -> ([\d.]+) %', out, re.M)[1])
jobs = [(name, idea, None) for name, (_, idea, _) in PROGRAMS.items()]; random.seed(1)
for name, (_, idea, wrong) in PROGRAMS.items():        # with several mistakes in each: up to 4 different ones for each function
    found = []
    for some in itertools.combinations(wrong, many):
        bad = idea
        for a, b in some: bad = bad.replace(a, b, 1) if a in bad and bad.replace(a, b, 1) != bad else ''
        if bad: found.append((name, bad, some))
    jobs += found if many == 1 else random.sample(found, min(4, len(found)))
with ThreadPoolExecutor(free.qsize()) as pool: found = list(pool.map(left, [j[:2] for j in jobs]))
aim = {}; done = total = 0
for (name, idea, wrong), (said, rest) in zip(jobs, found):
    if not wrong: aim[name] = float(re.match(r'right, ([\d.]+) %', said)[1]); print(f'{name}: the idea without a mistake needs {aim[name]} % of the work'); continue
    good = rest <= aim[name] * 1.15 + .3; done += good; total += 1; print('repaired    ' if good else 'NOT repaired', f'{name}: {" and ".join((b or "nothing").strip() + " for " + a.strip() for a, b in wrong)}. {said}. {rest} % of the work left')
print(f'{done} of {total} repaired in {seconds} seconds on one processor, with {many} in each')
