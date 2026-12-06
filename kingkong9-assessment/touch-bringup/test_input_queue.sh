#!/bin/bash
set -euo pipefail
cd '/path/to/kingkong9-workspace/xnu-kernel-mtk-helio'
out=/home/port-builder/hakios-kingkong9/build/kk9-input-queue-test
gcc -std=gnu11 -Wall -Wextra -Wno-unknown-pragmas -Wno-unused-parameter -O2 -pthread \
    -Itests -Itests/fakekernel -Ikernel/overlay/bsd/dev -Ikernel/overlay/bsd \
    tests/fakekernel/fakekernel.c tests/input_queue_test.c -o "$out"
for scenario in $("$out"); do "$out" "$scenario"; done
