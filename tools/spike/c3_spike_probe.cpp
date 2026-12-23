// C3 Spike standalone read-only Pro/TOOLKIT probe (MIT).
// Zero edits to production native/*.cpp or creo_worker.exe.
// NEVER calls ProMdlSave; Insert Mode runs strictly on an in-memory copy
// created via ProMdlnameCopy and erased via ProMdlErase.
//
// Usage:
//   c3_spike_probe.exe <spike14|spike2|spike3> <prt_path> <out_json_path>

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>

#include <Pro2dEntdef.h>
#include <ProArray.h>
#include <ProAxis.h>
#include <ProChamfer.h>
#include <ProCollect.h>
#include <ProContour.h>
#include <ProCore.h>
#include <ProCrvcollection.h>
#include <ProEdge.h>
#include <ProElemId.h>
#include <ProElement.h>
#include <ProExtrude.h>
#include <ProFeatType.h>
#include <ProFeature.h>
#include <ProGeomitem.h>
#include <ProGeomitemdata.h>
#include <ProMdl.h>
#include <ProModelitem.h>
#include <ProObjects.h>
#include <ProReference.h>
#include <ProRevolve.h>
#include <ProRound.h>
#include <ProSecConstr.h>
#include <ProSecdim.h>
#include <ProSecdimType.h>
#include <ProSection.h>
#include <ProSelection.h>
#include <ProSizeConst.h>
#include <ProSolid.h>
#include <ProSurface.h>
#include <ProToolkit.h>
#include <ProUtil.h>

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <string>
#include <vector>

#include "third_party/json.hpp"

using J = nlohmann::json;

namespace {

constexpr double kPi = 3.14159265358979323846;

using Vec3 = std::array<double, 3>;

Vec3 v_add(const Vec3 &a, const Vec3 &b) {
    return {a[0] + b[0], a[1] + b[1], a[2] + b[2]};
}
Vec3 v_sub(const Vec3 &a, const Vec3 &b) {
    return {a[0] - b[0], a[1] - b[1], a[2] - b[2]};
}
Vec3 v_scale(const Vec3 &a, double s) {
    return {a[0] * s, a[1] * s, a[2] * s};
}
double v_dot(const Vec3 &a, const Vec3 &b) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}
Vec3 v_cross(const Vec3 &a, const Vec3 &b) {
    return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]};
}
double v_norm(const Vec3 &a) {
    return std::sqrt(v_dot(a, a));
}
bool v_normalize(const Vec3 &a, Vec3 &out) {
    double n = v_norm(a);
    if (!std::isfinite(n) || n < 1e-12)
        return false;
    out = v_scale(a, 1.0 / n);
    return true;
}

J vec3_json(const Vec3 &v) {
    return J::array({v[0], v[1], v[2]});
}

std::string utf8_from_wide(const std::wstring &s) {
    if (s.empty())
        return {};
    int n = WideCharToMultiByte(CP_UTF8, 0, s.data(), (int)s.size(), nullptr, 0, nullptr, nullptr);
    std::string out(n, '\0');
    WideCharToMultiByte(CP_UTF8, 0, s.data(), (int)s.size(), &out[0], n, nullptr, nullptr);
    return out;
}

std::wstring wide_from_utf8(const std::string &s) {
    if (s.empty())
        return {};
    int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(), nullptr, 0);
    std::wstring out(n, L'\0');
    MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(), &out[0], n);
    return out;
}

std::string feat_type_name(ProFeattype t) {
    switch (t) {
    case PRO_FEAT_PROTRUSION:
        return "PRO_FEAT_PROTRUSION";
    case PRO_FEAT_CUT:
        return "PRO_FEAT_CUT";
    case PRO_FEAT_ROUND:
        return "PRO_FEAT_ROUND";
    case PRO_FEAT_CHAMFER:
        return "PRO_FEAT_CHAMFER";
    case PRO_FEAT_DATUM:
        return "PRO_FEAT_DATUM";
    case PRO_FEAT_DATUM_AXIS:
        return "PRO_FEAT_DATUM_AXIS";
    case PRO_FEAT_DATUM_POINT:
        return "PRO_FEAT_DATUM_POINT";
    case PRO_FEAT_CSYS:
        return "PRO_FEAT_CSYS";
    case PRO_FEAT_CURVE:
        return "PRO_FEAT_CURVE";
    case PRO_FEAT_HOLE:
        return "PRO_FEAT_HOLE";
    case PRO_FEAT_SHELL:
        return "PRO_FEAT_SHELL";
    case PRO_FEAT_RIB:
        return "PRO_FEAT_RIB";
    case PRO_FEAT_FIRST_FEAT:
        return "PRO_FEAT_FIRST_FEAT";
    default:
        return "FEAT_TYPE_" + std::to_string((int)t);
    }
}

std::string constr_type_name(ProConstraintType t) {
    switch (t) {
    case PRO_CONSTRAINT_SAME_POINT:
        return "SAME_POINT";
    case PRO_CONSTRAINT_HORIZONTAL_ENT:
        return "HORIZONTAL_ENT";
    case PRO_CONSTRAINT_VERTICAL_ENT:
        return "VERTICAL_ENT";
    case PRO_CONSTRAINT_PNT_ON_ENT:
        return "PNT_ON_ENT";
    case PRO_CONSTRAINT_TANGENT_ENTS:
        return "TANGENT_ENTS";
    case PRO_CONSTRAINT_ORTHOG_ENTS:
        return "ORTHOG_ENTS";
    case PRO_CONSTRAINT_EQUAL_RADII:
        return "EQUAL_RADII";
    case PRO_CONSTRAINT_PARALLEL_ENTS:
        return "PARALLEL_ENTS";
    case PRO_CONSTRAINT_EQUAL_SEGMENTS:
        return "EQUAL_SEGMENTS";
    case PRO_CONSTRAINT_COLLINEAR_LINES:
        return "COLLINEAR_LINES";
    case PRO_CONSTRAINT_SYMMETRY:
        return "SYMMETRY";
    case PRO_CONSTRAINT_SAME_COORD:
        return "SAME_COORD";
    case PRO_CONSTRAINT_SAME_Y_COORD:
        return "SAME_Y_COORD";
    case PRO_CONSTRAINT_SAME_X_COORD:
        return "SAME_X_COORD";
    case PRO_CONSTRAINT_MIDDLE_POINT:
        return "MIDDLE_POINT";
    case PRO_CONSTRAINT_EQUAL_CURVATURE:
        return "EQUAL_CURVATURE";
    default:
        return "UNKNOWN_" + std::to_string((int)t);
    }
}

std::string secdim_type_name(ProSecdimType t) {
    switch (t) {
    case PRO_TK_DIM_LINE:
        return "DIM_LINE";
    case PRO_TK_DIM_LINE_LINE:
        return "DIM_LINE_LINE";
    case PRO_TK_DIM_LINE_POINT:
        return "DIM_LINE_POINT";
    case PRO_TK_DIM_PNT_PNT:
        return "DIM_PNT_PNT";
    case PRO_TK_DIM_DIA:
        return "DIM_DIA";
    case PRO_TK_DIM_RAD:
        return "DIM_RAD";
    case PRO_TK_DIM_LINES_ANGLE:
        return "DIM_LINES_ANGLE";
    case PRO_TK_DIM_ARC_ANGLE:
        return "DIM_ARC_ANGLE";
    default:
        return "DIM_TYPE_" + std::to_string((int)t);
    }
}

