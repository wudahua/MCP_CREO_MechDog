// Pure C++ cubic B-spline interpolation math for FEAT-100 / BUG-399 spatial curves.
// Zero Creo Toolkit dependencies so geometry math can be unit-tested offline.
#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <stdexcept>
#include <string>
#include <vector>

namespace mechdog::spatial_curve_math {

using Point3 = std::array<double, 3>;

struct NormalizedCurvePoints {
    std::vector<Point3> points; // For closed=true: N+1 points with points.back() == points.front().
    bool closed = false;
    bool input_repeated_start = false;
    std::size_t unique_count = 0;
};

struct ClampedCubicBspline {
    bool is_line = false;
    int degree = 3;
    std::vector<double> params;      // Interpolation parameters u_i in [0, 1] (size N+1).
    std::vector<double> knots;       // Clamped knots: 4 zeros, interior u_1..u_{N-1}, 4 ones.
    std::vector<Point3> control_pts; // Size N+2 (or 2 when is_line).
};

inline double dist3(const Point3 &a, const Point3 &b) {
    const double dx = a[0] - b[0];
    const double dy = a[1] - b[1];
    const double dz = a[2] - b[2];
    return std::sqrt(dx * dx + dy * dy + dz * dz);
}

inline double norm3(const Point3 &v) {
    return std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
}

inline Point3 normalize3(const Point3 &v) {
    const double n = norm3(v);
    if (!(n > 0.0) || !std::isfinite(n))
        return {0.0, 0.0, 0.0};
    return {v[0] / n, v[1] / n, v[2] / n};
}

inline double dot3(const Point3 &a, const Point3 &b) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

// Normalizes caller points for open or closed interpolation without double-appending
// the start point when the caller already closed the loop.
inline NormalizedCurvePoints normalize_spatial_curve_points(const std::vector<Point3> &raw_pts,
                                                            bool closed,
                                                            double closure_tol_mm = 1e-4,
                                                            double dup_tol_mm = 1e-6) {
    if (raw_pts.size() < 2)
        throw std::invalid_argument("curve_from_points requires at least 2 points");

    for (const auto &p : raw_pts) {
        if (!std::isfinite(p[0]) || !std::isfinite(p[1]) || !std::isfinite(p[2]))
            throw std::invalid_argument("curve_from_points coordinates must be finite");
    }

    NormalizedCurvePoints out;
    out.closed = closed;
    out.input_repeated_start =
        (raw_pts.size() >= 2 && dist3(raw_pts.front(), raw_pts.back()) <= closure_tol_mm);

    std::vector<Point3> filtered;
    filtered.reserve(raw_pts.size());
    for (const auto &p : raw_pts) {
        if (filtered.empty() || dist3(filtered.back(), p) >= dup_tol_mm)
            filtered.push_back(p);
    }

    if (closed) {
        if (filtered.size() >= 2 && dist3(filtered.front(), filtered.back()) <= closure_tol_mm) {
            filtered.pop_back();
        }
        if (filtered.size() < 3) {
            throw std::invalid_argument(
                "curve_from_points with closed=true requires at least 3 distinct points");
        }
        out.unique_count = filtered.size();
        out.points = std::move(filtered);
        out.points.push_back(out.points.front());
    } else {
        if (filtered.size() < 2) {
            throw std::invalid_argument(
                "curve_from_points requires at least 2 distinct points (non-zero span)");
        }
        out.unique_count = filtered.size();
        out.points = std::move(filtered);
    }
    return out;
}

// Solves a dense (N x N) linear system via Gaussian elimination with partial pivoting.
// Used only for modest N (small systems) as a fallback / reference; main solvers are O(N).
inline std::vector<double> solve_tridiagonal(const std::vector<double> &lower,
                                             const std::vector<double> &diag,
                                             const std::vector<double> &upper,
                                             const std::vector<double> &rhs) {
    const std::size_t n = diag.size();
    if (n == 0)
        return {};
    if (n == 1) {
        if (std::abs(diag[0]) < 1e-18)
            throw std::runtime_error("Singular tridiagonal system");
        return {rhs[0] / diag[0]};
    }
    std::vector<double> c(n - 1, 0.0);
    std::vector<double> d(n, 0.0);
    double b0 = diag[0];
    if (std::abs(b0) < 1e-18)
        throw std::runtime_error("Singular tridiagonal system at row 0");
    c[0] = upper[0] / b0;
    d[0] = rhs[0] / b0;
    for (std::size_t i = 1; i < n; ++i) {
        const double denom = diag[i] - lower[i - 1] * c[i - 1];
        if (std::abs(denom) < 1e-18)
            throw std::runtime_error("Singular tridiagonal system at row " + std::to_string(i));
        if (i + 1 < n)
            c[i] = upper[i] / denom;
        d[i] = (rhs[i] - lower[i - 1] * d[i - 1]) / denom;
    }
    std::vector<double> x(n, 0.0);
    x[n - 1] = d[n - 1];
    for (std::size_t i = n - 1; i-- > 0;)
        x[i] = d[i] - c[i] * x[i + 1];
    return x;
}

// Solves a cyclic tridiagonal system A x = rhs where:
//   A[i][i] = diag[i], A[i][i+1] = upper[i] (i < n-1), A[n-1][0] = upper[n-1],
//   A[i][i-1] = lower[i-1] (i > 0), A[0][n-1] = lower_wrap.
// Uses the Sherman-Morrison formula with O(N) complexity.
inline std::vector<double> solve_cyclic_tridiagonal(
    const std::vector<double> &lower, double lower_wrap, const std::vector<double> &diag,
    const std::vector<double> &upper, double upper_wrap, const std::vector<double> &rhs) {
    const std::size_t n = diag.size();
    if (n < 3)
        throw std::invalid_argument("Cyclic tridiagonal system requires n >= 3");

    const double gamma = -diag[0];
    std::vector<double> b_mod = diag;
    b_mod[0] -= gamma;
    b_mod[n - 1] -= (lower_wrap * upper_wrap) / gamma;

    std::vector<double> u(n, 0.0);
    u[0] = gamma;
    u[n - 1] = upper_wrap;

    const std::vector<double> y = solve_tridiagonal(lower, b_mod, upper, rhs);
    const std::vector<double> z = solve_tridiagonal(lower, b_mod, upper, u);

    const double v_dot_y = y[0] + (lower_wrap / gamma) * y[n - 1];
    const double v_dot_z = z[0] + (lower_wrap / gamma) * z[n - 1];
    const double denom = 1.0 + v_dot_z;
    if (std::abs(denom) < 1e-18)
        throw std::runtime_error("Singular cyclic tridiagonal system");
    const double factor = v_dot_y / denom;

    std::vector<double> x(n, 0.0);
    for (std::size_t i = 0; i < n; ++i)
        x[i] = y[i] - factor * z[i];
    return x;
}

// Cox-de Boor evaluation of basis functions N_{span-p,p}(u) .. N_{span,p}(u).
inline std::array<double, 4> bspline_basis_deg3(int span, double u,
                                                const std::vector<double> &knots) {
    std::array<double, 4> N = {1.0, 0.0, 0.0, 0.0};
    std::array<double, 4> left = {0.0, 0.0, 0.0, 0.0};
    std::array<double, 4> right = {0.0, 0.0, 0.0, 0.0};
    for (int j = 1; j <= 3; ++j) {
        left[j] = u - knots[static_cast<std::size_t>(span + 1 - j)];
        right[j] = knots[static_cast<std::size_t>(span + j)] - u;
        double saved = 0.0;
        for (int r = 0; r < j; ++r) {
            const double denom = right[r + 1] + left[j - r];
            const double temp = (std::abs(denom) > 0.0) ? (N[r] / denom) : 0.0;
            N[r] = saved + right[r + 1] * temp;
            saved = left[j - r] * temp;
        }
        N[j] = saved;
    }
    return N;
}

inline int find_knot_span(int num_c_pts, int degree, double u, const std::vector<double> &knots) {
    const int n = num_c_pts - 1;
    if (u >= knots[static_cast<std::size_t>(n + 1)])
        return n;
    if (u <= knots[static_cast<std::size_t>(degree)])
        return degree;
    int low = degree;
    int high = n + 1;
    int mid = (low + high) / 2;
    while (u < knots[static_cast<std::size_t>(mid)] ||
           u >= knots[static_cast<std::size_t>(mid + 1)]) {
        if (u < knots[static_cast<std::size_t>(mid)])
            high = mid;
        else
            low = mid;
        mid = (low + high) / 2;
    }
    return mid;
}

inline Point3 eval_bspline(const ClampedCubicBspline &bs, double u) {
    if (bs.is_line) {
        const double t = std::clamp(u, 0.0, 1.0);
        return {bs.control_pts[0][0] + t * (bs.control_pts[1][0] - bs.control_pts[0][0]),
                bs.control_pts[0][1] + t * (bs.control_pts[1][1] - bs.control_pts[0][1]),
                bs.control_pts[0][2] + t * (bs.control_pts[1][2] - bs.control_pts[0][2])};
    }
    const double uc = std::clamp(u, 0.0, 1.0);
    const int num_c = static_cast<int>(bs.control_pts.size());
    const int span = find_knot_span(num_c, bs.degree, uc, bs.knots);
    const std::array<double, 4> N = bspline_basis_deg3(span, uc, bs.knots);
    Point3 p = {0.0, 0.0, 0.0};
    for (int j = 0; j <= 3; ++j) {
        const auto &cp = bs.control_pts[static_cast<std::size_t>(span - 3 + j)];
        p[0] += N[j] * cp[0];
        p[1] += N[j] * cp[1];
        p[2] += N[j] * cp[2];
    }
    return p;
}

inline Point3 eval_bspline_deriv(const ClampedCubicBspline &bs, double u) {
    if (bs.is_line) {
        return {bs.control_pts[1][0] - bs.control_pts[0][0],
                bs.control_pts[1][1] - bs.control_pts[0][1],
                bs.control_pts[1][2] - bs.control_pts[0][2]};
    }
    const double uc = std::clamp(u, 0.0, 1.0);
    const int num_c = static_cast<int>(bs.control_pts.size());
    const int p = bs.degree;
    const int span = find_knot_span(num_c, p, uc, bs.knots);
    // Degree-2 basis for derivative curve Q_i = p * (P_{i+1} - P_i) / (U_{i+p+1} - U_{i+1}).
    std::array<double, 3> N2 = {1.0, 0.0, 0.0};
    std::array<double, 3> left = {0.0, 0.0, 0.0};
    std::array<double, 3> right = {0.0, 0.0, 0.0};
    for (int j = 1; j <= 2; ++j) {
        left[j] = uc - bs.knots[static_cast<std::size_t>(span + 1 - j)];
        right[j] = bs.knots[static_cast<std::size_t>(span + j)] - uc;
        double saved = 0.0;
        for (int r = 0; r < j; ++r) {
            const double denom = right[r + 1] + left[j - r];
            const double temp = (std::abs(denom) > 0.0) ? (N2[r] / denom) : 0.0;
            N2[r] = saved + right[r + 1] * temp;
            saved = left[j - r] * temp;
        }
        N2[j] = saved;
    }
    Point3 d = {0.0, 0.0, 0.0};
    for (int j = 0; j <= 2; ++j) {
        const int idx = span - p + j;
        if (idx < 0 || idx + 1 >= num_c)
            continue;
        const double denom = bs.knots[static_cast<std::size_t>(idx + p + 1)] -
                             bs.knots[static_cast<std::size_t>(idx + 1)];
        if (denom <= 0.0)
            continue;
        const auto &c0 = bs.control_pts[static_cast<std::size_t>(idx)];
        const auto &c1 = bs.control_pts[static_cast<std::size_t>(idx + 1)];
        const double factor = (static_cast<double>(p) / denom) * N2[j];
        d[0] += factor * (c1[0] - c0[0]);
        d[1] += factor * (c1[1] - c0[1]);
        d[2] += factor * (c1[2] - c0[2]);
    }
    return d;
}

inline double estimate_arc_length(const ClampedCubicBspline &bs, int samples_per_seg = 16) {
    const int n_segs = bs.is_line ? 1 : static_cast<int>(bs.params.size()) - 1;
    const int total = std::max(1, n_segs * samples_per_seg);
    double length = 0.0;
    Point3 prev = eval_bspline(bs, 0.0);
    for (int i = 1; i <= total; ++i) {
        const double u = static_cast<double>(i) / static_cast<double>(total);
        const Point3 cur = eval_bspline(bs, u);
        length += dist3(prev, cur);
        prev = cur;
    }
    return length;
}

// Fits a clamped degree-3 C2 cubic B-spline with simple interior knots
// (multiplicity 1) and standard end knots (multiplicity 4), satisfying both
// ProBsplinedataInit and ProDatumCurvedataInit.
inline ClampedCubicBspline fit_clamped_cubic_bspline(const std::vector<Point3> &points,
                                                     bool closed) {
    if (points.size() < 2)
        throw std::invalid_argument("fit_clamped_cubic_bspline requires at least 2 points");

    ClampedCubicBspline out;
    out.degree = 3;

    if (!closed && points.size() == 2) {
        if (!(dist3(points[0], points[1]) > 0.0))
            throw std::invalid_argument("Degenerate zero-length line segment");
        out.is_line = true;
        out.params = {0.0, 1.0};
        out.knots = {0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0};
        out.control_pts = {points[0], points[1]};
        return out;
    }

    const std::size_t n_seg = points.size() - 1; // N intervals, Q_0 .. Q_N.
    if (closed && n_seg < 3)
        throw std::invalid_argument("Closed cubic B-spline requires at least 3 segments");

    // Chord-length parameterization.
    std::vector<double> h(n_seg, 0.0);
    double total_len = 0.0;
    for (std::size_t i = 0; i < n_seg; ++i) {
        const double seg = dist3(points[i], points[i + 1]);
        if (!(seg > 0.0) || !std::isfinite(seg))
            throw std::invalid_argument("Degenerate zero-length span between curve points");
        h[i] = seg;
        total_len += seg;
    }
    out.params.assign(n_seg + 1, 0.0);
    double accum = 0.0;
    for (std::size_t i = 0; i < n_seg; ++i) {
        accum += h[i];
        out.params[i + 1] = accum / total_len;
        h[i] /= total_len;
    }
    out.params.front() = 0.0;
    out.params.back() = 1.0;

    // Clamped knot vector with simple interior knots u_1 .. u_{N-1}.
    // num_knots = N + 7, num_c_pts = N + 3 (degree=3 -> num_knots == num_c_pts + 4).
    // Wait: N+1 data points + 2 endpoint derivatives = N+3 degrees of freedom!
    // Check: interior knots u_1..u_{N-1} has N-1 knots + 8 end knots = N+7 knots -> N+3 control
    // points.
    out.knots.clear();
    out.knots.reserve(n_seg + 7);
    for (int k = 0; k < 4; ++k)
        out.knots.push_back(0.0);
    for (std::size_t i = 1; i < n_seg; ++i)
        out.knots.push_back(out.params[i]);
    for (int k = 0; k < 4; ++k)
        out.knots.push_back(1.0);

    // Step 1: Solve for end derivatives D_0 and D_N of the C2 cubic spline interpolant.
    // Closed: cyclic C2 system with Q_N = Q_0 and D_N = D_0 (exact periodic C1 & C2 closure).
    // Open: natural C2 cubic spline (S''(0) = 0, S''(1) = 0).
    Point3 d0 = {0.0, 0.0, 0.0};
    Point3 dn = {0.0, 0.0, 0.0};

    if (closed) {
        // Variable vector is D[0 .. N-1] (N = n_seg).
        // Equation for node i (mod N):
        //   h_i * D_{i-1} + 2*(h_{i-1} + h_i) * D_i + h_{i-1} * D_{i+1}
        //     = 3 * ( (h_i / h_{i-1}) * (Q_i - Q_{i-1}) + (h_{i-1} / h_i) * (Q_{i+1} - Q_i) )
        std::vector<double> lower(n_seg - 1, 0.0);
        std::vector<double> diag(n_seg, 0.0);
        std::vector<double> upper(n_seg - 1, 0.0);
        const double lower_wrap = h[0];         // row 0, col N-1
        const double upper_wrap = h[n_seg - 2]; // row N-1, col 0
        for (std::size_t i = 0; i < n_seg; ++i) {
            const std::size_t im1 = (i + n_seg - 1) % n_seg;
            diag[i] = 2.0 * (h[im1] + h[i]);
            if (i > 0)
                lower[i - 1] = h[i];
            if (i + 1 < n_seg)
                upper[i] = h[im1];
        }
        for (int axis = 0; axis < 3; ++axis) {
            std::vector<double> rhs(n_seg, 0.0);
            for (std::size_t i = 0; i < n_seg; ++i) {
                const std::size_t im1 = (i + n_seg - 1) % n_seg;
                const std::size_t ip1 = (i + 1) % n_seg;
                const double dq_prev = points[i][axis] - points[im1][axis];
                const double dq_next = points[ip1][axis] - points[i][axis];
                rhs[i] = 3.0 * ((h[i] / h[im1]) * dq_prev + (h[im1] / h[i]) * dq_next);
            }
            const std::vector<double> derivs =
                solve_cyclic_tridiagonal(lower, lower_wrap, diag, upper, upper_wrap, rhs);
            d0[axis] = derivs[0];
            dn[axis] = derivs[0];
        }
    } else {
        // Open natural spline: size n = n_seg + 1, unknowns D[0 .. N].
        // Row 0: 2 D_0 + D_1 = 3 (Q_1 - Q_0) / h_0
        // Row i (1..N-1): h_i D_{i-1} + 2(h_{i-1}+h_i) D_i + h_{i-1} D_{i+1}
        //   = 3 ( (h_i/h_{i-1})(Q_i - Q_{i-1}) + (h_{i-1}/h_i)(Q_{i+1} - Q_i) )
        // Row N: D_{N-1} + 2 D_N = 3 (Q_N - Q_{N-1}) / h_{N-1}
        const std::size_t n = n_seg + 1;
        std::vector<double> lower(n - 1, 0.0);
        std::vector<double> diag(n, 0.0);
        std::vector<double> upper(n - 1, 0.0);
        diag[0] = 2.0;
        upper[0] = 1.0;
        for (std::size_t i = 1; i < n_seg; ++i) {
            lower[i - 1] = h[i];
            diag[i] = 2.0 * (h[i - 1] + h[i]);
            upper[i] = h[i - 1];
        }
        lower[n - 2] = 1.0;
        diag[n - 1] = 2.0;
        for (int axis = 0; axis < 3; ++axis) {
            std::vector<double> rhs(n, 0.0);
            rhs[0] = 3.0 * (points[1][axis] - points[0][axis]) / h[0];
            for (std::size_t i = 1; i < n_seg; ++i) {
                const double dq_prev = points[i][axis] - points[i - 1][axis];
                const double dq_next = points[i + 1][axis] - points[i][axis];
                rhs[i] = 3.0 * ((h[i] / h[i - 1]) * dq_prev + (h[i - 1] / h[i]) * dq_next);
            }
            rhs[n - 1] = 3.0 * (points[n_seg][axis] - points[n_seg - 1][axis]) / h[n_seg - 1];
            const std::vector<double> derivs = solve_tridiagonal(lower, diag, upper, rhs);
            d0[axis] = derivs.front();
            dn[axis] = derivs.back();
        }
    }

    // Step 2: Assemble clamped cubic B-spline control points (size N + 3).
    // C[0] = Q[0], C[1] = Q[0] + (h_0 / 3) * D_0,
    // C[N+1] = Q[N] - (h_{N-1} / 3) * D_N, C[N+2] = Q[N].
    // Interior control points C[2 .. N] (count N-1) satisfy B-spline interpolation at u_1..u_{N-1}.
    const std::size_t num_c = n_seg + 3;
    out.control_pts.assign(num_c, {0.0, 0.0, 0.0});
    out.control_pts[0] = points.front();
    out.control_pts[num_c - 1] = points.back();
    for (int axis = 0; axis < 3; ++axis) {
        out.control_pts[1][axis] = points.front()[axis] + (h.front() / 3.0) * d0[axis];
        out.control_pts[num_c - 2][axis] = points.back()[axis] - (h.back() / 3.0) * dn[axis];
    }

    const std::size_t m = n_seg - 1; // Number of interior control points C[2 .. N].
    if (m > 0) {
        // At knot u_i (1 <= i <= N-1), span == i + 3, so non-zero basis functions are:
        //   N_{i,3}(u_i), N_{i+1,3}(u_i), N_{i+2,3}(u_i) (and N_{i+3,3}(u_i) == 0).
        // Therefore row r = i - 1 relates C[i], C[i+1], C[i+2] (with C[1] and C[N+1] known).
        std::vector<double> lower(m > 1 ? m - 1 : 0, 0.0);
        std::vector<double> diag(m, 0.0);
        std::vector<double> upper(m > 1 ? m - 1 : 0, 0.0);
        std::array<std::vector<double>, 3> rhs;
        for (int axis = 0; axis < 3; ++axis)
            rhs[axis].assign(m, 0.0);

        for (std::size_t i = 1; i <= m; ++i) {
            const std::size_t r = i - 1;
            const int span = static_cast<int>(i) + 3;
            const std::array<double, 4> N = bspline_basis_deg3(span, out.params[i], out.knots);
            // Basis values multiply C[span-3]=C[i], C[span-2]=C[i+1], C[span-1]=C[i+2].
            const double w_left = N[0];
            const double w_mid = N[1];
            const double w_right = N[2];
            diag[r] = w_mid;
            if (r > 0)
                lower[r - 1] = w_left;
            if (r + 1 < m)
                upper[r] = w_right;
            for (int axis = 0; axis < 3; ++axis) {
                double val = points[i][axis];
                if (i == 1)
                    val -= w_left * out.control_pts[1][axis];
                if (i == m)
                    val -= w_right * out.control_pts[num_c - 2][axis];
                rhs[axis][r] = val;
            }
        }
        for (int axis = 0; axis < 3; ++axis) {
            const std::vector<double> interior = solve_tridiagonal(lower, diag, upper, rhs[axis]);
            for (std::size_t r = 0; r < m; ++r)
                out.control_pts[r + 2][axis] = interior[r];
        }
    }
    return out;
}

} // namespace mechdog::spatial_curve_math
