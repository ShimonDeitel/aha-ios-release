orbit: orbit.c
	$(CC) -O2 -Wall -o $@ $<
test: orbit
	./tests/run.sh
clean:
	rm -f orbit
