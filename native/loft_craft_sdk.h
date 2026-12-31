// loft_craft_sdk.h — FEAT-277 Toolkit adapter for loft_craft_precheck.h.
// Template entry so it can be included before SurfaceLoftInput is declared in
// surface_loft.cpp; instantiated after SurfaceLoftInput is complete.
#ifndef MECHDOG_LOFT_CRAFT_SDK_H
#define MECHDOG_LOFT_CRAFT_SDK_H

#include <ProCurve.h>
#include <ProEdge.h>

#include <algorithm>
#include <cmath>
#include <vector>

#include "curve_continuity.h"
#include "loft_craft_precheck.h"

namespace mechdog_loft_craft_sdk {

using Point3 = mechdog_loft_craft::Point3;

template <typename InputT>
bool sample_input_points(const InputT &input, int curve_samples, std::vector<Point3> &out,
                         int &error_code, bool &closed_detected) {
    namespace craft = mechdog_loft_craft;
    out.clear();
    closed_detected = false;
    if (input.type == PRO_POINT || input.ids.empty())
        return false;
    const std::size_t count = input.ids.size();
    if (input.type == PRO_EDGE) {
        ProEdge edge = nullptr;
        if (ProEdgeInit((ProSolid)board, input.ids.front(), &edge) != PRO_TK_NO_ERROR || !edge)
            return false;
        for (int i = 0; i < curve_samples; ++i) {
            const double t = static_cast<double>(i) / static_cast<double>(curve_samples - 1);
            ProVector xyz = {0.0, 0.0, 0.0};
            const ProError code = ProEdgeXyzdataEval(edge, t, xyz, nullptr, nullptr, nullptr);
            if (code != PRO_TK_NO_ERROR) {
                error_code = (int)code;
                out.clear();
                return false;
            }
            out.push_back({xyz[0], xyz[1], xyz[2]});
        }
    } else {
        for (std::size_t c = 0; c < count; ++c) {
            ProCurve curve = nullptr;
            if (ProCurveInit((ProSolid)board, input.ids[c], &curve) != PRO_TK_NO_ERROR ||
                !curve)
                return false;
            // Two-curve closed profile: 32 points per curve. Single curve: full budget.
            const int n = count == 2 ? (curve_samples / 2) : curve_samples;
            for (int i = 0; i < n; ++i) {
                const double t = count == 2
                                     ? static_cast<double>(i) / static_cast<double>(n)
                                     : static_cast<double>(i) / static_cast<double>(n - 1);
                ProVector xyz = {0.0, 0.0, 0.0};
                const ProError code = ProCurveXyzdataEval(curve, t, xyz, nullptr, nullptr);
                if (code != PRO_TK_NO_ERROR) {
                    error_code = (int)code;
                    out.clear();
                    return false;
                }
                out.push_back({xyz[0], xyz[1], xyz[2]});
            }
        }
    }
    const Point3 first = out.front();
    const Point3 last = out.back();
    closed_detected = input.ids.size() == 2 ||
                      craft::distance(first, last) <= 1e-3;
    return true;
}

template <typename InputT>
J run_craft_precheck(const std::vector<InputT> &sections,
                     const std::vector<InputT> &guides,
                     double scale_to_mm, bool scale_known) {
    namespace craft = mechdog_loft_craft;
    using namespace mechdog_curve_continuity;
    J block = {{"contract", "loft-craft-precheck-v1"},
               {"checked", false},
               {"blocking", false},
               {"non_blocking", true},
               {"warnings", J::array()},
               {"thresholds",
                {{"area_drop_warn", craft::AREA_DROP_WARN},
                 {"area_grow_warn", craft::AREA_GROW_WARN},
                 {"phase_step_cycles_warn", craft::PHASE_STEP_WARN},
                 {"bend_radius_ratio_warn_below", 1.0}}}};
    if (!scale_known || !(scale_to_mm > 0.0)) {
        block["status"] = "unavailable";
        block["reason"] = "model length unit scale to mm is unknown";
        return block;
    }

    std::vector<craft::SectionInput> inputs;
    inputs.reserve(sections.size());
    int unmeasured = 0;
    for (std::size_t i = 0; i < sections.size(); ++i) {
        craft::SectionInput in;
        in.request_index = i;
        in.number = (int)i + 1;
        in.label = sections[i].record.value("source", std::string("section")) + "#" +
                   std::to_string(i + 1);
        if (sections[i].type == PRO_POINT || sections[i].ids.empty()) {
            in.measured = false;
            in.unverified_reason = "point section (no profile polyline)";
            unmeasured++;
            inputs.push_back(std::move(in));
            continue;
        }
        std::vector<Point3> native_pts;
        int err = 0;
        bool closed_det = false;
        if (!sample_input_points(sections[i], 65, native_pts, err, closed_det)) {
            in.measured = false;
            in.unverified_reason = "ProCurve/ProEdge sampling failed (code " +
                                   std::to_string(err) + ")";
            unmeasured++;
            inputs.push_back(std::move(in));
            continue;
        }
        std::vector<Point3> pts_mm;
        pts_mm.reserve(native_pts.size());
        for (const auto &p : native_pts)
            pts_mm.push_back({p[0] * scale_to_mm, p[1] * scale_to_mm, p[2] * scale_to_mm});
        in.closed = closed_det;
        in.measured = true;
        if (in.closed && pts_mm.size() > 2) {
            // For closed profiles drop duplicate endpoint if sampled at both t=0 and t=1.
            if (craft::distance(pts_mm.front(), pts_mm.back()) <= 1e-3)
                pts_mm.pop_back();
            // Angle-order samples around centroid so 2-curve profiles (arcs from
            // separate geomitems) form one ordered loop rather than jumping chords.
            Point3 mean{0.0, 0.0, 0.0};
            for (const auto &p : pts_mm) {
                mean[0] += p[0] / (double)pts_mm.size();
                mean[1] += p[1] / (double)pts_mm.size();
                mean[2] += p[2] / (double)pts_mm.size();
            }
            // Newell normal from un-sorted samples first only if already ordered;
            // for single-curve t order is already the boundary order. Only sort
            // when it is a two-curve profile whose pieces may sit in arc order.
            if (sections[i].ids.size() >= 2) {
                // Plane basis from centroid-relative covariance-free cross of spread.
                Point3 u = {1.0, 0.0, 0.0};
                Point3 best = {0.0, 0.0, 0.0};
                double max_r2 = 0.0;
                for (const auto &p : pts_mm) {
                    const Point3 d = craft::sub(p, mean);
                    const double r2 = craft::dot(d, d);
                    if (r2 > max_r2) {
                        max_r2 = r2;
                        best = d;
                    }
                }
                if (max_r2 > 1e-12)
                    u = {best[0] / std::sqrt(max_r2), best[1] / std::sqrt(max_r2),
                         best[2] / std::sqrt(max_r2)};
                Point3 ref = std::fabs(u[0]) < 0.9 ? Point3{1.0, 0.0, 0.0}
                                                   : Point3{0.0, 1.0, 0.0};
                Point3 nvec = craft::cross(u, ref);
                const double nl = craft::norm(nvec);
                if (nl > 1e-12) {
                    nvec = {nvec[0] / nl, nvec[1] / nl, nvec[2] / nl};
                    const Point3 v = craft::cross(nvec, u);
                    std::sort(pts_mm.begin(), pts_mm.end(), [&](const Point3 &a, const Point3 &b) {
                        const Point3 da = craft::sub(a, mean);
                        const Point3 db = craft::sub(b, mean);
                        return std::atan2(craft::dot(da, v), craft::dot(da, u)) <
                               std::atan2(craft::dot(db, v), craft::dot(db, u));
                    });
                }
            }
        }
        in.samples = std::move(pts_mm);
        inputs.push_back(std::move(in));
    }

    // Guide minimum curvature radius (reference only; section spacing craft uses
    // the section-centreline radius computed inside analyse()).
    bool guide_measured = false;
    double guide_min_radius_mm = 0.0;
    for (const auto &g : guides) {
        if (g.type == PRO_POINT || g.ids.empty())
            continue;
        std::vector<Point3> gpts_native, gpts_mm;
        int err = 0;
        bool gclosed = false;
        if (!sample_input_points(g, 181, gpts_native, err, gclosed))
            continue;
        for (const auto &p : gpts_native)
            gpts_mm.push_back({p[0] * scale_to_mm, p[1] * scale_to_mm, p[2] * scale_to_mm});
        const auto gs = mechdog_curve_continuity::summarize_polyline(gpts_mm, gclosed);
        if (gs.min_curvature_radius_finite && gs.min_curvature_radius_mm > 0.0) {
            guide_min_radius_mm = guide_measured
                                      ? std::min(guide_min_radius_mm, gs.min_curvature_radius_mm)
                                      : gs.min_curvature_radius_mm;
            guide_measured = true;
        }
    }

    const craft::CraftReportData rep = craft::analyse(inputs, guide_measured, guide_min_radius_mm);
    block["checked"] = true;
    block["status"] = unmeasured == 0 ? "checked" : "partial";
    if (unmeasured > 0)
        block["unmeasured_non_curve_or_failed_count"] = unmeasured;

    J sec_json = J::array();
    for (const auto &s : rep.sections) {
        if (!s.measured)
            continue;
        sec_json.push_back({{"request_index", (int)s.request_index},
                            {"number", s.number},
                            {"closed", s.closed},
                            {"area_mm2", s.area_available ? J(s.area_mm2) : J(nullptr)},
                            {"perimeter_mm", s.perimeter_mm},
                            {"max_radius_mm", s.max_radius_mm},
                            {"centroid_mm", J::array({s.centroid[0], s.centroid[1], s.centroid[2]})}});
    }
    J pair_json = J::array();
    for (const auto &m : rep.pairs) {
        pair_json.push_back({
            {"section_index_a", (int)m.index_a},
            {"section_index_b", (int)m.index_b},
            {"number_a", m.number_a},
            {"number_b", m.number_b},
            {"centroid_distance_mm", m.centroid_distance_mm},
            {"min_point_distance_mm", m.min_point_distance_mm},
            {"mean_corresponding_displacement_mm", m.mean_corresponding_displacement_mm},
            {"max_corresponding_displacement_mm", m.max_corresponding_displacement_mm},
            {"area_ratio", m.area_ratio_available ? J(m.area_ratio) : J(nullptr)},
            {"oriented_normal_dot", m.oriented_normal_available ? J(m.oriented_normal_dot)
                                                                 : J(nullptr)}});
    }
    J coinc_json = J::array();
    for (const auto &pair : rep.coincident_pairs) {
        // Pair stores original request_index values (0-based).
        coinc_json.push_back(
            {{"section_index_a", (int)pair.first},
             {"section_index_b", (int)pair.second},
             {"number_a", (int)pair.first + 1},
             {"number_b", (int)pair.second + 1}});
    }
    block["section_metrics"] = std::move(sec_json);
    block["adjacent_pairs"] = std::move(pair_json);
    block["coincident_sections"] = std::move(coinc_json);
    block["blocking"] = !rep.coincident_pairs.empty();
    block["min_centroid_spacing_mm"] =
        rep.min_centroid_spacing_mm >= 0.0 ? J(rep.min_centroid_spacing_mm) : J(nullptr);
    block["max_area_drop_fraction"] = rep.max_area_drop_fraction;
    block["max_section_radius_mm"] = rep.max_section_radius_mm;
    block["centerline_curvature"] = {
        {"min_curvature_radius_mm",
         rep.centerline_radius_available ? J(rep.centerline_min_curvature_radius_mm)
                                         : J(nullptr)},
        {"max_section_radius_mm", rep.max_section_radius_mm},
        {"radius_to_section_radius_ratio",
         rep.centerline_ratio_available ? J(rep.centerline_radius_to_section_ratio)
                                        : J(nullptr)},
        {"method",
         "circumcircle radius of consecutive section centroids (minimum over non-collinear triples)"}};
    block["guide_curvature"] = {
        {"available", rep.guide_radius_measured},
        {"min_curvature_radius_mm", rep.guide_radius_measured
                                       ? J(rep.guide_min_curvature_radius_mm)
                                       : J(nullptr)},
        {"radius_to_section_radius_ratio",
         rep.guide_ratio_available ? J(rep.guide_radius_to_section_ratio) : J(nullptr)}};
    block["phase_aliasing"] = {
        {"checked", rep.phase_check_run},
        {"heuristic", true},
        {"dominant_harmonic_order",
         rep.phase_check_run ? J(rep.dominant_harmonic_order) : J(nullptr)},
        {"dominant_harmonic_relative_amplitude",
         rep.phase_check_run ? J(rep.dominant_harmonic_relative_amplitude) : J(nullptr)},
        {"max_phase_step_cycles_per_station",
         rep.phase_check_run ? J(rep.max_phase_step_cycles) : J(nullptr)},
        {"limit_cycles_per_station", craft::PHASE_STEP_WARN}};
    block["lateral_area_estimate"] = {
        {"available", rep.expected_lateral_area_available},
        {"expected_lateral_area_mm2",
         rep.expected_lateral_area_available ? J(rep.expected_lateral_area_mm2) : J(nullptr)},
        {"basis",
         "sum of 0.5*(P_i+P_{i+1})*centroid_spacing_mm over adjacent closed non-point "
         "sections (dimension mm2; compare with measured surface_area_mm2)"}};
    J warns = J::array();
    for (const auto &w : rep.warnings)
        warns.push_back(w);
    block["warnings"] = std::move(warns);
    block["warning_count"] = (int)rep.warnings.size();
    block["method"] =
        "64-point per-curve polylines from ProCurveXyzdataEval / ProEdgeXyzdataEval "
        "(angle-ordered for two-curve profiles); craft warnings are advisory only";
    return block;
}

// Pure geometry coincidence verdict shared with the hard precreate check.
inline bool craft_block_has_coincident(const J &craft_block) {
    return craft_block.value("blocking", false);
}

} // namespace mechdog_loft_craft_sdk

#endif
