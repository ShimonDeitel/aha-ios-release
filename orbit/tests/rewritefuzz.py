"""Random programs that rewrite, try and save themselves while they run.
   Usage: rewritefuzz.py SEED COUNT [COMPILER...]      default: ./orbit
   Every program is started three times in a row, live and built, with every compiler. If it saves
   itself, the next start goes on from there. All of them must print the same and end the same way,
   and the source they saved must be the same. Random damage makes a few programs crash or hang by
   themselves: then every one of them has to."""
import os, random, subprocess, sys, tempfile
INT, FLT, STR, REC = 'int', 'float', 'str', 'P'
# Every function has one signature for good and calls only those before it, so nothing recurses.
SIGNATURE = {'a': ([INT], INT), 'b': ([INT, INT], INT), 'c': ([STR], STR), 'd': ([FLT], FLT), 'e': ([INT, STR], STR), 'f': ([STR, INT], INT), 'g': ([FLT, INT], FLT),
             'h': ([INT], INT), 'i': ([INT], REC), 'j': ([REC, INT], INT), 'k': ([], INT), 'l': ([STR], INT), 'm': ([INT], STR), 'n': ([INT, FLT, STR], INT), 'o': ([REC], STR)}
NAMES = list(SIGNATURE)
def quote(s): return '"' + s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n') + '"'