std::string srf_type_name(ProSrftype t) {
    switch (t) {
    case PRO_SRF_PLANE:
        return "PLANE";
    case PRO_SRF_CYL:
        return "CYLINDER";
    case PRO_SRF_CONE:
        return "CONE";
    case PRO_SRF_TORUS:
        return "TORUS";
    case PRO_SRF_SPL:
        return "SPLINE";
    case PRO_SRF_B_SPL:
        return "B_SPLINE";
    default:
        return "SRF_" + std::to_string((int)t);
    }
}

std::string feat_name_utf8(ProFeature *f) {
    ProName nm = {};
    if (ProModelitemNameGet((ProModelitem *)f, nm) == PRO_TK_NO_ERROR)
        return utf8_from_wide(std::wstring(nm));
    return {};
}

ProError elem_child(ProElement parent, ProElemId id, ProElement *out) {
    ProElempath path = nullptr;
    ProError err = ProElempathAlloc(&path);
    if (err != PRO_TK_NO_ERROR)
        return err;
    ProElempathItem item;
    item.type = PRO_ELEM_PATH_ITEM_TYPE_ID;
    item.path_item.elem_id = id;
    err = ProElempathDataSet(path, &item, 1);
    if (err == PRO_TK_NO_ERROR)
        err = ProElemtreeElementGet(parent, path, out);
    ProElempathFree(&path);
    return err;
}

ProError elem_path(ProElement root, const std::vector<ProElemId> &ids, ProElement *out) {
    ProElempath path = nullptr;
    ProError err = ProElempathAlloc(&path);
    if (err != PRO_TK_NO_ERROR)
        return err;
    std::vector<ProElempathItem> items(ids.size());
    for (size_t i = 0; i < ids.size(); ++i) {
        items[i].type = PRO_ELEM_PATH_ITEM_TYPE_ID;
        items[i].path_item.elem_id = ids[i];
    }
    err = ProElempathDataSet(path, items.data(), (int)items.size());
    if (err == PRO_TK_NO_ERROR)
        err = ProElemtreeElementGet(root, path, out);
    ProElempathFree(&path);
    return err;
}

bool get_elem_int(ProElement root, const std::vector<ProElemId> &ids, int &out) {
    ProElement e = nullptr;
    if (elem_path(root, ids, &e) != PRO_TK_NO_ERROR || !e)
        return false;
    return ProElementIntegerGet(e, nullptr, &out) == PRO_TK_NO_ERROR;
}

bool get_elem_double(ProElement root, const std::vector<ProElemId> &ids, double &out) {
    ProElement e = nullptr;
    if (elem_path(root, ids, &e) != PRO_TK_NO_ERROR || !e)
        return false;
    return ProElementDoubleGet(e, nullptr, &out) == PRO_TK_NO_ERROR;
}

std::string get_elem_wstring(ProElement root, const std::vector<ProElemId> &ids) {
    ProElement e = nullptr;
    if (elem_path(root, ids, &e) != PRO_TK_NO_ERROR || !e)
        return {};
    wchar_t *ws = nullptr;
    if (ProElementWstringGet(e, nullptr, &ws) == PRO_TK_NO_ERROR && ws) {
        std::string s = utf8_from_wide(ws);
        ProWstringFree(ws);
        return s;
    }
    return {};
}

Vec3 xform_2d_to_3d(const ProMatrix loc, double u, double v) {
    return {
        loc[3][0] + u * loc[0][0] + v * loc[1][0],
        loc[3][1] + u * loc[0][1] + v * loc[1][1],
        loc[3][2] + u * loc[0][2] + v * loc[1][2],
    };
}

ProError collect_feats_cb(ProFeature *f, ProError status, ProAppData data) {
    (void)status;
    auto *vec = static_cast<std::vector<ProFeature> *>(data);
    vec->push_back(*f);
    return PRO_TK_NO_ERROR;
}

ProError collect_surfs_cb(ProGeomitem *item, ProError status, ProAppData data) {
    (void)status;
    auto *vec = static_cast<std::vector<ProSurface> *>(data);
    ProSurface srf = nullptr;
    if (ProGeomitemToSurface(item, &srf) == PRO_TK_NO_ERROR && srf)
        vec->push_back(srf);
    return PRO_TK_NO_ERROR;
}

ProError collect_edges_cb(ProEdge edge, ProError status, ProAppData data) {
    (void)status;
    auto *vec = static_cast<std::vector<ProEdge> *>(data);
    vec->push_back(edge);
    return PRO_TK_NO_ERROR;
}

ProError collect_contours_cb(ProContour contour, ProError status, ProAppData data) {
    (void)status;
    auto *vec = static_cast<std::vector<ProContour> *>(data);
    vec->push_back(contour);
    return PRO_TK_NO_ERROR;
}

std::vector<ProFeature> get_all_features(ProSolid solid) {
    std::vector<ProFeature> feats;
    ProSolidFeatVisit(solid, collect_feats_cb, nullptr, &feats);
    return feats;
}

