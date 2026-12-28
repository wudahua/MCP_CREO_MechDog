// Offline unit test for native/spatial_curve_math.h (BUG-399).
// Zero Creo Toolkit dependencies.
#include "spatial_curve_math.h"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <stdexcept>
#include <vector>

using namespace mechdog::spatial_curve_math;

static constexpr double kPi = 3.14159265358979323846;

static std::vector<Point3> make_circle_points(int count, double radius, bool repeat_start) {
    std::vector<Point3> pts;
    pts.reserve(static_cast<std::size_t>(count + (repeat_start ? 1 : 0)));
    for (int i = 0; i < count; ++i) {
        const double ang = (2.0 * kPi * static_cast<double>(i)) / static_cast<double>(count);
        pts.push_back({radius * std::cos(ang), radius * std::sin(ang), 0.0});
    }
    if (repeat_start)
        pts.push_back(pts.front());
    return pts;
}

static void assert_interpolation(const ClampedCubicBspline &bs, const std::vector<Point3> &pts,
                                 double tol) {
    assert(bs.params.size() == pts.size());
    for (std::size_t i = 0; i < pts.size(); ++i) {
        const Point3 eval = eval_bspline(bs, bs.params[i]);
        const double err = dist3(eval, pts[i]);
        assert(err < tol);
    }
}

int main() {
    // 1. 40 unique points on R25 circle, closed=true.
    {
        const auto raw = make_circle_points(40, 25.0, false);
        const auto norm = normalize_spatial_curve_points(raw, true);
        assert(!norm.input_repeated_start);
        assert(norm.unique_count == 40);
        assert(norm.points.size() == 41);
        assert(dist3(norm.points.front(), norm.points.back()) == 0.0);

        const auto bs = fit_clamped_cubic_bspline(norm.points, true);
        assert(!bs.is_line && bs.degree == 3);
        assert(bs.knots.size() == bs.control_pts.size() + 4);
        assert(bs.knots.size() == 40 + 7);
        assert(bs.control_pts.size() == 40 + 3);
        assert_interpolation(bs, norm.points, 1e-11);

        // Verify simple interior knots (strictly increasing).
        for (std::size_t i = 3; i + 1 < bs.knots.size() - 3; ++i)
            assert(bs.knots[i] < bs.knots[i + 1]);

        const Point3 p0 = eval_bspline(bs, 0.0);
        const Point3 p1 = eval_bspline(bs, 1.0);
        assert(dist3(p0, p1) < 1e-12);

        const Point3 t0 = normalize3(eval_bspline_deriv(bs, 0.0));
        const Point3 t1 = normalize3(eval_bspline_deriv(bs, 1.0));
        assert(dot3(t0, t1) > 0.999999999);

        const double len = estimate_arc_length(bs, 16);
        assert(std::abs(len - 2.0 * kPi * 25.0) < 0.01);

        // 2. 41 points (repeated start) must normalize identically to 40 unique points.
        const auto raw41 = make_circle_points(40, 25.0, true);
        const auto norm41 = normalize_spatial_curve_points(raw41, true);
        assert(norm41.input_repeated_start);
        assert(norm41.unique_count == 40);
        assert(norm41.points.size() == 41);
        const auto bs41 = fit_clamped_cubic_bspline(norm41.points, true);
        assert(bs41.control_pts.size() == bs.control_pts.size());
        for (std::size_t i = 0; i < bs.control_pts.size(); ++i)
            assert(dist3(bs41.control_pts[i], bs.control_pts[i]) < 1e-12);
        assert(std::abs(estimate_arc_length(bs41, 16) - len) < 1e-12);
    }

    // 3. Minimal closed triangle (N=3).
    {
        const std::vector<Point3> tri = {{0.0, 0.0, 0.0}, {10.0, 0.0, 0.0}, {5.0, 8.0, 2.0}};
        const auto norm = normalize_spatial_curve_points(tri, true);
        const auto bs = fit_clamped_cubic_bspline(norm.points, true);
        assert_interpolation(bs, norm.points, 1e-11);
        const Point3 t0 = normalize3(eval_bspline_deriv(bs, 0.0));
        const Point3 t1 = normalize3(eval_bspline_deriv(bs, 1.0));
        assert(dot3(t0, t1) > 0.999999999);
    }

    // 4. Open 3D spline (5 pts) and 3-pt open curve (m=1) and 2-pt line.
    {
        const std::vector<Point3> pts5 = {{0.0, 0.0, 0.0},
                                          {10.0, 5.0, 2.0},
                                          {20.0, 0.0, 8.0},
                                          {30.0, -5.0, 4.0},
                                          {40.0, 2.0, 0.0}};
        const auto norm5 = normalize_spatial_curve_points(pts5, false);
        const auto bs5 = fit_clamped_cubic_bspline(norm5.points, false);
        assert_interpolation(bs5, norm5.points, 1e-11);

        const std::vector<Point3> pts3 = {{0.0, 0.0, 0.0}, {5.0, 10.0, 2.0}, {12.0, 0.0, 5.0}};
        const auto norm3 = normalize_spatial_curve_points(pts3, false);
        const auto bs3 = fit_clamped_cubic_bspline(norm3.points, false);
        assert_interpolation(bs3, norm3.points, 1e-11);

        const std::vector<Point3> pts2 = {{1.0, 2.0, 3.0}, {4.0, 6.0, 3.0}};
        const auto norm2 = normalize_spatial_curve_points(pts2, false);
        const auto bs2 = fit_clamped_cubic_bspline(norm2.points, false);
        assert(bs2.is_line);
        assert(std::abs(estimate_arc_length(bs2, 1) - 5.0) < 1e-12);
    }

    // 5. Rejects invalid inputs: closed with <3 unique points, zero-length span.
    {
        bool threw = false;
        try {
            (void)normalize_spatial_curve_points({{0.0, 0.0, 0.0}, {1.0, 0.0, 0.0}}, true);
        } catch (const std::invalid_argument &) {
            threw = true;
        }
        assert(threw);

        threw = false;
        try {
            (void)normalize_spatial_curve_points(
                {{0.0, 0.0, 0.0}, {1.0, 0.0, 0.0}, {0.0, 0.0, 0.0}}, true);
        } catch (const std::invalid_argument &) {
            threw = true;
        }
        assert(threw);

        threw = false;
        try {
            (void)normalize_spatial_curve_points({{1.0, 1.0, 1.0}, {1.0, 1.0, 1.0}}, false);
        } catch (const std::invalid_argument &) {
            threw = true;
        }
        assert(threw);
    }

    // 6. Consecutive duplicates are collapsed cleanly.
    {
        const std::vector<Point3> dup = {
            {0.0, 0.0, 0.0}, {0.0, 0.0, 0.0}, {10.0, 0.0, 0.0}, {10.0, 10.0, 0.0}};
        const auto norm = normalize_spatial_curve_points(dup, true);
        assert(norm.unique_count == 3);
        const auto bs = fit_clamped_cubic_bspline(norm.points, true);
        assert_interpolation(bs, norm.points, 1e-11);
    }

    std::puts("SPATIAL_CURVE_MATH_OK cases=6");
    return 0;
}
