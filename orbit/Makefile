# The compiler is one static binary without libc, at a fixed address: see the top of orbit.c.
FIXED = -ffreestanding -nostdlib -static -fno-pie -no-pie -mno-red-zone -fno-stack-protector -fcf-protection=none \
	-fno-asynchronous-unwind-tables -Wl,-Ttext-segment=0x41000000,-z,noseparate-code,--build-id=none
orbit: orbit.c Makefile
	$(CC) -O2 -Wall $(FIXED) -o $@ $< -lgcc
test: orbit
	./tests/run.sh
# The compiler written in Orbit, built by the one in C, then twice by itself. Use build/orbit2.
self: orbit
	mkdir -p build
	./orbit build orbit.orb -o build/orbit1
	build/orbit1 build orbit.orb -o build/orbit2
	build/orbit2 build orbit.orb -o build/orbit3
	cmp build/orbit2 build/orbit3
clean:
	rm -f orbit build/orbit1 build/orbit2 build/orbit3
.PHONY: test self clean
