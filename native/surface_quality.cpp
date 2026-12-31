#include "pch.h"
#include "generic_api.h"
#include "inspection_units.h"
#include "assembly_units.h"
#include "surface_measure.h"
#include "quilt_query.h"
// surface_quality.cpp — FEAT-099: two-edge seam inspection and single-face
// smoothness analysis.
//
// Reuses the Toolkit-free algorithms in surface_quality_core.h via the
// adapters in surface_quality_toolkit.h, plus curvature_uv_range() from
// surface_curvature.cpp.
//
// Contract: docs/development/G5-NATIVE-CONTRACT.md §4.4.1 (every value ships
// its unit context, a failure never fabricates zero, an unknown unit scale
// keeps mm and 1/mm values null).
//
// This file is included by generic.cpp after surface_curvature.cpp.
#include <ProEdge.h>
#include <ProSurface.h>
#include <ProUvStat.h>

#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <string>
#include <vector>

#include "surface_quality_toolkit.h"
#include "merged_seam_core.h"
#include <ProContour.h>
#include <map>
#include <set>

static constexpr int SURFACE_QUALITY_MIN_EDGE_SAMPLES = 5;
static constexpr int SURFACE_QUALITY_MAX_EDGE_SAMPLES = 129;
static constexpr int SURFACE_QUALITY_MIN_DENSITY = 5;
static constexpr int SURFACE_QUALITY_MAX_DENSITY = 50;

static J sq_vec3_json(const sq::Vec3 &v) {
    return J::array({v.x, v.y, v.z});
}

static J sq_surface_jet_json(const sq::SurfaceJet &jet) {
    return {{"du", sq_vec3_json(jet.du)},
            {"dv", sq_vec3_json(jet.dv)},
            {"duu", sq_vec3_json(jet.duu)},
            {"duv", sq_vec3_json(jet.duv)},
            {"dvv", sq_vec3_json(jet.dvv)}};
}

static int parse_nonneg_int_id(const J &ref, const char *expected_kind, const char *label) {
    if (!ref.is_object() || !ref.contains("kind") || ref.at("kind") != expected_kind)
        throw std::runtime_error(std::string(label) + " must be {kind:\"" + expected_kind +
                                 "\",id:N}");
    if (!ref.contains("id") || !ref.at("id").is_number_integer())
        throw std::runtime_error(std::string(label) + ".id must be a nonnegative 32-bit integer");
    const long long raw = ref.at("id").get<long long>();
    if (raw < 0 || raw > 2147483647LL)
        throw std::runtime_error(std::string(label) + ".id must be a nonnegative 32-bit integer");
    return (int)raw;
}

