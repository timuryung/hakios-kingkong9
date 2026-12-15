#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

static char captured[32768];
static size_t captured_length;
static void capture(char c) { assert(captured_length < sizeof(captured)); captured[captured_length++] = c; }
#define putc capture
#include "checkpoint_graphics_log.h"
#undef putc

static void check(const char *input, size_t size, size_t limit, const char *expected)
{
    captured_length = 0;
    uint64_t n = probe_graphics_log(input, size, limit);
    assert(n == captured_length && n <= limit);
    assert(n == strlen(expected) && !memcmp(captured, expected, n));
}

int main(void)
{
    check("", 0, 0, "");
    check("statusdiag: x", 13, 14, "statusdiag: x\n");
    check("statusdiag: x", 13, 13, "");
    const char *ordered = "ordinary\nrwm draw\nstatusdiag: tree\nignored\n";
    check(ordered, strlen(ordered), 200, "statusdiag: tree\nrwm draw\n");
    check(ordered, strlen(ordered), 17, "statusdiag: tree\n");
    const char *replayed = "[1]: kept: statusdiag: old\nstatusdiag: new\nrwm draw\n";
    check(replayed, strlen(replayed), 100, "statusdiag: new\nrwm draw\n");
    char large[2100];
    memset(large, 'x', sizeof(large));
    memcpy(large, "statusdiag", 10); large[2048] = '\n';
    memcpy(large + 2049, "rwm z", 5);
    check(large, 2054, 100, "rwm z\n");
    long page = sysconf(_SC_PAGESIZE);
    char *guard = mmap(NULL, page * 2, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(guard != MAP_FAILED && !mprotect(guard + page, page, PROT_NONE));
    memcpy(guard + page - 5, "rwm x", 5);
    check(guard + page - 5, 5, 6, "rwm x\n");
    check(guard + page - 5, 5, 0, "");
    assert(!munmap(guard, page * 2));
    for (unsigned i = 0; i < 500; ++i) {
        for (size_t j = 0; j < sizeof(large); ++j) large[j] = (char)(rand() % 256);
        memcpy(large + 500, "\nstatusdiag: selected\n", 22);
        captured_length = 0;
        uint64_t n = probe_graphics_log(large, sizeof(large), i % 128);
        assert(n == captured_length && n <= i % 128);
    }
    puts("graphics log selection: ordering, capacity, long/truncated lines, guarded end and 500 byte-stream cases PASS");
    return 0;
}
