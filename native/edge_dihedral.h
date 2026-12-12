#pragma once
// FEAT-158 (P2-2): edge dihedral angle & coplanar seam evaluation extracted from
// geometry_selectors.cpp to keep translation unit line counts under the native layout gate.

#include "generic_internal.h"
#include <ProEdge.h>
#include <ProSurface.h>
#include <algorithm>
#include <cmath>

struct EdgeDihedralInfo {
    bool valid = false;
    double dihedral_deg = 0.0;
    bool both_planar = false;
};

static EdgeDihedralInfo eval_edge_dihedral_info(int edge_id) {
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
    if (ProEdgeXyzdataEval(eh, 0.5, pt, d1, d2, dir) != PRO_TK_NO_ERROR)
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
    double cos_a =
        std::fabs((norm1[0] * norm2[0] + norm1[1] * norm2[1] + norm1[2] * norm2[2]) / (l1 * l2));
    cos_a = std::min(1.0, std::max(0.0, cos_a));
    constexpr double kRadToDeg = 180.0 / 3.14159265358979323846;
    info.dihedral_deg = std::acos(cos_a) * kRadToDeg;
    info.valid = true;
    return info;
}