static J surface_quality_seam_block(ProSolid solid, const std::vector<int> &edge_ids,
                                    int edge_samples, double tolerance_mm, double gap_search_mm,
                                    double angle_tolerance_deg, double curvature_tolerance,
                                    double relative_epsilon, const InspectionLengthUnits &units,
                                    const MillimeterScale &scale) {
    ProEdge edge_handles[2] = {nullptr, nullptr};
    ProSurface face_handles[2] = {nullptr, nullptr};
    int surface_ids[2] = {-1, -1};
    double edge_lengths_mm[2] = {0.0, 0.0};

    for (int i = 0; i < 2; i++) {
        ProError code = ProEdgeInit(solid, edge_ids[i], &edge_handles[i]);
        if (code || !edge_handles[i])
            throw std::runtime_error("surface_quality_inspect could not resolve edge " +
                                     std::to_string(edge_ids[i]) + " (code " +
                                     std::to_string((int)code) + ")");
        ProEdge next1 = nullptr, next2 = nullptr;
        ProSurface s1 = nullptr, s2 = nullptr;
        code = ProEdgeNeighborsGet(edge_handles[i], &next1, &next2, &s1, &s2);
        if (code)
            throw std::runtime_error("surface_quality_inspect could not read neighbors of edge " +
                                     std::to_string(edge_ids[i]) + " (code " +
                                     std::to_string((int)code) + ")");
        if (s1 && s2 && s1 != s2)
            throw std::runtime_error("surface_quality_inspect edge " + std::to_string(edge_ids[i]) +
                                     " has two adjacent faces; pass an open boundary edge");
        face_handles[i] = s1 ? s1 : s2;
        if (!face_handles[i])
            throw std::runtime_error("surface_quality_inspect edge " + std::to_string(edge_ids[i]) +
                                     " has no adjacent face");
        if (ProSurfaceIdGet(face_handles[i], &surface_ids[i]) != PRO_TK_NO_ERROR)
            surface_ids[i] = -1;
        double len_native = 0.0;
        if (scale.known && ProEdgeLengthEval(edge_handles[i], &len_native) == PRO_TK_NO_ERROR &&
            len_native > 0.0 && std::isfinite(len_native))
            edge_lengths_mm[i] = len_native * scale.scale;
    }

    if (!scale.known) {
        MeasurementOutcome out;
        out.available = false;
        out.reason = "unit_scale_unknown";
        J status = measurement_status_json(out, units, scale);
        return {{"edge_ids", J::array({edge_ids[0], edge_ids[1]})},
                {"surface_ids", J::array({surface_ids[0] >= 0 ? J(surface_ids[0]) : J(nullptr),
                                          surface_ids[1] >= 0 ? J(surface_ids[1]) : J(nullptr)})},
                {"status", status},
                {"state", nullptr},
                {"state_reason", "unit_scale_unknown"},
                {"tolerance_mm", tolerance_mm},
                {"gap_search_mm", gap_search_mm},
                {"angle_tolerance_deg", angle_tolerance_deg},
                {"curvature_tolerance_per_mm", curvature_tolerance},
                {"relative_epsilon_per_mm", relative_epsilon},
                {"samples_per_edge", edge_samples},
                {"samples_total", nullptr},
                {"evaluated_samples", nullptr},
                {"paired_samples", nullptr},
                {"angle_samples", nullptr},
                {"angle_failures", nullptr},
                {"max_gap_mm", nullptr},
                {"worst_gap_mm", nullptr},
                {"max_normal_angle_deg", nullptr},
                {"worst_angle", nullptr},
                {"coverage", J::array()},
                {"samples", J::array()}};
    }

    sq::PairOptions opts;
    opts.samples = edge_samples;
    opts.tolerance = tolerance_mm;
    opts.gap_search = gap_search_mm;
    opts.angle_tolerance_deg = angle_tolerance_deg;

    const sq::EdgeEval e_a =
        sq_tk::make_edge_eval(edge_handles[0], edge_lengths_mm[0], scale.scale);
    const sq::EdgeEval e_b =
        sq_tk::make_edge_eval(edge_handles[1], edge_lengths_mm[1], scale.scale);
    const sq::FaceEval f_a = sq_tk::make_face_eval(solid, face_handles[0], scale.scale);
    const sq::FaceEval f_b = sq_tk::make_face_eval(solid, face_handles[1], scale.scale);

    const sq::PairResult res = sq::inspect_edge_pair(e_a, f_a, e_b, f_b, opts);

    MeasurementOutcome status_out;
    status_out.available = res.gap_available || res.evaluated_samples > 0;
    status_out.reason = status_out.available ? nullptr : res.state_reason;
    J status = measurement_status_json(status_out, units, scale);
    status["gap_available"] = res.gap_available;
    status["angle_available"] = res.angle_available;
    status["angle_failure_reason"] =
        res.angle_failure_reason ? J(res.angle_failure_reason) : J(nullptr);

    J worst_gap = nullptr;
    if (res.gap_available && res.worst_gap_index >= 0) {
        const sq::PairSample &s = res.samples[res.worst_gap_index];
        const sq::Vec3 mid = (s.point_self + s.point_other) * 0.5;
        worst_gap = {{"edge_id", edge_ids[s.side]},
                     {"other_edge_id", edge_ids[1 - s.side]},
                     {"t_self", s.t_self},
                     {"t_other", s.t_other},
                     {"point_self_mm", sq_vec3_json(s.point_self)},
                     {"point_other_mm", sq_vec3_json(s.point_other)},
                     {"midpoint_mm", sq_vec3_json(mid)},
                     {"gap_mm", s.gap}};
    }

    J worst_angle = nullptr;
    if (res.angle_available && res.worst_angle_index >= 0) {
        const sq::PairSample &s = res.samples[res.worst_angle_index];
        const sq::Vec3 mid = (s.point_self + s.point_other) * 0.5;
        worst_angle = {{"edge_id", edge_ids[s.side]},
                       {"other_edge_id", edge_ids[1 - s.side]},
                       {"t_self", s.t_self},
                       {"t_other", s.t_other},
                       {"point_self_mm", sq_vec3_json(s.point_self)},
                       {"point_other_mm", sq_vec3_json(s.point_other)},
                       {"midpoint_mm", sq_vec3_json(mid)},
                       {"angle_deg", s.angle_deg}};
    }

    J coverage = J::array();
    for (int side = 0; side < 2; side++) {
        const sq::PairSide &ps = res.sides[side];
        J ranges = J::array();
        for (const auto &r : ps.ranges) {
            ranges.push_back({{"t_start", r.t_start},
                              {"t_end", r.t_end},
                              {"length_mm", r.length},
                              {"samples", r.samples}});
        }
        const double ratio =
            (ps.edge_length > 1e-12) ? std::min(1.0, ps.covered_length / ps.edge_length) : 0.0;
        coverage.push_back({{"edge_id", edge_ids[side]},
                            {"edge_length_mm", ps.edge_length},
                            {"covered_length_mm", ps.covered_length},
                            {"coverage_ratio", ps.edge_length > 1e-12 ? J(ratio) : J(nullptr)},
                            {"paired_samples", ps.paired_samples},
                            {"evaluated_samples", ps.evaluated_samples},
                            {"ranges", ranges}});
    }

    J samples = J::array();
    for (const auto &s : res.samples) {
        samples.push_back(
            {{"edge_id", edge_ids[s.side]},
             {"t_self", s.t_self},
             {"t_other", s.evaluated ? J(s.t_other) : J(nullptr)},
             {"point_self_mm", s.evaluated ? sq_vec3_json(s.point_self) : J(nullptr)},
             {"point_other_mm", s.evaluated ? sq_vec3_json(s.point_other) : J(nullptr)},
             {"paired", s.paired},
             {"gap_mm", s.paired ? J(s.gap) : J(nullptr)},
             {"angle_deg", s.angle_ok ? J(s.angle_deg) : J(nullptr)},
             {"jet_self", s.jet_self_ok ? sq_surface_jet_json(s.jet_self) : J(nullptr)},
             {"jet_other", s.jet_other_ok ? sq_surface_jet_json(s.jet_other) : J(nullptr)},
             {"reason", s.reason ? J(s.reason) : J(nullptr)}});
    }

    return {{"edge_ids", J::array({edge_ids[0], edge_ids[1]})},
            {"surface_ids", J::array({surface_ids[0] >= 0 ? J(surface_ids[0]) : J(nullptr),
                                      surface_ids[1] >= 0 ? J(surface_ids[1]) : J(nullptr)})},
            {"status", status},
            {"state", res.state ? J(res.state) : J(nullptr)},
            {"state_reason", res.state_reason ? J(res.state_reason) : J(nullptr)},
            {"tolerance_mm", tolerance_mm},
            {"gap_search_mm", gap_search_mm},
            {"angle_tolerance_deg", angle_tolerance_deg},
            {"curvature_tolerance_per_mm", curvature_tolerance},
            {"relative_epsilon_per_mm", relative_epsilon},
            {"samples_per_edge", res.samples_per_edge},
            {"samples_total", res.samples_total},
            {"evaluated_samples", res.evaluated_samples},
            {"paired_samples", res.paired_samples},
            {"angle_samples", res.angle_samples},
            {"angle_failures", res.angle_failures},
            {"max_gap_mm", res.gap_available ? J(res.max_gap) : J(nullptr)},
            {"worst_gap_mm", worst_gap},
            {"max_normal_angle_deg", res.angle_available ? J(res.max_angle_deg) : J(nullptr)},
            {"worst_angle", worst_angle},
            {"coverage", coverage},
            {"samples", samples}};
}

static const char *sq_shape_name(sq::ShapeClass shape) {
    switch (shape) {
    case sq::SHAPE_CONVEX:
        return "convex";
    case sq::SHAPE_CONCAVE:
        return "concave";
    case sq::SHAPE_SADDLE:
        return "saddle";
    default:
        return "near_planar";
    }
}

