#pragma once
// FEAT-158 (P2-2): edge dihedral angle & coplanar seam evaluation extracted from
// geometry_selectors.cpp to keep translation unit line counts under the native layout gate.

#include "generic_internal.h"
#include <ProEdge.h>
#include <ProSurface.h>
#include <algorithm>
#include <cmath>

#include <string>

struct EdgeDihedralInfo {
    bool valid = false;
    double dihedral_deg = 0.0;
    double normal_dot = 0.0;
    bool both_planar = false;
    std::string convexity = "unknown";
};

static EdgeDihedralInfo eval_edge_dihedral_info(int edge_id, double parameter = 0.5) {
    EdgeDihedralInfo info;
    ProEdge eh = nullptr;
    if (ProEdgeInit((ProSolid)board, edge_id, &eh) != PRO_TK_NO_ERROR || !eh)
        return info;
    ProEdge n1 = nullptr, n2 = nullptr;
    ProSurface s1 = nullptr, s2 = nullptr;
    if (ProEdgeNeighborsGet(eh, &n1, &n2, &s1, &s2) != PRO_TK_NO_ERROR || !s1 || !s2)
        return info;
    ProSrftype t1 = PRO_SRF_NONE, t2 = PRO_SRF_NONE;
    ProSurfaceTypeGet(s1, &t1);
    ProSurfaceTypeGet(s2, &t2);
    info.both_planar = (t1 == PRO_SRF_PLANE && t2 == PRO_SRF_PLANE);
    ProVector pt = {}, d1 = {}, d2 = {}, dir = {};
    if (ProEdgeXyzdataEval(eh, parameter, pt, d1, d2, dir) != PRO_TK_NO_ERROR)
        return info;
    ProUvParam uv1 = {}, uv2 = {};
    ProVector xyz1 = {}, du1[2] = {}, dv1[3] = {}, norm1 = {};
    ProVector xyz2 = {}, du2[2] = {}, dv2[3] = {}, norm2 = {};
    if (ProSurfaceParamEval((ProSolid)board, s1, pt, uv1) != PRO_TK_NO_ERROR ||
        ProSurfaceXyzdataEval(s1, uv1, xyz1, du1, dv1, norm1) != PRO_TK_NO_ERROR)
        return info;
    if (ProSurfaceParamEval((ProSolid)board, s2, pt, uv2) != PRO_TK_NO_ERROR ||
        ProSurfaceXyzdataEval(s2, uv2, xyz2, du2, dv2, norm2) != PRO_TK_NO_ERROR)
        return info;
    double l1 = std::sqrt(norm1[0] * norm1[0] + norm1[1] * norm1[1] + norm1[2] * norm1[2]);
    double l2 = std::sqrt(norm2[0] * norm2[0] + norm2[1] * norm2[1] + norm2[2] * norm2[2]);
    if (l1 <= 1e-12 || l2 <= 1e-12)
        return info;
    const double u1[3] = {norm1[0] / l1, norm1[1] / l1, norm1[2] / l1};
    const double u2[3] = {norm2[0] / l2, norm2[1] / l2, norm2[2] / l2};
    info.normal_dot = u1[0] * u2[0] + u1[1] * u2[1] + u1[2] * u2[2];
    double cos_a = std::fabs(info.normal_dot);
    cos_a = std::min(1.0, std::max(0.0, cos_a));
    constexpr double kRadToDeg = 180.0 / 3.14159265358979323846;
    info.dihedral_deg = std::acos(cos_a) * kRadToDeg;
    if (info.dihedral_deg < 1.0 || info.dihedral_deg > 179.0) {
        info.convexity = "tangent";
    } else {
        const double tlen = std::sqrt(dir[0] * dir[0] + dir[1] * dir[1] + dir[2] * dir[2]);
        int dir1 = 1;
        if (tlen > 1e-12 && ProEdgeDirGet(eh, s1, &dir1) == PRO_TK_NO_ERROR) {
            const double sgn = (dir1 == PRO_EDGE_OPPOSITE_DIRECTION) ? -1.0 : 1.0;
            const double et[3] = {sgn * dir[0] / tlen, sgn * dir[1] / tlen, sgn * dir[2] / tlen};
            const double b1[3] = {u1[1] * et[2] - u1[2] * et[1], u1[2] * et[0] - u1[0] * et[2],
                                  u1[0] * et[1] - u1[1] * et[0]};
            const double cvx_dot = u2[0] * b1[0] + u2[1] * b1[1] + u2[2] * b1[2];
            if (cvx_dot > 1e-3)
                info.convexity = "convex";
            else if (cvx_dot < -1e-3)
                info.convexity = "concave";
        }
    }
    info.valid = true;
    return info;
}

static bool edge_filter_needs_dihedral(const J &filter) {
    const bool ete = filter.contains("exclude_tangent_edges") &&
                     filter.at("exclude_tangent_edges").is_boolean() &&
                     filter.at("exclude_tangent_edges").get<bool>();
    const bool ece = filter.contains("exclude_coplanar_edges") &&
                     filter.at("exclude_coplanar_edges").is_boolean() &&
                     filter.at("exclude_coplanar_edges").get<bool>();
    const bool hmin =
        filter.contains("min_dihedral_deg") && filter.at("min_dihedral_deg").is_number();
    const bool hmax =
        filter.contains("max_dihedral_deg") && filter.at("max_dihedral_deg").is_number();
    const bool hcvx = filter.contains("convexity") && filter.at("convexity").is_string() &&
                      !filter.at("convexity").get<std::string>().empty();
    return ete || ece || hmin || hmax || hcvx;
}

static bool edge_passes_dihedral_filter(const J &filter, const EdgeDihedralInfo &dinfo) {
    const bool ete = filter.contains("exclude_tangent_edges") &&
                     filter.at("exclude_tangent_edges").is_boolean() &&
                     filter.at("exclude_tangent_edges").get<bool>();
    const bool ece = filter.contains("exclude_coplanar_edges") &&
                     filter.at("exclude_coplanar_edges").is_boolean() &&
                     filter.at("exclude_coplanar_edges").get<bool>();
    const bool hmin =
        filter.contains("min_dihedral_deg") && filter.at("min_dihedral_deg").is_number();
    const bool hmax =
        filter.contains("max_dihedral_deg") && filter.at("max_dihedral_deg").is_number();
    const std::string want_cvx =
        (filter.contains("convexity") && filter.at("convexity").is_string())
            ? filter.at("convexity").get<std::string>()
            : std::string();
    if (!dinfo.valid)
        return want_cvx.empty();
    if (ete && dinfo.dihedral_deg <= 1.0)
        return false;
    if (ece && dinfo.both_planar && dinfo.dihedral_deg <= 1.0)
        return false;
    if (hmin && dinfo.dihedral_deg < filter.at("min_dihedral_deg").get<double>())
        return false;
    if (hmax && dinfo.dihedral_deg > filter.at("max_dihedral_deg").get<double>())
        return false;
    if (!want_cvx.empty() && dinfo.convexity != want_cvx)
        return false;
    return true;
}
