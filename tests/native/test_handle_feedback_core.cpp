// Offline analytic checks for native/curve_continuity.h and
// native/loft_craft_precheck.h (FEAT-277 / FEAT-278, BUG-415 / feedback 7).
#include <cmath>
#include <iostream>
#include <string>
#include <vector>

#include "curve_continuity.h"
#include "loft_craft_precheck.h"

namespace cc = mechdog_curve_continuity;
namespace cr = mechdog_loft_craft;

static bool approx(double a, double b, double tol) {
    return std::fabs(a - b) <= tol;
}

static bool near(double a, double b, double rel_tol, double abs_tol) {
    return std::fabs(a - b) <= (abs_tol + rel_tol * std::fabs(b));
}

static std::vector<cc::Point3> circle_samples(double radius_mm, double z_mm, int intervals) {
    std::vector<cc::Point3> pts;
    for (int i = 0; i <= intervals; ++i) {
        const double t = 2.0 * cc::PI * static_cast<double>(i) / static_cast<double>(intervals);
        pts.push_back({radius_mm * std::cos(t), radius_mm * std::sin(t), z_mm});
    }
    return pts;
}

static bool test_continuity() {
    const std::vector<int> intervals = {180, 360, 720, 1440};
    // 1) Smooth circle R=10 mm: jump halves (~2 ratio), R recovered, G0 false.
    std::vector<std::vector<cc::Point3>> circle_levels;
    for (int n : intervals)
        circle_levels.push_back(circle_samples(10.0, 0.0, n));
    const auto circle_rep = cc::analyse_levels(intervals, circle_levels, true);
    if (!circle_rep.measured || circle_rep.g0_degenerated || !circle_rep.g2_consistent) {
        std::cerr << "circle continuity flags wrong\n";
        return false;
    }
    if (circle_rep.tangent_jump_ratios.size() != 3) {
        std::cerr << "circle expected 3 tangent jump ratios\n";
        return false;
    }
    for (double r : circle_rep.tangent_jump_ratios) {
        if (!near(r, 2.0, 0.03, 0.0)) {
            std::cerr << "circle jump ratio expected ~2 got " << r << "\n";
            return false;
        }
    }
    const double r_est = circle_rep.levels.back().min_curvature_radius_mm;
    if (!circle_rep.levels.back().min_curvature_radius_finite || !near(r_est, 10.0, 1e-4, 1e-4)) {
        std::cerr << "circle R=10 recovery failed got " << r_est << "\n";
        return false;
    }

    // 2) True kink of 2 deg (below a classic fixed 5 deg cut!): constant chord
    //    angle jump at fixed t=0.5 -> convergence ratio ~1 -> g0_degenerated=true.
    {
        const double kink_rad = 2.0 * cc::PI / 180.0;
        const double dirx = std::cos(kink_rad), diry = std::sin(kink_rad);
        std::vector<std::vector<cc::Point3>> kink_levels;
        for (int n : intervals) {
            std::vector<cc::Point3> pts;
            for (int i = 0; i <= n; ++i) {
                const double t = static_cast<double>(i) / static_cast<double>(n);
                if (t <= 0.5) {
                    const double s = (t / 0.5) * 10.0;
                    pts.push_back({s, 0.0, 0.0});
                } else {
                    const double s = ((t - 0.5) / 0.5) * 10.0;
                    pts.push_back({10.0 + s * dirx, s * diry, 0.0});
                }
            }
            kink_levels.push_back(std::move(pts));
        }
        const auto kink_rep = cc::analyse_levels(intervals, kink_levels, false);
        if (!kink_rep.g0_degenerated || kink_rep.g2_consistent) {
            std::cerr << "2 deg true kink not detected by ratio method; finest jump="
                      << kink_rep.levels.back().max_tangent_jump_deg
                      << " median ratio=" << kink_rep.median_tangent_jump_ratio << "\n";
            return false;
        }
        if (!near(kink_rep.median_tangent_jump_ratio, 1.0, 0.02, 0.0)) {
            std::cerr << "kink ratio expected ~1 got " << kink_rep.median_tangent_jump_ratio << "\n";
            return false;
        }
    }

    // 3) Straight segment: zero curvature, finite min radius omitted, no G0.
    {
        std::vector<std::vector<cc::Point3>> line_levels;
        for (int n : intervals) {
            std::vector<cc::Point3> pts;
            for (int i = 0; i <= n; ++i)
                pts.push_back({0.1 * i * (10.0 / n), 0.0, 0.0});
            line_levels.push_back(std::move(pts));
        }
        const auto line_rep = cc::analyse_levels(intervals, line_levels, false);
        if (line_rep.g0_degenerated || !line_rep.g2_consistent ||
            line_rep.levels.back().min_curvature_radius_finite) {
            std::cerr << "straight line continuity flags wrong\n";
            return false;
        }
    }
    return true;
}

static cr::SectionInput make_circle_section(std::size_t idx, double cx, double cy, double cz,
                                            double radius_mm) {
    cr::SectionInput in;
    in.request_index = idx;
    in.number = (int)idx + 1;
    in.label = "s" + std::to_string(idx);
    in.closed = true;
    in.measured = true;
    for (int j = 0; j < 64; ++j) {
        const double th = 2.0 * cr::PI * static_cast<double>(j) / 64.0;
        in.samples.push_back({cx + radius_mm * std::cos(th), cy + radius_mm * std::sin(th), cz});
    }
    return in;
}

static bool has_warning_containing(const cr::CraftReportData &rep, const std::string &needle) {
    for (const auto &w : rep.warnings)
        if (w.find(needle) != std::string::npos)
            return true;
    return false;
}

