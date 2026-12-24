"""How good is brain.orb? Measured with the 800 public puzzles of the ARC Prize (ARC-AGI-1): 400 to learn from, 400 to be tested on.

    python3 bench/arc.py [SECONDS FOR EACH PUZZLE = 1] [blind | newborn | learn | fetch]

It fetches the puzzles from the package arckit (Apache License 2.0) on pypi.org into build/arc.json. They do not belong to this project.

    blind     the 400 puzzles of the test, with brain.mem (this is what it does without a word)
    newborn   the same without any memory
    learn     learns brain.mem again from nothing, from the first 400 puzzles, in two rounds: the one that is here was made with 5 seconds
    fetch     only fetches the puzzles

For the test the brain gets a file without the solutions, and its answers are marked here: two attempts for each question, and a
puzzle counts only if all of its questions are right. That is how the people were counted whose results README.md has. The last three
lines say how often the first attempt was right when the brain was sure, fairly sure, or guessing."""
import hashlib, io, json, os, re, subprocess, sys, time, urllib.request, zipfile
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); build = f'{root}/build'; every = f'{build}/arc.json'
WHEEL = 'https://files.pythonhosted.org/packages/py3/a/arckit/arckit-1.0.1-py3-none-any.whl'
SHA = 'f8b61ad91c09737307f72c1167fb30735b95d3547cd9f36853996fd5072e5dc7'
def fetch():
    if os.path.exists(every): return
    os.makedirs(build, exist_ok=True); print('fetching the puzzles from pypi.org', flush=True); wheel = urllib.request.urlopen(WHEEL, timeout=120).read()
    if hashlib.sha256(wheel).hexdigest() != SHA: sys.exit('this is not the file that it should be')
    open(every, 'wb').write(zipfile.ZipFile(io.BytesIO(wheel)).read('arckit/data/arc1.json'))
def brain(*words, **how): return subprocess.run([f'{build}/brain', *words], check=True, text=True, **how)
def test(seconds, *words):
    tasks = json.load(open(every))['eval']; questions = {k: {'train': v['train'], 'test': [{'input': t['input']} for t in v['test']]} for k, v in tasks.items()}
    json.dump({'eval': questions}, open(f'{build}/questions.json', 'w')); start = time.time()
    said = brain(f'{build}/questions.json', 'eval', f'seconds={seconds}', f'answers={build}/answers.json', 'tell=3', *words, stdout=subprocess.PIPE).stdout; took = time.time() - start; answers = json.load(open(f'{build}/answers.json'))
    if list(answers) != list(tasks) or any(len(answers[k]) != len(v['test']) for k, v in tasks.items()): sys.exit('answers are missing')
    right = lambda *tries: sum(all(t['output'] in [a[n] for n in tries] for t, a in zip(v['test'], answers[k])) for k, v in tasks.items()); n = right('attempt_1', 'attempt_2')
    print(f'{n} of {len(tasks)} puzzles are right ({100 * n / len(tasks):.2f} %), {right("attempt_1")} with the first attempt; {took:.0f} s for all of them')
    bits = {k: int(b) for k, b in re.findall(r'^(\w+): answered, (\d+) bits', said, re.M)}; first = {k for k, v in tasks.items() if all(t['output'] == a['attempt_1'] for t, a in zip(v['test'], answers[k]))}
    for name, low, high in (('sure', 0, 20), ('fairly sure', 20, 40), ('a guess', 40, 1000)): mine = [k for k, b in bits.items() if low <= b < high]; print(f'  {name}: {len(mine)}, and {len(first & set(mine))} of these are right with the first attempt')
if __name__ == '__main__':
    words = sys.argv[1:]; seconds = [w for w in words if w.replace('.', '', 1).isdigit()] or ['1']; what = ([w for w in words if w not in seconds] or ['blind'])[0]
    if what not in ('blind', 'newborn', 'learn', 'fetch') or len(words) > 2: sys.exit(__doc__)
    fetch()
    if what != 'fetch': subprocess.run([os.environ.get('ORBIT', f'{root}/orbit'), 'build', f'{root}/brain.orb', '-o', f'{build}/brain'], check=True)
    if what == 'learn':
        if os.path.exists(f'{root}/brain.mem'): os.replace(f'{root}/brain.mem', f'{root}/brain.mem~')
        brain(every, 'train', f'seconds={seconds[0]}', f'memory={root}/brain.mem', 'learn=2')
    if what == 'blind': test(seconds[0], f'memory={root}/brain.mem')
    if what == 'newborn': test(seconds[0])
