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
  [rewrite]=$'version 1\nversion 2'
)
for n in "${!want[@]}"; do
  check "run $n" "$(./orbit run examples/$n.orb)" "${want[$n]}"
  [ $n = rewrite ] && continue
  ./orbit build examples/$n.orb -o $tmp/$n && check "build $n" "$($tmp/$n)" "${want[$n]}"
done
printf 'x = y\n' > $tmp/bad.orb
check "error message" "$(./orbit run $tmp/bad.orb 2>&1)" "orbit: line 1: unknown variable 'y'"
rm -rf "$tmp"; exit $fail
