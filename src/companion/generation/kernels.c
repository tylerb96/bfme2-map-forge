/* The generator's heaviest arithmetic, compiled (tools/build_kernels.py -> kernels.dll, loaded by kernels.py).
 *
 * Each routine does the same operations in the same order as the NumPy it stands in for, in double precision and
 * without contraction (-ffp-contract=off), so a map comes out the same to the last bit with or without it
 * (tools/test_fastnoise.py checks). No memory is allocated, no file, network or system call made: arrays in, arrays out. */
#include <math.h>
#include <stdint.h>
#define API __declspec(dllexport)

API int32_t kernels_version(void) { return 1; }

/* fastnoise.fbm over n points. gxs, gys: one 256x256 table of gradient directions for each octave. */
API void fbm(const double *restrict x0, const double *restrict y0, double *restrict out, int64_t n, double scale0,
             int32_t octaves, const double *const *gxs, const double *const *gys)
{
    enum { B = 1024 };
    double x[B], y[B], value[B];
    for (int64_t s = 0; s < n; s += B) {
        int m = (int)(n - s < B ? n - s : B);
        for (int i = 0; i < m; i++) { x[i] = x0[s + i]; y[i] = y0[s + i]; value[i] = 0; }
        double scale = scale0, weight = 1, total = 0;
        for (int o = 0; o < octaves; o++) {
            const double *gx = gxs[o], *gy = gys[o];
            for (int i = 0; i < m; i++) {
                double px = x[i] / scale, py = y[i] / scale, fx = floor(px), fy = floor(py);
                int32_t ix = (int32_t)fx, iy = (int32_t)fy;
                double u = px - fx, v = py - fy;
                int32_t r0 = (iy & 255) << 8, r1 = ((iy + 1) & 255) << 8, c0 = ix & 255, c1 = (ix + 1) & 255;
                double a = gx[r0 + c0] * (u - 0) + gy[r0 + c0] * (v - 0), b = gx[r0 + c1] * (u - 1) + gy[r0 + c1] * (v - 0);
                double c = gx[r1 + c0] * (u - 0) + gy[r1 + c0] * (v - 1), d = gx[r1 + c1] * (u - 1) + gy[r1 + c1] * (v - 1);
                double fu = u * u * u * (u * (u * 6 - 15) + 10), fv = v * v * v * (v * (v * 6 - 15) + 10);
                value[i] += weight * (((a * (1 - fu) + b * fu) * (1 - fv) + (c * (1 - fu) + d * fu) * fv) * 1.45);
            }
            total += weight;
            double kx = .173 * scale, ky = .317 * scale;
            for (int i = 0; i < m; i++) {
                double X = x[i], Y = y[i];
                x[i] = .8 * X - .6 * Y + kx;
                y[i] = .6 * X + .8 * Y - ky;
            }
            scale *= .5;
            weight *= .52;
        }
        for (int i = 0; i < m; i++) out[s + i] = value[i] / total;
    }
}

/* terrain.gaussian: rows r0..r1 of the blur down (0) and across (1), the edge repeated, summed in the weights' order.
 * buf: w + 2 * radius doubles of the caller's. */
API void blur_down(const double *restrict a, double *restrict out, int64_t h, int64_t w, const double *weights,
                   int32_t radius, int64_t r0, int64_t r1)
{
    for (int64_t r = r0; r < r1; r++) {
        double *o = out + r * w;
        for (int64_t c = 0; c < w; c++) o[c] = 0;
        for (int i = 0; i <= 2 * radius; i++) {
            int64_t q = r + i - radius;
            const double *p = a + (q < 0 ? 0 : q >= h ? h - 1 : q) * w;
            double g = weights[i];
            for (int64_t c = 0; c < w; c++) o[c] += p[c] * g;
        }
    }
}