static J sq_curvature_summary_json(const sq::SmoothResult &res) {
    if (!res.available)
        return nullptr;
    J distribution = J::object();
    for (int shape = 0; shape < sq::SHAPE_COUNT; shape++) {
        const int count = res.shape_counts[shape];
        distribution[sq_shape_name((sq::ShapeClass)shape)] = {
            {"count", count}, {"ratio", (double)count / (double)res.measured}};
    }
    J changes = J::array();
    for (const auto &change : res.sign_changes) {
        const sq::CurvatureSample &a = res.samples[change.a];
        const sq::CurvatureSample &b = res.samples[change.b];
        changes.push_back(
            {{"metric", change.metric == sq::SIGN_CHANGE_GAUSSIAN ? "gaussian_k" : "mean_h"},
             {"a_point_mm", sq_vec3_json(a.point)},
             {"b_point_mm", sq_vec3_json(b.point)},
             {"midpoint_mm", sq_vec3_json((a.point + b.point) * 0.5)},
             {"midpoint_uv", J::array({0.5 * (a.uv[0] + b.uv[0]), 0.5 * (a.uv[1] + b.uv[1])})}});
    }
    auto point = [&](int index) { return sq_vec3_json(res.samples[index].point); };
    auto uv = [&](int index) {
        return J::array({res.samples[index].uv[0], res.samples[index].uv[1]});
    };
    return {{"complete", res.failures == 0},
            {"min_gaussian_k_per_mm2", res.samples[res.min_gaussian_index].gaussian_k},
            {"max_gaussian_k_per_mm2", res.samples[res.max_gaussian_index].gaussian_k},
            {"min_gaussian_k_point_mm", point(res.min_gaussian_index)},
            {"max_gaussian_k_point_mm", point(res.max_gaussian_index)},
            {"min_gaussian_k_uv", uv(res.min_gaussian_index)},
            {"max_gaussian_k_uv", uv(res.max_gaussian_index)},
            {"min_mean_h_per_mm", res.samples[res.min_mean_h_index].mean_h},
            {"max_mean_h_per_mm", res.samples[res.max_mean_h_index].mean_h},
            {"min_mean_h_point_mm", point(res.min_mean_h_index)},
            {"max_mean_h_point_mm", point(res.max_mean_h_index)},
            {"min_mean_h_uv", uv(res.min_mean_h_index)},
            {"max_mean_h_uv", uv(res.max_mean_h_index)},
            {"shape_distribution", distribution},
            {"sign_changes", changes}};
}

static J sq_draft_summary_json(const sq::SmoothResult &res, bool requested, double tolerance_deg) {
    if (!requested)
        return {{"available", false},
                {"complete", false},
                {"reason", "pull_direction_not_provided"},
                {"tolerance_deg", tolerance_deg}};
    const bool complete = res.available && res.failures == 0 && res.draft_failures == 0 &&
                          res.draft_measured == res.measured;
    J worst = nullptr;
    J max_point = nullptr;
    if (res.min_draft_index >= 0) {
        const sq::CurvatureSample &sample = res.samples[res.min_draft_index];
        worst = {{"angle_deg", sample.draft_angle},
                 {"point_mm", sq_vec3_json(sample.point)},
                 {"uv", J::array({sample.uv[0], sample.uv[1]})}};
    }
    if (res.max_draft_index >= 0)
        max_point = sq_vec3_json(res.samples[res.max_draft_index].point);
    return {
        {"available", res.draft_available},
        {"complete", complete},
        {"reason", complete ? J(nullptr) : J("uv_or_normal_evaluation_failed")},
        {"convention", "asin(dot(kernel_surface_normal,unit_pull_direction));positive=normal_"
                       "release;negative=undercut"},
        {"tolerance_deg", tolerance_deg},
        {"measured_samples", res.draft_measured},
        {"failure_count", res.draft_failures},
        {"min_angle_deg",
         res.min_draft_index >= 0 ? J(res.samples[res.min_draft_index].draft_angle) : J(nullptr)},
        {"max_angle_deg",
         res.max_draft_index >= 0 ? J(res.samples[res.max_draft_index].draft_angle) : J(nullptr)},
        {"negative_samples", res.negative_draft_samples},
        {"below_tolerance_samples", res.below_draft_samples},
        {"worst", worst},
        {"max_angle_point_mm", max_point}};
}

