#pragma once
// BUG-279 (P1-2) & BUG-268: per-edge round classification, degenerate full-round
// pair detection, and full_round failure diagnostics extracted from generic_round.cpp
// to keep translation unit line counts under the native layout gate.

#include "generic_internal.h"
#include "round_preview.h"
#include <ProEdge.h>
#include <ProSurface.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <limits>
#include <set>
#include <string>
#include <vector>

struct DegenerateRoundPair {
    int a = -1;
    int b = -1;
    double distance_mm = 0.0;
};

static bool edge_ref_id(const J &ref, int &id) {
    if (!ref.is_object() || !ref.contains("edge"))
        return false;
    const J &edge = ref.at("edge");
    if (!edge.is_object() || !edge.contains("id") || !edge["id"].is_number_integer())
        return false;
    id = edge["id"].get<int>();
    return id >= 0;
}

static bool sample_edge_points(int edge_id, double mm_scale,
                               std::vector<std::array<double, 3>> &out) {
    ProEdge edge = nullptr;
    if (ProEdgeInit((ProSolid)board, edge_id, &edge) != PRO_TK_NO_ERROR || !edge)
        return false;
    for (int step = 0; step <= 8; ++step) {
        ProVector p = {}, d1 = {}, d2 = {}, dir = {};
        if (ProEdgeXyzdataEval(edge, step / 8.0, p, d1, d2, dir) != PRO_TK_NO_ERROR)
            return false;
        out.push_back({p[0] * mm_scale, p[1] * mm_scale, p[2] * mm_scale});
    }
    return true;
}

static bool find_degenerate_full_round_pair(const J &refs, double size_mm, double mm_scale,
                                            DegenerateRoundPair &pair) {
    if (!(size_mm > 0.0))
        return false;
    std::vector<int> ids;
    for (const auto &ref : refs) {
        int id = -1;
        if (edge_ref_id(ref, id))
            ids.push_back(id);
    }
    if (ids.size() < 2)
        return false;
    std::vector<std::vector<std::array<double, 3>>> samples(ids.size());
    for (size_t i = 0; i < ids.size(); ++i)
        sample_edge_points(ids[i], mm_scale, samples[i]);
    const double target = 2.0 * size_mm;
    const double tol = std::max(0.05, 0.02 * target);
    bool found = false;
    double best_miss = std::numeric_limits<double>::infinity();
    for (size_t i = 0; i < ids.size(); ++i) {
        if (samples[i].empty())
            continue;
        for (size_t j = i + 1; j < ids.size(); ++j) {
            if (samples[j].empty())
                continue;
            double min_distance = std::numeric_limits<double>::infinity();
            for (const auto &pa : samples[i]) {
                for (const auto &pb : samples[j]) {
                    const double dx = pa[0] - pb[0], dy = pa[1] - pb[1], dz = pa[2] - pb[2];
                    min_distance = std::min(min_distance, std::sqrt(dx * dx + dy * dy + dz * dz));
                }
            }
            if (!std::isfinite(min_distance) || min_distance <= 1e-6)
                continue;
            const double miss = std::fabs(min_distance - target);
            if (miss <= tol && miss < best_miss) {
                best_miss = miss;
                pair = {ids[i], ids[j], min_distance};
                found = true;
            }
        }
    }
    return found;
}

