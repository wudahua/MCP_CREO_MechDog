#pragma once
#include <ProPoint.h>
#include <ProWindows.h>
#include "toolkit_raii.h"

#include "panel_control_macro.h"

static J panel_create_control(int curve_id, double t, int group, int index) {
    ProCurve curve;
    CK(ProCurveInit((ProSolid)board, curve_id, &curve));
    double total = 0, partial = 0;
    CK(ProCurveLengthEval(curve, &total));
    if (!std::isfinite(total) || total <= 1e-7)
        throw std::runtime_error("PANEL_CP_DEGENERATE");
    if (t > 0 && t < 1)
        CK(ProCurveLengthT1T2Eval(curve, 0, t, &partial));
    const double ratio = t == 1 ? 1 : partial / total;
    if (!std::isfinite(ratio) || ratio < 0 || ratio > 1)
        throw std::runtime_error("PANEL_CP_RATIO");
    ProVector xyz;
    CK(ProCurveXyzdataEval(curve, t, xyz, nullptr, nullptr));
    mechdog::raii::ProElementHandle root(node(nullptr, PRO_E_FEATURE_TREE));
    integer(root.get(), PRO_E_FEATURE_TYPE, PRO_FEAT_DATUM_POINT);
    integer(root.get(), PRO_E_DPOINT_TYPE, PRO_DPOINT_TYPE_GENERAL);
    auto point = node(node(root.get(), PRO_E_DPOINT_POINTS_ARRAY), PRO_E_DPOINT_POINT);
    auto name = "MCP_CP_" + std::to_string(curve_id) + "_" + std::to_string(group);
    text(point, PRO_E_DPOINT_POINT_NAME, wide(name).c_str());
    auto placement = node(node(point, PRO_E_DPOINT_PLA_CONSTRAINTS), PRO_E_DPOINT_PLA_CONSTRAINT);
    mechdog::raii::ProSelectionHandle sel(selection(curve_id, PRO_CURVE));
    ref(placement, PRO_E_DPOINT_PLA_CONSTR_REF, sel.get());
    integer(placement, PRO_E_DPOINT_PLA_CONSTR_TYPE, PRO_DTMPNT_CONSTR_TYPE_ON);
    auto dim = node(node(point, PRO_E_DPOINT_DIM_CONSTRAINTS), PRO_E_DPOINT_DIM_CONSTRAINT);
    ref(dim, PRO_E_DPOINT_DIM_CONSTR_REF, sel.get());
    integer(dim, PRO_E_DPOINT_DIM_CONSTR_TYPE, PRO_DTMPNT_CONSTR_TYPE_RATIO);
    real(dim, PRO_E_DPOINT_DIM_CONSTR_VAL, ratio);
    ProFeature f = create(root.get());
    J ids = J::array();
    CK(ProFeatureGeomitemVisit(&f, PRO_POINT, collect_geom_ids, nullptr, &ids));
    if (ids.size() != 1)
        throw std::runtime_error("PANEL_CP_POINT_COUNT");
    int pid = ids.at(0).at("id");
    ProPoint pt;
    CK(ProPointInit((ProSolid)board, pid, &pt));
    ProVector actual;
    CK(ProPointCoordGet(pt, actual));
    for (int d = 0; d < 3; ++d)
        if (!std::isfinite(actual[d] - xyz[d]) || std::abs(actual[d] - xyz[d]) > 1e-6)
            throw std::runtime_error("PANEL_CP_LOCATION");
    return {{"kind", "point"}, {"feature_id", f.id},
            {"point_id", pid}, {"section", index},
            {"set", group},    {"t", t},
            {"ratio", ratio},  {"xyz", {actual[0], actual[1], actual[2]}}};
}

static void panel_check_control_parents(const J &features, const J &staged) {
    for (const auto &f : features) {
        if (f.at("id") != staged.at("feature_id"))
            continue;
        auto parents = panel_id_set(f.at("parent_ids"));
        for (const auto &cp : staged.at("control_points"))
            if (!parents.count(cp.at("feature_id").get<int>()))
                throw std::runtime_error("PANEL_CP_NOT_BOUND");
        return;
    }
    throw std::runtime_error("PANEL_CP_NO_LOFT");
}
