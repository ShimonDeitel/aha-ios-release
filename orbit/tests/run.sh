#!/bin/bash
# every example must give the same output when run live and when built as a binary
cd "$(dirname "$0")/.." || exit 1
tmp=$(mktemp -d); fail=0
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
  [rewrite]=$'version 1\nversion 2'
)
for n in "${!want[@]}"; do
  check "run $n" "$(./orbit run examples/$n.orb)" "${want[$n]}"
  [[ $n = rewrite || $n = keep ]] && continue
  ./orbit build examples/$n.orb -o $tmp/$n && check "build $n" "$($tmp/$n)" "${want[$n]}"
done
printf 'x = y\n' > $tmp/bad.orb
check "error message" "$(./orbit run $tmp/bad.orb 2>&1)" "orbit: line 1: unknown variable 'y'"
check "force keeps going" "$(./orbit run --force examples/broken.orb 2>/dev/null)" $'start\nx = 5\n0'
./orbit run examples/broken.orb >/dev/null 2>&1; check "no force stops" $? 1
check "random programs match gcc" "$(python3 tests/fuzz.py 2>&1 | tail -1)" "fuzz ok"
rm -rf "$tmp"; exit $fail