static J surface_quality_smoothness_block(
    ProSolid solid, const std::vector<int> &surface_ids, int density, double jump_threshold,
    double relative_factor, double curvature_epsilon, double wall_thickness, bool draft_requested,
    const sq::Vec3 &pull_direction, double draft_tolerance_deg, const InspectionLengthUnits &units,
    const MillimeterScale &scale) {
    J faces = J::array();
    bool any_available = false;
    bool all_smooth = true;
    ProError first_code = PRO_TK_NO_ERROR;
    const char *first_reason = nullptr;

    sq::SmoothOptions opts;
    opts.density = density;
    opts.jump_threshold = jump_threshold;
    opts.relative_factor = relative_factor;
    opts.curvature_epsilon = curvature_epsilon;
    opts.wall_thickness = wall_thickness;
    opts.draft_requested = draft_requested;
    opts.pull_direction = pull_direction;
    opts.draft_tolerance_deg = draft_tolerance_deg;

    for (int sid : surface_ids) {
        ProSurface surface = nullptr;
        ProError init_code = ProSurfaceInit(solid, sid, &surface);
        if (init_code || !surface)
            throw std::runtime_error("surface_quality_inspect could not resolve surface " +
                                     std::to_string(sid) + " (code " +
                                     std::to_string((int)init_code) + ")");
        if (!scale.known) {
            MeasurementOutcome f_out;
            f_out.available = false;
            f_out.reason = "unit_scale_unknown";
            faces.push_back({{"surface_id", sid},
                             {"status", measurement_status_json(f_out, units, scale)},
                             {"smooth", nullptr},
                             {"measured_samples", nullptr},
                             {"outside_contour_count", nullptr},
                             {"failure_count", nullptr},
                             {"neighbour_pairs", nullptr},
                             {"max_abs_curvature_per_mm", nullptr},
                             {"curvature", nullptr},
                             {"local_min_concave_radius_mm", nullptr},
                             {"local_min_concave_radius_point_mm", nullptr},
                             {"local_thicken_risk_level", nullptr},
                             {"local_thicken_risk_complete", false},
                             {"draft", nullptr},
                             {"max_jump_per_mm", nullptr},
                             {"median_jump_per_mm", nullptr},
                             {"threshold_used_per_mm", nullptr},
                             {"flagged_pairs", nullptr},
                             {"flagged_samples", nullptr},
                             {"hotspots", J::array()},
                             {"samples", J::array()}});
            all_smooth = false;
            if (!first_reason)
                first_reason = "unit_scale_unknown";
            continue;
        }

        CurvatureUvRange range = curvature_uv_range(surface);
        if (!range.available) {
            MeasurementOutcome f_out;
            f_out.available = false;
            f_out.query_code = range.query_code;
            f_out.reason = range.reason;
            if (!first_code && range.query_code)
                first_code = range.query_code;
            if (!first_reason)
                first_reason = range.reason;
            faces.push_back({{"surface_id", sid},
                             {"status", measurement_status_json(f_out, units, scale)},
                             {"smooth", nullptr},
                             {"measured_samples", 0},
                             {"outside_contour_count", 0},
                             {"failure_count", 0},
                             {"neighbour_pairs", 0},
                             {"max_abs_curvature_per_mm", nullptr},
                             {"curvature", nullptr},
                             {"local_min_concave_radius_mm", nullptr},
                             {"local_min_concave_radius_point_mm", nullptr},
                             {"local_thicken_risk_level", nullptr},
                             {"local_thicken_risk_complete", false},
                             {"draft", nullptr},
                             {"max_jump_per_mm", nullptr},
                             {"median_jump_per_mm", nullptr},
                             {"threshold_used_per_mm", nullptr},
                             {"flagged_pairs", nullptr},
                             {"flagged_samples", nullptr},
                             {"hotspots", J::array()},
                             {"samples", J::array()}});
            all_smooth = false;
            continue;
        }

        const sq::CurvatureFace cface = sq_tk::make_curvature_face(
            solid, surface, range.u_min, range.u_max, range.v_min, range.v_max, scale.scale);
        const sq::SmoothResult res = sq::inspect_smoothness(cface, opts);

        MeasurementOutcome f_out;
        f_out.available = res.available;
        f_out.reason = res.reason;
        if (res.available)
            any_available = true;
        else if (!first_reason)
            first_reason = res.reason;
        if (!res.available || !res.smooth)
            all_smooth = false;

        J hotspots = J::array();
        for (const auto &h : res.hotspots) {
            const sq::CurvatureSample &sa = res.samples[h.a];
            const sq::CurvatureSample &sb = res.samples[h.b];
            const sq::Vec3 mid = (sa.point + sb.point) * 0.5;
            hotspots.push_back(
                {{"point_mm", sq_vec3_json(mid)},
                 {"uv", J::array({0.5 * (sa.uv[0] + sb.uv[0]), 0.5 * (sa.uv[1] + sb.uv[1])})},
                 {"jump_per_mm", h.jump},
                 {"distance_mm", h.distance},
                 {"kmax_a_per_mm", sa.kmax},
                 {"kmax_b_per_mm", sb.kmax},
                 {"kmin_a_per_mm", sa.kmin},
                 {"kmin_b_per_mm", sb.kmin}});
        }

        J samples = J::array();
        for (const auto &s : res.samples) {
            if (s.status != 1)
                continue;
            samples.push_back({{"iu", s.iu},
                               {"iv", s.iv},
                               {"uv", J::array({s.uv[0], s.uv[1]})},
                               {"point_mm", sq_vec3_json(s.point)},
                               {"kmax_per_mm", s.kmax},
                               {"kmin_per_mm", s.kmin},
                               {"gaussian_k_per_mm2", s.gaussian_k},
                               {"mean_h_per_mm", s.mean_h},
                               {"shape", sq_shape_name(s.shape)},
                               {"draft_angle_deg", s.draft_ok ? J(s.draft_angle) : J(nullptr)}});
        }

        faces.push_back(
            {{"surface_id", sid},
             {"status", measurement_status_json(f_out, units, scale)},
             {"smooth", res.available ? J(res.smooth) : J(nullptr)},
             {"measured_samples", res.measured},
             {"outside_contour_count", res.outside},
             {"failure_count", res.failures},
             {"neighbour_pairs", res.neighbour_pairs},
             {"max_abs_curvature_per_mm", res.available ? J(res.max_abs_curvature) : J(nullptr)},
             {"curvature", sq_curvature_summary_json(res)},
             {"local_min_concave_radius_mm",
              res.min_concave_index >= 0 ? J(res.local_min_concave_radius) : J(nullptr)},
             {"local_min_concave_radius_point_mm",
              res.min_concave_index >= 0 ? sq_vec3_json(res.samples[res.min_concave_index].point)
                                         : J(nullptr)},
             {"local_thicken_risk_level",
              res.local_thicken_risk_level ? J(res.local_thicken_risk_level) : J(nullptr)},
             {"local_thicken_risk_complete", res.local_thicken_risk_level != nullptr},
             {"draft", sq_draft_summary_json(res, draft_requested, draft_tolerance_deg)},
             {"max_jump_per_mm",
              res.available && res.neighbour_pairs > 0 ? J(res.max_jump) : J(nullptr)},
             {"median_jump_per_mm",
              res.available && res.neighbour_pairs > 0 ? J(res.median_jump) : J(nullptr)},
             {"threshold_used_per_mm", res.available ? J(res.threshold_used) : J(nullptr)},
             {"flagged_pairs", res.available ? J(res.flagged_pairs) : J(nullptr)},
             {"flagged_samples", res.available ? J(res.flagged_samples) : J(nullptr)},
             {"hotspots", hotspots},
             {"samples", samples}});
    }

    MeasurementOutcome g_out;
    g_out.available = any_available && scale.known;
    g_out.query_code = first_code;
    g_out.reason = !scale.known ? "unit_scale_unknown" : (any_available ? nullptr : first_reason);
    J status = measurement_status_json(g_out, units, scale);
    status["curvature_unit"] = "1/mm";

    return {{"status", status},
            {"density", density},
            {"curvature_unit", "1/mm"},
            {"curvature_epsilon_per_mm", curvature_epsilon},
            {"wall_thickness_mm", wall_thickness},
            {"normal_convention", "kernel_surface_normal;positive_principal_curvature_is_concave"},
            {"local_thicken_risk_policy",
             "local_only;pass_at_or_above_wall_thickness;warning_between_0.8_and_1.0_wall_"
             "thickness;hard_fail_at_or_below_0.8_wall_thickness;null_on_any_UV_failure;no_global_"
             "offset_or_shell_self_intersection_guarantee"},
            {"pull_direction", draft_requested ? sq_vec3_json(pull_direction) : J(nullptr)},
            {"draft_convention", "asin(dot(kernel_surface_normal,unit_pull_direction));positive="
                                 "normal_release;negative=undercut"},
            {"draft_tolerance_deg", draft_tolerance_deg},
            {"jump_threshold_per_mm", jump_threshold},
            {"relative_factor", relative_factor},
            {"all_smooth", g_out.available ? J(all_smooth) : J(nullptr)},
            {"faces", faces}};
}