// ---------------------------------------------------------------------------
// Spike 1 + Spike 4: Section 2D geometry, 3D frame, constraints, dimensions
// ---------------------------------------------------------------------------
J dump_section(ProSection section) {
    J out = J::object();
    ProMatrix loc = {};
    ProError loc_err = ProSectionLocationGet(section, loc);
    out["location_error"] = (int)loc_err;
    if (loc_err == PRO_TK_NO_ERROR) {
        J mat = J::array();
        for (int r = 0; r < 4; ++r)
            mat.push_back(J::array({loc[r][0], loc[r][1], loc[r][2], loc[r][3]}));
        out["location_matrix_row_vec"] = mat;
        out["frame"] = {
            {"origin_mm", J::array({loc[3][0], loc[3][1], loc[3][2]})},
            {"xdir", J::array({loc[0][0], loc[0][1], loc[0][2]})},
            {"ydir", J::array({loc[1][0], loc[1][1], loc[1][2]})},
            {"zdir", J::array({loc[2][0], loc[2][1], loc[2][2]})},
        };
    }

    // Entities
    J ents = J::array();
    ProIntlist ids = nullptr;
    int count = 0;
    ProError id_err = ProSectionEntityIdsGet(section, &ids, &count);
    out["entity_ids_error"] = (int)id_err;
    if (id_err == PRO_TK_NO_ERROR) {
        for (int i = 0; i < count; ++i) {
            int eid = ids[i];
            Pro2dEntdef *def = nullptr;
            if (ProSectionEntityGet(section, eid, &def) != PRO_TK_NO_ERROR || !def) {
                ents.push_back({{"id", eid}, {"error", "ProSectionEntityGet_failed"}});
                continue;
            }
            ProBoolean is_constr = PRO_B_FALSE;
            ProSectionEntityIsConstruction(section, eid, &is_constr);
            J ej = {
                {"id", eid},
                {"type_int", (int)def->type},
                {"is_construction", is_constr == PRO_B_TRUE},
            };
            if (def->type == PRO_2D_POINT || def->type == PRO_2D_COORD_SYS) {
                auto *p = (Pro2dPointdef *)def;
                ej["kind"] = def->type == PRO_2D_POINT ? "point" : "coord_sys";
                ej["pnt_2d"] = J::array({p->pnt[0], p->pnt[1]});
                if (loc_err == PRO_TK_NO_ERROR)
                    ej["pnt_3d_mm"] = vec3_json(xform_2d_to_3d(loc, p->pnt[0], p->pnt[1]));
            } else if (def->type == PRO_2D_LINE || def->type == PRO_2D_CENTER_LINE) {
                auto *l = (Pro2dLinedef *)def;
                ej["kind"] = def->type == PRO_2D_LINE ? "line" : "centerline";
                ej["end1_2d"] = J::array({l->end1[0], l->end1[1]});
                ej["end2_2d"] = J::array({l->end2[0], l->end2[1]});
                if (loc_err == PRO_TK_NO_ERROR) {
                    ej["end1_3d_mm"] = vec3_json(xform_2d_to_3d(loc, l->end1[0], l->end1[1]));
                    ej["end2_3d_mm"] = vec3_json(xform_2d_to_3d(loc, l->end2[0], l->end2[1]));
                }
            } else if (def->type == PRO_2D_CIRCLE) {
                auto *c = (Pro2dCircledef *)def;
                ej["kind"] = "circle";
                ej["center_2d"] = J::array({c->center[0], c->center[1]});
                ej["radius_mm"] = c->radius;
                if (loc_err == PRO_TK_NO_ERROR)
                    ej["center_3d_mm"] = vec3_json(xform_2d_to_3d(loc, c->center[0], c->center[1]));
            } else if (def->type == PRO_2D_ARC) {
                auto *a = (Pro2dArcdef *)def;
                ej["kind"] = "arc";
                ej["center_2d"] = J::array({a->center[0], a->center[1]});
                ej["radius_mm"] = a->radius;
                ej["start_angle_rad"] = a->start_angle;
                ej["end_angle_rad"] = a->end_angle;
                ej["start_angle_deg"] = a->start_angle * 180.0 / kPi;
                ej["end_angle_deg"] = a->end_angle * 180.0 / kPi;
                if (loc_err == PRO_TK_NO_ERROR)
                    ej["center_3d_mm"] = vec3_json(xform_2d_to_3d(loc, a->center[0], a->center[1]));
            } else if (def->type == PRO_2D_SPLINE) {
                auto *sp = (Pro2dSplinedef *)def;
                ej["kind"] = "spline";
                ej["tangency_type"] = (int)sp->tangency_type;
                ej["n_points"] = (int)sp->n_points;
                J pts2 = J::array();
                J pts3 = J::array();
                for (unsigned int k = 0; k < sp->n_points && sp->point_arr; ++k) {
                    pts2.push_back(J::array({sp->point_arr[k][0], sp->point_arr[k][1]}));
                    if (loc_err == PRO_TK_NO_ERROR)
                        pts3.push_back(vec3_json(
                            xform_2d_to_3d(loc, sp->point_arr[k][0], sp->point_arr[k][1])));
                }
                ej["points_2d"] = pts2;
                if (loc_err == PRO_TK_NO_ERROR)
                    ej["points_3d_mm"] = pts3;
            } else if (def->type == PRO_2D_B_SPLINE) {
                auto *bs = (Pro2dBSplinedef *)def;
                ej["kind"] = "b_spline";
                ej["degree"] = bs->degree;
                ej["num_knots"] = bs->num_knots;
                ej["num_c_points"] = bs->num_c_points;
                J knots = J::array();
                for (int k = 0; k < bs->num_knots && bs->params; ++k)
                    knots.push_back(bs->params[k]);
                J cpts2 = J::array();
                J cpts3 = J::array();
                for (int k = 0; k < bs->num_c_points && bs->c_pnts; ++k) {
                    cpts2.push_back(J::array({bs->c_pnts[k][0], bs->c_pnts[k][1]}));
                    if (loc_err == PRO_TK_NO_ERROR)
                        cpts3.push_back(
                            vec3_json(xform_2d_to_3d(loc, bs->c_pnts[k][0], bs->c_pnts[k][1])));
                }
                ej["knots"] = knots;
                ej["control_points_2d"] = cpts2;
                if (loc_err == PRO_TK_NO_ERROR)
                    ej["control_points_3d_mm"] = cpts3;
            } else {
                ej["kind"] = "other_" + std::to_string((int)def->type);
            }
            ents.push_back(ej);
        }
        if (ids)
            ProArrayFree((ProArray *)&ids);
    }
    out["entities"] = ents;

    // Spike 4: Constraints
    J constrs = J::array();
    ProIntlist cids = nullptr;
    int ccount = 0;
    ProError c_err = ProSectionConstraintsIdsGet(section, &cids, &ccount);
    out["constraint_ids_error"] = (int)c_err;
    if (c_err == PRO_TK_NO_ERROR) {
        for (int i = 0; i < ccount; ++i) {
            ProConstraintType ctype = PRO_CONSTRAINT_TYPE_UNKNOWN;
            ProConstraintStatus cstatus = PRO_TK_CONSTRAINT_DENIED;
            int n = 0;
            int *entities = nullptr;
            ProSectionPointType *points = nullptr;
            ProError g_err = ProSectionConstraintsGet(section, cids[i], &ctype, &cstatus, &n,
                                                      &entities, &points);
            if (g_err != PRO_TK_NO_ERROR) {
                constrs.push_back({{"id", cids[i]}, {"error", (int)g_err}});
                continue;
            }
            J e_arr = J::array();
            J p_arr = J::array();
            for (int j = 0; j < n; ++j) {
                e_arr.push_back(entities ? entities[j] : -1);
                p_arr.push_back(points ? (int)points[j] : -1);
            }
            constrs.push_back({
                {"id", cids[i]},
                {"type_int", (int)ctype},
                {"type_name", constr_type_name(ctype)},
                {"status_enabled", cstatus == PRO_TK_CONSTRAINT_ENABLED},
                {"entity_ids", e_arr},
                {"point_types", p_arr},
            });
            if (entities)
                ProArrayFree((ProArray *)&entities);
            if (points)
                ProArrayFree((ProArray *)&points);
        }
        if (cids)
            ProArrayFree((ProArray *)&cids);
    }
    out["constraints"] = constrs;

    // Spike 4: Section dimensions
    J dims = J::array();
    ProIntlist dids = nullptr;
    int dcount = 0;
    ProError d_err = ProSecdimIdsGet(section, &dids, &dcount);
    out["secdim_ids_error"] = (int)d_err;
    if (d_err == PRO_TK_NO_ERROR) {
        for (int i = 0; i < dcount; ++i) {
            ProSecdimType dtype = PRO_TK_DIM_LINE;
            double dval = 0.0;
            ProError t_err = ProSecdimTypeGet(section, dids[i], &dtype);
            ProError v_err = ProSecdimValueGet(section, dids[i], &dval);
            dims.push_back({
                {"id", dids[i]},
                {"type_int", (int)dtype},
                {"type_name", secdim_type_name(dtype)},
                {"type_error", (int)t_err},
                {"value_error", (int)v_err},
                {"value", dval},
            });
        }
        if (dids)
            ProArrayFree((ProArray *)&dids);
    }
    out["secdims"] = dims;
    return out;
}

