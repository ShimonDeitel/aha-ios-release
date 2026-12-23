"""What the tests share. ORBIT=path picks the compiler."""
import atexit, os, resource, shutil, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
ORBIT = os.path.abspath(os.environ.get('ORBIT', './orbit'))
here = os.path.dirname(os.path.abspath(__file__))
top = tempfile.mkdtemp(prefix='orbit-rewrite-'); atexit.register(shutil.rmtree, top, True)
# A broken compiler makes programs that never stop. They must not take the whole machine with them: address space
# is limited to 4 GB (an Orbit program with its compiler reserves 1.5), and output to 64 MB for each stream.
resource.setrlimit(resource.RLIMIT_AS, (4 << 30, resource.getrlimit(resource.RLIMIT_AS)[1])); MOST = 64 << 20
def output(cmd, timeout, input=None, **k):
    """standard output and error output of a command, as bytes, and its exit code; None if it was still running or printing"""
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE if input is not None else None, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **k); got = [b'', b'']; end = time.time() + timeout
    def read(i, f):
        with f: got[i] = f.read(MOST)
        if len(got[i]) == MOST: p.kill()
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