class Program:
    def __init__(self, seed):
        self.r = random.Random(seed); self.n = self.strange = 0         # strange: how often something calls a function that may not be there
        self.base = [f for f in NAMES if self.r.random() < .75 or f in 'ac']      # the others come with a rewrite, or never
    def pick(self, *a): return self.r.choice(a)
    def p(self, x): return self.r.random() < x
    # an expression; v: the variables in scope with their types; top: the function that contains it
    def expr(self, ty, v, top, deep=2):
        r = self.r; own = [n for n, t in v if t == ty]
        if deep and self.p(.35):
            f = [n for n in NAMES[:top] if SIGNATURE[n][1] == ty and (n in self.base or self.p(self.strange))]
            if f: f = r.choice(f); return f'{f}({", ".join(self.expr(t, v, top, deep - 1) for t in SIGNATURE[f][0])})'
        x = lambda t: self.expr(t, v, top, deep - 1)
        if ty == INT:
            if not deep or self.p(.3): return r.choice(own * 3 + [str(r.choice([0, 1, 2, 3, 7, 100, 4096])), '$n', 'K', "'a'"])
            return self.pick(lambda: f'({x(INT)} {self.pick(*"+-*&|^<>")} {x(INT)})', lambda: f'({x(INT)} {self.pick("==", "!=", "<=", "&&", "||")} {x(INT)})', lambda: f'({x(INT)} {self.pick("/", "%")} {self.pick(3, 7, 16)})',
                lambda: f'len({x(STR)})', lambda: f'find({x(STR)}, {x(STR)})', lambda: f'({x(STR)} {self.pick("==", "!=")} {x(STR)})', lambda: f'int({x(FLT)} * 0.5)', lambda: f'-{x(INT)}', lambda: f'!{x(INT)}', lambda: f'({x(FLT)} < {x(FLT)})')()
        if ty == FLT:
            if not deep or self.p(.4): return r.choice(own * 3 + ['1.5', '0.25', '-2.0', '$x', 'HALF'])
            return self.pick(lambda: f'({x(FLT)} {self.pick(*"+-*")} {x(FLT)})', lambda: f'float({x(INT)} & 1023)', lambda: f'({x(FLT)} / 4.0)')()
        if ty == STR:
            if not deep or self.p(.4): return r.choice(own * 3 + ['"x"', '"yz\\n"', '""', '"é函"', '$s', 'NAME'])
            return self.pick(lambda: f'({x(STR)} + {x(STR)})', lambda: f'str({x(INT)})', lambda: f'cut({x(STR)}, {self.pick(0, 1)}, {self.pick(2, 5)})', lambda: f'str({x(FLT)})')()
        return r.choice(own * 2 + [f'P({x(INT)}, {x(STR)}, {x(FLT)}, 0)']) if deep else (r.choice(own) if own else 'P(1, "r", 0.5, 0)')
    def function(self, name):
        types, ty = SIGNATURE[name]; top = NAMES.index(name); v = [('uvw'[i], t) for i, t in enumerate(types)]; e = lambda t, more=[]: self.expr(t, v + more, top)
        head = f'{self.pick("fn", "fn", "函")} {name}({", ".join(n if t == INT else f"{n}: {t}" for n, t in v)})' + ('' if ty == INT else f' -> {ty}')
        body = self.pick(lambda: f'ret {e(ty)}', lambda: f'if {e(INT)} {{ ret {e(ty)} }} ret {e(ty)}', lambda: f'z = {e(INT)} $n = ($n + z) & 65535 ret {e(ty, [("z", INT)])}',
            lambda: f'z = {e(ty)} y = 0 while y < {self.pick(1, 2, 3)} {{ {self.pick("", "$s = cut($s + str(y), 0, 9) ")}{"z = " + e(ty, [("z", ty), ("y", INT)]) if ty != STR else "z = cut(" + e(STR, [("z", STR), ("y", INT)]) + ", 0, 40)"} y = y + 1 }} ret z',
            lambda: f'q = {self.expr(REC, v, top)} {self.pick("q.t = q.t + str(q.a) ", "q.a = q.a + 1 ", "")}ret {e(ty, [("q", REC), ("q.a", INT), ("q.t", STR), ("q.f", FLT)])}')()
        return f'{head} {{ {body} }}' if self.p(.7) else f'{head} {{\n  {body}   # {{ {self.n}\n}}'
    def rewriter(self, deep):                                 # a function that changes the program, perhaps itself, while it runs
        name = self.pick('r', 'rr'); return f'fn {name}(u) {{ if $deep > 2 {{ ret -1 }} $deep = $deep + 1 {self.statement(deep)} $deep = $deep - 1 ret u + $n }}'
    def state(self):                                          # the results of some functions, for pt
        some = self.r.sample(self.base, min(len(self.base), self.r.randint(1, 4))); v = [('$n', INT), ('$s', STR), ('$x', FLT)]
        some = [self.pick('{}', 'str({})') .format(self.expr(SIGNATURE[f][1], v, NAMES.index(f) + 1)) if SIGNATURE[f][1] != REC else f'({self.expr(REC, v, NAMES.index(f) + 1)} != 0)' for f in some]
        return ', '.join(some + self.r.sample(['$n', '$s', '$x', 'why()'], 2))
    def unit(self, deep):                                     # what a rewrite gets
        self.strange = .15
        parts = [self.function(self.pick(*NAMES)) for _ in range(self.pick(0, 1, 1, 1, 2, 3))]
        if self.p(.2): self.n += 1; parts.append(self.pick(f'const C{self.n % 4} = {self.n % 3 + 1}', f'struct S{self.n % 3} {{ a, b: S{self.n % 2}, c: str }} struct S0 {{ q }}', f'$g{self.n % 3}: {self.pick("str", "float", "int")}', f'const K = {self.pick(5, 5, 6)}', f'struct P {{ a, t: str, f: float, next: {self.pick("P", "P", "int")} }}'))
        if self.p(.15): parts.append(f'fixed fn z{self.pick(0, 1)}(u) {{ ret u }}')
        if self.p(.2) and deep: parts.append(self.rewriter(deep - 1))
        if self.p(.5) or not parts: parts.append(self.statement(deep - 1) if deep else f'pt {self.state()}')
        if self.p(.2): self.r.shuffle(parts)
        s = self.pick(' ', '\n').join(parts)
        if self.p(.25):                                       # and now it is wrong somewhere, or only different
            at = self.r.randrange(len(s) + 1)
            s = self.pick(lambda: s[:at] + s[at + self.pick(1, 2, 5):], lambda: s[:at] + self.pick(' }', ' {', ' ret ', ' nowhere(1) ', '"', '$s', ' 1.5 ', ' + ', '(', ' struct ', '#') + s[at:], lambda: s[:at], lambda: s.replace('u', 'u: str', 1), lambda: s.replace('ret', 'ret nope +', 1), lambda: s.replace('(', '(1, ', 1))()
        self.strange = 0; return s
    def statement(self, deep=2):
        self.n += 1
        def rewrite():
            s = f'rewrite {quote(self.unit(deep))}'
            if self.p(.4): s += f' try {self.pick("1", "0", "peek(0)", "sys(60, 3)", "$n < 60000", "len(source()) > 10", "a(3) == a(3)", "(save() == 9)", "c($s) != " + quote("no"))} within {self.pick(9000, 60000)}'
            return self.pick(f'pt {self.n}, ({s}), why()', f'e{self.n} = {s} pt e{self.n}, why()', f'pt str({s}) + why()') if self.p(.9) else s
        def loop(): i = f'i{self.n}'; return f'{i} = 0 while {i} < {self.pick(2, 5)} {{ {rewrite()} {i} = {i} + 1 }}'
        def grow(): return f'pt rewrite "fn a(u) {{ ret u + " + str($n) + " }}", a(1)'
        return self.pick(rewrite, rewrite, rewrite, rewrite, loop, grow, lambda: f'pt {self.state()}', lambda: f'pt {self.state()}', lambda: 'pt save(), why()', lambda: 'pt save(), why()', lambda: 'pt source()',
            lambda: f'pt source("{self.pick(*NAMES, "P", "S0", "nope", "")}")', lambda: '$n = $n + 1 $s = $s + "+" $x = $x * 1.5', lambda: f'if $n & 1 {{ {rewrite()} }} else {{ {rewrite()} }}', lambda: f'pt {self.pick("r", "rr")}({self.n})', lambda: f'pt {self.pick("r", "rr")}({self.n})')()
    def text(self):
        head = ['struct P { a, t: str, f: float, next: P }', 'const K = 5, HALF = 0.5, NAME = "name"', '$n = 1', '$s: str = "s"', '$x: float = 1.0', '$deep = 0'] + [self.function(f) for f in self.base] + [self.rewriter(1), self.rewriter(1)]
        if self.p(.5): head = head[:2] + head[6:] + head[2:6]                       # definitions first, or what uses them
        return '\n'.join(head + [self.statement() for _ in range(self.r.randint(3, 9))]) + self.pick('\n', '')

