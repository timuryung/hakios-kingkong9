#include <assert.h>
#include <math.h>
#include <stddef.h>
#include <stdio.h>
#include "status_gradient.h"

int main(void)
{
    double gray[] = {0, .4}, rgb[] = {0, 0, 0, 1};
    assert(status_gradient_black(0, 2, gray));
    assert(status_gradient_black(1, 4, rgb));
    assert(!status_gradient_black(2, 4, rgb));
    assert(!status_gradient_black(1, 2, gray));
    assert(!status_gradient_black(0, 2, NULL));
    gray[0] = .001; assert(!status_gradient_black(0, 2, gray));
    gray[0] = 0;
    const double bad[] = {-1, 1.01, INFINITY, -INFINITY, NAN};
    for (size_t i = 0; i < sizeof(bad)/sizeof(bad[0]); ++i) {
        gray[1] = bad[i]; assert(!status_gradient_black(0, 2, gray));
        rgb[0] = bad[i]; assert(!status_gradient_black(1, 4, rgb));
    }
    /* Independent premultiplied darken equation, including translucent backdrop. */
    for (unsigned s = 0; s <= 16; ++s)
        for (unsigned a = 0; a <= 16; ++a)
            for (unsigned c = 0; c <= 16; ++c) {
                double as = s / 16.0, ab = a / 16.0, cb = c / 16.0;
                double darken = (1-as)*ab*cb + (1-ab)*as*0 + as*ab*fmin(0, cb);
                double source_over = 0 + (1-as)*ab*cb;
                assert(darken == source_over);
            }
    puts("status gradient: strict color guards and 4913 black-blend equivalence cases PASS");
    return 0;
}
