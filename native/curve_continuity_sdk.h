// curve_continuity_sdk.h — FEAT-278 Toolkit adapter for curve_continuity.h.
// Samples the live curve with ProCurveXyzdataEval (positions only, which works
// for non-composite and composite curves alike) and converts the pure report
// into the `continuity_report` JSON block. Never fabricates zeros on failure.
#ifndef MECHDOG_CURVE_CONTINUITY_SDK_H
#define MECHDOG_CURVE_CONTINUITY_SDK_H

#include <ProCurve.h>

#include <cmath>
#include <vector>

#include "curve_continuity.h"

inline J curve_continuity_report_json(ProCurve curve, double scale_to_mm, bool closed) {
    using namespace mechdog_curve_continuity;
    const std::vector<int> intervals = {180, 360, 720, 1440};
    J report = {{"contract", "curve-continuity-v1"},
                {"available", false},
                {"measured", false},
                {"closed", closed},
                {"intervals", intervals}};
    if (!curve || !(scale_to_mm > 0.0)) {
        report["unavailable_reason"] = "curve handle or mm length scale unavailable";
        return report;
    }
    std::vector<std::vector<Point3>> samples;
    for (int n : intervals) {
        std::vector<Point3> pts;
        pts.reserve((std::size_t)n + 1);
        for (int i = 0; i <= n; ++i) {
            const double t = static_cast<double>(i) / static_cast<double>(n);
            ProVector xyz = {0.0, 0.0, 0.0};
            const ProError code = ProCurveXyzdataEval(curve, t, xyz, nullptr, nullptr);
            if (code != PRO_TK_NO_ERROR) {
                report["unavailable_reason"] =
                    "ProCurveXyzdataEval failed with code " + std::to_string((int)code) +
                    " at t=" + std::to_string(t);
                return report;
            }
            pts.push_back({xyz[0] * scale_to_mm, xyz[1] * scale_to_mm,
                           xyz[2] * scale_to_mm});
        }
        samples.push_back(std::move(pts));
    }
    const ContinuityReportData data = analyse_levels(intervals, samples, closed);
    if (!data.measured) {
        report["unavailable_reason"] = data.unavailable_reason;
        return report;
    }
    J levels = J::array();
    for (std::size_t i = 0; i < data.levels.size(); ++i) {
        const PolylineSummary &s = data.levels[i];
        levels.push_back(
            {{"intervals", intervals[i]},
             {"max_tangent_jump_deg", s.max_tangent_jump_deg},
             {"peak_curvature_per_mm", s.peak_curvature_per_mm},
             {"min_curvature_radius_mm",
              s.min_curvature_radius_finite ? J(s.min_curvature_radius_mm) : J(nullptr)},
             {"max_curvature_step_per_mm", s.max_curvature_step_per_mm}});
    }
    const PolylineSummary &finest = data.levels.back();
    report.update({
        {"available", true},
        {"measured", true},
        {"method",
         "ProCurveXyzdataEval positions at uniform normalized t on [0,1]; max chord-angle "
         "jump and circumcircle curvature per resolution"},
        {"levels", levels},
        {"tangent_jump_convergence_ratios", data.tangent_jump_ratios},
        {"median_tangent_jump_convergence_ratio",
         data.median_tangent_jump_ratio_available ? J(data.median_tangent_jump_ratio)
                                                  : J(nullptr)},
        {"curvature_step_convergence_ratios", data.curvature_step_ratios},
        {"median_curvature_step_convergence_ratio",
         data.median_curvature_step_ratio_available ? J(data.median_curvature_step_ratio)
                                                    : J(nullptr)},
        {"g0_degenerated", data.g0_degenerated},
        {"g0_rule",
         {{"median_tangent_jump_ratio_below", G0_RATIO_MAX},
          {"min_finest_jump_deg", G0_ANGLE_FLOOR_DEG},
          {"note", "uses multi-resolution convergence ratio, never a fixed 5 deg angle cut"}}},
        {"g2_consistent", data.g2_consistent},
        {"g2_rule",
         "consistent with G2 when not G0-degenerated and adjacent curvature steps halve "
         "(median ratio >= 1.5) or finest step is <= 10% of peak curvature"},
        {"peak_curvature_per_mm", finest.peak_curvature_per_mm},
        {"min_curvature_radius_mm", finest.min_curvature_radius_finite
                                       ? J(finest.min_curvature_radius_mm)
                                       : J(nullptr)},
        {"verdict", data.g0_degenerated ? "g0_kink_suspected" : "no_g0_kink_detected"},
        {"scope_note",
         "Sampling-based evidence on the measured curve, not an analytic proof of C2."},
    });
    return report;
}

#endif
