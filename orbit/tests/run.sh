#!/bin/bash
# every example must give the same output when run live and when built as a binary
# ORBIT=path tests another compiler binary; SELF=1: that one comes from orbit.orb, so do not build it from there again
export ORBIT; ORBIT=$(realpath "${ORBIT:-$(dirname "$0")/../orbit}")
cd "$(dirname "$0")/.." || exit 1
tmp=$(mktemp -d); fail=0
for t in fuzz values rewrite; do python3 tests/$t.py > $tmp/$t.log 2>&1 & done   # looked at below
check() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: got [$2] want [$3]"; fail=1; fi; }
declare -A want=(
  [hello]="hello world"
  [fib]="fib(32) = 2178309"
  [lowlevel]=$'Hi\n-12345 72'
  [ascii]="ok 5050 -3"
  [structs]=$'dist2 = 18.250000\nsum = 55\n7 0.333333 1\n100000000000000000.000000e13 inf -inf nan 123456789.125000'
  [sieve]="78498"
  [zero]="1669 19"
  [keep]=$'1.500000 199.500000\n1 2 3 4 5 6 0.500000 1.500000 2.500000 3.500000 4.500000 5.500000 6.500000'
  [slow]="1229 primes 5000050000 21"
  [rewrite]=$'version 1\nversion 2'
  [generations]="1000 generations were right. Now it reads: 函 f(x) { 返 x * 3 + 1000 }"
  [improve]=$'refused: the check did not hold\nrefused: the candidate crashed: division by zero or overflow (signal 8)
refused: still running after 300 ms\nrefused: line 1: expected a value\n5050\nadopted: fn sum(n) { ret n * (n + 1) / 2 }\n500000000500000000'
)
[ -n "$SELF" ] && want[extend]=$'wrong ** refused: the check did not hold\n** adopted\nunless adopted\na loop refused: still running after 1000 ms\n0 125 0'
for n in "${!want[@]}"; do
  check "run $n" "$($ORBIT run examples/$n.orb)" "${want[$n]}"
  $ORBIT build examples/$n.orb -o $tmp/$n; check "build $n" "$($tmp/$n)" "${want[$n]}"
done
printf 'x = y\n' > $tmp/bad.orb
check "error message" "$($ORBIT run $tmp/bad.orb 2>&1)" "orbit: line 1: unknown variable 'y'"
check "force keeps going" "$($ORBIT run --force examples/broken.orb 2>/dev/null)" $'start\nx = 5\n0'
$ORBIT run examples/broken.orb >/dev/null 2>&1; check "no force stops" $? 1
wait
check "random programs match gcc" "$(tail -1 $tmp/fuzz.log)" "fuzz ok"
check "strings, globals, float literals" "$(tail -5 $tmp/values.log)" "values ok"
grep -v '^rewrite tests ok' $tmp/rewrite.log; check "programs that rewrite themselves" "$(tail -1 $tmp/rewrite.log)" "rewrite tests ok"
python3 tests/better.py > $tmp/better.log 2>&1                                   # these need the processors for themselves
grep -v '^better tests ok' $tmp/better.log; check "the program that improves programs" "$(tail -1 $tmp/better.log)" "better tests ok"
python3 tests/brain.py > $tmp/brain.log 2>&1
grep -v '^brain tests ok' $tmp/brain.log; check "the program that finds rules by itself" "$(tail -1 $tmp/brain.log)" "brain tests ok"
# orbit.orb, the compiler in its own language: its own tests, then all of the above with the compiler that it has built of itself
if [ -z "$SELF" ]; then
  python3 tests/selfhost.py > $tmp/self.log 2>&1
  grep -v '^self-hosting tests ok' $tmp/self.log; check "the compiler written in Orbit" "$(tail -1 $tmp/self.log)" "self-hosting tests ok"
  $ORBIT build orbit.orb -o $tmp/orbit1 && $tmp/orbit1 build orbit.orb -o $tmp/orbit2
  SELF=1 ORBIT=$tmp/orbit2 ./tests/run.sh 2>&1 | sed 's/^/orbit2: /'; check "everything again with orbit2" ${PIPESTATUS[0]} 0
fi
rm -rf "$tmp"; exit $fail
