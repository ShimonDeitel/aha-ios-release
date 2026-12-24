# Orbit (v0.4)

A small compiled language meant to be written by AI agents. Orbit source goes
straight to x86-64 machine code: no LLVM, no assembler, no linker, no libc.
The compiler is one C file, `orbit.c`. `orbit.orb` is the same compiler written in Orbit;
it compiles itself.

    make test
    ./orbit run examples/fib.orb
    ./orbit build examples/hello.orb -o hello && ./hello
    make self && build/orbit2 run examples/fib.orb     # the compiler from orbit.orb

Linux x86-64 only.

## Language

Each keyword has a one-character form and an ASCII form.

| Symbol | ASCII | Meaning |
|---|---|---|
| 函 | fn | define a function |
| 若 / 否 | if / else | branch |
| 当 | while | loop |
| 返 | ret | return |
| 印 | pt | print values and a newline |
| 改 | rewrite | compile a string of source now and replace functions while running |
| 内 | alloc(n) | get n bytes of memory |
| 取 / 存 | peek8 / poke8 | read / write a byte |
| 读 / 写 | peek / poke | read / write 8 bytes |
| 系 | sys(nr, ...) | any Linux system call; arguments left out are 0 |
| 型 | struct | declare a struct |
| 浮 / 整 / 文 | float(x) / int(x) / str(x) | convert a value; also the type names |
| 长 / 段 | len(s) / cut(s, from, to) | length of a string / bytes from..to-1 of it |
| 寻 | find(s, t) or find(s, t, from) | where t begins in s, or -1 |
| 址 | addr(s) | address of a string's bytes; a zero byte follows them |
| 串 | str_at(p) | the string whose bytes begin at address p, without a copy; the 8 bytes before p hold its length |
| 恒 | const | a name for a value that is known when the program is compiled |
| 护 | safe(x, y) | x, or y if working out x crashes: a bad address, a division by zero, a recursion without an end. What x had changed until then stays changed |
| 崩 | crash() | the signal number of the crash in the last `safe`, 0 if there was none |
| 参 | arg(i) | word i of the command line, an empty string after the last one; arg(0) is the program |

Values are 64-bit integers, 64-bit floats (`1.5`), strings, or pointers to structs. A
variable's type is fixed by its first assignment, and one that is first set inside a
branch or loop that never runs is 0. Parameters, fields and return values are integers
unless marked:

    型 Point { x: float, y: float }
    函 len2(p: Point) -> float { 返 p.x*p.x + p.y*p.y }
    p = Point(3, 4)      # or Point() for zeros
    p.x = 1.5
    印 len2(p)

`a[i]` is the i-th 8-byte integer at address `a`; it can be read or assigned.
Operators: `+ - * / % == != < <= > >= && || ! & | ^ << >>`. `#` starts a comment.
Functions and structs may be defined in any order, but only once in one file. `'a'` is the number of a character.

    const SIZE = 64 << 10, LAST = SIZE - 1, GREETING = "hello"

The value of a `const` is a number, a character, a string or a constant defined before it,
or integers combined with any operator except `/ % && || !`.

In `orbit run FILE one two`, the words after the file are for the program: `arg(1)` is "one".

Strings are bytes that never change. `+` joins them, comparisons compare them, and `s[i]`
is a byte. `str(address, n)` copies n bytes from memory. Escapes: `\n \t \" \\ \x41`.

`$name` is a global variable. Its type comes from `$name: type` or from its first
assignment:

    $log: str
    fn note(s: str) { $log = $log + s + "\n" }

### Programs that rewrite themselves

A program can read its own source, build a new version of it as text, try that version in
a copy of itself, install it while running, and save itself to its own file:

    e = rewrite "fn price(n) { ret n * 5 / 2 }" try check() within 200
    if e { pt "refused:", why() } else { save() }

A rewrite that does not compile or does not pass its check changes nothing. In programs
compiled with `orbit.orb`, the same works for the compiler that the program carries: it can
add an operator or a keyword and go on in the new language.
[SELF_REWRITE.md](SELF_REWRITE.md) has the details and the limits.

### Programs that get better