static std::string classify_skipped_edge_reason(int eid, double req_size, const J &edge_diags,
                                                bool has_degenerate_pair,
                                                const DegenerateRoundPair &deg) {
    if (has_degenerate_pair && eid >= 0 && (eid == deg.a || eid == deg.b))
        return "degenerate_full_round";
    if (edge_diags.is_array() && !edge_diags.empty()) {
        const J &ed = edge_diags[0];
        if (ed.contains("dihedral_angle_deg") && ed["dihedral_angle_deg"].is_number()) {
            double dih = ed["dihedral_angle_deg"].get<double>();
            if (dih < 1.0 || dih > 179.0)
                return "tangent_intersection";
        }
        double min_adj = -1.0;
        for (const char *vk : {"start_vertex", "end_vertex"}) {
            if (ed.contains(vk) && ed[vk].is_object() && ed[vk].contains("min_adjacent_edge_mm") &&
                ed[vk]["min_adjacent_edge_mm"].is_number()) {
                double v = ed[vk]["min_adjacent_edge_mm"].get<double>();
                if (min_adj < 0.0 || v < min_adj)
                    min_adj = v;
            }
        }
        if (req_size > 0.0 && min_adj > 0.0 && req_size >= min_adj)
            return "radius_too_large";
        std::string fc = "kernel_rejected";
        std::string gd;
        round_preview::classify_surface_width_oversize(ed, req_size, fc, gd);
        if (fc != "kernel_rejected")
            return fc;
    }
    return "kernel_rejected";
}

static std::string format_full_round_error_suffix(const J &fr);

template <typename DiagnoseEdgesFn, typename SurfTypeNameFn>
static J diagnose_full_round_reference_impl(const J &ref_obj, double mm_scale,
                                            DiagnoseEdgesFn &&diag_edges,
                                            SurfTypeNameFn &&surf_type_name) {
    J out = J::object();
    if (!ref_obj.is_object())
        return out;
    if (ref_obj.contains("edges") && ref_obj["edges"].is_array() && ref_obj["edges"].size() == 2) {
        out["input_form"] = "edge_pair";
        J syn = J::array({J{{"edge", ref_obj["edges"][0]}}, J{{"edge", ref_obj["edges"][1]}}});
        J ed = diag_edges(syn, mm_scale);
        if (!ed.empty())
            out["edge_diagnostics"] = ed;
        int id0 = -1, id1 = -1;
        if (ref_obj["edges"][0].is_object() && ref_obj["edges"][0].contains("id") &&
            ref_obj["edges"][0]["id"].is_number_integer())
            id0 = ref_obj["edges"][0]["id"].get<int>();
        if (ref_obj["edges"][1].is_object() && ref_obj["edges"][1].contains("id") &&
            ref_obj["edges"][1]["id"].is_number_integer())
            id1 = ref_obj["edges"][1]["id"].get<int>();
        if (id0 >= 0 && id1 >= 0) {
            out["edge_ids"] = J::array({id0, id1});
            std::vector<std::array<double, 3>> s0, s1;
            if (sample_edge_points(id0, mm_scale, s0) && sample_edge_points(id1, mm_scale, s1) &&
                !s0.empty() && !s1.empty()) {
                double dmin = std::numeric_limits<double>::infinity();
                double dmax = 0.0;
                for (const auto &pa : s0) {
                    double best_a = std::numeric_limits<double>::infinity();
                    for (const auto &pb : s1) {
                        const double dx = pa[0] - pb[0], dy = pa[1] - pb[1], dz = pa[2] - pb[2];
                        const double d = std::sqrt(dx * dx + dy * dy + dz * dz);
                        best_a = std::min(best_a, d);
                        dmin = std::min(dmin, d);
                    }
                    if (std::isfinite(best_a))
                        dmax = std::max(dmax, best_a);
                }
                if (std::isfinite(dmin))
                    out["edge_distance_min_mm"] = dmin;
                if (dmax > 0.0)
                    out["edge_distance_max_mm"] = dmax;
            }
        }
        if (ed.size() == 2 && ed[0].contains("adjacent_surfaces") &&
            ed[1].contains("adjacent_surfaces")) {
            std::set<int> s0_ids;
            for (const auto &sf : ed[0]["adjacent_surfaces"])
                if (sf.is_object() && sf.contains("id") && sf["id"].is_number_integer())
                    s0_ids.insert(sf["id"].get<int>());
            J shared = J::array();
            for (const auto &sf : ed[1]["adjacent_surfaces"])
                if (sf.is_object() && sf.contains("id") && sf["id"].is_number_integer() &&
                    s0_ids.count(sf["id"].get<int>()))
                    shared.push_back(sf["id"].get<int>());
            out["shared_surface_ids"] = shared;
        }
    } else if (ref_obj.contains("surfaces") && ref_obj["surfaces"].is_array() &&
               ref_obj["surfaces"].size() == 3) {
        out["input_form"] = "surface_triple";
        J sinfo = J::array();
        for (size_t k = 0; k < 3; ++k) {
            try {
                ProSelection sel = resolve(ref_obj["surfaces"][k]);
                ProModelitem mi = {};
                ProError ic = ProSelectionModelitemGet(sel, &mi);
                ProSelectionFree(&sel);
                if (ic != PRO_TK_NO_ERROR || mi.type != PRO_SURFACE)
                    continue;
                ProSurface surf = nullptr;
                if (ProSurfaceInit((ProSolid)board, mi.id, &surf) != PRO_TK_NO_ERROR)
                    continue;
                ProSrftype stype = PRO_SRF_NONE;
                ProSurfaceTypeGet(surf, &stype);
                J rec = {{"role",
                          k == 2 ? "replace_surface" : ("side_surface_" + std::to_string(k + 1))},
                         {"surface_id", mi.id},
                         {"type_name", surf_type_name(stype)}};
                double area = 0.0;
                if (ProSurfaceAreaEval(surf, &area) == PRO_TK_NO_ERROR && area >= 0.0)
                    rec["area_mm2"] = area * mm_scale * mm_scale;
                sinfo.push_back(std::move(rec));
            } catch (...) {
            }
        }
        out["surfaces"] = std::move(sinfo);
    }
    return out;
}