J run_spike14(ProSolid solid) {
    J features_out = J::array();
    J inventory = J::array();
    for (ProFeature &f : get_all_features(solid)) {
        ProFeattype ftype = PRO_FEAT_FIRST_FEAT;
        ProFeatureTypeGet(&f, &ftype);
        ProSection sec = nullptr;
        std::string method;
        ProError copy_err = ProFeatureSectionCopy(&f, 0, &sec);
        inventory.push_back({
            {"feat_id", f.id},
            {"feat_name", feat_name_utf8(&f)},
            {"feat_type_int", (int)ftype},
            {"feat_type_name", feat_type_name(ftype)},
            {"section_copy_error", (int)copy_err},
        });
        if (copy_err == PRO_TK_NO_ERROR && sec != nullptr) {
            method = "ProFeatureSectionCopy";
            J entry = {
                {"feat_id", f.id},
                {"feat_name", feat_name_utf8(&f)},
                {"feat_type_int", (int)ftype},
                {"feat_type_name", feat_type_name(ftype)},
                {"section_copy_error", (int)copy_err},
                {"extraction_method", method},
                {"section", dump_section(sec)},
            };
            features_out.push_back(entry);
            ProSectionFree(&sec);
            continue;
        }
        // Reset potentially stale handle from failed ProFeatureSectionCopy.
        sec = nullptr;
        // Fallback via elemtree extraction (PRO_E_STD_SECTION / PRO_E_SKETCHER)
        ProElement root = nullptr;
        if (ProFeatureElemtreeExtract(&f, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &root) ==
                PRO_TK_NO_ERROR &&
            root) {
            ProElement sk = nullptr;
            if (elem_path(root, {PRO_E_STD_SECTION, PRO_E_SKETCHER}, &sk) == PRO_TK_NO_ERROR &&
                sk) {
                ProSection tmp = nullptr;
                if (ProElementSpecialvalueGet(sk, nullptr, (ProAppData *)&tmp) ==
                        PRO_TK_NO_ERROR &&
                    tmp) {
                    J entry = {
                        {"feat_id", f.id},
                        {"feat_name", feat_name_utf8(&f)},
                        {"feat_type_int", (int)ftype},
                        {"feat_type_name", feat_type_name(ftype)},
                        {"section_copy_error", (int)copy_err},
                        {"extraction_method", "elemtree_PRO_E_SKETCHER"},
                        {"section", dump_section(tmp)},
                    };
                    features_out.push_back(entry);
                }
            }
            ProFeatureElemtreeFree(&f, root);
        }
    }
    return {{"mode", "spike14"}, {"feature_inventory", inventory}, {"sections", features_out}};
}

// ---------------------------------------------------------------------------
// Spike 2: Extrude & Revolve Element Tree Extraction
// ---------------------------------------------------------------------------
J dump_axis_selection(ProSolid solid, ProElement root, ProElemId elem_id) {
    ProElement e = nullptr;
    if (elem_path(root, {elem_id}, &e) != PRO_TK_NO_ERROR || !e)
        return nullptr;
    ProReference ref = nullptr;
    ProError rerr = ProElementReferenceGet(e, nullptr, &ref);
    if (rerr != PRO_TK_NO_ERROR || !ref)
        return {{"error", (int)rerr}};
    int ref_id = -1;
    ProType ref_type = PRO_TYPE_UNUSED;
    ProReferenceIdGet(ref, &ref_id);
    ProReferenceTypeGet(ref, &ref_type);
    J info = {{"ref_id", ref_id}, {"ref_type", (int)ref_type}};
    ProSelection sel = nullptr;
    if (ProReferenceToSelection(ref, &sel) == PRO_TK_NO_ERROR && sel) {
        ProModelitem mi = {};
        if (ProSelectionModelitemGet(sel, &mi) == PRO_TK_NO_ERROR) {
            info["item_id"] = mi.id;
            info["item_type"] = (int)mi.type;
            ProGeomitemdata *gdata = nullptr;
            if (ProGeomitemdataGet((ProGeomitem *)&mi, &gdata) == PRO_TK_NO_ERROR && gdata) {
                if (mi.type == PRO_AXIS && gdata->data.p_curve_data &&
                    gdata->data.p_curve_data->line.type == PRO_ENT_LINE) {
                    const auto &ln = gdata->data.p_curve_data->line;
                    info["end1_mm"] = J::array({ln.end1[0], ln.end1[1], ln.end1[2]});
                    info["end2_mm"] = J::array({ln.end2[0], ln.end2[1], ln.end2[2]});
                    Vec3 d = {ln.end2[0] - ln.end1[0], ln.end2[1] - ln.end1[1],
                              ln.end2[2] - ln.end1[2]};
                    Vec3 u;
                    if (v_normalize(d, u))
                        info["direction"] = vec3_json(u);
                }
                ProGeomitemdataFree(&gdata);
            }
        }
        ProSelectionFree(&sel);
    }
    ProReferenceFree(ref);
    (void)solid;
    return info;
}

J run_spike2(ProSolid solid) {
    J feats_out = J::array();
    for (ProFeature &f : get_all_features(solid)) {
        ProFeattype ftype = PRO_FEAT_FIRST_FEAT;
        ProFeatureTypeGet(&f, &ftype);
        ProElement root = nullptr;
        ProError err = ProFeatureElemtreeExtract(&f, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &root);
        if (err != PRO_TK_NO_ERROR || !root)
            continue;
        int feat_type_val = -1, feat_form = -1, ext_surf_cut = -1, remove_mat = -1, std_dir = -1;
        get_elem_int(root, {PRO_E_FEATURE_TYPE}, feat_type_val);
        get_elem_int(root, {PRO_E_FEATURE_FORM}, feat_form);
        get_elem_int(root, {PRO_E_EXT_SURF_CUT_SOLID_TYPE}, ext_surf_cut);
        get_elem_int(root, {PRO_E_REMOVE_MATERIAL}, remove_mat);
        get_elem_int(root, {PRO_E_STD_DIRECTION}, std_dir);

        J fj = {
            {"feat_id", f.id},
            {"feat_name", feat_name_utf8(&f)},
            {"feat_type_int", (int)ftype},
            {"feat_type_name", feat_type_name(ftype)},
            {"elemtree_feature_type", feat_type_val},
            {"elemtree_feature_form", feat_form},
            {"std_feature_name", get_elem_wstring(root, {PRO_E_STD_FEATURE_NAME})},
            {"ext_surf_cut_solid_type", ext_surf_cut},
            {"remove_material", remove_mat},
            {"std_direction", std_dir},
        };

        // Extrude depth elements
        int d_from_type = -1, d_to_type = -1;
        double d_from_val = 0.0, d_to_val = 0.0;
        bool has_ext_from =
            get_elem_int(root, {PRO_E_STD_EXT_DEPTH, PRO_E_EXT_DEPTH_FROM, PRO_E_EXT_DEPTH_FROM_TYPE},
                         d_from_type);
        bool has_ext_to =
            get_elem_int(root, {PRO_E_STD_EXT_DEPTH, PRO_E_EXT_DEPTH_TO, PRO_E_EXT_DEPTH_TO_TYPE},
                         d_to_type);
        if (has_ext_from || has_ext_to) {
            bool has_fval = get_elem_double(
                root, {PRO_E_STD_EXT_DEPTH, PRO_E_EXT_DEPTH_FROM, PRO_E_EXT_DEPTH_FROM_VALUE},
                d_from_val);
            bool has_tval = get_elem_double(
                root, {PRO_E_STD_EXT_DEPTH, PRO_E_EXT_DEPTH_TO, PRO_E_EXT_DEPTH_TO_VALUE},
                d_to_val);
            fj["extrude"] = {
                {"depth_from_type", has_ext_from ? J(d_from_type) : J(nullptr)},
                {"depth_from_value_mm", has_fval ? J(d_from_val) : J(nullptr)},
                {"depth_to_type", has_ext_to ? J(d_to_type) : J(nullptr)},
                {"depth_to_value_mm", has_tval ? J(d_to_val) : J(nullptr)},
            };
        }

        // Revolve angle & axis elements
        int a_from_type = -1, a_to_type = -1, rev_axis_opt = -1;
        double a_from_val = 0.0, a_to_val = 0.0;
        bool has_rev_from =
            get_elem_int(root, {PRO_E_REV_ANGLE, PRO_E_REV_ANGLE_FROM, PRO_E_REV_ANGLE_FROM_TYPE},
                         a_from_type);
        bool has_rev_to =
            get_elem_int(root, {PRO_E_REV_ANGLE, PRO_E_REV_ANGLE_TO, PRO_E_REV_ANGLE_TO_TYPE},
                         a_to_type);
        if (has_rev_from || has_rev_to) {
            bool has_fval = get_elem_double(
                root, {PRO_E_REV_ANGLE, PRO_E_REV_ANGLE_FROM, PRO_E_REV_ANGLE_FROM_VAL},
                a_from_val);
            bool has_tval = get_elem_double(
                root, {PRO_E_REV_ANGLE, PRO_E_REV_ANGLE_TO, PRO_E_REV_ANGLE_TO_VAL}, a_to_val);
            bool has_axis_opt = get_elem_int(root, {PRO_E_REVOLVE_AXIS_OPT}, rev_axis_opt);
            fj["revolve"] = {
                {"angle_from_type", has_rev_from ? J(a_from_type) : J(nullptr)},
                {"angle_from_val_deg", has_fval ? J(a_from_val) : J(nullptr)},
                {"angle_to_type", has_rev_to ? J(a_to_type) : J(nullptr)},
                {"angle_to_val_deg", has_tval ? J(a_to_val) : J(nullptr)},
                {"revolve_axis_opt", has_axis_opt ? J(rev_axis_opt) : J(nullptr)},
                {"revolve_axis_ref", dump_axis_selection(solid, root, PRO_E_REVOLVE_AXIS)},
            };
        }

        // Only keep solid/sketch/datum-axis relevant entries
        if (ftype == PRO_FEAT_PROTRUSION || ftype == PRO_FEAT_CUT || fj.contains("extrude") ||
            fj.contains("revolve")) {
            feats_out.push_back(fj);
        }
        ProFeatureElemtreeFree(&f, root);
    }
    return {{"mode", "spike2"}, {"features", feats_out}};
}

