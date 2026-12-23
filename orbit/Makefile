# The compiler is one static binary without libc, at a fixed address: see the top of orbit.c.
FIXED = -ffreestanding -nostdlib -static -fno-pie -no-pie -mno-red-zone -fno-stack-protector -fcf-protection=none \
	-fno-asynchronous-unwind-tables -Wl,-Ttext-segment=0x41000000,-z,noseparate-code,--build-id=none
orbit: orbit.c Makefile
	$(CC) -O2 -Wall $(FIXED) -o $@ $< -lgcc
test: orbit
	./tests/run.sh
clean:
	rm -f orbit
.PHONY: test clean
