// loft_craft_precheck.h — FEAT-277: non-blocking craft warnings and hard
// coincident-section checks for multi-section surface_loft.
//
// Pure C++17 on millimetre polylines (no Toolkit calls). All craft thresholds
// produce `warnings` only and never change geometry; the sole hard rejection
// built here is geometric coincidence of adjacent non-point sections (e.g. an
// end-cap generator that clamped s to the end station and emitted four copies
// of the end profile, which drives smooth blends to overshoot/explode).
//
// Thresholds (2026-12-31 patterned-handle feedback, problem 2 & 7):
//   * bend curvature radius vs section radius: R_curv / max_section_radius >= 1
//     (warning when < 1.0; recipe recommends >= 1.3 for margin);
//   * section area drop: warn when A_next / A_prev < 0.80 (>20% drop) or > 1.25
//     (>25% growth, smooth-blend overshoot warning);
//   * radial-harmonic phase step (heuristic, closed fluted profiles only):
//     fraction of one lobe period per station = |arg(C_k_next) - arg(C_k_prev)|
//     wrapped to [-pi, pi] divided by 2*pi; warn when > 0.30 cycles/station.
//     (C_k = mean(r * exp(-i*k*theta)) of theta-resampled radius; shifting the
//     lobe pattern by d_phi shifts arg(C_k) by -k*d_phi, so |k*d_phi| / 2*pi of
//     lobe period is simply |wrap(arg C_k diff)| / 2*pi.)
#ifndef MECHDOG_LOFT_CRAFT_PRECHECK_H
#define MECHDOG_LOFT_CRAFT_PRECHECK_H

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <string>
#include <utility>
#include <vector>