// ---------------------------------------------------------------------------
// Spike 3: Consumed Edge Anchor Reconstruction (Strategy 1 & Strategy 2)
// ---------------------------------------------------------------------------
struct RoundCollectionInfo {
    std::vector<int> edge_ids;
    std::vector<int> instr_types;
    std::vector<double> radii_or_legs;
    ProCollection raw_collection = nullptr;
};

RoundCollectionInfo extract_rndch_info(ProFeature *f) {
    RoundCollectionInfo info;
    ProElement root = nullptr;
    if (ProFeatureElemtreeExtract(f, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &root) != PRO_TK_NO_ERROR ||
        !root)
        return info;
    ProElement sets = nullptr;
    if (elem_child(root, PRO_E_RNDCH_SETS, &sets) == PRO_TK_NO_ERROR && sets) {
        ProElement *set_elems = nullptr;
        ProArrayAlloc(0, sizeof(ProElement), 1, (ProArray *)&set_elems);
        if (ProElementArrayGet(sets, nullptr, &set_elems) == PRO_TK_NO_ERROR && set_elems) {
            int n_sets = 0;
            ProArraySizeGet((ProArray)set_elems, &n_sets);
            for (int i = 0; i < n_sets; ++i) {
                ProElement set_el = set_elems[i];
                if (!set_el)
                    continue;
                // Read radius / leg value
                double leg_val = 0.0;
                ProElement radii = nullptr;
                if (elem_child(set_el, PRO_E_RNDCH_RADII, &radii) == PRO_TK_NO_ERROR && radii) {
                    ProElement *rad_elems = nullptr;
                    ProArrayAlloc(0, sizeof(ProElement), 1, (ProArray *)&rad_elems);
                    if (ProElementArrayGet(radii, nullptr, &rad_elems) == PRO_TK_NO_ERROR &&
                        rad_elems) {
                        int nr = 0;
                        ProArraySizeGet((ProArray)rad_elems, &nr);
                        for (int r = 0; r < nr; ++r) {
                            ProElement rad_el = rad_elems[r];
                            if (rad_el &&
                                get_elem_double(rad_el, {PRO_E_RNDCH_LEG1, PRO_E_RNDCH_LEG_VALUE},
                                                leg_val))
                                info.radii_or_legs.push_back(leg_val);
                        }
                    }
                    if (rad_elems)
                        ProArrayFree((ProArray *)&rad_elems);
                }
                // Read references collection
                ProElement refs_el = nullptr;
                if (elem_child(set_el, PRO_E_RNDCH_REFERENCES, &refs_el) == PRO_TK_NO_ERROR &&
                    refs_el) {
                    ProElement coll_el = nullptr;
                    if (elem_child(refs_el, PRO_E_STD_CURVE_COLLECTION_APPL, &coll_el) ==
                            PRO_TK_NO_ERROR &&
                        coll_el) {
                        ProCollection coll = nullptr;
                        if (ProElementCollectionGet(coll_el, nullptr, &coll) == PRO_TK_NO_ERROR &&
                            coll) {
                            ProCrvcollinstr *instrs = nullptr;
                            if (ProCrvcollectionInstructionsGet(coll, &instrs) == PRO_TK_NO_ERROR &&
                                instrs) {
                                int n_ins = 0;
                                ProArraySizeGet((ProArray)instrs, &n_ins);
                                for (int k = 0; k < n_ins; ++k) {
                                    ProCrvcollinstrType itype = PRO_CURVCOLL_EMPTY_INSTR;
                                    ProCrvcollinstrTypeGet(instrs[k], &itype);
                                    info.instr_types.push_back((int)itype);
                                    ProReference *r_arr = nullptr;
                                    if (ProCrvcollinstrReferencesGet(instrs[k], &r_arr) ==
                                            PRO_TK_NO_ERROR &&
                                        r_arr) {
                                        int n_refs = 0;
                                        ProArraySizeGet((ProArray)r_arr, &n_refs);
                                        for (int m = 0; m < n_refs; ++m) {
                                            int rid = -1;
                                            if (ProReferenceIdGet(r_arr[m], &rid) ==
                                                PRO_TK_NO_ERROR)
                                                info.edge_ids.push_back(rid);
                                        }
                                        ProReferencearrayFree(r_arr);
                                    }
                                }
                                ProCrvcollinstrArrayFree(instrs);
                            }
                            if (!info.raw_collection)
                                info.raw_collection = coll;
                            else
                                ProCollectionFree(&coll);
                        }
                    }
                    // Chamfer/edge fallback: PRO_E_RNDCH_REFERENCE_EDGE1
                    ProElement e1 = nullptr;
                    if (elem_child(refs_el, PRO_E_RNDCH_REFERENCE_EDGE1, &e1) == PRO_TK_NO_ERROR &&
                        e1) {
                        ProReference r1 = nullptr;
                        if (ProElementReferenceGet(e1, nullptr, &r1) == PRO_TK_NO_ERROR && r1) {
                            int rid = -1;
                            if (ProReferenceIdGet(r1, &rid) == PRO_TK_NO_ERROR)
                                info.edge_ids.push_back(rid);
                            ProReferenceFree(r1);
                        }
                    }
                }
            }
        }
        if (set_elems)
            ProArrayFree((ProArray *)&set_elems);
    }
    ProFeatureElemtreeFree(f, root);
    // Deduplicate edge_ids preserving order
    std::vector<int> uniq;
    std::set<int> seen;
    for (int id : info.edge_ids) {
        if (seen.insert(id).second)
            uniq.push_back(id);
    }
    info.edge_ids = uniq;
    return info;
}