namespace {
struct SeamBoundary {
    ProSurface face;
    std::map<int, ProEdge> edges;
};
std::map<int, ProEdge> seam_boundary(ProSurface face) {
    SeamBoundary b{face, {}};
    CK(ProSurfaceContourVisit(
        face,
        [](ProContour contour, ProError status, ProAppData data) -> ProError {
            if (status)
                return status;
            return ProContourEdgeVisit(
                static_cast<SeamBoundary *>(data)->face, contour,
                [](ProEdge e, ProError code, ProAppData ptr) -> ProError {
                    if (code)
                        return code;
                    int id = -1;
                    code = ProEdgeIdGet(e, &id);
                    if (!code)
                        static_cast<SeamBoundary *>(ptr)->edges[id] = e;
                    return code;
                },
                nullptr, data);
        },
        nullptr, &b));
    return b.edges;
}

sq::Vec3 seam_vector(const J &v) {
    if (!v.is_array() || v.size() != 3)
        throw std::runtime_error("expected XYZ triple");
    auto xyz = sq::v3(v.at(0).get<double>(), v.at(1).get<double>(), v.at(2).get<double>());
    if (!sq::finite3(xyz))
        throw std::runtime_error("nonfinite XYZ");
    return xyz;
}
J merged_seam(ProSolid solid, const J &op, const InspectionLengthUnits &units,
              const MillimeterScale &scale) {
    if (!scale.known)
        throw std::runtime_error("unit_scale_unknown");
    const bool cut = op.contains("seam_plane") && !op.at("seam_plane").is_null();
    sq::SectionPlane plane;
    std::vector<int> ids;
    std::vector<ProSurface> faces;
    ProEdge edge = nullptr;
    int eid = -1;
    sq::EdgeEval path;
    if (cut) {
        const auto &spec = op.at("seam_plane");
        plane = {seam_vector(spec.at("origin")), seam_vector(spec.at("normal"))};
        if (!sq::normalize(plane.normal))
            throw std::runtime_error("zero seam_plane normal");
        if (op.contains("seam_quilt") && !op.at("seam_quilt").is_null()) {
            ProSelection target = resolve_quilt_reference(op.at("seam_quilt"), solid, units, scale);
            ProModelitem item{};
            ProError code = ProSelectionModelitemGet(target, &item);
            CK(ProSelectionFree(&target));
            CK(code);
            ProQuilt quilt = nullptr;
            CK(ProQuiltInit(solid, item.id, &quilt));
            CK(ProQuiltSurfaceVisit(
                quilt,
                [](ProSurface f, ProError status, ProAppData data) -> ProError {
                    if (status)
                        return status;
                    static_cast<std::vector<ProSurface> *>(data)->push_back(f);
                    return PRO_TK_NO_ERROR;
                },
                nullptr, &faces));
        } else
            for (const auto &r : op.at("seam_faces")) {
                ProSurface f = nullptr;
                CK(ProSurfaceInit(solid, parse_nonneg_int_id(r, "surface", "seam_faces"), &f));
                faces.push_back(f);
            }
        if (faces.empty() || faces.size() > 2)
            throw std::runtime_error("select one face or a pair of adjacent seam_faces");
        auto first = seam_boundary(faces[0]);
        if (faces.size() == 1) {
            std::vector<sq::Vec3> roots;
            // Count all trim crossings, including crossings on inner loops.
            for (auto &kv : first) {
                if (!sq::section_crossings(sq_tk::make_edge_eval(kv.second, 0, scale.scale), plane,
                                           roots))
                    throw std::runtime_error("ProEdgeXyzdataEval failed tracing seam trim");
            }
            if (roots.size() == 2)
                path = sq::section_path(sq_tk::make_face_eval(solid, faces[0], scale.scale), plane,
                                        roots[0], roots[1]);
        } else {
            // Require a common topological edge, not coincident open edges.
            for (auto &kv : seam_boundary(faces[1])) {
                if (!first.count(kv.first))
                    continue;
                auto candidate = sq_tk::make_edge_eval(kv.second, 0, scale.scale);
                bool matches = true;
                for (int i = 0; i <= 16; i++) {
                    sq::Vec3 p, d;
                    if (!candidate.eval(i / 16., p, d))
                        throw std::runtime_error("ProEdgeXyzdataEval failed checking common edge");
                    if (std::abs(plane.distance(p)) > 1e-7) {
                        matches = false;
                        break;
                    }
                }
                if (matches) {
                    if (edge)
                        throw std::runtime_error("ambiguous plane seam branches");
                    edge = kv.second;
                    eid = kv.first;
                }
            }
        }
    } else {
        eid = parse_nonneg_int_id(op.at("shared_edge"), "edge", "shared_edge");
        CK(ProEdgeInit(solid, eid, &edge));
    }
    if (edge) {
        ProEdge e1 = nullptr, e2 = nullptr;
        ProSurface f1 = nullptr, f2 = nullptr;
        CK(ProEdgeNeighborsGet(edge, &e1, &e2, &f1, &f2));
        if (!f1 || !f2 || f1 == f2)
            throw std::runtime_error(
                "shared_edge requires two distinct adjacent faces; use edges for open boundaries");
        faces = {f1, f2};
        double len = 0;
        CK(ProEdgeLengthEval(edge, &len));
        path = sq_tk::make_edge_eval(edge, len * scale.scale, scale.scale);
        if (cut) {
            auto a = sq::edge_frame(path, sq_tk::make_face_eval(solid, f1, scale.scale), 0.5);
            if (a.inward_ok && sq::dot(a.inward, plane.normal) < 0)
                std::swap(faces[0], faces[1]);
        }
    }
    for (auto face : faces) {
        int id = -1;
        CK(ProSurfaceIdGet(face, &id));
        ids.push_back(id);
    }
    if (ids.size() == 2 && ids[0] == ids[1])
        throw std::runtime_error("shared_edge needs distinct surface ids");
    auto a = sq_tk::make_face_eval(solid, faces.front(), scale.scale),
         b = sq_tk::make_face_eval(solid, faces.back(), scale.scale);
    int count = op.value("edge_samples", 33), positions = 0, angles = 0, valid_a = 0, valid_b = 0,
        pairs = 0;
    double max_angle = -1, max_gap = -1;
    J rows = J::array(), worst = nullptr, worst_gap = nullptr;
    for (int i = 0; i < count; ++i) {
        double t = double(i) / (count - 1);
        auto r = sq::section_station(path, a, b, t, cut ? &plane : nullptr, faces.size() == 1);
        positions += r.position;
        valid_a += r.a.valid;
        valid_b += r.b.valid;
        bool paired = r.a.valid && r.b.valid;
        double gap = sq::norm(r.a.point - r.b.point);
        J point = r.position ? sq_vec3_json(r.point) : J(nullptr);
        J row = {{"t_self", t},
                 {"point_mm", point},
                 {"paired", paired},
                 {"side_a_valid", r.a.valid},
                 {"side_b_valid", r.b.valid},
                 {"point_self_mm", r.a.valid ? sq_vec3_json(r.a.point) : J(nullptr)},
                 {"point_other_mm", r.b.valid ? sq_vec3_json(r.b.point) : J(nullptr)},
                 {"gap_mm", paired ? J(gap) : J(nullptr)},
                 {"angle_deg", paired ? J(r.angle) : J(nullptr)},
                 {"jet_self", r.a.jet_ok ? sq_surface_jet_json(r.a.jet) : J(nullptr)},
                 {"jet_other", r.b.jet_ok ? sq_surface_jet_json(r.b.jet) : J(nullptr)}};
        if (edge)
            row["edge_id"] = eid;
        if (paired) {
            ++pairs;
            ++angles;
            if (r.angle > max_angle) {
                max_angle = r.angle;
                worst = {{"point_mm", point}, {"angle_deg", max_angle}, {"t_self", t}};
            }
            if (gap > max_gap) {
                max_gap = gap;
                worst_gap = {{"point_mm", point}, {"gap_mm", gap}, {"t_self", t}};
            }
        } else
            row["reason"] = !path.eval    ? "no_unique_section"
                            : !r.position ? "section_eval_failed"
                                          : "side_probe_incomplete";
        rows.push_back(row);
    }
    MeasurementOutcome measured;
    measured.available = positions > 0;
    measured.reason = positions ? nullptr : "no_unique_section";
    J status = measurement_status_json(measured, units, scale);
    status["gap_available"] = pairs > 0;
    status["angle_available"] = angles > 0;
    status["angle_failure_reason"] =
        angles == count ? J(nullptr)
                        : J(!path.eval ? "no_unique_section" : "incomplete_bilateral_coverage");
    J coverage = J::array();
    for (int n : {valid_a, valid_b})
        coverage.push_back({{"evaluated_samples", n},
                            {"paired_samples", pairs},
                            {"coverage_ratio", double(n) / count}});
    return {{"seam_mode", cut ? "seam_plane" : "shared_edge"},
            {"edge_ids", edge ? J::array({eid}) : J::array()},
            {"surface_ids", ids},
            {"status", status},
            {"samples_per_edge", count},
            {"samples_total", count},
            {"parameterization", edge ? "edge_parameter" : "section_chord"},
            {"gap_search_mm", op.value("gap_search_mm", 1.)},
            {"position_samples", positions},
            {"evaluated_samples", positions},
            {"paired_samples", pairs},
            {"side_a_valid_samples", valid_a},
            {"side_b_valid_samples", valid_b},
            {"angle_samples", angles},
            {"angle_failures", count - angles},
            {"max_gap_mm", pairs ? J(max_gap) : J(nullptr)},
            {"worst_gap_mm", worst_gap},
            {"max_normal_angle_deg", angles ? J(max_angle) : J(nullptr)},
            {"worst_angle", worst},
            {"tolerance_mm", op.value("tolerance_mm", 0.01)},
            {"angle_tolerance_deg", op.value("angle_tolerance_deg", 0.5)},
            {"curvature_tolerance_per_mm", op.value("curvature_tolerance_per_mm", 0.005)},
            {"relative_epsilon_per_mm", op.value("relative_epsilon_per_mm", 1e-9)},
            {"coverage", coverage},
            {"samples", rows}};
}
} // namespace

