# Orbit (v0)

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

Values are 64-bit integers; string literals work in `印` and `改`.
Operators: `+ - * / % == != < <= > >= && || ! & | ^ << >>`. `#` starts a comment.

The one-character forms are shorter to type. Whether they use fewer model
tokens than the ASCII forms has not been measured.

## Measured (one run each, in the development container)

| Test | Orbit | gcc |
|---|---|---|
| compile about 1M lines (166k small functions) | 0.36 s, including running it | 99.5 s at `-O0` |
| run `fib(35)` | 0.10 s | 0.017 s at `-O2` |

Orbit compiles very fast because it does no optimization. For the same reason
its code runs about 6x slower than optimized C on this benchmark.

## Not there yet

- types other than integers: structs, floats, string values
- an optimizer (register allocation, inlining)
- `改` in built binaries (it needs the compiler at run time, so `orbit run` only)
- freeing memory, threads, modules, calling C libraries
- other CPUs and operating systems
- runtime safety checks: a bad address or divide by zero crashes
