"""What rewrite.py and selfhost.py share. ORBIT=path picks the compiler."""
import os, shutil, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
ORBIT = os.path.abspath(os.environ.get('ORBIT', './orbit'))
here = os.path.dirname(os.path.abspath(__file__))
top = tempfile.mkdtemp(prefix='orbit-rewrite-')
tests, count = [], [0]
class Fail(Exception): pass
def test(f): tests.append(f); return f
def folder():
    count[0] += 1; d = f'{top}/{count[0]}-{threading.get_ident()}'; os.mkdir(d); return d
def sh(cmd, timeout=60, **k):
    try: r = subprocess.run(cmd, capture_output=True, text=True, errors='replace', timeout=timeout, **k)
    except subprocess.TimeoutExpired: raise Fail(f'{cmd} still running after {timeout} s')
    return r.stdout, r.stderr, r.returncode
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
def alone(binary, *more, keep=None):
    """run it in a directory tree that holds this one file and nothing else: no compiler, no libraries, no /proc, no /dev"""
    d = keep or folder()
    if not keep: shutil.copy(binary, f'{d}/prog')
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
    shutil.rmtree(top)
    print(f'{what} ok' if not bad else f'{what} FAILED: {bad} of {len(chosen)}'); sys.exit(bad > 0)