ProError collect_active_solid_surface_ids(ProSolid, std::set<int> &);

static J evaluate_surface(ProSolid solid, const J &q, double mm) {
    auto miss = [](const char *why) {
        return J{
            {"hit", false},         {"reason", why},        {"surface_id", nullptr},
            {"uv", nullptr},        {"point_mm", nullptr},  {"normal", nullptr},
            {"tangent_u", nullptr}, {"tangent_v", nullptr}, {"min_curvature_radius_mm", nullptr}};
    };
    std::set<int> ids;
    const bool quilt = q.contains("quilt_id") && !q["quilt_id"].is_null();
    if (quilt) {
        ProQuilt handle = nullptr;
        if (ProQuiltInit(solid, q.at("quilt_id").get<int>(), &handle) ||
            ProQuiltSurfaceVisit(
                handle,
                [](ProSurface f, ProError e, ProAppData data) -> ProError {
                    if (e)
                        return e;
                    int id;
                    e = ProSurfaceIdGet(f, &id);
                    if (!e)
                        static_cast<std::set<int> *>(data)->insert(id);
                    return e;
                },
                nullptr, &ids))
            return miss("quilt_unavailable");
    } else if (collect_active_solid_surface_ids(solid, ids))
        return miss("solid_unavailable");
    auto vec = [](const J &v) {
        return sq::v3(v.at(0).get<double>(), v.at(1).get<double>(), v.at(2).get<double>());
    };
    auto arr = [](sq::Vec3 v) { return J::array({v.x, v.y, v.z}); };
    bool ray = q.contains("origin") && !q.at("origin").is_null();
    auto origin = vec(q.at(ray ? "origin" : "target_point"));
    sq::Vec3 dir;
    ProSelection *hits = nullptr;
    int count = 0;
    if (ray) {
        dir = vec(q.at("direction"));
        if (!sq::normalize(dir))
            return miss("invalid_direction");
        ProRay r = {{origin.x / mm, origin.y / mm, origin.z / mm}, {dir.x, dir.y, dir.z}};
        auto code = ProSolidRayIntersectionCompute((ProMdl)solid, 0.001, &r, &hits, &count);
        if (code)
            return miss(code == PRO_TK_E_NOT_FOUND ? "no_hit" : "ray_query_failed");
    }
    double best = 1e100;
    J result = miss("no_hit");
    auto consider = [&](int id, ProVector xyz) {
        ProSurface f = nullptr;
        ProUvParam uv = {};
        ProUvStatus inside = PRO_UV_OUTSIDE;
        ProVector p = {}, d1[2] = {}, d2[3] = {}, n = {};
        if (ProSurfaceInit(solid, id, &f) || ProSurfaceParamEval(solid, f, xyz, uv) ||
            ProSurfaceUvpntVerify(solid, f, uv, &inside) || inside != PRO_UV_INSIDE ||
            ProSurfaceXyzdataEval(f, uv, p, d1, d2, n))
            return;
        auto point = sq::v3(p[0], p[1], p[2]) * mm;
        auto delta = point - origin;
        double distance = ray ? sq::dot(delta, dir) : sq::norm(delta);
        if (!std::isfinite(distance) || distance < -1e-7 || distance > best + 1e-6 ||
            (ray && sq::norm(delta - dir * distance) > 1e-4))
            return;
        if (std::abs(distance - best) <= 1e-6) {
            if (result["surface_id"] != id)
                result = miss("ambiguous_hit");
            return;
        }
        best = distance;
        auto normal = sq::v3(n[0], n[1], n[2]);
        result = miss("degenerate_frame");
        sq::Vec3 u, v;
        if (!sq::sketch_frame(normal, u, v))
            return;
        double a = 0, b = 0;
        ProVector axes[2] = {};
        J radius = nullptr;
        if (!ProSurfacePrincipalCrvtEval(f, uv, &a, &b, axes) && std::isfinite(a) &&
            std::isfinite(b)) {
            double k = std::max(std::abs(a), std::abs(b));
            if (k > 1e-14)
                radius = mm / k;
        }
        result = {{"hit", true},
                  {"surface_id", id},
                  {"uv", {uv[0], uv[1]}},
                  {"point_mm", arr(point)},
                  {"normal", arr(normal)},
                  {"orient", quilt ? "quilt_surface" : "outward"},
                  {"tangent_u", arr(u)},
                  {"tangent_v", arr(v)},
                  {"min_curvature_radius_mm", radius}};
    };
    if (ray) {
        // Borrowed selection array remains valid until the next ray call.
        // The SDK sorts by signed distance and includes the negative half-ray.
        // Resolve the first piercing before evaluating UV. An unusable entry
        // must not let a deeper face on the opposite wall win.
        int first = -1;
        double near_t = 0;
        ProPoint3d first_point = {};
        for (int i = 0; i < count; i++) {
            ProModelitem item = {};
            ProPoint3d p = {};
            if (ProSelectionModelitemGet(hits[i], &item))
                return miss("selection_unavailable");
            if (item.type != PRO_SURFACE || !ids.count(item.id))
                continue;
            if (ProSelectionPoint3dGet(hits[i], p))
                return miss("hit_point_unavailable");
            double t = sq::dot(sq::v3(p[0], p[1], p[2]) * mm - origin, dir);
            if (!std::isfinite(t))
                return miss("invalid_hit_point");
            if (t < -1e-7)
                continue;
            if (first >= 0) {
                if (t > near_t + 1e-6)
                    break;
                if (item.id != first)
                    return miss("ambiguous_hit");
                continue;
            }
            first = item.id;
            near_t = t;
            std::copy_n(p, 3, first_point);
        }
        if (first >= 0) {
            consider(first, first_point);
            if (best == 1e100)
                return miss("first_hit_outside_face_interior");
        }
    } else {
        ProVector p = {origin.x / mm, origin.y / mm, origin.z / mm};
        for (int id : ids)
            consider(id, p);
    }
    // A trimmed-out orthogonal projection must never cause a more distant face
    // to win when an edge is closer. A boundary lacks a unique incident frame.
    if (!ray && best == 1e100)
        return miss("no_interior_projection");
    if (!ray && result.at("hit").get<bool>()) {
        std::set<int> checked;
        for (int id : ids) {
            ProSurface face = nullptr;
            if (ProSurfaceInit(solid, id, &face))
                return miss("face_unavailable");
            for (auto &edge : seam_boundary(face)) {
                if (!checked.insert(edge.first).second)
                    continue;
                // Certify that the entire edge is farther than the candidate.
                // For any point Q on an arc AB, d(A)+d(B) <= 2*d(Q)+length(AB).
                // ParamEval alone may fail for a far-away target or find a local minimum.
                auto distance_at = [&](double s) {
                    ProVector p = {}, d1 = {}, d2 = {}, tangent = {};
                    if (ProEdgeXyzdataEval(edge.second, s, p, d1, d2, tangent))
                        return -1.;
                    return sq::norm(sq::v3(p[0], p[1], p[2]) * mm - origin);
                };
                int budget = 256;
                auto prove = [&](auto &self, double a, double b, double da, double db) -> bool {
                    if (--budget < 0 || !(da > best + 1e-6) || !(db > best + 1e-6))
                        return false;
                    double length = 0;
                    if (ProEdgeLengthT1T2Eval(edge.second, a, b, &length) || !(length >= 0))
                        return false;
                    if (da + db - length * mm > 2 * (best + 1e-6))
                        return true;
                    double mid = (a + b) / 2, dm = distance_at(mid);
                    return self(self, a, mid, da, dm) && self(self, mid, b, dm, db);
                };
                if (!prove(prove, 0., 1., distance_at(0.), distance_at(1.)))
                    return miss("boundary_clearance_unresolved");
            }
        }
    }
    return result;
}