static bool test_craft() {
    // A) Clamped end cap -> adjacent sections coincide; tangent extrapolation does not.
    {
        std::vector<cr::SectionInput> secs;
        for (int i = 0; i < 3; ++i)
            secs.push_back(make_circle_section(i, 0.0, 0.0, 10.0 * i, 8.0));
        // 2 extra sections clamped at z=20
        secs.push_back(make_circle_section(3, 0.0, 0.0, 20.0, 8.0));
        secs.push_back(make_circle_section(4, 0.0, 0.0, 20.0, 8.0));
        const auto bad = cr::analyse(secs, false, 0.0);
        if (bad.coincident_pairs.empty() || !has_warning_containing(bad, "coincide")) {
            std::cerr << "clamped end-cap coincidence not flagged\n";
            return false;
        }
        secs[3] = make_circle_section(3, 0.0, 0.0, 23.0, 8.0);
        secs[4] = make_circle_section(4, 0.0, 0.0, 26.0, 8.0);
        const auto good = cr::analyse(secs, false, 0.0);
        if (!good.coincident_pairs.empty()) {
            std::cerr << "tangent-extrapolated end sections falsely marked coincident\n";
            return false;
        }
    }

    // B) Area drop 36% (ratio 0.64 < 0.80) warned; matching diameters no area warning.
    {
        std::vector<cr::SectionInput> secs = {
            make_circle_section(0, 0.0, 0.0, 0.0, 10.0),
            make_circle_section(1, 0.0, 0.0, 5.0, 10.0),
            make_circle_section(2, 0.0, 0.0, 10.0, 8.0)};
        const auto rep = cr::analyse(secs, false, 0.0);
        if (!near(rep.max_area_drop_fraction, 0.36, 1e-6, 1e-4) ||
            !has_warning_containing(rep, "area drops") || !rep.expected_lateral_area_available) {
            std::cerr << "area drop 0.36 not reported; got " << rep.max_area_drop_fraction << "\n";
            return false;
        }
        if (has_warning_containing(rep, "oriented section normals oppose")) {
            std::cerr << "identical orientation falsely flagged normal flip\n";
            return false;
        }
    }

    // C) Tight centerline bend radius 8 mm vs section radius 10 mm -> ratio 0.8 < 1.0 warning.
    {
        std::vector<cr::SectionInput> secs;
        for (int i = 0; i < 7; ++i) {
            const double a = (120.0 / 6.0) * i * (cr::PI / 180.0);
            secs.push_back(make_circle_section(i, 8.0 * std::cos(a), 0.0, 8.0 * std::sin(a), 10.0));
        }
        // Rotate circles into radial planes so they are distinct sections along bend.
        const auto rep = cr::analyse(secs, false, 0.0);
        if (!rep.centerline_ratio_available ||
            !near(rep.centerline_radius_to_section_ratio, 0.8, 0.02, 0.0) ||
            !has_warning_containing(rep, "section-centreline minimum curvature radius")) {
            std::cerr << "centerline bend ratio warning missing: ratio="
                      << rep.centerline_radius_to_section_ratio << "\n";
            return false;
        }
    }

    // D) Lobe phase aliasing: k=12 lobes rotated by 0.40 lobe pitches per station.
    {
        std::vector<cr::SectionInput> secs;
        const int k = 12;
        const double pitch = 2.0 * cr::PI / k;
        for (int s = 0; s < 7; ++s) {
            const double phi = s * (0.40 * pitch);
            cr::SectionInput in = make_circle_section(s, 0.0, 0.0, 8.0 * s, 10.0);
            for (int j = 0; j < 64; ++j) {
                const double th = 2.0 * cr::PI * static_cast<double>(j) / 64.0;
                const double r = 10.0 + 0.8 * std::cos(k * th - 12.0 * phi);
                in.samples[j] = {r * std::cos(th), r * std::sin(th), 8.0 * s};
            }
            secs.push_back(std::move(in));
        }
        const auto rep = cr::analyse(secs, false, 0.0);
        if (!rep.phase_check_run || rep.dominant_harmonic_order != k ||
            !near(rep.max_phase_step_cycles, 0.40, 0.02, 0.01) ||
            !has_warning_containing(rep, "aliasing")) {
            std::cerr << "phase aliasing check failed: order=" << rep.dominant_harmonic_order
                      << " max_cycles=" << rep.max_phase_step_cycles << "\n";
            return false;
        }

        // Slow twist (0.05 pitches per station) must NOT alias.
        std::vector<cr::SectionInput> slow;
        for (int s = 0; s < 7; ++s) {
            const double phi = s * (0.05 * pitch);
            cr::SectionInput in = make_circle_section(s, 0.0, 0.0, 8.0 * s, 10.0);
            for (int j = 0; j < 64; ++j) {
                const double th = 2.0 * cr::PI * static_cast<double>(j) / 64.0;
                const double r = 10.0 + 0.8 * std::cos(k * th - 12.0 * phi);
                in.samples[j] = {r * std::cos(th), r * std::sin(th), 8.0 * s};
            }
            slow.push_back(std::move(in));
        }
        const auto slow_rep = cr::analyse(slow, false, 0.0);
        if (!slow_rep.phase_check_run || slow_rep.max_phase_step_cycles > 0.30 ||
            has_warning_containing(slow_rep, "aliasing")) {
            std::cerr << "slow twist falsely flagged as aliasing: max_cycles="
                      << slow_rep.max_phase_step_cycles << "\n";
            return false;
        }
    }
    (void)approx;
    return true;
}

int main() {
    if (!test_continuity())
        return 1;
    if (!test_craft())
        return 2;
    std::cout << "handle feedback core: all checks passed\n";
    return 0;
}
