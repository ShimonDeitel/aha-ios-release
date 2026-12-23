# Programs that rewrite themselves

An Orbit program can put together new source text while it runs, try it, install it, and
save the result to its own file. This works with `orbit run` and in binaries from
`orbit build`, on machines without Orbit.

Examples: `examples/improve.orb`, `examples/generations.orb`.
Tests: `python3 tests/rewrite.py`, part of `make test`.

## Using it

    fn price(n) { ret n * 3 }
    fixed fn check() { ret price(0) == 0 && price(10) == 25 }

    s = source("price")                      # its text right now
    at = find(s, "3")
    e = rewrite cut(s, 0, at) + "5 / 2 }" try check() within 200
    if e { pt "kept the old one:", why() } else { save() }

| Symbol | ASCII | Meaning |
|---|---|---|
| 改 S | rewrite S | compile the string S and install its functions, structs and globals, then run its top-level code. The value is 0, or an error code and nothing has changed |
| 改 S 试 C 限 T | rewrite S try C within T | the same, but only if C is true in a copy of the program, within T milliseconds (1000 if left out) |
| 源("f") | source("f") | the current text of a function or struct; `源()` gives the whole program |
| 误() | why() | what was wrong with the last rewrite or save, or an empty string |
| 保() | save() | write the current version to the program's own file. The value is 0 or an error code |
| 码() | codesize() | bytes of machine code in memory |
| 固 函 | fixed fn | a function that no rewrite can replace, such as a check |

As a statement of its own, a refused `改` prints the reason to stderr and the program goes on.

| Code | Meaning | Code | Meaning |
|---|---|---|---|
| 1 | syntax | 6 | the check did not hold |
| 2 | types | 7 | the candidate crashed or ended the process |
| 3 | changed signature or struct; fixed or built-in function | 8 | still running after the time limit |
| 4 | unknown function, variable, type or field | 9 | the system refused: no trial or no save possible |
| 5 | too large or nested too deeply | | |

## How it works

**Calls go through a table.** Every call is `call [slot]`, and installing a function
writes its slot. The old code stays where it is. A function can therefore replace itself
or its callers in a loop or deep in a recursion: calls that are under way finish the old
code with their variables intact, and the next call reaches the new code.

**A rewrite compiles completely or changes nothing.** New code, constants and names go
behind the existing ones. Everything that gets replaced is noted first. At the first
error the additions are cut off and the notes put back. Nothing runs in the meantime, so
no half-installed version can be seen.

**A trial runs in a copy of the process.** The copy installs the candidate and evaluates
the check with all of the program's data. It can compute, allocate up to 1 GB, sleep and
read files. Any other system call ends it (a seccomp filter), what it prints is thrown
away, and it is killed at the time limit or when the program dies. Its answer comes back
through a shared page that is read-only while the candidate runs, so neither exit code 0
nor a stray write passes for a yes. After a yes, the program compiles the same text again.
The compiler always makes the same code from the same text, so what was tried is what runs.

**The compiler travels with the program.** It uses no libc and is linked at a fixed
address. Code, tables, constants and source text have fixed addresses too, all below
2 GB. If a program uses any form above, `build` writes them all into the binary as they
are. This adds about 90 KB; other programs stay at about 8 KB.

**A save is one step.** The new text is the original file, comments included, with every
rewritten function in the place of its old version and additions at the end. A child
process compiles that from scratch, so a saved binary is byte for byte what `build` makes
of the saved text. It is written to a file without a name, flushed to disk, named
`<file>.<random>.tmp`, and renamed over the old file. At every moment the program's file
is the complete old or the complete new version. If the file changed since the program
started, the save is refused.

## Measured

`python3 bench/rewrite.py` on an Intel Xeon 2.1 GHz, 4 cores, Linux 6.18:

- A rewrite of a one-line function takes 0.4 to 0.5 µs. Reading version N, making version
  N+1 from its text and installing it takes 1.1 to 1.6 µs.
- Code memory grows in a straight line: 72 bytes for each version of
  `fn f(x) { ret x * 3 + N }`, the same after 1,000 and after 1,000,000 versions. With
  source text and strings it is about 295 bytes. The 512 MB for code were full after
  about 7.4 million versions. The next rewrite got code 5 and the program kept running.
- A trial takes 0.4 to 0.6 ms, 1.9 ms with 100 MB of data in use and 13 ms with 1 GB.
- A save of a built binary takes about 1 ms on this machine's disk.

## Why this design, and what was ruled out