`better.orb` is an Orbit program that improves other Orbit programs. It takes their functions
into its own running code, changes them at random, runs every version at once, about 100,000
per second and processor, and keeps what is better. At the end the best version goes into the
file. The old one stays as `FILE~`, or `FILE~2` if there is one already, and so on.

    ./orbit run better.orb examples/slow.orb 10     # 10 seconds: the same answers with less work
    ./orbit run better.orb goals/leap.orb 10        # better means what the goal file says
    ./orbit run better.orb --ideas examples/slow_ideas.orb examples/slow.orb 2     # with ideas, right or wrong

**A program without a goal** is run once, to see what its functions are asked for. From then on
better means: the same answers with less work. After 10 seconds with the first line above:

    fn sum(n) { t = 0 i = 1 while i <= n { t = t + i i = i + 1 } ret t }    # before
    fn sum(n) { ret n + n * n >> 1 }                                        # after

    prime(0..19999): 1.3 % of its work, the same answer in all 20,000 cases
    sum(0..200001): 0.0 % of its work, the same answer in 808 cases chosen at random
    the whole program: 10.00 ms -> 0.69 ms, the same output

It is a matter of luck how far it gets in a given time: five such runs ended at 0.5, 0.7, 0.7, 1.9
and 5.2 ms.

**With ideas from an AI** or a person it gets further, and sooner. An AI knows quicker ways to write a
function, but gets details wrong. So `--ideas FILE` takes other versions of the functions, as many as
you like, and they need not be right. All three in `examples/slow_ideas.orb` are wrong:

    slow_ideas.orb, line 3, sum: wrong, sum(1) is 0, not 1
    slow_ideas.orb, line 4, prime: wrong, prime(4) is 1, not 0
    slow_ideas.orb, line 5, gcd: wrong, gcd(2142, 462) is 0, not 42
    ...
    the whole program: 9.91 ms -> 0.62 ms, the same output

It says of each idea how much work it takes if it is right, and otherwise a case that it gets wrong.
What is right and quicker it takes. Then it tries all that is one change away from each idea: another
operator, name or number, one statement, condition or pair of parentheses more or less. This repaired
all three here, in 2 seconds. Of 88 ideas with one mistake each it repaired 87, in 3 seconds each on
one processor (`python3 bench/ideas.py`), and with two mistakes in each 20 of 60. For the others there
is the case that they get wrong: it tells the author what to look at.

**A goal file** says in Orbit what better means. This one asks for a line through some points:

    fn f(x) { ret 0 }                                          # what may change
    fixed fn off(from, to) { ... }                             # how far f is from the points
    fixed fn reward() { ret -off(-6, 6) }                      # the more the better
    fixed fn enough() { ret 0 }                                # there is no more than this
    fixed fn check() { ret -off(7, 20) }                       # who gets worse here is out
    fixed fn test() { ret -off(-90, 90) }                      # only told, before and after

`reward()` is all it needs. If the first line is `# improve lib.orb: f g`, it is about `f` and
`g` in `lib.orb`. These goals are examples. Each was run 4 times, 20 seconds on one processor:

| | at the start | after 20 seconds |
|---|---|---|
| `goals/leap.orb`: which years are leap years? Learn it from a list | 606 of 800 years right | all 800 in all 4 runs. Of 7,600 years that were not in the list, at most one wrong |
| `goals/adder.orb`: add three bits with few logic operators | 160 of 256 | all 256 in 3 runs, 242 in one |
| `goals/pole.orb`: keep a pole upright on a cart by pushing the cart | falls after 27 steps | stays up for all 500 steps from all 10 starts. From 100 new starts it stayed up for 90 to 100 % of 5,000 steps |
| `goals/sort.orb`: sort lists in as few rounds as possible | exchange sort | 34 to 37 % of the work |
| `goals/packs.orb`: things come one by one. Which box does each go into? | best fit: 4.5 % more boxes than the least possible, for 20 new lists | 1.2, 1.2, 1.6 and 3.1 % more |

What it finds can be short. This one kept the pole up from all 100 new starts. `x` and `v` are
the place and speed of the cart, `a` and `w` the angle and turning speed of the pole:

    fn push(x: float, v: float, a: float, w: float) -> float { ret w + a * 6 + (w + v) }

What to know before using it:

- It tests, it does not prove. Without a goal, answers are compared for arguments from 0 to
  twice the largest ones that the program used: all of them if that is at most 4 million cases,
  otherwise up to 200,000 at random. The report says which. Beyond that an answer can be wrong.
  When a later check finds a mistake, that function goes back to an older version, and the others
  keep what they have.
