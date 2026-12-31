// curve_continuity.h — FEAT-278: multi-resolution G0 / curvature evidence from
// sampled curve positions.
//
// Pure C++17, no Toolkit calls. Inputs are polylines in millimetres sampled at
// uniform normalized parameter t in [0, 1] at several resolutions. A smooth G1
// curve's maximum chord-angle jump halves whenever the sample count doubles
// (convergence ratio ~ 2), whereas a true G0 corner keeps a fixed angle jump
// (ratio ~ 1). Deciding G0 from convergence ratios instead of a fixed angle
// threshold avoids misreading the normal discrete step of a smooth arc as a
// kink (2026-12-31 patterned-handle feedback, problem 5).
#ifndef MECHDOG_CURVE_CONTINUITY_H
#define MECHDOG_CURVE_CONTINUITY_H

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <string>
#include <vector>

namespace mechdog_curve_continuity {

using Point3 = std::array<double, 3>;

constexpr double PI = 3.1415926535897932384626433832795;
// G0 verdict thresholds (published in every report so callers see the rule).
constexpr double G0_RATIO_MAX = 1.5;
constexpr double G0_ANGLE_FLOOR_DEG = 1.0;
constexpr double G2_STEP_RATIO_MIN = 1.5;
constexpr double G2_STEP_TO_PEAK_MAX = 0.10;

inline double dot(const Point3 &a, const Point3 &b) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

inline Point3 cross(const Point3 &a, const Point3 &b) {
    return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0]};
}

inline Point3 sub(const Point3 &a, const Point3 &b) {
    return {a[0] - b[0], a[1] - b[1], a[2] - b[2]};
}

inline double norm(const Point3 &a) {
    return std::sqrt(dot(a, a));
}

inline double distance(const Point3 &a, const Point3 &b) {
    return norm(sub(a, b));
}

inline double chord_angle_deg(const Point3 &p0, const Point3 &p1, const Point3 &p2) {
    const Point3 a = sub(p1, p0);
    const Point3 b = sub(p2, p1);
    const double na = norm(a);
    const double nb = norm(b);
    if (na <= 1e-12 || nb <= 1e-12)
        return -1.0;
    const double c = std::clamp(dot(a, b) / (na * nb), -1.0, 1.0);
    return std::acos(c) * (180.0 / PI);
}

// Curvature of the circumcircle through three points in mm (1/mm). Collinear or
// coincident points return 0.0 (infinite radius) rather than a fabricated value.
inline double circumcircle_curvature_per_mm(const Point3 &a, const Point3 &b,
                                           const Point3 &c) {
    const double l1 = distance(a, b);
    const double l2 = distance(b, c);
    const double l3 = distance(a, c);
    if (l1 <= 1e-12 || l2 <= 1e-12 || l3 <= 1e-12)
        return 0.0;
    // 4*area = 2*|cross|, so R = l1*l2*l3 / (2*|cross|) and k = 1/R.
    const double cross_len = norm(cross(sub(b, a), sub(c, a)));
    if (cross_len <= 1e-12)
        return 0.0;
    const double kappa = (2.0 * cross_len) / (l1 * l2 * l3);
    return std::isfinite(kappa) ? kappa : 0.0;
}

struct PolylineSummary {
    std::size_t sample_count = 0;
    double max_tangent_jump_deg = 0.0;
    double peak_curvature_per_mm = 0.0;
    // 0 when curvature is effectively zero everywhere (straight segment).
    double min_curvature_radius_mm = 0.0;
    bool min_curvature_radius_finite = false;
    double max_curvature_step_per_mm = 0.0;
    bool measured = false;
};