J intersect_plane_plane(const ProPlanedata &p1, const ProPlanedata &p2,
                        const std::vector<Vec3> &pts) {
    Vec3 o1 = {p1.origin[0], p1.origin[1], p1.origin[2]};
    Vec3 n1_raw = {p1.e3[0], p1.e3[1], p1.e3[2]};
    Vec3 o2 = {p2.origin[0], p2.origin[1], p2.origin[2]};
    Vec3 n2_raw = {p2.e3[0], p2.e3[1], p2.e3[2]};
    Vec3 n1, n2, dir;
    if (!v_normalize(n1_raw, n1) || !v_normalize(n2_raw, n2))
        return {{"status", "degenerate_normal"}};
    if (!v_normalize(v_cross(n1, n2), dir))
        return {{"status", "parallel_planes"}};

    double d1 = v_dot(n1, o1);
    double d2 = v_dot(n2, o2);
    // Point p0 on intersection line: c1*n1 + c2*n2
    double n1n2 = v_dot(n1, n2);
    double det = 1.0 - n1n2 * n1n2;
    if (std::fabs(det) < 1e-12)
        return {{"status", "parallel_planes"}};
    double c1 = (d1 - d2 * n1n2) / det;
    double c2 = (d2 - d1 * n1n2) / det;
    Vec3 p0 = v_add(v_scale(n1, c1), v_scale(n2, c2));

    if (pts.empty()) {
        return {
            {"status", "ok_unbounded"},
            {"geometry", "line"},
            {"point_on_line_mm", vec3_json(p0)},
            {"dir", vec3_json(dir)},
        };
    }
    double tmin = 1e30, tmax = -1e30;
    for (const Vec3 &p : pts) {
        double t = v_dot(v_sub(p, p0), dir);
        tmin = std::min(tmin, t);
        tmax = std::max(tmax, t);
    }
    Vec3 a = v_add(p0, v_scale(dir, tmin));
    Vec3 b = v_add(p0, v_scale(dir, tmax));
    Vec3 mid = v_scale(v_add(a, b), 0.5);
    return {
        {"status", "ok"},
        {"geometry", "line"},
        {"near_mm", vec3_json(mid)},
        {"dir", vec3_json(dir)},
        {"end1_mm", vec3_json(a)},
        {"end2_mm", vec3_json(b)},
        {"length_mm", tmax - tmin},
    };
}

J intersect_plane_cylinder(const ProPlanedata &pl, const ProCylinderdata &cy) {
    Vec3 po = {pl.origin[0], pl.origin[1], pl.origin[2]};
    Vec3 pn_raw = {pl.e3[0], pl.e3[1], pl.e3[2]};
    Vec3 co = {cy.origin[0], cy.origin[1], cy.origin[2]};
    Vec3 ca_raw = {cy.e3[0], cy.e3[1], cy.e3[2]};
    Vec3 pn, ca;
    if (!v_normalize(pn_raw, pn) || !v_normalize(ca_raw, ca))
        return {{"status", "degenerate_normal"}};
    double align = std::fabs(v_dot(pn, ca));
    if (align < 0.999)
        return {{"status", "oblique_plane_cylinder"}, {"dot_abs", align}};
    double dist = v_dot(v_sub(co, po), pn);
    Vec3 center = v_sub(co, v_scale(pn, dist));
    Vec3 u_ref = std::fabs(pn[0]) < 0.9 ? Vec3{1, 0, 0} : Vec3{0, 1, 0};
    Vec3 u;
    v_normalize(v_cross(pn, u_ref), u);
    Vec3 sample_pt = v_add(center, v_scale(u, cy.radius));
    return {
        {"status", "ok"},
        {"geometry", "circle"},
        {"center_mm", vec3_json(center)},
        {"axis", vec3_json(pn)},
        {"radius_mm", cy.radius},
        {"near_mm", vec3_json(sample_pt)},
        {"length_mm", 2.0 * kPi * cy.radius},
    };
}

