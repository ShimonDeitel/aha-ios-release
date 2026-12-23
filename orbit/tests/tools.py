"""What the tests share. ORBIT=path picks the compiler."""
import atexit, functools, os, resource, shutil, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
ORBIT = os.path.abspath(os.environ.get('ORBIT', './orbit'))
here = os.path.dirname(os.path.abspath(__file__))
top = tempfile.mkdtemp(prefix='orbit-rewrite-'); atexit.register(shutil.rmtree, top, True)
# A broken compiler makes programs that never stop. They must not take the whole machine with them: address space
# is limited to 4 GB (an Orbit program with its compiler reserves 1.5), and output to 64 MB for each stream.
# That limit holds for this process as well, and it runs hundreds of threads: so those get small stacks.
resource.setrlimit(resource.RLIMIT_AS, (4 << 30, resource.getrlimit(resource.RLIMIT_AS)[1])); MOST = 64 << 20; threading.stack_size(1 << 20)
def output(cmd, timeout, input=None, **k):
    """standard output and error output of a command, as bytes, and its exit code; None if it was still running or printing"""
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE if input is not None else None, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **k); got = [b'', b'']; end = time.time() + timeout
    def read(i, f):
        parts = []; n = 0
        with f:
            while n < MOST and (b := f.read1(1 << 16)): parts.append(b); n += len(b)
        got[i] = b''.join(parts)[:MOST]
        if n >= MOST: p.kill()
    readers = [threading.Thread(target=read, args=a, daemon=True) for a in ((0, p.stdout), (1, p.stderr))]
    for r in readers: r.start()
    if input is not None:
        try: p.stdin.write(input.encode()); p.stdin.close()
        except BrokenPipeError: pass
    for r in readers: r.join(max(0, end - time.time()))
    try: p.wait(max(0, end - time.time()))
    except subprocess.TimeoutExpired: p.kill(); p.wait(); return None
    if any(r.is_alive() for r in readers) or MOST in map(len, got): return None
    return got[0], got[1], p.returncode
def text(r): return r[0].decode('utf8', 'replace'), r[1].decode('utf8', 'replace'), r[2]
tests, count = [], [0]
class Fail(Exception): pass
def test(f): tests.append(f); return f
def folder():
    count[0] += 1; d = f'{top}/{count[0]}-{threading.get_ident()}'; os.mkdir(d); return d
def sh(cmd, timeout=60, **k):
    r = output(cmd, timeout, **k)
    if r is None: raise Fail(f'{cmd} still running after {timeout} s, or it printed more than {MOST} bytes')
    return text(r)
def left_running(d, patience=2):
    """Processes whose working directory is this folder. One that has just been killed gets the time to go; all others are ended here"""
    until = time.time() + patience
    while True:
        r = []
        for p in os.listdir('/proc'):
            try: p.isdigit() and os.readlink(f'/proc/{p}/cwd') == os.path.realpath(d) and r.append(int(p))
            except OSError: pass
        if not r or time.time() > until: break
        time.sleep(.02)
    for p in r: os.kill(p, 9)
    return r
def same(what, got, want):
    if got != want: raise Fail(f'{what}:\n--- got\n{str(got)[-3000:]}\n--- want\n{str(want)[-3000:]}')
def build(src, name='prog'):
    d = folder(); open(f'{d}/{name}.orb', 'w').write(src)
    same('build', sh([ORBIT, 'build', f'{d}/{name}.orb', '-o', f'{d}/{name}']), ('', '', 0)); return f'{d}/{name}'
def both(src, want, err=''):
    """the program prints `want`, live and built, and its error output is `err`"""
    b = build(src); want = want.strip('\n') + '\n'
    same('orbit run', sh([ORBIT, 'run', b + '.orb']), (want, err, 0))
    same('built binary', sh([b]), (want, err, 0)); return b
def copy(binary, to):
    """a program that is started at once: `cp` writes it, because a fork in another thread would hold a file open that this process writes"""
    subprocess.run(['cp', binary, to], check=True)
def alone(binary, *more, keep=None):
    """run it in a directory tree that holds this one file and nothing else: no compiler, no libraries, no /proc, no /dev"""
    d = keep or folder()
    if not keep: copy(binary, f'{d}/prog')
    root = [] if os.geteuid() == 0 else ['unshare', '-r']          # chroot needs root, or a name space where we are root
    if subprocess.run(root + ['chroot', '/', '/bin/true'], capture_output=True).returncode: raise Fail('chroot is not allowed here, so this could not be tested')
    return d, sh(root + ['chroot', d, '/prog', *more])