inline PolylineSummary summarize_polyline(const std::vector<Point3> &points, bool closed) {
    PolylineSummary out;
    out.sample_count = points.size();
    if (points.size() < 3)
        return out;
    const std::size_t n = points.size();
    out.max_tangent_jump_deg = 0.0;
    for (std::size_t j = 1; j + 1 < n; ++j) {
        const double jump = chord_angle_deg(points[j - 1], points[j], points[j + 1]);
        if (jump >= 0.0)
            out.max_tangent_jump_deg = std::max(out.max_tangent_jump_deg, jump);
    }
    if (closed && n >= 4) {
        const double wrap_jump = chord_angle_deg(points[n - 2], points[0], points[1]);
        if (wrap_jump >= 0.0)
            out.max_tangent_jump_deg = std::max(out.max_tangent_jump_deg, wrap_jump);
    }

    std::vector<double> curvatures;
    for (std::size_t j = 1; j + 1 < n; ++j)
        curvatures.push_back(circumcircle_curvature_per_mm(points[j - 1], points[j],
                                                          points[j + 1]));
    if (!curvatures.empty()) {
        double max_step = 0.0;
        for (std::size_t i = 0; i < curvatures.size(); ++i) {
            out.peak_curvature_per_mm = std::max(out.peak_curvature_per_mm, curvatures[i]);
            if (i > 0)
                max_step = std::max(max_step, std::fabs(curvatures[i] - curvatures[i - 1]));
        }
        out.max_curvature_step_per_mm = max_step;
    }
    out.min_curvature_radius_finite = out.peak_curvature_per_mm > 1e-12;
    out.min_curvature_radius_mm =
        out.min_curvature_radius_finite ? (1.0 / out.peak_curvature_per_mm) : 0.0;
    out.measured = true;
    return out;
}

inline double median_of(std::vector<double> values) {
    if (values.empty())
        return 0.0;
    std::sort(values.begin(), values.end());
    const std::size_t mid = values.size() / 2;
    if (values.size() % 2 != 0)
        return values[mid];
    return 0.5 * (values[mid - 1] + values[mid]);
}

struct ContinuityReportData {
    bool measured = false;
    std::string unavailable_reason;
    std::vector<int> intervals;
    std::vector<PolylineSummary> levels;
    std::vector<double> tangent_jump_ratios;
    double median_tangent_jump_ratio = 0.0;
    bool median_tangent_jump_ratio_available = false;
    std::vector<double> curvature_step_ratios;
    double median_curvature_step_ratio = 0.0;
    bool median_curvature_step_ratio_available = false;
    bool g0_degenerated = false;
    bool g2_consistent = false;
};

inline ContinuityReportData analyse_levels(const std::vector<int> &intervals,
                                           const std::vector<std::vector<Point3>> &samples,
                                           bool closed) {
    ContinuityReportData out;
    out.intervals = intervals;
    if (intervals.size() < 2 || samples.size() != intervals.size()) {
        out.unavailable_reason = "at least two matching sample levels are required";
        return out;
    }
    for (const auto &pts : samples) {
        out.levels.push_back(summarize_polyline(pts, closed));
        if (!out.levels.back().measured) {
            out.unavailable_reason = "a sample level had fewer than 3 points";
            return out;
        }
    }
    // Ratios follow the feedback convention coarser / finer: smooth G1 curves
    // give ~2.0 per doubling, a true G0 corner gives ~1.0.
    for (std::size_t i = 0; i + 1 < out.levels.size(); ++i) {
        const double prev_jump = out.levels[i].max_tangent_jump_deg;
        const double next_jump = out.levels[i + 1].max_tangent_jump_deg;
        if (next_jump > 1e-6 && prev_jump >= next_jump * 1e-3)
            out.tangent_jump_ratios.push_back(prev_jump / next_jump);
        const double prev_step = out.levels[i].max_curvature_step_per_mm;
        const double next_step = out.levels[i + 1].max_curvature_step_per_mm;
        if (next_step > 1e-12 && prev_step > next_step * 1e-3)
            out.curvature_step_ratios.push_back(prev_step / next_step);
    }
    out.median_tangent_jump_ratio_available = !out.tangent_jump_ratios.empty();
    out.median_tangent_jump_ratio = median_of(out.tangent_jump_ratios);
    out.median_curvature_step_ratio_available = !out.curvature_step_ratios.empty();
    out.median_curvature_step_ratio = median_of(out.curvature_step_ratios);

    const PolylineSummary &finest = out.levels.back();
    out.g0_degenerated =
        (out.median_tangent_jump_ratio_available &&
         out.median_tangent_jump_ratio < G0_RATIO_MAX &&
         finest.max_tangent_jump_deg > G0_ANGLE_FLOOR_DEG);
    const double step_to_peak =
        finest.peak_curvature_per_mm > 1e-12
            ? (finest.max_curvature_step_per_mm / finest.peak_curvature_per_mm)
            : 0.0;
    out.g2_consistent = !out.g0_degenerated &&
                        (!out.median_curvature_step_ratio_available
                             ? step_to_peak <= G2_STEP_TO_PEAK_MAX
                             : (out.median_curvature_step_ratio >= G2_STEP_RATIO_MIN ||
                                step_to_peak <= G2_STEP_TO_PEAK_MAX));
    out.measured = true;
    return out;
}

} // namespace mechdog_curve_continuity

#endif