void generic_surface_quality_inspect(const J &op) {
    const bool has_edges = op.contains("edges") && !op.at("edges").is_null();
    const bool has_faces = op.contains("faces") && !op.at("faces").is_null();
    const bool shared = op.contains("shared_edge") && !op.at("shared_edge").is_null();
    const bool cut = op.contains("seam_plane") && !op.at("seam_plane").is_null();
    const bool section_faces = op.contains("seam_faces") && !op.at("seam_faces").is_null();
    const bool section_quilt = op.contains("seam_quilt") && !op.at("seam_quilt").is_null();
    if (int(section_faces) + int(section_quilt) != int(cut))
        throw std::runtime_error("seam_plane requires exactly one target");
    if (int(shared) + int(cut) + int(has_edges) > 1)
        throw std::runtime_error("mutually exclusive seam modes");
    if (!shared && !cut && !has_edges && !has_faces && !op.contains("queries"))
        throw std::runtime_error("surface_quality_inspect requires edges and/or faces");

    std::vector<int> edge_ids;
    if (has_edges) {
        const J &edges = op.at("edges");
        if (!edges.is_array() || edges.size() != 2)
            throw std::runtime_error(
                "surface_quality_inspect edges must contain exactly 2 {kind:\"edge\",id:N} items");
        edge_ids.push_back(parse_nonneg_int_id(edges[0], "edge", "edges[0]"));
        edge_ids.push_back(parse_nonneg_int_id(edges[1], "edge", "edges[1]"));
        if (edge_ids[0] == edge_ids[1])
            throw std::runtime_error("surface_quality_inspect edges must be two distinct edges");
    }

    std::vector<int> surface_ids;
    if (has_faces) {
        const J &faces = op.at("faces");
        if (!faces.is_array() || faces.empty() || faces.size() > 8)
            throw std::runtime_error(
                "surface_quality_inspect faces must contain 1..8 {kind:\"surface\",id:N} items");
        for (size_t i = 0; i < faces.size(); i++) {
            const std::string label = "faces[" + std::to_string(i) + "]";
            const int sid = parse_nonneg_int_id(faces[i], "surface", label.c_str());
            if (std::find(surface_ids.begin(), surface_ids.end(), sid) != surface_ids.end())
                throw std::runtime_error("surface_quality_inspect faces must be distinct");
            surface_ids.push_back(sid);
        }
    }

    const int edge_samples = op.value("edge_samples", 33);
    if (edge_samples < SURFACE_QUALITY_MIN_EDGE_SAMPLES ||
        edge_samples > SURFACE_QUALITY_MAX_EDGE_SAMPLES)
        throw std::runtime_error("surface_quality_inspect edge_samples must be between 5 and 129");
    const double tolerance_mm = op.value("tolerance_mm", 0.01);
    const double gap_search_mm = op.value("gap_search_mm", 1.0);
    const double angle_tolerance_deg = op.value("angle_tolerance_deg", 0.5);
    const double curvature_tolerance = op.value("curvature_tolerance_per_mm", 0.005);
    const double relative_epsilon = op.value("relative_epsilon_per_mm", 1e-9);
    if (!(tolerance_mm > 0.0) || !(gap_search_mm >= tolerance_mm) || !(angle_tolerance_deg >= 0.0))
        throw std::runtime_error(
            "surface_quality_inspect needs tolerance_mm > 0, gap_search_mm >= tolerance_mm, "
            "angle_tolerance_deg >= 0");
    if (!(curvature_tolerance > 0.0) || !std::isfinite(curvature_tolerance) ||
        !(relative_epsilon > 0.0) || !std::isfinite(relative_epsilon))
        throw std::runtime_error(
            "surface_quality_inspect needs finite curvature_tolerance_per_mm and "
            "relative_epsilon_per_mm > 0");

    const int smoothness_density = op.value("smoothness_density", 15);
    if (smoothness_density < SURFACE_QUALITY_MIN_DENSITY ||
        smoothness_density > SURFACE_QUALITY_MAX_DENSITY)
        throw std::runtime_error(
            "surface_quality_inspect smoothness_density must be between 5 and 50");
    const double jump_threshold = op.value("curvature_jump_threshold_per_mm", 0.005);
    const double relative_factor = op.value("curvature_relative_factor", 3.0);
    if (!(jump_threshold > 0.0) || !(relative_factor >= 1.0))
        throw std::runtime_error(
            "surface_quality_inspect needs curvature_jump_threshold_per_mm > 0 and "
            "curvature_relative_factor >= 1.0");
    const double curvature_epsilon = op.value("curvature_epsilon_per_mm", 1e-9);
    const double wall_thickness = op.value("wall_thickness_mm", 2.5);
    const double draft_tolerance_deg = op.value("draft_tolerance_deg", 0.0);
    if (!(curvature_epsilon > 0.0) || !std::isfinite(curvature_epsilon) ||
        !(wall_thickness > 0.0) || !std::isfinite(wall_thickness) ||
        !(draft_tolerance_deg >= 0.0) || !std::isfinite(draft_tolerance_deg))
        throw std::runtime_error("surface_quality_inspect needs finite curvature_epsilon_per_mm "
                                 "and wall_thickness_mm > 0 "
                                 "and finite draft_tolerance_deg >= 0");
    const bool draft_requested =
        op.contains("pull_direction") && !op.at("pull_direction").is_null();
    sq::Vec3 pull_direction = sq::v3(0.0, 0.0, 1.0);
    if (draft_requested) {
        const J &values = op.at("pull_direction");
        if (!values.is_array() || values.size() != 3)
            throw std::runtime_error(
                "surface_quality_inspect pull_direction must be three finite numbers");
        for (int index = 0; index < 3; index++) {
            if (!values[index].is_number() || !std::isfinite(values[index].get<double>()))
                throw std::runtime_error(
                    "surface_quality_inspect pull_direction must be three finite numbers");
        }
        pull_direction =
            sq::v3(values[0].get<double>(), values[1].get<double>(), values[2].get<double>());
        if (!sq::normalize(pull_direction))
            throw std::runtime_error("surface_quality_inspect pull_direction must be non-zero");
    }

    auto units = inspect_length_units(board);
    auto scale = length_scale_to_mm(board, units);

    J details = {{"op", "surface_quality_inspect"},
                 {"unit_name", units.length.name[0] ? J(utf8(units.length.name)) : J(nullptr)},
                 {"length_scale_to_mm", scale.known ? J(scale.scale) : J(nullptr)}};

    if (op.contains("queries")) {
        if (!scale.known || scale.scale <= 0)
            throw std::runtime_error("unit_scale_unknown");
        details["evaluations"] = J::array();
        for (const auto &q : op.at("queries"))
            details["evaluations"].push_back(evaluate_surface((ProSolid)board, q, scale.scale));
    }
    if (shared || cut)
        details["seam"] = merged_seam((ProSolid)board, op, units, scale);
    if (has_edges)
        details["seam"] = surface_quality_seam_block(
            (ProSolid)board, edge_ids, edge_samples, tolerance_mm, gap_search_mm,
            angle_tolerance_deg, curvature_tolerance, relative_epsilon, units, scale);
    if (has_faces)
        details["smoothness"] = surface_quality_smoothness_block(
            (ProSolid)board, surface_ids, smoothness_density, jump_threshold, relative_factor,
            curvature_epsilon, wall_thickness, draft_requested, pull_direction, draft_tolerance_deg,
            units, scale);

    stage_operation_result(details);
}