CALL = dict(l.split(':')[::-1] for l in 'read:0 write:1 open:2 close:3 fstat:5 lseek:8 mmap:9 mprotect:10 munmap:11 sigaction:13 pread:17 access:21 dup2:33 getpid:39 clone:56 execve:59 exit:60 kill:62 fcntl:72 fsync:74 rename:82 unlink:87 readlink:89 fchmod:91 fchown:93 setpgid:109 getppid:110 prctl:157 exit_group:231 linkat:265 dup3:292 prlimit:302 getrandom:318 memfd_create:319 close_range:436'.split())
ERRORS = {'exit': (), 'exit_group': (), 'open': (13, 28, 95), 'write': (28, 5), 'mmap': (12,), 'clone': (11,), 'linkat': (2,), 'rename': (1,), 'fchown': (1,), 'memfd_create': (38,), 'getrandom': (38,)}      # with what they can fail, if at all; the others: EIO
@functools.lru_cache(None)
def injector(): return build(open(f'{here}/inject.orb').read(), 'inject')
def disturbed(d, k, how, *cmd):
    """A command in this folder, but its k-th system call, counted over all of its processes, ends the process ("kill"), ends all
       of them ("all") or fails with this error number, see inject.orb. Its answer, and all calls: process, name, arguments"""
    r = sh([injector(), f'{d}.calls', str(k), str(how), *cmd], cwd=d); calls = [l.split() for l in open(f'{d}.calls')]; os.unlink(f'{d}.calls')
    return r, [(int(c[0]), CALL.get(c[1], c[1]), [int(a) for a in c[2:]]) for c in calls]
def every_call(first, cmd, judge, file='prog', only=lambda who: True, ways=('kill', 'all')):
    """Runs cmd once for each system call that these of its processes make and for each way to disturb that call. judge() looks at what is left."""
    def start(k, how): d = folder(); copy(first, f'{d}/{file}'); return d, *disturbed(d, k, how, *cmd)
    calls = start(0, 'none')[2]; jobs = [(k, how) for k, (who, name, _) in enumerate(calls, 1) if only(who) for how in (*ways, *ERRORS.get(name, (5,)))]
    def one(job):
        k, how = job; who, name, _ = calls[k - 1]; what = f'{how} at call {k}, {name} in process {who}'; d, r, seen = start(k, how)
        if [c[:2] for c in seen[:k]] != [c[:2] for c in calls[:k]]: raise Fail(f'{what}: missed')
        try: judge(k, who, name, how, r, d)
        except (Fail, OSError) as e: raise Fail(f'{what}: {e}\n{r}')
        shutil.rmtree(d)
    with ThreadPoolExecutor(os.cpu_count()) as pool: list(pool.map(one, jobs))
    return calls, len(jobs)
def contents(path): return open(path, 'rb').read()
def intact(d, file, versions, killed_between=False):
    """which version of the program is in the file. Nothing else may be in the folder; only a kill between naming and renaming leaves a complete copy"""
    now = contents(f'{d}/{file}'); left = [f for f in os.listdir(d) if f not in (file, 'log')]
    if now not in versions: raise Fail(f'the file is none of the {len(versions)} versions that it can be ({len(now)} bytes)')
    if left and not (killed_between and len(left) == 1 and left[0].endswith('.tmp') and contents(f'{d}/{left[0]}') in versions[1:]): raise Fail(f'left {left}')
    return versions.index(now)
def between(calls, k):
    """is this call of the process that saves between those that name and rename the new file?"""
    named, renamed = [[c[:2] for c in calls].index((1, x)) + 1 for x in ('linkat', 'rename')]; return named < k <= renamed
def run(f):
    t = time.time()
    try: f(); return f'ok   {f.__name__.replace("_", " ")} ({time.time()-t:.1f} s)'
    except Fail as e: return f'FAIL {f.__name__}: {e}'
    except Exception as e: return f'FAIL {f.__name__}: {type(e).__name__}: {e} (line {e.__traceback__.tb_next.tb_lineno})'
def run_tests(what):
    """all of them, or those whose name contains a word of the command line; as many at once as there are processors"""
    chosen = [f for f in tests if not sys.argv[1:] or any(w in f.__name__ for w in sys.argv[1:])]; bad = 0
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        for line in pool.map(run, chosen): print(line, flush=True); bad += line.startswith('FAIL')
    print(f'{what} ok' if not bad else f'{what} FAILED: {bad} of {len(chosen)}'); sys.exit(bad > 0)
