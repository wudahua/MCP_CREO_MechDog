#pragma once

// FEAT-142 & BUG-271: read-only round/chamfer dry_run preview and single-reference
// failure diagnostics helpers, kept in a dedicated header so generic_round.cpp
// stays within the 2000-line native layout gate.

#include "generic_internal.h"

#include <ProEdge.h>
#include <ProGeomitemdata.h>
#include <ProSolid.h>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <string>
#include <vector>

namespace round_preview {

inline J detect_duplicate_circle_pairs(const J &resolved_refs, const MillimeterScale &scale,
                                       double mm_scale) {
    struct SeenCircle {
        int id;
        V center;
        double radius;
        V p_start;
        V p_end;
    };
    J dup_pairs = J::array();
    std::vector<SeenCircle> seen_circles;
    const double ctol = scale.known ? 0.01 / scale.scale : 0.01;
    const double ep_tol = scale.known ? 1e-3 / scale.scale : 1e-3;
    auto pt_dist = [](const V &a, const V &b) -> double {
        const double dx = a[0] - b[0], dy = a[1] - b[1], dz = a[2] - b[2];
        return std::sqrt(dx * dx + dy * dy + dz * dz);
    };
    auto arcs_share_endpoint = [&](const SeenCircle &a, const SeenCircle &b) -> bool {
        return pt_dist(a.p_start, b.p_start) <= ep_tol || pt_dist(a.p_start, b.p_end) <= ep_tol ||
               pt_dist(a.p_end, b.p_start) <= ep_tol || pt_dist(a.p_end, b.p_end) <= ep_tol;
    };
    for (const auto &ref : resolved_refs) {
        if (!ref.is_object() || !ref.contains("edge"))
            continue;
        const J &er = ref.at("edge");
        if (!er.is_object() || er.value("kind", "") != "edge" || !er.contains("id") ||
            !er["id"].is_number_integer())
            continue;
        const int eid = er["id"].get<int>();
        ProEdge edge = nullptr;
        if (ProEdgeInit((ProSolid)board, eid, &edge) != PRO_TK_NO_ERROR)
            continue;
        ProGeomitemdata *data = nullptr;
        if (ProEdgeDataGet(edge, &data) != PRO_TK_NO_ERROR || !data)
            continue;
        ProCurvedata *curve = data->data.p_curve_data;
        ProEnttype ctype = PRO_ENT_NONE;
        ProVector v1, v2, origin;
        double s0 = 0, s1 = 0, rad = 0;
        const bool circular =
            curve && ProCurvedataTypeGet(curve, &ctype) == PRO_TK_NO_ERROR &&
            ctype == PRO_ENT_ARC &&
            ProArcdataGet(curve, v1, v2, origin, &s0, &s1, &rad) == PRO_TK_NO_ERROR;
        ProGeomitemdataFree(&data);
        if (!circular)
            continue;
        const V ctr = {origin[0], origin[1], origin[2]};
        const V ps = {origin[0] + rad * (std::cos(s0) * v1[0] + std::sin(s0) * v2[0]),
                      origin[1] + rad * (std::cos(s0) * v1[1] + std::sin(s0) * v2[1]),
                      origin[2] + rad * (std::cos(s0) * v1[2] + std::sin(s0) * v2[2])};
        const V pe = {origin[0] + rad * (std::cos(s1) * v1[0] + std::sin(s1) * v2[0]),
                      origin[1] + rad * (std::cos(s1) * v1[1] + std::sin(s1) * v2[1]),
                      origin[2] + rad * (std::cos(s1) * v1[2] + std::sin(s1) * v2[2])};
        const SeenCircle cur{eid, ctr, rad, ps, pe};
        bool matched_seen = false;
        for (const auto &sc : seen_circles) {
            if (std::fabs(sc.radius - rad) <= ctol && std::fabs(sc.center[0] - ctr[0]) <= ctol &&
                std::fabs(sc.center[1] - ctr[1]) <= ctol &&
                std::fabs(sc.center[2] - ctr[2]) <= ctol && arcs_share_endpoint(sc, cur)) {
                dup_pairs.push_back({{"edge_id_1", sc.id},
                                     {"edge_id_2", eid},
                                     {"radius_mm", rad * mm_scale},
                                     {"keep_id", std::min(sc.id, eid)}});
                matched_seen = true;
                break;
            }
        }
        if (!matched_seen)
            seen_circles.push_back(cur);
    }
    return dup_pairs;
}

inline double conservative_max_feasible_size_mm(double limit_mm) {
    if (limit_mm <= 0.0)
        return 0.0;
    double est = std::floor(limit_mm * 0.95 * 100.0) / 100.0;
    if (est <= 0.0)
        est = limit_mm * 0.95;
    return est;
}

inline void classify_edge_convexity(ProEdge edge, ProSurface s1, const double n1[3],
                                    const double n2[3], const double tm[3], double dihedral_deg,
                                    J &entry, double mm_scale = 0.0) {
    // BUG-322: annotate circular arc radius so feasibility precheck can detect
    // convex arcs where requested round size >= arc_radius_mm (degenerate pole).
    if (edge && mm_scale > 0.0 && !entry.contains("arc_radius_mm")) {
        ProGeomitemdata *edata = nullptr;
        if (ProEdgeDataGet(edge, &edata) == PRO_TK_NO_ERROR && edata) {
            ProCurvedata *ecurve = edata->data.p_curve_data;
            ProEnttype ect = PRO_ENT_NONE;
            ProVector ev1 = {}, ev2 = {}, eorg = {};
            double es0 = 0.0, es1 = 0.0, erad = 0.0;
            if (ecurve && ProCurvedataTypeGet(ecurve, &ect) == PRO_TK_NO_ERROR &&
                ect == PRO_ENT_ARC &&
                ProArcdataGet(ecurve, ev1, ev2, eorg, &es0, &es1, &erad) == PRO_TK_NO_ERROR &&
                erad > 0.0) {
                entry["arc_radius_mm"] = erad * mm_scale;
            }
            ProGeomitemdataFree(&edata);
        }
    }
    if (dihedral_deg < 1.0 || dihedral_deg > 179.0) {
        entry["edge_convexity"] = "tangent";
        return;
    }
    const double tlen = std::sqrt(tm[0] * tm[0] + tm[1] * tm[1] + tm[2] * tm[2]);
    if (tlen <= 1e-12 || !edge || !s1) {
        entry["edge_convexity"] = "unknown";
        return;
    }
    int dir1 = 1;
    if (ProEdgeDirGet(edge, s1, &dir1) != PRO_TK_NO_ERROR) {
        entry["edge_convexity"] = "unknown";
        return;
    }
    const double sgn = (dir1 == PRO_EDGE_OPPOSITE_DIRECTION) ? -1.0 : 1.0;
    const double t1[3] = {sgn * tm[0] / tlen, sgn * tm[1] / tlen, sgn * tm[2] / tlen};
    // b1 = n1 x t1 points into s1's interior when s1's outer loop is CCW around outward n1.
    const double b1[3] = {n1[1] * t1[2] - n1[2] * t1[1], n1[2] * t1[0] - n1[0] * t1[2],
                          n1[0] * t1[1] - n1[1] * t1[0]};
    const double cvx_dot = n2[0] * b1[0] + n2[1] * b1[1] + n2[2] * b1[2];
    entry["convexity_dot"] = cvx_dot;
    // Empirically verified on Creo 10 (L-bracket): cvx_dot = +1.0 for convex (90 deg outer),
    // cvx_dot = -1.0 for concave (90 deg inner).
    if (cvx_dot > 1e-3)
        entry["edge_convexity"] = "convex";
    else if (cvx_dot < -1e-3)
        entry["edge_convexity"] = "concave";
    else
        entry["edge_convexity"] = "unknown";
}

inline int append_dedup_per_edge(const J &dedup_receipt, J &per_edge) {
    int dropped_count = 0;
    if (!dedup_receipt.is_array())
        return 0;
    for (const auto &grp : dedup_receipt) {
        if (!grp.is_object() || !grp.contains("dropped_edge_ids") ||
            !grp["dropped_edge_ids"].is_array())
            continue;
        const int kept_id = grp.value("kept_edge_id", -1);
        for (const auto &did : grp["dropped_edge_ids"]) {
            if (!did.is_number_integer())
                continue;
            per_edge.push_back({{"edge_id", did.get<int>()},
                                {"status", "deduplicated"},
                                {"kept_edge_id", kept_id >= 0 ? J(kept_id) : J(nullptr)},
                                {"reason", "same_circle_deduplicated"}});
            dropped_count++;
        }
    }
    return dropped_count;
}

inline void append_adjacent_fillet_guidance(const J &edge_diags, const std::string &failure_class,
                                            std::string &guidance, bool is_chamfer = false,
                                            bool propagate_chain = false) {
    if (failure_class != "kernel_rejected" || !guidance.empty() || !edge_diags.is_array())
        return;
    for (const auto &ed : edge_diags) {
        if (!ed.is_object() || !ed.contains("adjacent_surfaces") ||
            !ed["adjacent_surfaces"].is_array())
            continue;
        for (const auto &sf : ed["adjacent_surfaces"]) {
            if (!sf.is_object())
                continue;
            const std::string tname = sf.value("type_name", std::string(""));
            if (tname == "fillet" || tname == "torus") {
                guidance = std::string(is_chamfer ? "Chamfer" : "Edge") +
                           " borders an existing round/fillet surface (" + tname +
                           "); try reducing the requested " +
                           (is_chamfer ? "chamfer size" : "radius") +
                           " below the neighboring blend clearance or applying the larger "
                           "blend first" +
                           (is_chamfer ? ", or cutting the bevel directly via revolve(mode='cut') "
                                         "/ extrude(mode='cut')."
                                       : ".");
                return;
            }
        }
    }
    if (is_chamfer) {
        bool has_tangent_neighbor = false;
        for (const auto &ed : edge_diags) {
            if (!ed.is_object())
                continue;
            for (const char *vk : {"start_vertex", "end_vertex"}) {
                if (ed.contains(vk) && ed[vk].is_object() &&
                    ed[vk].contains("tangent_adjacent_edge_ids") &&
                    ed[vk]["tangent_adjacent_edge_ids"].is_array() &&
                    !ed[vk]["tangent_adjacent_edge_ids"].empty()) {
                    has_tangent_neighbor = true;
                    break;
                }
            }
            if (has_tangent_neighbor)
                break;
        }
        if (has_tangent_neighbor && !propagate_chain) {
            guidance = "Chamfer failed with propagate='single' on an edge with tangent neighbors; "
                       "retry with propagate='chain', or if tangent/fillet interference persists, "
                       "model the bevel with revolve(mode='cut') or extrude(mode='cut').";
        } else {
            guidance = "Chamfer was rejected by Creo on this edge (check neighboring "
                       "blends/fillets or tight clearance); try reducing chamfer size, switching "
                       "propagate='chain', or cutting the bevel directly via revolve(mode='cut') "
                       "/ extrude(mode='cut').";
        }
    }
}

inline double compute_annular_step_width_mm(ProSurface srf, ProEdge ref_edge, double mm_scale) {
    if (!srf || !ref_edge || mm_scale <= 0.0)
        return -1.0;
    ProSrftype stype = PRO_SRF_NONE;
    if (ProSurfaceTypeGet(srf, &stype) != PRO_TK_NO_ERROR || stype != PRO_SRF_PLANE)
        return -1.0;
    ProGeomitemdata *rdata = nullptr;
    if (ProEdgeDataGet(ref_edge, &rdata) != PRO_TK_NO_ERROR || !rdata)
        return -1.0;
    ProCurvedata *rcurve = rdata->data.p_curve_data;
    ProEnttype rtype = PRO_ENT_NONE;
    ProVector rv1 = {}, rv2 = {}, rorg = {};
    double rs0 = 0.0, rs1 = 0.0, rrad = 0.0;
    const bool r_is_arc =
        rcurve && ProCurvedataTypeGet(rcurve, &rtype) == PRO_TK_NO_ERROR && rtype == PRO_ENT_ARC &&
        ProArcdataGet(rcurve, rv1, rv2, rorg, &rs0, &rs1, &rrad) == PRO_TK_NO_ERROR;
    ProGeomitemdataFree(&rdata);
    if (!r_is_arc)
        return -1.0;
    struct AnnularCtx {
        ProSurface srf = nullptr;
        double cx = 0.0, cy = 0.0, cz = 0.0, r_ref = 0.0;
        double tol = 0.01;
        double min_delta = -1.0;
    } ctx = {srf, rorg[0], rorg[1], rorg[2], rrad, 0.01 / mm_scale, -1.0};
    ProSurfaceContourVisit(
        srf,
        [](ProContour cntr, ProError, ProAppData d) -> ProError {
            auto *c0 = (AnnularCtx *)d;
            ProContourEdgeVisit(
                c0->srf, cntr,
                [](ProEdge e, ProError, ProAppData d2) -> ProError {
                    auto *c = (AnnularCtx *)d2;
                    ProGeomitemdata *ed = nullptr;
                    if (ProEdgeDataGet(e, &ed) != PRO_TK_NO_ERROR || !ed)
                        return PRO_TK_NO_ERROR;
                    ProCurvedata *cv = ed->data.p_curve_data;
                    ProEnttype ct = PRO_ENT_NONE;
                    ProVector v1 = {}, v2 = {}, org = {};
                    double s0 = 0.0, s1 = 0.0, rad = 0.0;
                    const bool ok =
                        cv && ProCurvedataTypeGet(cv, &ct) == PRO_TK_NO_ERROR &&
                        ct == PRO_ENT_ARC &&
                        ProArcdataGet(cv, v1, v2, org, &s0, &s1, &rad) == PRO_TK_NO_ERROR;
                    ProGeomitemdataFree(&ed);
                    if (!ok)
                        return PRO_TK_NO_ERROR;
                    if (std::fabs(org[0] - c->cx) <= c->tol &&
                        std::fabs(org[1] - c->cy) <= c->tol &&
                        std::fabs(org[2] - c->cz) <= c->tol) {
                        const double dr = std::fabs(rad - c->r_ref);
                        if (dr > c->tol && (c->min_delta < 0.0 || dr < c->min_delta))
                            c->min_delta = dr;
                    }
                    return PRO_TK_NO_ERROR;
                },
                nullptr, d);
            return PRO_TK_NO_ERROR;
        },
        nullptr, &ctx);
    return ctx.min_delta > 0.0 ? ctx.min_delta * mm_scale : -1.0;
}

inline J build_empty_filter_skip_result(const J &edge_filter_receipts, int skipped_filter_count) {
    return {{"degraded", true},
            {"on_reference_failure", "skip_failed"},
            {"degradation_reason", "edge_filter_matched_zero_edges_skipped"},
            {"applied_feature_count", 0},
            {"created_reference_count", 0},
            {"skipped_reference_count", skipped_filter_count},
            {"created_surface_count", 0},
            {"created_surface_area_mm2", 0.0},
            {"per_edge", J::array()},
            {"edge_filter_matches", edge_filter_receipts}};
}

inline J collect_feasibility_warnings(const J &edge_diags, double req_size,
                                      bool is_chamfer = false) {
    J warnings = J::array();
    for (const auto &ed : edge_diags) {
        const int eid = ed.value("edge_id", -1);
        const bool is_concave = ed.value("edge_convexity", std::string("")) == "concave";
        if (ed.contains("dihedral_angle_deg") && ed["dihedral_angle_deg"].is_number()) {
            double dih = ed["dihedral_angle_deg"].get<double>();
            if (dih < 1.0 || dih > 179.0) {
                warnings.push_back(
                    {{"edge_id", eid},
                     {"kind", "tangent_intersection"},
                     {"dihedral_angle_deg", dih},
                     {"message",
                      "Adjacent faces meet tangentially; constant-radius solid round is not "
                      "applicable"}});
            }
        }
        if (req_size <= 0.0)
            continue;
        // BUG-322: convex circular arc rounded with size >= arc_radius_mm hits a
        // zero-radius spherical pole in Creo and fails regeneration.
        if (!is_chamfer && ed.value("edge_convexity", std::string("")) == "convex" &&
            ed.contains("arc_radius_mm") && ed["arc_radius_mm"].is_number()) {
            const double arc_r = ed["arc_radius_mm"].get<double>();
            if (arc_r > 0.0 && req_size >= arc_r - 1e-6) {
                warnings.push_back(
                    {{"edge_id", eid},
                     {"kind", "round_size_reaches_arc_radius"},
                     {"severity", "warning"},
                     {"advisory", false},
                     {"requested_size_mm", req_size},
                     {"arc_radius_mm", arc_r},
                     {"limiting_geometry_mm", arc_r},
                     {"max_feasible_size_mm", conservative_max_feasible_size_mm(arc_r)},
                     {"note",
                      "Requested round radius is at or above the convex circular arc's own "
                      "radius, which produces a degenerate zero-radius spherical pole in Creo; "
                      "reduce size slightly below arc_radius_mm (e.g. max_feasible_size_mm)."}});
            }
        }
        double min_adj = -1.0;
        for (const char *vk : {"start_vertex", "end_vertex"}) {
            if (ed.contains(vk) && ed[vk].is_object()) {
                const J &vobj = ed[vk];
                const char *key = (vobj.contains("min_non_tangent_adjacent_edge_mm") &&
                                   vobj["min_non_tangent_adjacent_edge_mm"].is_number())
                                      ? "min_non_tangent_adjacent_edge_mm"
                                      : "min_adjacent_edge_mm";
                if (vobj.contains(key) && vobj[key].is_number()) {
                    double v = vobj[key].get<double>();
                    if (min_adj < 0.0 || v < min_adj)
                        min_adj = v;
                }
            }
        }
        if (min_adj > 0.0 && req_size >= min_adj) {
            J warn = {{"edge_id", eid},
                      {"kind", (is_chamfer && is_concave) ? "concave_chamfer_exceeds_adjacent_edge"
                                                          : "radius_exceeds_adjacent_edge"},
                      {"requested_size_mm", req_size},
                      {"min_adjacent_edge_mm", min_adj},
                      {"limiting_geometry_mm", min_adj},
                      {"max_feasible_size_mm", conservative_max_feasible_size_mm(min_adj)}};
            if (is_concave && is_chamfer) {
                warn["advisory"] = false;
                warn["severity"] = "warning";
                warn["note"] =
                    "Concave chamfer exceeding the adjacent step width can silently extend into "
                    "an unintended distorted cone in Creo (unlike SolidWorks); model the "
                    "transition with revolve(mode='add') or reduce size below step width.";
            } else if (is_concave) {
                warn["advisory"] = true;
                warn["severity"] = "info";
                warn["note"] = "Concave fillet adds material and may succeed even when R >= "
                               "min_adjacent_edge_mm.";
            }
            warnings.push_back(std::move(warn));
        }
        if (ed.contains("adjacent_surfaces") && ed["adjacent_surfaces"].is_array()) {
            for (const auto &sf : ed["adjacent_surfaces"]) {
                if (sf.is_object() && sf.contains("approx_width_mm") &&
                    sf["approx_width_mm"].is_number()) {
                    double w = sf["approx_width_mm"].get<double>();
                    if (w > 0.0 && req_size > w * 1.05) {
                        J warn = {{"edge_id", eid},
                                  {"surface_id", sf.value("id", -1)},
                                  {"kind", (is_chamfer && is_concave)
                                               ? "concave_chamfer_exceeds_step_width"
                                               : "radius_exceeds_adjacent_surface_width"},
                                  {"requested_size_mm", req_size},
                                  {"approx_surface_width_mm", w},
                                  {"limiting_geometry_mm", w},
                                  {"max_feasible_size_mm", conservative_max_feasible_size_mm(w)}};
                        if (is_concave && is_chamfer) {
                            warn["advisory"] = false;
                            warn["severity"] = "warning";
                            warn["note"] = "Concave chamfer exceeding the adjacent step width can "
                                           "silently extend into an unintended distorted cone in "
                                           "Creo (unlike SolidWorks); model the transition with "
                                           "revolve(mode='add') or reduce size below step width.";
                        } else if (is_concave) {
                            warn["advisory"] = true;
                            warn["severity"] = "info";
                            warn["note"] = "Concave fillet adds material and may succeed even "
                                           "when R exceeds adjacent surface width.";
                        }
                        warnings.push_back(std::move(warn));
                    }
                }
            }
        }
    }
    return warnings;
}

inline void classify_surface_width_oversize(const J &ed, double req_size,
                                            std::string &failure_class, std::string &guidance,
                                            double *limiting_mm_out = nullptr,
                                            double *max_feasible_out = nullptr) {
    if (failure_class != "kernel_rejected" || req_size <= 0.0 ||
        !ed.contains("adjacent_surfaces") || !ed["adjacent_surfaces"].is_array())
        return;
    double min_width = -1.0;
    int narrow_sid = -1;
    for (const auto &sf : ed["adjacent_surfaces"]) {
        if (sf.is_object() && sf.contains("approx_width_mm") && sf["approx_width_mm"].is_number()) {
            double w = sf["approx_width_mm"].get<double>();
            if (w > 0.0 && (min_width < 0.0 || w < min_width)) {
                min_width = w;
                narrow_sid = sf.value("id", -1);
            }
        }
    }
    if (min_width > 0.0 && req_size > min_width * 1.05) {
        failure_class = "radius_too_large";
        const double max_est = conservative_max_feasible_size_mm(min_width);
        if (limiting_mm_out)
            *limiting_mm_out = min_width;
        if (max_feasible_out)
            *max_feasible_out = max_est;
        char buf[384];
        std::snprintf(buf, sizeof(buf),
                      "Requested size (%.4g mm) exceeds adjacent surface #%d effective width "
                      "(~%.4g mm, area/edge_length); try max_feasible_size_mm<=%.4g mm or model "
                      "the transition via surface blend / sketch profile.",
                      req_size, narrow_sid, min_width, max_est);
        guidance = buf;
    }
}

inline J build_single_ref_staged_failure(J &diag, const J &resolved_refs,
                                         const std::string &create_err) {
    if (!resolved_refs.empty()) {
        diag["failed_reference_index"] = 0;
        diag["failed_reference"] = resolved_refs[0];
    }
    const std::string tag = "failed with code ";
    size_t pos = create_err.find(tag);
    if (pos != std::string::npos) {
        try {
            diag["native_error_code"] = std::stoi(create_err.substr(pos + tag.size()));
        } catch (...) {
        }
    }
    J staged = {{"round_failure", diag}};
    if (!resolved_refs.empty()) {
        staged["failed_reference_index"] = 0;
        staged["failed_reference"] = resolved_refs[0];
    }
    return staged;
}

inline J deduplicate_same_circle_references(J &resolved_refs, bool chamfer, bool auto_dedup) {
    // BUG-357: when callers explicitly opt out with deduplicate_same_circle=false,
    // pass all explicit edge references straight to Creo instead of throwing a
    // Catch-22 rejection that blocks supplying both seam-split semicircle arcs.
    if (!auto_dedup)
        return J::array();
    struct CircleRef {
        size_t ref_index;
        int id;
        V center;
        double radius;
        V p_start;
        V p_end;
    };
    const MillimeterScale scale = length_scale_to_mm((ProMdl)board, inspect_length_units(board));
    const double tolerance = scale.known ? 1e-6 / scale.scale : 1e-6;
    const double ep_tol = scale.known ? 1e-3 / scale.scale : 1e-3;
    const double report_scale = scale.known ? scale.scale : 1.0;
    auto pt_dist = [](const V &a, const V &b) -> double {
        const double dx = a[0] - b[0], dy = a[1] - b[1], dz = a[2] - b[2];
        return std::sqrt(dx * dx + dy * dy + dz * dz);
    };
    auto arcs_share_endpoint = [&](const CircleRef &a, const CircleRef &b) -> bool {
        return pt_dist(a.p_start, b.p_start) <= ep_tol || pt_dist(a.p_start, b.p_end) <= ep_tol ||
               pt_dist(a.p_end, b.p_start) <= ep_tol || pt_dist(a.p_end, b.p_end) <= ep_tol;
    };
    std::vector<CircleRef> circles;
    std::vector<bool> drop(resolved_refs.size(), false);
    // Map from kept ref_index -> list of dropped edge IDs (and circle metadata).
    struct DedupGroup {
        int kept_id;
        V center;
        double radius;
        std::vector<int> dropped_ids;
    };
    std::vector<DedupGroup> groups;
    for (size_t idx = 0; idx < resolved_refs.size(); ++idx) {
        const auto &refs = resolved_refs[idx];
        if (!refs.is_object() || !refs.contains("edge"))
            continue;
        ProSelection s = resolve(refs.at("edge"));
        ProModelitem item;
        const ProError item_code = ProSelectionModelitemGet(s, &item);
        ProSelectionFree(&s);
        if (item_code != PRO_TK_NO_ERROR || item.type != PRO_EDGE)
            continue;
        ProEdge edge;
        if (ProEdgeInit((ProSolid)board, item.id, &edge) != PRO_TK_NO_ERROR)
            continue;
        ProGeomitemdata *data = nullptr;
        if (ProEdgeDataGet(edge, &data) != PRO_TK_NO_ERROR || !data)
            continue;
        ProCurvedata *curve = data->data.p_curve_data;
        ProEnttype curve_type = PRO_ENT_NONE;
        ProVector v1, v2, origin;
        double start = 0, end = 0, radius = 0;
        const bool circular =
            curve && ProCurvedataTypeGet(curve, &curve_type) == PRO_TK_NO_ERROR &&
            curve_type == PRO_ENT_ARC &&
            ProArcdataGet(curve, v1, v2, origin, &start, &end, &radius) == PRO_TK_NO_ERROR;
        ProGeomitemdataFree(&data);
        if (!circular)
            continue;
        const V center = {origin[0], origin[1], origin[2]};
        const V ps = {origin[0] + radius * (std::cos(start) * v1[0] + std::sin(start) * v2[0]),
                      origin[1] + radius * (std::cos(start) * v1[1] + std::sin(start) * v2[1]),
                      origin[2] + radius * (std::cos(start) * v1[2] + std::sin(start) * v2[2])};
        const V pe = {origin[0] + radius * (std::cos(end) * v1[0] + std::sin(end) * v2[0]),
                      origin[1] + radius * (std::cos(end) * v1[1] + std::sin(end) * v2[1]),
                      origin[2] + radius * (std::cos(end) * v1[2] + std::sin(end) * v2[2])};
        CircleRef cur{idx, item.id, center, radius, ps, pe};
        bool matched_continuous = false;
        for (auto &seen : circles) {
            if (std::fabs(seen.radius - radius) > tolerance ||
                std::fabs(seen.center[0] - center[0]) > tolerance ||
                std::fabs(seen.center[1] - center[1]) > tolerance ||
                std::fabs(seen.center[2] - center[2]) > tolerance)
                continue;
            // Disconnected arcs on a trimmed/interrupted circle (e.g. circle_policy='all_arcs')
            // do not share endpoints and must both be preserved.
            if (!arcs_share_endpoint(seen, cur))
                continue;
            if (!auto_dedup) {
                const char *unit = scale.known ? " mm" : " (model units)";
                throw std::runtime_error(
                    std::string(chamfer ? "chamfer" : "round") + " references edges " +
                    std::to_string(seen.id) + " and " + std::to_string(item.id) +
                    " that lie on one circle (centre " + std::to_string(center[0] * report_scale) +
                    ", " + std::to_string(center[1] * report_scale) + ", " +
                    std::to_string(center[2] * report_scale) + unit + ", radius " +
                    std::to_string(radius * report_scale) + unit + "); keep the smallest id (" +
                    std::to_string(std::min(seen.id, item.id)) +
                    ") and remove the duplicate reference; if selecting via edge_filter, set "
                    "merge_same_circle=true (or curve_type='circle') to keep one arc per circle "
                    "automatically");
            }
            matched_continuous = true;
            int kept_id = seen.id;
            int dropped_id = item.id;
            if (item.id < seen.id) {
                drop[seen.ref_index] = true;
                dropped_id = seen.id;
                kept_id = item.id;
                seen.ref_index = idx;
                seen.id = item.id;
                seen.p_start = ps;
                seen.p_end = pe;
            } else {
                drop[idx] = true;
            }
            bool updated = false;
            for (auto &g : groups) {
                if (g.kept_id == kept_id || g.kept_id == dropped_id) {
                    if (g.kept_id == dropped_id) {
                        g.dropped_ids.push_back(dropped_id);
                        g.kept_id = kept_id;
                    } else {
                        g.dropped_ids.push_back(dropped_id);
                    }
                    updated = true;
                    break;
                }
            }
            if (!updated)
                groups.push_back({kept_id, center, radius, {dropped_id}});
            break;
        }
        if (!matched_continuous)
            circles.push_back(cur);
    }
    J dedup_receipt = J::array();
    if (!groups.empty()) {
        J filtered = J::array();
        for (size_t idx = 0; idx < resolved_refs.size(); ++idx) {
            if (!drop[idx])
                filtered.push_back(std::move(resolved_refs[idx]));
        }
        resolved_refs = std::move(filtered);
        for (const auto &g : groups) {
            dedup_receipt.push_back({{"kept_edge_id", g.kept_id},
                                     {"dropped_edge_ids", g.dropped_ids},
                                     {"center_mm",
                                      {g.center[0] * report_scale, g.center[1] * report_scale,
                                       g.center[2] * report_scale}},
                                     {"radius_mm", g.radius * report_scale}});
        }
    }
    return dedup_receipt;
}

inline void reject_duplicate_round_circles(const J &op, bool chamfer) {
    J refs = op["references"];
    (void)deduplicate_same_circle_references(refs, chamfer, false);
}

} // namespace round_preview