static std::string format_full_round_error_suffix(const J &fr) {
    std::string suffix = " (full_round, failed_reference_index=0";
    if (fr.contains("edge_ids") && fr["edge_ids"].is_array() && fr["edge_ids"].size() == 2) {
        suffix += ", edges=[" + std::to_string(fr["edge_ids"][0].get<int>()) + "," +
                  std::to_string(fr["edge_ids"][1].get<int>()) + "]";
    }
    if (fr.contains("edge_distance_min_mm") && fr["edge_distance_min_mm"].is_number()) {
        char dbuf[96];
        std::snprintf(dbuf, sizeof(dbuf), ", edge_distance_min_mm=%.4g",
                      fr["edge_distance_min_mm"].get<double>());
        suffix += dbuf;
    }
    if (fr.contains("edge_distance_max_mm") && fr["edge_distance_max_mm"].is_number()) {
        char dbuf[96];
        std::snprintf(dbuf, sizeof(dbuf), ", edge_distance_max_mm=%.4g",
                      fr["edge_distance_max_mm"].get<double>());
        suffix += dbuf;
    }
    if (fr.contains("shared_surface_ids") && fr["shared_surface_ids"].is_array()) {
        suffix += ", shared_surface_ids=" + fr["shared_surface_ids"].dump();
        if (fr["shared_surface_ids"].empty())
            suffix += " (the two edges do not share a common band surface; use the "
                      "3-surface form {surfaces:[side1,side2,band]} or verify both edges "
                      "bound the same end face)";
    }
    if (fr.contains("surfaces") && fr["surfaces"].is_array())
        suffix += ", surfaces=" + fr["surfaces"].dump();
    suffix += ")";
    return suffix;
}

static std::string degenerate_full_round_guidance(double size_mm, const DegenerateRoundPair &pair) {
    char buf[640];
    std::snprintf(
        buf, sizeof(buf),
        "edges %d and %d are %.4g mm apart, which is 2*requested size (%.4g mm): the radius "
        "consumes the full local width, so this is a degenerate full round, not a smaller "
        "fillet. Resubmit with surface_type='full_round' and references=[{\"edges\": "
        "[{\"kind\": \"edge\", \"id\": %d}, {\"kind\": \"edge\", \"id\": %d}]}] (omit size "
        "or keep it only as an echo), or supply the three surfaces [side1, side2, end_band] "
        "for a surface full round; alternatively reduce size below %.4g mm.",
        pair.a, pair.b, pair.distance_mm, size_mm, pair.a, pair.b, pair.distance_mm * 0.5);
    return buf;
}