API void blur_across(const double *restrict a, double *restrict out, double *restrict buf, int64_t w,
                     const double *weights, int32_t radius, int64_t r0, int64_t r1)
{
    for (int64_t r = r0; r < r1; r++) {
        const double *p = a + r * w;
        double *o = out + r * w;
        for (int64_t c = 0; c < w + 2 * radius; c++) {
            int64_t q = c - radius;
            buf[c] = p[q < 0 ? 0 : q >= w ? w - 1 : q];
        }
        for (int64_t c = 0; c < w; c++) o[c] = 0;
        for (int i = 0; i <= 2 * radius; i++) {
            const double *b = buf + i;
            double g = weights[i];
            for (int64_t c = 0; c < w; c++) o[c] += b[c] * g;
        }
    }
}

/* mapkit.relief.distance_to: d is 0 on the mask and h + w elsewhere when it comes in. */
API void distance_to(double *restrict d, int64_t h, int64_t w, double diagonal)
{
    for (int64_t r = 0; r < h; r++) {
        double *q = d + r * w;
        if (r) {
            const double *p = q - w;
            for (int64_t c = 0; c < w; c++) { double t = p[c] + 1; if (t < q[c]) q[c] = t; }
            for (int64_t c = 1; c < w; c++) { double t = p[c - 1] + diagonal; if (t < q[c]) q[c] = t; }
            for (int64_t c = 0; c < w - 1; c++) { double t = p[c + 1] + diagonal; if (t < q[c]) q[c] = t; }
        }
        double least = q[0] - 0;
        for (int64_t c = 0; c < w; c++) { double t = q[c] - (double)c; if (t < least) least = t; q[c] = least + (double)c; }
    }
    for (int64_t r = h - 1; r >= 0; r--) {
        double *q = d + r * w;
        if (r < h - 1) {
            const double *p = q + w;
            for (int64_t c = 0; c < w; c++) { double t = p[c] + 1; if (t < q[c]) q[c] = t; }
            for (int64_t c = 1; c < w; c++) { double t = p[c - 1] + diagonal; if (t < q[c]) q[c] = t; }
            for (int64_t c = 0; c < w - 1; c++) { double t = p[c + 1] + diagonal; if (t < q[c]) q[c] = t; }
        }
        double least = q[w - 1] + (double)(w - 1);
        for (int64_t c = w - 1; c >= 0; c--) { double t = q[c] + (double)c; if (t < least) least = t; q[c] = least - (double)c; }
    }
}

/* mapkit.earth.thermal_erosion on z in place. delta: h * w doubles of the caller's, row: w + 1. limits: how steep a step
 * may be along (0,1), (1,0), (1,1) and (1,-1). */
API void thermal_erosion(double *restrict z, double *restrict delta, double *restrict row, int64_t h, int64_t w,
                         int32_t iterations, const double *limits)
{
    static const int DY[4] = {0, 1, 1, 1}, DX[4] = {1, 0, 1, -1};
    for (int it = 0; it < iterations; it++) {
        for (int64_t i = 0; i < h * w; i++) delta[i] = 0;
        for (int k = 0; k < 4; k++) {
            int dy = DY[k], dx = DX[k];
            int64_t c0 = dx < 0 ? 1 : 0, c1 = dx > 0 ? w - 1 : w, n = c1 - c0;
            double limit = limits[k];
            /* A cell gives first (as the upper of its pair) and takes after, as the whole-array version does: going up
             * the rows, a row has given before the row above it gives to it. */
            for (int64_t r = h - 1 - dy; r >= 0; r--) {
                const double *a = z + r * w + c0, *b = z + (r + dy) * w + c0 + dx;
                double *da = delta + r * w + c0, *db = delta + (r + dy) * w + c0 + dx;
                for (int64_t c = 0; c < n; c++) {
                    double d = a[c] - b[c], over = fabs(d) - limit;
                    row[c] = (double)((d > 0) - (d < 0)) * (over > 0 ? over : 0) * .09;
                }
                for (int64_t c = 0; c < n; c++) da[c] -= row[c];
                for (int64_t c = 0; c < n; c++) db[c] += row[c];
            }
        }
        for (int64_t i = 0; i < h * w; i++) z[i] += delta[i];
    }
}