| Instead of | Because |
|---|---|
| direct calls, patched on every rewrite | SBCL calls its own built-in functions that way and says it "forbids redefinition" [1]. Patching would need a list of all call sites, and a rewrite would no longer be a single step. Gforth's deferred words [2] use a cell that holds the code address, like the table here |
| writing over the old code | the old version may be running, and the new one has another length and other variables |
| keeping only two versions, like Erlang | loading a third one kills the processes that still run the first [3]. An Orbit program is one process |
| freeing old code | it can be done by searching the stack for return addresses, but it only matters after millions of rewrites, and saving and starting again does the same |
| a memory image, like Lisp and Smalltalk | an image also keeps values: "all variables, classes, and definitions you have added" [4]. That includes open files that no longer exist and data a bug has damaged, and it cannot be read or reviewed. Orbit saves source text, so the next start is a normal start |
| changing the fields of existing structs | GNU Smalltalk does it and warns that old objects "might happen to be initialized incorrectly" [4]. Use a new name |
| a compiler library such as libtcc | libtcc also compiles "a C string containing the program" into memory [5], but it needs libc and does not undo a failed compile |
| trying in the same process and catching the crash | a wrong candidate may have overwritten data before it crashes, and that cannot be undone |
| trying in a separate, freshly started program | the check could not use the program's data |
| adopting first and going back after a failure | systemd [6] does this for kernels, which cannot be tried any other way. A program may have given wrong answers by then. The second half of the idea is kept: Erlang makes a new release permanent only once it runs [3], and here `rewrite` and `save` are separate |

GCC checks itself by compiling itself three times and comparing the last two results [7].
Stage B of this work will do the same.

## Limits

- A trial is a test, not a proof. What the check does not cover is not found, and a
  candidate made to deceive could notice that it is being tried.
- Only definitions are saved. Values, and top-level statements that came with a rewrite, are not.
- The number and types of parameters, and the fields of a struct, cannot change. A struct
  that `--force` skipped has no fields, and that cannot change either. A check
  can only call functions that exist before the rewrite, so give new ones a stub first.
- Old code (512 MB), constants (206 MB) and source text (560 MB) are not freed until the
  program starts again.
- Memory that a program shares with others through `mmap` is not protected during a trial.
- If a second running copy of the program has saved, this one gets code 9, because the file
  has changed. Only when both save at the same instant, the last one wins.
- A process killed between naming and renaming leaves a complete copy named `.tmp` beside
  the program. On file systems without unnamed files (`O_TMPFILE`) that copy can be
  incomplete. The program's own file is whole in every case.
- A saved file keeps its name, owner and mode. Other hard links to it stay at the old
  version, and access control lists and capabilities are lost.
- The code memory of such a program is writable and executable. Systems that forbid this
  cannot run it, and without seccomp every trial is refused.
- A power failure was not tested. The order of the system calls (flush, rename, flush the
  directory) was.

## Sources

Read in the packages and source archives of Ubuntu 24.04, because the network here blocks
most project sites:

1. SBCL 2.2.9 manual, "Open Coding and Inline Expansion" and `save-lisp-and-die`:
   [sbcl-doc](http://archive.ubuntu.com/ubuntu/pool/universe/s/sbcl/sbcl-doc_2.2.9-1ubuntu2_all.deb)
2. Gforth 0.7.3, `compat/defer.fs`, `savesys.fs` and `marker`:
   [source](http://archive.ubuntu.com/ubuntu/pool/universe/g/gforth/gforth_0.7.3+dfsg.orig.tar.xz). Its manual is not included there, so it was not read
3. Erlang/OTP 25 reference manual, "Code Loading", and design principles, "Release Handling":
   [erlang-doc](http://archive.ubuntu.com/ubuntu/pool/main/e/erlang/erlang-doc_25.3.2.8%2bdfsg-1ubuntu4.8_all.deb)
4. GNU Smalltalk 3.2.5 manual and tutorial:
   [source](http://archive.ubuntu.com/ubuntu/pool/universe/g/gnu-smalltalk/gnu-smalltalk_3.2.5.orig.tar.gz)
5. TCC 0.9.27 manual, "The libtcc library":
   [tcc](http://archive.ubuntu.com/ubuntu/pool/universe/t/tcc/tcc_0.9.27%2bgit20200814.62c30a4a-1_amd64.deb)
6. systemd 255, `docs/AUTOMATIC_BOOT_ASSESSMENT.md`:
   [source](http://archive.ubuntu.com/ubuntu/pool/main/s/systemd/systemd_255.4.orig.tar.gz)
7. GCC 13.3 installation manual, "Building a native compiler":
   [gcc-13-source](http://archive.ubuntu.com/ubuntu/pool/universe/g/gcc-13/gcc-13-source_13.3.0-6ubuntu2%7e24.04.2_all.deb)
8. Linux manual pages rename(2), fsync(2), open(2), linkat(2), clone(2), wait(2), prctl(2), seccomp(2):
   [manpages-dev](http://archive.ubuntu.com/ubuntu/pool/main/m/manpages/manpages-dev_6.7-2_all.deb)

Blocked, and therefore not used: erlang.org, sbcl.org, lispworks.com, gforth.org,
bellard.org, pharo.org, vpri.org, arxiv.org, dl.acm.org, man7.org, kernel.org, lwn.net,
gcc.gnu.org, go.dev, bootstrappable.org, reproducible-builds.org, wikipedia.org. Of two
papers only the search engine's excerpt could be seen:
[Darwin Gödel Machine](https://arxiv.org/abs/2505.22954), which tests its own changes
instead of proving them right, and
[Mvedsua](https://srg.doc.ic.ac.uk/publications/19-mvedsua-asplos.html), which runs an
updated server beside the old one and goes back when they differ.