namespace mechdog_loft_craft {

using Point3 = std::array<double, 3>;

constexpr double PI = 3.1415926535897932384626433832795;
constexpr double AREA_DROP_WARN = 0.20;   // area_ratio < 0.80
constexpr double AREA_GROW_WARN = 0.25;   // area_ratio > 1.25
constexpr double PHASE_STEP_WARN = 0.30;  // cycles per lobe period per station
// Hard coincidence tolerance (mm): centroid AND max corresponding point gap.
constexpr double COINCIDENT_CENTROID_MM = 0.02;
constexpr double COINCIDENT_POINT_MM = 0.05;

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

struct SectionInput {
    std::size_t request_index = 0;  // original slot index in `sections`
    int number = 0;                 // 1-based slot number for messages
    std::string label;
    std::vector<Point3> samples;    // uniform parameter samples in mm
    bool closed = false;
    bool measured = false;
    std::string unverified_reason;
};

struct SectionSummary {
    std::size_t request_index = 0;
    int number = 0;
    std::string label;
    bool measured = false;
    bool closed = false;
    double area_mm2 = 0.0;
    bool area_available = false;
    double perimeter_mm = 0.0;
    double max_radius_mm = 0.0;
    Point3 centroid{0.0, 0.0, 0.0};
    Point3 unit_normal{0.0, 0.0, 0.0};
    bool normal_available = false;
};

inline SectionSummary summarize_section(const SectionInput &in) {
    SectionSummary s;
    s.request_index = in.request_index;
    s.number = in.number;
    s.label = in.label;
    s.closed = in.closed;
    s.measured = in.measured && in.samples.size() >= 3;
    if (!s.measured)
        return s;
    const std::size_t n = in.samples.size();
    Point3 mean{0.0, 0.0, 0.0};
    for (const auto &p : in.samples) {
        mean[0] += p[0] / (double)n;
        mean[1] += p[1] / (double)n;
        mean[2] += p[2] / (double)n;
    }
    s.centroid = mean;
    Point3 newell{0.0, 0.0, 0.0};
    double perim = 0.0;
    const std::size_t edge_count = in.closed ? n : (n - 1);
    for (std::size_t i = 0; i < edge_count; ++i) {
        const Point3 &a = in.samples[i];
        const Point3 &b = in.samples[(i + 1) % n];
        perim += distance(a, b);
        newell[0] += a[1] * b[2] - a[2] * b[1];
        newell[1] += a[2] * b[0] - a[0] * b[2];
        newell[2] += a[0] * b[1] - a[1] * b[0];
    }
    s.perimeter_mm = perim;
    s.max_radius_mm = 0.0;
    for (const auto &p : in.samples)
        s.max_radius_mm = std::max(s.max_radius_mm, distance(p, mean));
    const double nlen = norm(newell);
    if (in.closed) {
        s.area_mm2 = 0.5 * nlen;
        s.area_available = s.area_mm2 > 1e-9;
    }
    if (nlen > 1e-12) {
        s.normal_available = true;
        s.unit_normal = {newell[0] / nlen, newell[1] / nlen, newell[2] / nlen};
    }
    return s;
}

struct PairMetric {
    std::size_t index_a = 0;
    std::size_t index_b = 0;
    int number_a = 0;
    int number_b = 0;
    double centroid_distance_mm = 0.0;
    double min_point_distance_mm = 0.0;
    double mean_corresponding_displacement_mm = 0.0;
    double max_corresponding_displacement_mm = 0.0;
    bool area_ratio_available = false;
    double area_ratio = 0.0;
    bool oriented_normal_available = false;
    double oriented_normal_dot = 0.0;
};

inline PairMetric measure_pair(const SectionSummary &a, const SectionSummary &b,
                               const SectionInput &ia, const SectionInput &ib) {
    PairMetric m;
    m.index_a = a.request_index;
    m.index_b = b.request_index;
    m.number_a = a.number;
    m.number_b = b.number;
    m.centroid_distance_mm = distance(a.centroid, b.centroid);
    double min_d = std::numeric_limits<double>::infinity();
    double sum_corr = 0.0;
    double max_corr = 0.0;
    const std::size_t n = std::min(ia.samples.size(), ib.samples.size());
    for (std::size_t i = 0; i < n; ++i) {
        const double d = distance(ia.samples[i], ib.samples[i]);
        sum_corr += d;
        max_corr = std::max(max_corr, d);
    }
    // Min pairwise distance on a coarser sub-grid (<=24 points per side) bounds
    // local touching cost at O(24^2) per adjacent pair.
    const std::size_t stride_a = std::max<std::size_t>(1, ia.samples.size() / 24);
    const std::size_t stride_b = std::max<std::size_t>(1, ib.samples.size() / 24);
    for (std::size_t i = 0; i < ia.samples.size(); i += stride_a)
        for (std::size_t j = 0; j < ib.samples.size(); j += stride_b)
            min_d = std::min(min_d, distance(ia.samples[i], ib.samples[j]));
    m.min_point_distance_mm = std::isfinite(min_d) ? min_d : 0.0;
    m.mean_corresponding_displacement_mm = n ? sum_corr / (double)n : 0.0;
    m.max_corresponding_displacement_mm = max_corr;
    if (a.area_available && b.area_available) {
        m.area_ratio_available = true;
        m.area_ratio = b.area_mm2 / a.area_mm2;
    }
    if (a.normal_available && b.normal_available) {
        m.oriented_normal_available = true;
        m.oriented_normal_dot = dot(a.unit_normal, b.unit_normal);
    }
    return m;
}

// Resample closed radial profile onto uniform angles in [0, 2*pi) and return
// complex Fourier coefficient C_k = (re, im) of r(theta)*exp(-i*k*theta)/M.
inline bool radial_harmonic(const SectionInput &in, const SectionSummary &summary,
                            int harmonic, double &re_out, double &im_out, double &mean_r) {
    re_out = im_out = mean_r = 0.0;
    if (!summary.closed || in.samples.size() < 32)
        return false;
    const Point3 nvec = summary.unit_normal;
    Point3 ref = std::fabs(nvec[0]) < 0.9 ? Point3{1.0, 0.0, 0.0} : Point3{0.0, 1.0, 0.0};
    Point3 u = cross(nvec, ref);
    const double ulen = norm(u);
    if (ulen <= 1e-12)
        return false;
    u = {u[0] / ulen, u[1] / ulen, u[2] / ulen};
    const Point3 v = cross(nvec, u);

    std::vector<std::pair<double, double>> polar;
    polar.reserve(in.samples.size());
    for (const auto &p : in.samples) {
        const Point3 d = sub(p, summary.centroid);
        const double x = dot(d, u);
        const double y = dot(d, v);
        double th = std::atan2(y, x);
        if (th < 0.0)
            th += 2.0 * PI;
        polar.push_back({th, norm(d)});
    }
    std::sort(polar.begin(), polar.end(),
              [](const auto &a, const auto &b) { return a.first < b.first; });
    const int m_count = 256;
    auto sample_r = [&](double theta) {
        while (theta < 0.0)
            theta += 2.0 * PI;
        while (theta >= 2.0 * PI)
            theta -= 2.0 * PI;
        for (std::size_t i = 0; i < polar.size(); ++i) {
            const std::size_t j = (i + 1) % polar.size();
            double t0 = polar[i].first;
            double t1 = polar[j].first;
            if (j == 0)
                t1 += 2.0 * PI;
            double th = theta;
            if (th < t0)
                th += 2.0 * PI;
            if (th <= t1 && t1 > t0) {
                const double w = (th - t0) / (t1 - t0);
                return polar[i].second + w * (polar[j].second - polar[i].second);
            }
        }
        return polar.front().second;
    };
    double re = 0.0, im = 0.0, rsum = 0.0;
    for (int m = 0; m < m_count; ++m) {
        const double th = (2.0 * PI * m) / (double)m_count;
        const double r = sample_r(th);
        rsum += r;
        re += r * std::cos((double)harmonic * th);
        im -= r * std::sin((double)harmonic * th);
    }
    mean_r = rsum / (double)m_count;
    re_out = re / (double)m_count;
    im_out = im / (double)m_count;
    return mean_r > 1e-9;
}

struct CraftReportData {
    bool checked = false;
    std::vector<SectionSummary> sections;
    std::vector<PairMetric> pairs;
    std::vector<std::string> warnings;
    std::vector<std::pair<std::size_t, std::size_t>> coincident_pairs;
    bool coincident_pairs_available = false; // always true once checked (explicit flag)
    double min_centroid_spacing_mm = -1.0;
    double max_area_drop_fraction = 0.0;
    double max_section_radius_mm = 0.0;
    double centerline_min_curvature_radius_mm = 0.0;
    bool centerline_radius_available = false;
    double centerline_radius_to_section_ratio = 0.0;
    bool centerline_ratio_available = false;
    bool guide_radius_measured = false;
    double guide_min_curvature_radius_mm = 0.0;
    double guide_radius_to_section_ratio = 0.0;
    bool guide_ratio_available = false;
    bool phase_check_run = false;
    int dominant_harmonic_order = 0;
    double dominant_harmonic_relative_amplitude = 0.0;
    double max_phase_step_cycles = 0.0;
    bool expected_lateral_area_available = false;
    double expected_lateral_area_mm2 = 0.0;
};

inline CraftReportData analyse(const std::vector<SectionInput> &inputs,
                               bool guide_radius_measured, double guide_min_radius_mm) {
    CraftReportData out;
    out.checked = true;
    out.coincident_pairs_available = true;
    out.guide_radius_measured = guide_radius_measured;
    out.guide_min_curvature_radius_mm = guide_min_radius_mm;

    std::vector<const SectionInput *> curve_inputs;
    std::vector<std::size_t> curve_positions; // index into out.sections
    for (std::size_t pos = 0; pos < inputs.size(); ++pos) {
        out.sections.push_back(summarize_section(inputs[pos]));
        const SectionSummary &s = out.sections.back();
        if (s.measured) {
            curve_inputs.push_back(&inputs[pos]);
            curve_positions.push_back(pos);
            out.max_section_radius_mm = std::max(out.max_section_radius_mm, s.max_radius_mm);
        }
    }

    for (std::size_t i = 0; i + 1 < curve_inputs.size(); ++i) {
        const auto *ia = curve_inputs[i];
        const auto *ib = curve_inputs[i + 1];
        // Only compare sections that are adjacent in the ORIGINAL section list;
        // a convergence point between two sections is not a zero-gap pair.
        if (ib->request_index != ia->request_index + 1)
            continue;
        const SectionSummary &a = out.sections[curve_positions[i]];
        const SectionSummary &b = out.sections[curve_positions[i + 1]];
        PairMetric m = measure_pair(a, b, *ia, *ib);
        out.pairs.push_back(m);
        if (out.min_centroid_spacing_mm < 0.0)
            out.min_centroid_spacing_mm = m.centroid_distance_mm;
        else
            out.min_centroid_spacing_mm =
                std::min(out.min_centroid_spacing_mm, m.centroid_distance_mm);

        if (m.centroid_distance_mm < COINCIDENT_CENTROID_MM &&
            m.max_corresponding_displacement_mm < COINCIDENT_POINT_MM) {
            out.coincident_pairs.push_back({m.index_a, m.index_b});
            out.warnings.push_back(
                "adjacent sections at slot " + std::to_string(m.number_a) + " and " +
                std::to_string(m.number_b) +
                " coincide geometrically (centroid gap " +
                std::to_string(m.centroid_distance_mm) + " mm, max point gap " +
                std::to_string(m.max_corresponding_displacement_mm) +
                " mm); extrapolate end-cap stations along the end tangent instead of "
                "clamping s to the end");
        }
        if (m.area_ratio_available && a.area_available && a.area_mm2 > 0.0) {
            const double drop = 1.0 - m.area_ratio;
            if (drop > 0.0)
                out.max_area_drop_fraction = std::max(out.max_area_drop_fraction, drop);
            if (m.area_ratio < 1.0 - AREA_DROP_WARN) {
                out.warnings.push_back(
                    "section area drops by " + std::to_string(100.0 * drop) +
                    "% from slot " + std::to_string(m.number_a) + " to " +
                    std::to_string(m.number_b) + " (area_ratio=" +
                    std::to_string(m.area_ratio) +
                    " < 0.80); check radial harmonic amplitudes and self-folding profiles");
            } else if (m.area_ratio > 1.0 + AREA_GROW_WARN) {
                out.warnings.push_back(
                    "section area grows by " +
                    std::to_string(100.0 * (m.area_ratio - 1.0)) + "% from slot " +
                    std::to_string(m.number_a) + " to " + std::to_string(m.number_b) +
                    " (area_ratio=" + std::to_string(m.area_ratio) +
                    " > 1.25); watch for smooth-loft end overshoot");
            }
        }
        if (m.oriented_normal_available && m.oriented_normal_dot < -0.5) {
            out.warnings.push_back(
                "oriented section normals oppose between slots " +
                std::to_string(m.number_a) + " and " + std::to_string(m.number_b) +
                " (dot=" + std::to_string(m.oriented_normal_dot) +
                "); verify curve start/direction alignment (a reversed parameter direction "
                "also flips the oriented Newell normal)");
        }
    }

    // Bend curvature radius vs largest section radius, measured on the section
    // centroid path (the loft centreline) from consecutive non-point triples.
    {
        double min_r = std::numeric_limits<double>::infinity();
        int triples = 0;
        for (std::size_t i = 0; i + 2 < inputs.size(); ++i) {
            // Require three consecutive non-point slots in the original order.
            const SectionSummary &a = out.sections[i];
            const SectionSummary &b = out.sections[i + 1];
            const SectionSummary &c = out.sections[i + 2];
            if (!a.measured || !b.measured || !c.measured)
                continue;
            const Point3 ab = sub(b.centroid, a.centroid);
            const Point3 bc = sub(c.centroid, b.centroid);
            const double l1 = norm(ab), l2 = norm(bc), l3 = distance(a.centroid, c.centroid);
            const double cross_len = norm(cross(sub(b.centroid, a.centroid),
                                                sub(c.centroid, a.centroid)));
            if (l1 <= 1e-6 || l2 <= 1e-6 || cross_len <= 1e-6)
                continue; // collinear -> locally infinite bend radius
            const double r_mm = (l1 * l2 * l3) / (2.0 * cross_len);
            if (r_mm > 0.0 && std::isfinite(r_mm)) {
                min_r = std::min(min_r, r_mm);
                ++triples;
            }
        }
        if (triples > 0 && std::isfinite(min_r)) {
            out.centerline_radius_available = true;
            out.centerline_min_curvature_radius_mm = min_r;
            if (out.max_section_radius_mm > 0.0) {
                out.centerline_ratio_available = true;
                out.centerline_radius_to_section_ratio =
                    min_r / out.max_section_radius_mm;
                if (out.centerline_radius_to_section_ratio < 1.0) {
                    out.warnings.push_back(
                        "loft section-centreline minimum curvature radius " +
                        std::to_string(min_r) +
                        " mm is smaller than the largest section radius " +
                        std::to_string(out.max_section_radius_mm) +
                        " mm (R_curv/max_section_radius=" +
                        std::to_string(out.centerline_radius_to_section_ratio) +
                        " < 1.0); inner-bend foldover is likely — increase bend radius");
                }
            }
        }
    }

    // Bend curvature radius vs largest section radius (guide curves, reference).
    if (guide_radius_measured && guide_min_radius_mm > 0.0 && out.max_section_radius_mm > 0.0) {
        out.guide_ratio_available = true;
        out.guide_radius_to_section_ratio = guide_min_radius_mm / out.max_section_radius_mm;
        if (out.guide_radius_to_section_ratio < 1.0) {
            out.warnings.push_back(
                "guide/spine minimum curvature radius " +
                std::to_string(guide_min_radius_mm) +
                " mm is smaller than the largest section radius " +
                std::to_string(out.max_section_radius_mm) +
                " mm (R_curv/max_section_radius=" +
                std::to_string(out.guide_radius_to_section_ratio) +
                " < 1.0); inner-bend foldover is likely — increase bend radius");
        }
    }

    // Dominant lobe harmonic & phase-step heuristic (closed fluted sections).
    const std::size_t first_curve_count =
        curve_inputs.size() >= 6 ? curve_inputs.size() : 0;
    if (first_curve_count >= 6) {
        // Measure dominant harmonic on the middle section (least end-cap taper).
        const auto &mid_in = *curve_inputs[curve_inputs.size() / 2];
        const SectionSummary &mid_s =
            out.sections[curve_positions[curve_positions.size() / 2]];
        int best_k = 0;
        double best_rel = 0.0;
        for (int k = 3; k <= 24; ++k) {
            double re = 0.0, im = 0.0, mean_r = 0.0;
            if (!radial_harmonic(mid_in, mid_s, k, re, im, mean_r))
                continue;
            const double rel = std::sqrt(re * re + im * im) / mean_r;
            if (rel > best_rel) {
                best_rel = rel;
                best_k = k;
            }
        }
        if (best_k >= 3 && best_rel >= 0.01) {
            out.phase_check_run = true;
            out.dominant_harmonic_order = best_k;
            out.dominant_harmonic_relative_amplitude = best_rel;
            std::vector<double> phases;
            for (std::size_t c = 0; c < curve_inputs.size(); ++c) {
                const auto *in_ptr = curve_inputs[c];
                const SectionSummary &s = out.sections[curve_positions[c]];
                double re = 0.0, im = 0.0, mean_r = 0.0;
                if (!radial_harmonic(*in_ptr, s, best_k, re, im, mean_r)) {
                    phases.clear();
                    break;
                }
                phases.push_back(std::atan2(im, re));
            }
            for (std::size_t i = 0; i + 1 < phases.size(); ++i) {
                double d = phases[i + 1] - phases[i];
                while (d > PI)
                    d -= 2.0 * PI;
                while (d < -PI)
                    d += 2.0 * PI;
                const double cycles = std::fabs(d) / (2.0 * PI);
                out.max_phase_step_cycles = std::max(out.max_phase_step_cycles, cycles);
            }
            if (out.max_phase_step_cycles > PHASE_STEP_WARN) {
                out.warnings.push_back(
                    "dominant lobe harmonic k=" + std::to_string(best_k) +
                    " advances by up to " + std::to_string(out.max_phase_step_cycles) +
                    " cycles per station (> 0.30); B-spline loft blends peaks into beads "
                    "(aliasing) — add stations or reduce twist/lobes");
            }
        }
    }

    // Expected lateral surface area from perimeter integral along centroids.
    double lat = 0.0;
    bool lat_ok = true;
    int counted = 0;
    for (std::size_t i = 0; i + 1 < curve_inputs.size(); ++i) {
        if (curve_inputs[i + 1]->request_index != curve_inputs[i]->request_index + 1)
            continue;
        const SectionSummary &a = out.sections[curve_positions[i]];
        const SectionSummary &b = out.sections[curve_positions[i + 1]];
        if (!a.closed || !b.closed || a.perimeter_mm <= 0.0 || b.perimeter_mm <= 0.0) {
            lat_ok = false;
            break;
        }
        lat += 0.5 * (a.perimeter_mm + b.perimeter_mm) * distance(a.centroid, b.centroid);
        ++counted;
    }
    if (lat_ok && counted >= 1 && lat > 0.0) {
        out.expected_lateral_area_available = true;
        out.expected_lateral_area_mm2 = lat;
    }
    return out;
}

} // namespace mechdog_loft_craft

#endif