- Without a goal it only takes functions that compute numbers from numbers. Those that use memory,
  text or global variables stay as they are: write a goal for them.
- It does what the reward says and not what you meant. Everything that a version could do wrong
  has to cost something in `reward()` or `check()`.
- By itself it finds steps, not ideas. A loop becomes a formula, a test moves to the right place, a
  rule is found from examples. It will not invent a new algorithm for a long function: give it one
  with `--ideas`.
- What it finds can also be hard to read.
- Without a goal the program is run several times, with its output kept back. Do not do this
  with one that deletes, sends or orders something. Versions that are only tried are locked
  in: they cannot write files, open connections or start anything.

**It also improves itself.** `./orbit run better.orb goals/self.orb 600` puts a second `better.orb`
into the running one, lets it solve 16 small problems, and counts its tries. One change that it
found in its own code this way is part of it now. On fresh runs of these problems it needs about
7 % fewer tries than before, and about 4 % fewer on problems that it had not practised on.

### A program that finds rules by itself

`brain.orb` gets a few examples of a puzzle, finds the rule behind them and answers a new case. Nobody
tells it what the puzzle is about, and it says in words what it has found:

    ./orbit run brain.orb examples/puzzle.json memory=brain.mem

    answer 1, right (sure): where [the picture > does the empty room touch the edge] is no: yellow; else [the picture]
      1 1 0 1 1 0 0 0 0
      1 0 0 0 1 0 0 0 0
      1 0 0 0 1 0 0 0 0
      1 1 1 1 1 1 1 1 1
      0 0 0 0 0 1 4 4 1
      0 0 0 0 0 1 4 4 1
      1 1 0 0 0 1 1 1 1

