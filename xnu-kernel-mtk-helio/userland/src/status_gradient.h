/* Only normalized black in Gray or RGB has darken-source-over == source-over.
 * Keep colored, extended-range and unrecognized color spaces unchanged. */
static int status_gradient_black(int model, size_t count, const double *values)
{
    if (values == NULL || !((model == 0 && count == 2) || (model == 1 && count == 4)))
        return 0;
    for (size_t i = 0; i + 1 < count; ++i)
        if (values[i] != 0.0) return 0;
    return values[count - 1] >= 0.0 && values[count - 1] <= 1.0;
}
