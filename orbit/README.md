# Orbit (v0.3)

A small compiled language meant to be written by AI agents. Orbit source goes
straight to x86-64 machine code: no LLVM, no assembler, no linker, no libc.
The compiler is one C file.

    make test
    ./orbit run examples/fib.orb
    ./orbit build examples/hello.orb -o hello && ./hello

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
| 改 | rewrite | compile source now and replace functions while running |
| 内 | alloc(n) | get n bytes of memory |
| 取 / 存 | peek8 / poke8 | read / write a byte |
| 读 / 写 | peek / poke | read / write 8 bytes |
| 系 | sys(nr, ...) | any Linux system call |
| 型 | struct | declare a struct |
| 浮 / 整 | float(x) / int(x) | convert a number; also the type names |

Values are 64-bit integers, 64-bit floats (`1.5`), or pointers to structs. String
literals work in `印` and `改`. A variable's type is fixed by its first assignment,
and one that is first set inside a branch or loop that never runs is 0.
Parameters, fields and return values are integers unless marked:

    型 Point { x: float, y: float }
    函 len2(p: Point) -> float { 返 p.x*p.x + p.y*p.y }
    p = Point(3, 4)      # or Point() for zeros
    p.x = 1.5
    印 len2(p)

A function whose signature uses types must be defined before it is called.
`a[i]` is the i-th 8-byte integer at address `a`; it can be read or assigned.
Operators: `+ - * / % == != < <= > >= && || ! & | ^ << >>`. `#` starts a comment.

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
    fib                71       22       65       26       41       86       99      906
    sieve              62       58      127       56       55      147      134      895
    collatz            86       55      102       43       69      109      345     1703
    mandelbrot         27       22       55       22       23       73       56      636
    particles         9.4      7.9       15      8.2      9.6       67       47      281
    compile, ms       1.7     51.7     34.4    134.7    161.6    484.4        -        -

Orbit compiles 20 to 300 times faster than the other compilers here. Its programs run
about as fast as C, Rust and Go on `sieve`, `mandelbrot` and `particles`; timings move
by up to a third between runs, so small gaps mean nothing. C, Rust and Go are clearly
ahead on `fib` (function calls), and C and Rust on `collatz` (integer loops).

A generated file of about 1 million lines (166k small functions) compiles and runs in
0.35 s. `gcc -O0` took 99.5 s to compile the C version of it (measured once).

## How it is tested

`make test` runs the examples both live and as built binaries, then `tests/fuzz.py`:
3,000 random expressions and 500 random functions whose results must match gcc's
exactly, and 3,000 corrupted programs that must never crash the compiler. Pass a
number (`python3 tests/fuzz.py 7`) for a different random set.

## Not there yet

- string values, arrays of floats, global variables
- inlining, and registers for more than five integers and six floats per function
- `改` in built binaries (it needs the compiler at run time, so `orbit run` only)
- freeing memory, threads, modules, calling C libraries
- other CPUs and operating systems
- runtime safety checks: a bad address or divide by zero crashes