The puzzles are those of the [ARC Prize](https://arcprize.org/arc-agi), a test of abstract thinking for
people and machines: a few pairs of small pictures in ten colours, then a picture without its answer,
and two attempts. The brain knows more than 800 small steps, such as "mirror left-right" or "how far
from the edge". It thinks in chains of them, tries every thought on all examples at once, follows the
likeliest first, and looks for the shortest rules that explain every cell. It also looks for what each
thing in the picture does: "it goes to green and leaves a trail". The beginning of `brain.orb` says
more, `./orbit run brain.orb help` lists the options.

**It learns.** For each puzzle that it has solved it remembers which step helped after which, and tries
such steps earlier the next time. `brain.mem` is what it has learned from the 400 puzzles that the ARC
Prize has made for this, a text file with a line for each. Before learning, half of its right answers
there take it more than 6,000 thoughts, afterwards fewer than 600. This makes a memory of your own:

    ./orbit run brain.orb PUZZLES.json memory=my.mem learn=2

**How good is it?** `python3 bench/arc.py` fetches the puzzles and measures it. These are the 400 public
puzzles that the ARC Prize has made for testing (ARC-AGI-1). A puzzle counts if all of its questions are
answered right within two attempts, for people within three:

| | right |
|---|---|
| people, [on average](https://arxiv.org/abs/2409.01374) | 64.2 % |
| the winner of the 2020 competition, [also a search program](https://arcprize.org/blog/introducing-arc-agi-public-leaderboard) | 39 % |
| `brain.orb` with `brain.mem`, 10 seconds for each puzzle | 38.5 % |
| the same with 1 second | 35 % |
| the same without its memory | 33.5 % |
| GPT-4o [in 2024](https://arcprize.org/blog/openai-o1-results-arc-prize) | 9 % |

So it is far from people, and further from the best AI models: OpenAI's o3 reached 75.7 % at the end of
2024, on [a similar set](https://arcprize.org/blog/oai-o3-pub-breakthrough) that is not public. The brain
is one file of about 1,900 lines and runs on a normal processor. Two runs differ by about one per cent.

**It knows when it knows.** With each answer it says how sure it is. In this test, with 1 second,
its first answer was right 96 times out of 103 when it was sure, 34 times out of 47 when it was fairly
sure, and 7 times out of 250 when it had only a guess or nothing.

How fair is that? It gets these puzzles without the solutions, and they were not used to make it: ideas
came from the 400 puzzles for learning and from 233 newer ones of the ARC Prize (those for learning of
ARC-AGI-2 that have nothing in common with this test). But the totals of the test were looked at about 20
times on the way. By mistake one step was once tried on a puzzle of the test, and one wrong answer to
another was seen; nothing followed from either. And an AI wrote the steps, which may have seen these
puzzles in its own training. Of the 233 newer puzzles, which are harder, it solves about 13 % in 1 second,
although some of its ideas come from them.

What to know:

- It can do this one thing: puzzles with pictures of up to 30 by 30 cells in ten colours. It cannot talk,
  read or act, and it is not an artificial general intelligence.
- Its steps are built in. It learns which ones to try, and it combines them, but it does not invent new ones.
- If it finds no rule it says the likeliest thing that it has, and calls it a guess.

### Broken code: `--force`

With `--force` the compiler adds a missing `)`, `]`, `}` or `"` when there is one
obvious place for it, and skips any statement it still cannot compile. Every repair
and skip is reported with its line, and a skipped statement prints a warning to
stderr when the program reaches it. Without `--force` the first error stops the build.
The program may behave differently from what was meant, so read the report.

The one-character forms are shorter to type. Whether they use fewer model
tokens than the ASCII forms has not been measured.

## Measured

`python3 bench/bench.py`, in the development container (Intel Xeon 2.3 GHz). Same
algorithm in each language, best of 3 runs (1 for Python), start-up included, and
every language must print the same answer:

    run, ms         Orbit    C -O2    C -O0  Rust -O       Go     Java     Node   Python
    fib                64       15       64       24       40       64       93     1258
    sieve              58       60       70       49       46       95       94      807
    collatz            86       57       99       41       66      101      304     2554
    mandelbrot         26       21       48       22       23       75       48      867
    particles         9.2      7.6       11      8.0       11       53       51      292
    compile, ms       0.7     43.0     29.7    103.3    130.3    401.6        -        -

Orbit compiles 40 to 500 times faster than the other compilers here. Its programs run
about as fast as C, Rust and Go on `sieve`, `mandelbrot` and `particles`; timings move
by up to a third between runs, so small gaps mean nothing. C, Rust and Go are clearly
ahead on `fib` (function calls) and `collatz` (integer loops).

A generated file of about 1 million lines (166k small functions) compiles and runs in
0.13 s. `gcc -O0` took 99.5 s to compile the C version of it (measured once).
The compiler from `orbit.orb` makes the same code in about twice the time.

## How it is tested

`make test` runs the examples both live and as built binaries, and these programs, which
can also be run alone:

- `tests/fuzz.py`: 3,000 random expressions and 500 random functions whose results must
  match gcc's exactly, and 3,000 corrupted programs that must never crash the compiler.
- `tests/values.py`: float literals must give the same 64 bits as in Python, and 1,500
  random string operations the same bytes.
- `tests/rewrite.py`: programs that rewrite and save themselves, live and built. They are
  given broken, crashing, endless and hostile candidates. At every system call of a trial
  and of a save, one after the other, the process is killed or the call fails.
- `tests/better.py`: the improver finds what it should, keeps to the functions it was given, and
  does not lose a rare case. Its versions stay locked in, and every program in this folder is the
  same machine code after it has read and written it.
- `tests/brain.py`: the brain solves puzzles with 28 rules that it was never told, and answers without
  knowing the solutions. What it learns helps and is not lost. Each of its steps is tried on 2,000
  pictures of all sizes, and it is given puzzles without a rule and 300 damaged files.
- `tests/selfhost.py`: `orbit.orb` compiles itself to the same bytes, gives the same answers
  as `orbit.c` for 6,000 damaged programs and 320 random programs that rewrite themselves,
  and keeps its promises when a running program changes it, 8,000 times at random. After
  such changes, every file that `save()` accepts must be able to go on.

Then everything except the last one runs again with the compiler that `orbit.orb` has
built of itself.

`fuzz.py` and `values.py` take a number for a different random set, the others take parts of
the names of tests. `ORBIT=path` tests another compiler binary.

## Not there yet

- arrays of floats
- inlining, and registers for more than five integers and six floats per function
- freeing memory, threads, modules, calling C libraries
- other CPUs and operating systems
- checks while a program runs: a bad address or a division by zero ends it, unless it happens in `safe()`,
  and a wrong address that happens to be a good one is not noticed