J run_virtual_sharp_edge(ProFeature *feat) {
    auto t0 = std::chrono::steady_clock::now();
    std::vector<ProSurface> feat_surfs;
    ProFeatureGeomitemVisit(feat, PRO_SURFACE, collect_surfs_cb, nullptr, &feat_surfs);
    std::set<int> feat_surf_ids;
    for (ProSurface s : feat_surfs) {
        int sid = -1;
        if (ProSurfaceIdGet(s, &sid) == PRO_TK_NO_ERROR)
            feat_surf_ids.insert(sid);
    }

    J reconstructed = J::array();
    std::set<std::pair<int, int>> seen_pairs;
    for (ProSurface rs : feat_surfs) {
        std::vector<ProContour> contours;
        ProSurfaceContourVisit(rs, collect_contours_cb, nullptr, &contours);
        std::map<int, ProSurface> adj_surfs;
        std::vector<Vec3> bpts;
        for (ProContour cnt : contours) {
            std::vector<ProEdge> edges;
            ProContourEdgeVisit(rs, cnt, collect_edges_cb, nullptr, &edges);
            for (ProEdge e : edges) {
                ProVector p0 = {}, p1 = {};
                if (ProEdgeXyzdataEval(e, 0.0, p0, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR)
                    bpts.push_back({p0[0], p0[1], p0[2]});
                if (ProEdgeXyzdataEval(e, 1.0, p1, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR)
                    bpts.push_back({p1[0], p1[1], p1[2]});
                ProEdge e1 = nullptr, e2 = nullptr;
                ProSurface f1 = nullptr, f2 = nullptr;
                if (ProEdgeNeighborsGet(e, &e1, &e2, &f1, &f2) == PRO_TK_NO_ERROR) {
                    for (ProSurface fs : {f1, f2}) {
                        if (!fs)
                            continue;
                        int sid = -1;
                        if (ProSurfaceIdGet(fs, &sid) == PRO_TK_NO_ERROR &&
                            feat_surf_ids.find(sid) == feat_surf_ids.end()) {
                            adj_surfs[sid] = fs;
                        }
                    }
                }
            }
        }
        if (adj_surfs.size() >= 2) {
            auto it = adj_surfs.begin();
            int id_a = it->first;
            ProSurface s_a = it->second;
            ++it;
            int id_b = it->first;
            ProSurface s_b = it->second;
            if (id_a > id_b) {
                std::swap(id_a, id_b);
                std::swap(s_a, s_b);
            }
            if (!seen_pairs.insert({id_a, id_b}).second)
                continue;
            ProGeomitemdata *da = nullptr, *db = nullptr;
            ProError ea = ProSurfaceDataGet(s_a, &da);
            ProError eb = ProSurfaceDataGet(s_b, &db);
            if (ea == PRO_TK_NO_ERROR && eb == PRO_TK_NO_ERROR && da && db &&
                da->data.p_surface_data && db->data.p_surface_data) {
                auto *sa = da->data.p_surface_data;
                auto *sb = db->data.p_surface_data;
                J item = {
                    {"surface_pair", J::array({id_a, id_b})},
                    {"surface_types", J::array({srf_type_name(sa->type), srf_type_name(sb->type)})},
                };
                if (sa->type == PRO_SRF_PLANE && sb->type == PRO_SRF_PLANE) {
                    item["result"] =
                        intersect_plane_plane(sa->srf_shape.plane, sb->srf_shape.plane, bpts);
                } else if (sa->type == PRO_SRF_PLANE && sb->type == PRO_SRF_CYL) {
                    item["result"] =
                        intersect_plane_cylinder(sa->srf_shape.plane, sb->srf_shape.cylinder);
                } else if (sa->type == PRO_SRF_CYL && sb->type == PRO_SRF_PLANE) {
                    item["result"] =
                        intersect_plane_cylinder(sb->srf_shape.plane, sa->srf_shape.cylinder);
                } else {
                    item["result"] = {{"status", "unsupported_analytic_pair"}};
                }
                reconstructed.push_back(item);
            }
            if (da)
                ProGeomitemdataFree(&da);
            if (db)
                ProGeomitemdataFree(&db);
        }
    }
    auto t1 = std::chrono::steady_clock::now();
    double ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    return {
        {"elapsed_ms", ms},
        {"round_surface_count", feat_surfs.size()},
        {"reconstructed_edges", reconstructed},
    };
}

J sample_edge_handle(ProEdge edge, int edge_id) {
    J ej = {{"edge_id", edge_id}};
    double len = 0.0;
    if (ProEdgeLengthEval(edge, &len) == PRO_TK_NO_ERROR)
        ej["length_mm"] = len;
    ProVector mid = {}, d1 = {}, p0 = {}, p1 = {};
    if (ProEdgeXyzdataEval(edge, 0.5, mid, d1, nullptr, nullptr) == PRO_TK_NO_ERROR) {
        ej["near_mm"] = J::array({mid[0], mid[1], mid[2]});
        Vec3 u;
        if (v_normalize({d1[0], d1[1], d1[2]}, u))
            ej["dir"] = vec3_json(u);
    }
    if (ProEdgeXyzdataEval(edge, 0.0, p0, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR)
        ej["end1_mm"] = J::array({p0[0], p0[1], p0[2]});
    if (ProEdgeXyzdataEval(edge, 1.0, p1, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR)
        ej["end2_mm"] = J::array({p1[0], p1[1], p1[2]});
    ProGeomitemdata *gd = nullptr;
    if (ProEdgeDataGet(edge, &gd) == PRO_TK_NO_ERROR && gd && gd->data.p_curve_data) {
        auto ct = gd->data.p_curve_data->line.type;
        ej["curve_type_int"] = (int)ct;
        if (ct == PRO_ENT_ARC) {
            const auto &ar = gd->data.p_curve_data->arc;
            ej["geometry"] = "arc";
            ej["center_mm"] = J::array({ar.origin[0], ar.origin[1], ar.origin[2]});
            ej["radius_mm"] = ar.radius;
        } else if (ct == PRO_ENT_LINE) {
            ej["geometry"] = "line";
        } else {
            ej["geometry"] = "other_" + std::to_string((int)ct);
        }
        ProGeomitemdataFree(&gd);
    }
    return ej;
}

ProError collect_solid_surfs_cb(ProSurface srf, ProError status, ProAppData data) {
    (void)status;
    auto *vec = static_cast<std::vector<ProSurface> *>(data);
    vec->push_back(srf);
    return PRO_TK_NO_ERROR;
}

int count_solid_edges(ProSolid solid) {
    std::vector<ProSurface> surfs;
    if (ProSolidSurfaceVisit(solid, collect_solid_surfs_cb, nullptr, &surfs) != PRO_TK_NO_ERROR)
        return -1;
    std::set<int> edge_ids;
    for (ProSurface s : surfs) {
        std::vector<ProContour> cnts;
        ProSurfaceContourVisit(s, collect_contours_cb, nullptr, &cnts);
        for (ProContour c : cnts) {
            std::vector<ProEdge> edges;
            ProContourEdgeVisit(s, c, collect_edges_cb, nullptr, &edges);
            for (ProEdge e : edges) {
                int eid = -1;
                if (ProEdgeIdGet(e, &eid) == PRO_TK_NO_ERROR)
                    edge_ids.insert(eid);
            }
        }
    }
    return (int)edge_ids.size();
}

J run_memcopy_insert_mode(ProMdl src_mdl, int target_feat_id, int prev_feat_id) {
    auto t0 = std::chrono::steady_clock::now();
    J out = J::object();
    ProMdl copy_mdl = nullptr;
    static int copy_seq = 0;
    std::wstring copy_name = L"c3_sp_mc_" + std::to_wstring(++copy_seq);
    ProError copy_err = ProMdlnameCopy(src_mdl, const_cast<wchar_t *>(copy_name.c_str()), &copy_mdl);
    out["copy_error"] = (int)copy_err;
    if (copy_err != PRO_TK_NO_ERROR || !copy_mdl) {
        auto t1 = std::chrono::steady_clock::now();
        out["elapsed_ms"] = std::chrono::duration<double, std::milli>(t1 - t0).count();
        return out;
    }

    ProSolid copy_solid = (ProSolid)copy_mdl;
    out["edge_count_before_insert_mode"] = count_solid_edges(copy_solid);

    ProFeature copy_target = {};
    ProFeature copy_prev = {};
    ProError tf_err = ProModelitemInit(copy_mdl, target_feat_id, PRO_FEATURE, &copy_target);
    ProError pf_err = ProModelitemInit(copy_mdl, prev_feat_id, PRO_FEATURE, &copy_prev);
    out["target_init_error"] = (int)tf_err;
    out["prev_init_error"] = (int)pf_err;

    // Extract collection & referenced edge IDs BEFORE activating Insert Mode.
    RoundCollectionInfo info = extract_rndch_info(&copy_target);
    out["extracted_edge_ids"] = info.edge_ids;
    out["extracted_instr_types"] = info.instr_types;
    out["extracted_radii_or_legs_mm"] = info.radii_or_legs;

    ProError act_err = ProFeatureInsertmodeWithoptionsActivate(&copy_prev, PRO_REGEN_NO_FLAGS);
    out["insert_mode_activate_error"] = (int)act_err;
    ProBoolean is_active = PRO_B_FALSE;
    ProInsertModeIsActive(copy_solid, &is_active);
    out["insert_mode_active"] = (is_active == PRO_B_TRUE);
    out["edge_count_in_insert_mode"] = count_solid_edges(copy_solid);

    J direct_samples = J::array();
    J regen_samples = J::array();
    if (act_err == PRO_TK_NO_ERROR) {
        // 1. Direct edge ID lookup
        for (int eid : info.edge_ids) {
            ProModelitem item = {};
            ProError ie = ProModelitemInit(copy_mdl, eid, PRO_EDGE, &item);
            if (ie != PRO_TK_NO_ERROR) {
                direct_samples.push_back({{"edge_id", eid}, {"init_error", (int)ie}});
                continue;
            }
            ProEdge edge = nullptr;
            if (ProGeomitemToEdge(&item, &edge) != PRO_TK_NO_ERROR || !edge) {
                direct_samples.push_back({{"edge_id", eid}, {"error", "to_edge_failed"}});
                continue;
            }
            direct_samples.push_back(sample_edge_handle(edge, eid));
        }

        // 2. Curve collection regeneration
        if (info.raw_collection) {
            ProSelection *sel_list = nullptr;
            int n_sel = 0;
            ProError rg_err = ProCrvcollectionRegenerate(info.raw_collection, &sel_list, &n_sel);
            out["collection_regen_error"] = (int)rg_err;
            out["collection_regen_count"] = n_sel;
            if (rg_err == PRO_TK_NO_ERROR && sel_list) {
                for (int i = 0; i < n_sel; ++i) {
                    ProModelitem mi = {};
                    if (ProSelectionModelitemGet(sel_list[i], &mi) == PRO_TK_NO_ERROR &&
                        mi.type == PRO_EDGE) {
                        ProEdge edge = nullptr;
                        if (ProGeomitemToEdge(&mi, &edge) == PRO_TK_NO_ERROR && edge)
                            regen_samples.push_back(sample_edge_handle(edge, mi.id));
                    }
                }
                ProSelectionarrayFree(sel_list);
            }
        }
    }
    out["direct_id_samples"] = direct_samples;
    out["collection_regen_samples"] = regen_samples;

    if (info.raw_collection)
        ProCollectionFree(&info.raw_collection);

    ProError cancel_err =
        ProInsertmodeWithoptionsCancel(copy_solid, PRO_B_TRUE, PRO_REGEN_NO_FLAGS);
    out["insert_mode_cancel_error"] = (int)cancel_err;
    ProError erase_err = ProMdlErase(copy_mdl);
    out["copy_erase_error"] = (int)erase_err;

    auto t1 = std::chrono::steady_clock::now();
    out["elapsed_ms"] = std::chrono::duration<double, std::milli>(t1 - t0).count();
    return out;
}

J run_spike3(ProMdl src_mdl) {
    ProSolid solid = (ProSolid)src_mdl;
    auto feats = get_all_features(solid);
    J rounds = J::array();
    int prev_valid_id = -1;
    for (ProFeature &f : feats) {
        ProFeattype ftype = PRO_FEAT_FIRST_FEAT;
        ProFeatureTypeGet(&f, &ftype);
        if (ftype == PRO_FEAT_ROUND || ftype == PRO_FEAT_CHAMFER) {
            RoundCollectionInfo top_info = extract_rndch_info(&f);
            if (top_info.raw_collection)
                ProCollectionFree(&top_info.raw_collection);
            J s1 = run_virtual_sharp_edge(&f);
            J s2 = (prev_valid_id > 0)
                       ? run_memcopy_insert_mode(src_mdl, f.id, prev_valid_id)
                       : J({{"error", "no_preceding_feature"}});
            rounds.push_back({
                {"feat_id", f.id},
                {"feat_name", feat_name_utf8(&f)},
                {"feat_type_name", feat_type_name(ftype)},
                {"prev_feat_id", prev_valid_id},
                {"elemtree_radii_or_legs_mm", top_info.radii_or_legs},
                {"elemtree_edge_ids", top_info.edge_ids},
                {"elemtree_instr_types", top_info.instr_types},
                {"strategy1_virtual_sharp_edge", s1},
                {"strategy2_memcopy_insert_mode", s2},
            });
        }
        prev_valid_id = f.id;
    }
    return {{"mode", "spike3"}, {"features", rounds}};
}

} // namespace

static int run_single_job(const std::string &mode, const std::string &prt_utf8,
                          const std::string &out_path) {
    std::wstring prt_path = wide_from_utf8(prt_utf8);
    ProPath wpath = {};
    wcscpy_s(wpath, PRO_PATH_SIZE, prt_path.c_str());

    // Clear any stale undisplayed models before loading read-only.
    ProMdlEraseNotDisplayed();

    ProMdl mdl = nullptr;
    ProError lerr = ProMdlFiletypeLoad(wpath, PRO_MDLFILE_PART, PRO_B_FALSE, &mdl);
    if ((lerr == PRO_TK_E_FOUND || lerr == PRO_TK_BAD_CONTEXT) && !mdl) {
        // Fallback: model with same name may already be loaded in Creo session.
        size_t slash = prt_path.find_last_of(L"\\/");
        std::wstring base = (slash == std::wstring::npos) ? prt_path : prt_path.substr(slash + 1);
        size_t dot = base.find(L'.');
        if (dot != std::wstring::npos)
            base = base.substr(0, dot);
        ProMdlName wname = {};
        wcscpy_s(wname, PRO_MDLNAME_SIZE, base.c_str());
        ProError rerr = ProMdlnameInit(wname, PRO_MDLFILE_PART, &mdl);
        if (rerr == PRO_TK_NO_ERROR && mdl)
            lerr = PRO_TK_NO_ERROR;
    }
    if (lerr != PRO_TK_NO_ERROR || !mdl) {
        J err_j = {
            {"ok", false}, {"stage", "load"}, {"error_code", (int)lerr}, {"prt_path", prt_utf8}};
        std::ofstream(out_path) << err_j.dump(2) << "\n";
        return 1;
    }

    J payload;
    if (mode == "spike14") {
        payload = run_spike14((ProSolid)mdl);
    } else if (mode == "spike2") {
        payload = run_spike2((ProSolid)mdl);
    } else if (mode == "spike3") {
        payload = run_spike3(mdl);
    } else {
        payload = {{"ok", false}, {"error", "unknown_mode"}};
    }
    payload["ok"] = true;
    payload["prt_path"] = prt_utf8;

    // NEVER call ProMdlSave; strictly erase read-only loaded model.
    ProError erase_err = ProMdlErase(mdl);
    payload["src_erase_error"] = (int)erase_err;

    std::ofstream out(out_path);
    out << payload.dump(2) << "\n";
    out.close();
    return 0;
}

int main(int argc, char **argv) {
    if (argc < 3) {
        std::cerr << "Usage:\n"
                  << "  c3_spike_probe.exe batch <manifest.json>\n"
                  << "  c3_spike_probe.exe <spike14|spike2|spike3> <prt_path> <out_json>\n";
        return 2;
    }
    std::string mode = argv[1];

    char empty[] = "";
    char *selected = nullptr;
    size_t len = 0;
    _dupenv_s(&selected, &len, "MECHDOG_CREO_SESSION_ID");
    std::string expected = selected ? selected : "";
    free(selected);

    ProBoolean random = PRO_B_FALSE;
    ProProcessHandle proc = {};
    ProError cerr = ProEngineerConnect(expected.empty() ? empty : expected.data(), empty, empty,
                                       empty, PRO_B_FALSE, 30, &random, &proc);
    if (cerr != PRO_TK_NO_ERROR) {
        std::string err_out = (mode == "batch" || argc < 4) ? "c3_spike_connect_error.json" : argv[3];
        J err_j = {{"ok", false}, {"stage", "connect"}, {"error_code", (int)cerr}};
        std::ofstream(err_out) << err_j.dump(2) << "\n";
        std::cerr << "ProEngineerConnect failed: " << (int)cerr << "\n";
        return 1;
    }

    int rc = 0;
    if (mode == "batch") {
        std::ifstream mf(argv[2]);
        J manifest = J::parse(mf);
        for (const auto &job : manifest.at("jobs")) {
            std::string jm = job.at("mode").get<std::string>();
            std::string jp = job.at("prt_path").get<std::string>();
            std::string jo = job.at("out_json").get<std::string>();
            std::cout << "[BATCH] " << jm << " " << jp << std::endl;
            int jrc = run_single_job(jm, jp, jo);
            if (jrc != 0)
                rc = jrc;
        }
    } else if (argc == 4) {
        rc = run_single_job(mode, argv[2], argv[3]);
    } else {
        rc = 2;
    }

    ProMdlEraseNotDisplayed();
    ProEngineerDisconnect(&proc, 15);
    return rc;
}
