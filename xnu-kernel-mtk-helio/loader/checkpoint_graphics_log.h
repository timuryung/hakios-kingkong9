/* Bounded diagnostic selection from the validated XNU log, before head/tail
 * truncation. Uses the loader's putc; never reads beyond the supplied range. */
static int probe_log_contains(const volatile char *p, uint64_t n, const char *needle)
{
    unsigned length = 0;
    while (needle[length]) ++length;
    if (length > n) return 0;
    for (uint64_t i = 0; i <= n - length; ++i) {
        unsigned j = 0;
        while (j < length && p[i + j] == needle[j]) ++j;
        if (j == length) return 1;
    }
    return 0;
}

static unsigned probe_log_priority(const volatile char *p, uint64_t n)
{
    /* The kernel repeats kept lines every ten seconds. Their originals are
     * already in the log; repetitions must not crowd out compiler failures. */
    if (probe_log_contains(p, n, "]: kept:")) return 0;
    if (probe_log_contains(p, n, "statusdiag") || probe_log_contains(p, n, "hakios: layers")) return 1;
    static const char *const words[] = {"rwm ", "camtl=1", "a texture view", "not implemented",
        "Metal failed", "compiler library", "targetDeviceInfo", "QuartzCore's", "rwa:"};
    for (unsigned i = 0; i < sizeof(words) / sizeof(words[0]); ++i)
        if (probe_log_contains(p, n, words[i])) return 2;
    return 0;
}

static uint64_t probe_graphics_log(const volatile char *p, uint64_t length, uint64_t limit)
{
    uint64_t used = 0;
    for (unsigned priority = 1; priority <= 2; ++priority) {
        for (uint64_t start = 0; start < length;) {
            uint64_t end = start;
            while (end < length && p[end] != '\n') ++end;
            uint64_t size = end - start;
            /* A corrupted or unterminated giant line cannot consume the budget. */
            if (size && size <= 1024 && size + 1 <= limit - used &&
                probe_log_priority(p + start, size) == priority) {
                for (uint64_t i = start; i < end; ++i) putc(p[i]);
                putc('\n');
                used += size + 1;
            }
            start = end < length ? end + 1 : length;
        }
    }
    return used;
}
