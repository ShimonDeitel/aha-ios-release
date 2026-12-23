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
Functions and structs may be defined in any order. `'a'` is the number of a character.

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
- `tests/selfhost.py`: `orbit.orb` compiles itself to the same bytes, gives the same answers
  as `orbit.c` for 6,000 damaged programs and 320 random programs that rewrite themselves,
  and keeps its promises when a running program changes it, 8,000 times at random. After
  such changes, every file that `save()` accepts must be able to go on.

Then everything except the last one runs again with the compiler that `orbit.orb` has
built of itself.

`fuzz.py` and `values.py` take a number for a different random set, the other two take parts
of the names of tests. `ORBIT=path` tests another compiler binary.

## Not there yet

- arrays of floats
- inlining, and registers for more than five integers and six floats per function
- freeing memory, threads, modules, calling C libraries
- other CPUs and operating systems
- checks while a program runs: a bad address or a division by zero ends it, unless it happens in `safe()`,
  and a wrong address that happens to be a good one is not noticed