HUNG = 'still running after 5 s'
def run(cmd, cwd):
    try: p = subprocess.run(cmd, capture_output=True, cwd=cwd, timeout=5)
    except subprocess.TimeoutExpired: return HUNG, '', ''
    return p.returncode, p.stdout.decode('utf8', 'replace'), p.stderr.decode('utf8', 'replace')
def check(seed, compilers, where, starts=3):
    """what went wrong, or None. Also counts what the programs did."""
    text = Program(seed).text(); seen = {}
    for c in compilers:
        for how in 'live', 'built':
            d = f'{where}/{seed}'; os.makedirs(d, exist_ok=True); open(f'{d}/p.orb', 'w').write(text); r = []
            refused = how == 'built' and run([c, 'build', 'p.orb', '-o', 'p'], d)      # exit code and messages, as from `run`
            for _ in range(starts):
                if refused and refused[0]: r.append(refused); continue
                r.append(run([c, 'run', 'p.orb'] if how == 'live' else ['./p'], d))
                if r[-1][0] == HUNG: break
            if how == 'live': r.append(open(f'{d}/p.orb').read())
            else: r.append(None)
            for f in 'p', 'p.orb': os.path.exists(f'{d}/{f}') and os.unlink(f'{d}/{f}')
            left = os.listdir(d); os.rmdir(d) if not left else None
            if left: return f'left behind: {left}', text, {}
            seen[c, how] = r
    first = seen[compilers[0], 'live']
    for (c, how), r in seen.items():
        if r[:-1] != first[:len(r) - 1] or (r[-1] is not None and r[-1] != first[-1]): return f'{c} {how}:\n{show(r)}\n--- {compilers[0]} live:\n{show(first)}', text, {}
    return None, text, {'saved': first[-1] != text, 'crashed': any(x[0] not in (0, 1, 3) for x in first[:-1])}
def show(r): return '\n'.join(f'[start {i + 1}: exit {x[0]}]\n{x[1]}{x[2]}' if isinstance(x, tuple) else f'[file]\n{x}' for i, x in enumerate(r))
def main(seed, count, compilers):
    where = tempfile.mkdtemp(prefix='orbit-rewritefuzz-'); bad = 0; sums = {'saved': 0, 'crashed': 0}
    for i in range(count):
        wrong, text, did = check(seed * 1000000 + i, compilers, where)
        if wrong: bad += 1; print(f'=== program {seed * 1000000 + i}\n{text}\n=== {wrong}') if bad < 4 else None
        for k in did: sums[k] += did[k]
    if not bad: os.rmdir(where)
    print(f'rewritefuzz seed {seed}: {count} programs, {sums["saved"]} saved a new version, {sums["crashed"]} crashed by themselves, {bad} wrong'); return bad
if __name__ == '__main__':
    sys.exit(main(int(sys.argv[1]), int(sys.argv[2]), [os.path.abspath(c) for c in sys.argv[3:] or ['./orbit']]) > 0)
