// ir_source_section.cpp - C3 read-only section, entity, edge & surface sampler (MIT).
// Adapted from verified C3 Spike (tools/spike/c3_spike_probe.cpp).
// Strictly read-only: never saves or modifies any model.
#include "pch.h"
#include "ir_source_internal.h"
#include "section_regions.h"
#include <algorithm>
#include <cmath>
#include <set>

namespace irsrc {

bool v_normalize(const Vec3 &a, Vec3 &out) {
    double n = std::sqrt(v_dot(a, a));
    if (!std::isfinite(n) || n < 1e-12)
        return false;
    out = v_scale(a, 1.0 / n);
    return true;
}

J vec3_json(const Vec3 &v) {
    return J::array({v[0], v[1], v[2]});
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
    case PRO_FEAT_DRAFT:
        return "PRO_FEAT_DRAFT";
    case PRO_FEAT_DATUM_SURF:
        return "PRO_FEAT_DATUM_SURF";
    case PRO_FEAT_MERGE:
        return "PRO_FEAT_MERGE";
    case PRO_FEAT_GEN_MERGE:
        return "PRO_FEAT_GEN_MERGE";
    case PRO_FEAT_SRF_MDL:
        return "PRO_FEAT_SRF_MDL";
    case PRO_FEAT_THICKEN:
        return "PRO_FEAT_THICKEN";
    case PRO_FEAT_SOLIDIFY:
        return "PRO_FEAT_SOLIDIFY";
    case PRO_FEAT_GEOM_COPY:
        return "PRO_FEAT_GEOM_COPY";
    case PRO_FEAT_PATTERN_HEAD:
        return "PRO_FEAT_PATTERN_HEAD";
    case PRO_FEAT_FIRST_FEAT:
        return "PRO_FEAT_FIRST_FEAT";
    default:
        return "FEAT_TYPE_" + std::to_string((int)t);
    }
}

std::string feat_name_utf8(ProFeature *f) {
    ProName nm = {};
    if (ProModelitemNameGet((ProModelitem *)f, nm) == PRO_TK_NO_ERROR)
        return utf8(std::wstring(nm));
    return {};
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

std::string pattern_type_name(int genpat_type) {
    switch (genpat_type) {
    case PRO_GENPAT_DIM_DRIVEN:
        return "dimension";
    case PRO_GENPAT_TABLE_DRIVEN:
        return "table";
    case PRO_GENPAT_REF_DRIVEN:
        return "reference";
    case PRO_GENPAT_FILL_DRIVEN:
        return "fill";
    case PRO_GENPAT_DIR_DRIVEN:
        return "direction";
    case PRO_GENPAT_AXIS_DRIVEN:
        return "axis";
    case PRO_GENPAT_CRV_DRIVEN:
        return "curve";
    case PRO_GENPAT_POINT_DRIVEN:
        return "point";
    default:
        return "unknown_" + std::to_string(genpat_type);
    }
}

static std::string constr_type_name(ProConstraintType t) {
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

static std::string secdim_type_name(ProSecdimType t) {
    switch (t) {
    case PRO_TK_DIM_LINE:
        return "DIM_LINE";
    case PRO_TK_DIM_LINE_LINE:
        return "DIM_LINE_LINE";
    case PRO_TK_DIM_LINE_POINT:
        return "DIM_LINE_POINT";
    case PRO_TK_DIM_PNT_PNT:
        return "DIM_PNT_PNT";
    case PRO_TK_DIM_PNT_PNT_HORIZ:
        return "DIM_PNT_PNT_HORIZ";
    case PRO_TK_DIM_PNT_PNT_VERT:
        return "DIM_PNT_PNT_VERT";
    case PRO_TK_DIM_DIA:
        return "DIM_DIA";
    case PRO_TK_DIM_RAD:
        return "DIM_RAD";
    case PRO_TK_DIM_LINES_ANGLE:
        return "DIM_LINES_ANGLE";
    case PRO_TK_DIM_ARC_ANGLE:
        return "DIM_ARC_ANGLE";
    case PRO_TK_DIM_ELLIPSE_X_RADIUS:
        return "DIM_ELLIPSE_X_RADIUS";
    case PRO_TK_DIM_ELLIPSE_Y_RADIUS:
        return "DIM_ELLIPSE_Y_RADIUS";
    default:
        return "DIM_TYPE_" + std::to_string((int)t);
    }
}

ProError elem_child(ProElement parent, ProElemId id, ProElement *out) {
    ProElempath path = nullptr;
    ProError err = ProElempathAlloc(&path);
    if (err != PRO_TK_NO_ERROR)
        return err;
    ProElempathItem item = {};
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

bool elem_int(ProElement root, const std::vector<ProElemId> &ids, int &out) {
    ProElement e = nullptr;
    if (elem_path(root, ids, &e) != PRO_TK_NO_ERROR || !e)
        return false;
    return ProElementIntegerGet(e, nullptr, &out) == PRO_TK_NO_ERROR;
}

bool elem_double(ProElement root, const std::vector<ProElemId> &ids, double &out) {
    ProElement e = nullptr;
    if (elem_path(root, ids, &e) != PRO_TK_NO_ERROR || !e)
        return false;
    return ProElementDoubleGet(e, nullptr, &out) == PRO_TK_NO_ERROR;
}

std::string elem_wstring(ProElement root, const std::vector<ProElemId> &ids) {
    ProElement e = nullptr;
    if (elem_path(root, ids, &e) != PRO_TK_NO_ERROR || !e)
        return {};
    wchar_t *ws = nullptr;
    if (ProElementWstringGet(e, nullptr, &ws) == PRO_TK_NO_ERROR && ws) {
        std::string s = utf8(ws);
        ProWstringFree(ws);
        return s;
    }
    return {};
}

static Vec3 xform_2d_to_3d(const ProMatrix loc, double u, double v, double scale_mm) {
    return {
        (loc[3][0] + u * loc[0][0] + v * loc[1][0]) * scale_mm,
        (loc[3][1] + u * loc[0][1] + v * loc[1][1]) * scale_mm,
        (loc[3][2] + u * loc[0][2] + v * loc[1][2]) * scale_mm,
    };
}

J dump_section(ProSection section, double scale_mm, bool include_constraints) {
    J out = J::object();
    ProMatrix loc = {};
    ProError loc_err = ProSectionLocationGet(section, loc);
    out["location_error"] = (int)loc_err;
    if (loc_err == PRO_TK_NO_ERROR) {
        Vec3 xdir = {loc[0][0], loc[0][1], loc[0][2]};
        Vec3 ydir = {loc[1][0], loc[1][1], loc[1][2]};
        Vec3 zdir = {loc[2][0], loc[2][1], loc[2][2]};
        Vec3 xn = xdir, yn = ydir, zn = zdir;
        v_normalize(xdir, xn);
        v_normalize(ydir, yn);
        v_normalize(zdir, zn);
        out["frame"] = {
            {"origin_mm",
             J::array({loc[3][0] * scale_mm, loc[3][1] * scale_mm, loc[3][2] * scale_mm})},
            {"xdir", vec3_json(xn)},
            {"ydir", vec3_json(yn)},
            {"zdir", vec3_json(zn)},
        };
    }

    J ents = J::array();
    ProIntlist ids = nullptr;
    int count = 0;
    ProError id_err = ProSectionEntityIdsGet(section, &ids, &count);
    out["entity_ids_error"] = (int)id_err;
    if (id_err == PRO_TK_NO_ERROR && ids) {
        for (int i = 0; i < count; ++i) {
            int eid = ids[i];
            Pro2dEntdef *def = nullptr;
            if (ProSectionEntityGet(section, eid, &def) != PRO_TK_NO_ERROR || !def) {
                ents.push_back({{"id", eid}, {"error", "ProSectionEntityGet_failed"}});
                continue;
            }
            ProBoolean is_constr = PRO_B_FALSE;
            ProBoolean is_proj = PRO_B_FALSE;
            ProSectionEntityIsConstruction(section, eid, &is_constr);
            ProSectionEntityIsProjection(section, eid, &is_proj);
            J ej = {
                {"id", eid},
                {"type_int", (int)def->type},
                {"is_construction", is_constr == PRO_B_TRUE},
                {"is_projection", is_proj == PRO_B_TRUE},
            };
            if (def->type == PRO_2D_POINT || def->type == PRO_2D_COORD_SYS) {
                auto *p = (Pro2dPointdef *)def;
                ej["kind"] = def->type == PRO_2D_POINT ? "point" : "coord_sys";
                ej["pnt_2d_mm"] = J::array({p->pnt[0] * scale_mm, p->pnt[1] * scale_mm});
                if (loc_err == PRO_TK_NO_ERROR)
                    ej["pnt_3d_mm"] =
                        vec3_json(xform_2d_to_3d(loc, p->pnt[0], p->pnt[1], scale_mm));
            } else if (def->type == PRO_2D_LINE || def->type == PRO_2D_CENTER_LINE) {
                auto *l = (Pro2dLinedef *)def;
                ej["kind"] = def->type == PRO_2D_LINE ? "line" : "centerline";
                ej["end1_2d_mm"] = J::array({l->end1[0] * scale_mm, l->end1[1] * scale_mm});
                ej["end2_2d_mm"] = J::array({l->end2[0] * scale_mm, l->end2[1] * scale_mm});
                if (loc_err == PRO_TK_NO_ERROR) {
                    ej["end1_3d_mm"] =
                        vec3_json(xform_2d_to_3d(loc, l->end1[0], l->end1[1], scale_mm));
                    ej["end2_3d_mm"] =
                        vec3_json(xform_2d_to_3d(loc, l->end2[0], l->end2[1], scale_mm));
                }
                if (def->type == PRO_2D_CENTER_LINE) {
                    ProSelection ref_sel = nullptr;
                    if (ProSectionEntityReferenceGet(section, eid, &ref_sel) == PRO_TK_NO_ERROR &&
                        ref_sel) {
                        ProModelitem rmi = {};
                        if (ProSelectionModelitemGet(ref_sel, &rmi) == PRO_TK_NO_ERROR) {
                            ej["has_section_reference"] = true;
                            ej["section_ref_type_int"] = (int)rmi.type;
                            if (rmi.type == PRO_DATUM_PLANE || rmi.type == PRO_CSYS ||
                                rmi.type == PRO_AXIS || rmi.type == PRO_SURFACE) {
                                ej["is_system_axis"] = true;
                                ej["system_axis_source"] = "ProSectionEntityReferenceGet";
                            }
                        }
                        ProSelectionFree(&ref_sel);
                    }
                }
            } else if (def->type == PRO_2D_CIRCLE) {
                auto *c = (Pro2dCircledef *)def;
                ej["kind"] = "circle";
                ej["center_2d_mm"] = J::array({c->center[0] * scale_mm, c->center[1] * scale_mm});
                ej["radius_mm"] = c->radius * scale_mm;
                if (loc_err == PRO_TK_NO_ERROR)
                    ej["center_3d_mm"] =
                        vec3_json(xform_2d_to_3d(loc, c->center[0], c->center[1], scale_mm));
            } else if (def->type == PRO_2D_ARC) {
                auto *a = (Pro2dArcdef *)def;
                double s_ang = a->start_angle;
                double e_ang = a->end_angle;
                double sweep = e_ang - s_ang;
                while (sweep <= 0.0)
                    sweep += 2.0 * kPi;
                while (sweep > 2.0 * kPi)
                    sweep -= 2.0 * kPi;
                double m_ang = s_ang + 0.5 * sweep;
                double sx = a->center[0] + a->radius * std::cos(s_ang);
                double sy = a->center[1] + a->radius * std::sin(s_ang);
                double mx = a->center[0] + a->radius * std::cos(m_ang);
                double my = a->center[1] + a->radius * std::sin(m_ang);
                double ex = a->center[0] + a->radius * std::cos(e_ang);
                double ey = a->center[1] + a->radius * std::sin(e_ang);
                ej["kind"] = "arc";
                ej["center_2d_mm"] = J::array({a->center[0] * scale_mm, a->center[1] * scale_mm});
                ej["radius_mm"] = a->radius * scale_mm;
                ej["start_angle_rad"] = s_ang;
                ej["end_angle_rad"] = e_ang;
                ej["start_angle_deg"] = s_ang * 180.0 / kPi;
                ej["end_angle_deg"] = e_ang * 180.0 / kPi;
                ej["start_2d_mm"] = J::array({sx * scale_mm, sy * scale_mm});
                ej["mid_2d_mm"] = J::array({mx * scale_mm, my * scale_mm});
                ej["end_2d_mm"] = J::array({ex * scale_mm, ey * scale_mm});
                if (loc_err == PRO_TK_NO_ERROR)
                    ej["center_3d_mm"] =
                        vec3_json(xform_2d_to_3d(loc, a->center[0], a->center[1], scale_mm));
            } else if (def->type == PRO_2D_ELLIPSE) {
                auto *el = (Pro2dEllipsedef *)def;
                ej["kind"] = "ellipse";
                ej["center_2d_mm"] = J::array({el->origin[0] * scale_mm, el->origin[1] * scale_mm});
                ej["x_radius_mm"] = el->x_radius * scale_mm;
                ej["y_radius_mm"] = el->y_radius * scale_mm;
                if (loc_err == PRO_TK_NO_ERROR)
                    ej["center_3d_mm"] =
                        vec3_json(xform_2d_to_3d(loc, el->origin[0], el->origin[1], scale_mm));
            } else if (def->type == PRO_2D_SPLINE) {
                auto *sp = (Pro2dSplinedef *)def;
                ej["kind"] = "spline";
                ej["tangency_type"] = (int)sp->tangency_type;
                ej["closed"] = (sp->tangency_type == PRO_2D_SPLINE_TAN_PERIODIC);
                ej["n_points"] = (int)sp->n_points;
                J pts2 = J::array();
                J pts3 = J::array();
                for (unsigned int k = 0; k < sp->n_points && sp->point_arr; ++k) {
                    pts2.push_back(
                        J::array({sp->point_arr[k][0] * scale_mm, sp->point_arr[k][1] * scale_mm}));
                    if (loc_err == PRO_TK_NO_ERROR)
                        pts3.push_back(vec3_json(xform_2d_to_3d(loc, sp->point_arr[k][0],
                                                                sp->point_arr[k][1], scale_mm)));
                }
                ej["points_2d_mm"] = pts2;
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
                    cpts2.push_back(
                        J::array({bs->c_pnts[k][0] * scale_mm, bs->c_pnts[k][1] * scale_mm}));
                    if (loc_err == PRO_TK_NO_ERROR)
                        cpts3.push_back(vec3_json(
                            xform_2d_to_3d(loc, bs->c_pnts[k][0], bs->c_pnts[k][1], scale_mm)));
                }
                ej["knots"] = knots;
                ej["control_points_2d_mm"] = cpts2;
                if (loc_err == PRO_TK_NO_ERROR)
                    ej["control_points_3d_mm"] = cpts3;
                // Sample curve via ProSectionEntityEval for SW interpolation compatibility.
                J sample_pts = J::array();
                const int n_samp = 17;
                for (int s = 0; s < n_samp; ++s) {
                    double t = (double)s / (double)(n_samp - 1);
                    ProVector sp = {};
                    if (ProSectionEntityEval(section, eid, t, sp, nullptr, nullptr) ==
                        PRO_TK_NO_ERROR) {
                        sample_pts.push_back(J::array({sp[0] * scale_mm, sp[1] * scale_mm}));
                    }
                }
                if (!sample_pts.empty())
                    ej["sampled_points_2d_mm"] = sample_pts;
            } else {
                ej["kind"] = "other_" + std::to_string((int)def->type);
            }
            ents.push_back(ej);
        }
        ProArrayFree((ProArray *)&ids);
    }
    // Stage 1B: mark symmetric orthogonal centerline pairs accompanying a coord_sys entity.
    bool has_coord_sys = false;
    for (const auto &ej : ents) {
        if (ej.is_object() && ej.value("kind", "") == "coord_sys") {
            has_coord_sys = true;
            break;
        }
    }
    if (has_coord_sys) {
        struct AxisCand {
            size_t idx;
            double half_len;
        };
        std::vector<AxisCand> h_axes, v_axes;
        for (size_t i = 0; i < ents.size(); ++i) {
            const auto &ej = ents[i];
            if (!ej.is_object() || ej.value("kind", "") != "centerline")
                continue;
            if (ej.value("is_system_axis", false))
                continue;
            if (!ej.contains("end1_2d_mm") || !ej.contains("end2_2d_mm"))
                continue;
            const auto &p1 = ej["end1_2d_mm"];
            const auto &p2 = ej["end2_2d_mm"];
            if (!p1.is_array() || !p2.is_array() || p1.size() != 2 || p2.size() != 2)
                continue;
            double x1 = p1[0].get<double>(), y1 = p1[1].get<double>();
            double x2 = p2[0].get<double>(), y2 = p2[1].get<double>();
            if (std::fabs(y1) <= 1e-3 && std::fabs(y2) <= 1e-3 && std::fabs(x1 + x2) <= 1e-3 &&
                std::fabs(x2 - x1) > 1e-3) {
                h_axes.push_back({i, 0.5 * std::fabs(x2 - x1)});
            } else if (std::fabs(x1) <= 1e-3 && std::fabs(x2) <= 1e-3 &&
                       std::fabs(y1 + y2) <= 1e-3 && std::fabs(y2 - y1) > 1e-3) {
                v_axes.push_back({i, 0.5 * std::fabs(y2 - y1)});
            }
        }
        for (const auto &h : h_axes) {
            for (const auto &v : v_axes) {
                double tol = std::max(1e-3, 1e-3 * std::max(h.half_len, v.half_len));
                if (std::fabs(h.half_len - v.half_len) <= tol) {
                    ents[h.idx]["is_system_axis"] = true;
                    ents[h.idx]["system_axis_source"] = "coord_sys_pair";
                    ents[v.idx]["is_system_axis"] = true;
                    ents[v.idx]["system_axis_source"] = "coord_sys_pair";
                }
            }
        }
    }
    out["entities"] = ents;
    ProSectionShape sec_shape = PRO_SECSHAPE_EMPTY;
    if (ProSectionShapeGet(section, &sec_shape) == PRO_TK_NO_ERROR)
        out["section_shape_int"] = (int)sec_shape;
    {
        J reg = section_regions::analyze_section_regions(ents, out.value("frame", J(nullptr)), loc,
                                                         loc_err == PRO_TK_NO_ERROR, scale_mm);
        const auto &ra = reg["region_analysis"];
        if (ra.value("loop_count", 0) >= 2 || ra.value("has_intersecting_loops", false)) {
            out["region_analysis"] = ra;
            if (reg.contains("region_anchors") && reg["region_anchors"].is_array() &&
                !reg["region_anchors"].empty()) {
                out["region_anchors"] = reg["region_anchors"];
            }
        }
    }

    if (include_constraints) {
        J constrs = J::array();
        ProIntlist cids = nullptr;
        int ccount = 0;
        ProError c_err = ProSectionConstraintsIdsGet(section, &cids, &ccount);
        out["constraint_ids_error"] = (int)c_err;
        if (c_err == PRO_TK_NO_ERROR && cids) {
            for (int i = 0; i < ccount; ++i) {
                ProConstraintType ctype = PRO_CONSTRAINT_TYPE_UNKNOWN;
                ProConstraintStatus cstatus = PRO_TK_CONSTRAINT_DENIED;
                int n = 0;
                int *entities = nullptr;
                ProSectionPointType *points = nullptr;
                if (ProSectionConstraintsGet(section, cids[i], &ctype, &cstatus, &n, &entities,
                                             &points) != PRO_TK_NO_ERROR) {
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
            ProArrayFree((ProArray *)&cids);
        }
        out["constraints"] = constrs;

        J dims = J::array();
        ProIntlist dids = nullptr;
        int dcount = 0;
        ProError d_err = ProSecdimIdsGet(section, &dids, &dcount);
        out["secdim_ids_error"] = (int)d_err;
        if (d_err == PRO_TK_NO_ERROR && dids) {
            for (int i = 0; i < dcount; ++i) {
                ProSecdimType dtype = PRO_TK_DIM_LINE;
                double dval = 0.0;
                ProError t_err = ProSecdimTypeGet(section, dids[i], &dtype);
                ProError v_err = ProSecdimValueGet(section, dids[i], &dval);
                if (t_err == PRO_TK_NO_ERROR && v_err == PRO_TK_NO_ERROR) {
                    bool is_ang =
                        (dtype == PRO_TK_DIM_LINES_ANGLE || dtype == PRO_TK_DIM_ARC_ANGLE);
                    J dim_entry = {
                        {"id", dids[i]},
                        {"type_int", (int)dtype},
                        {"type_name", secdim_type_name(dtype)},
                        {"is_angle", is_ang},
                        {"value", is_ang ? dval : dval * scale_mm},
                        {"unit", is_ang ? "deg" : "mm"},
                    };
                    int *ref_eids = nullptr;
                    ProSectionPointType *ref_ptypes = nullptr;
                    int n_refs = 0;
                    if (ProSecdimReferencesGet(section, dids[i], &ref_eids, &ref_ptypes, &n_refs) ==
                            PRO_TK_NO_ERROR &&
                        n_refs > 0) {
                        J re_arr = J::array();
                        J rp_arr = J::array();
                        for (int r = 0; r < n_refs; ++r) {
                            re_arr.push_back(ref_eids ? ref_eids[r] : -1);
                            rp_arr.push_back(ref_ptypes ? (int)ref_ptypes[r] : -1);
                        }
                        dim_entry["entity_ids"] = re_arr;
                        dim_entry["point_types"] = rp_arr;
                    }
                    if (ref_eids)
                        ProArrayFree((ProArray *)&ref_eids);
                    if (ref_ptypes)
                        ProArrayFree((ProArray *)&ref_ptypes);
                    Pro2dPnt dim_loc = {};
                    if (ProSecdimLocationGet(section, dids[i], dim_loc) == PRO_TK_NO_ERROR) {
                        dim_entry["location_2d_mm"] =
                            J::array({dim_loc[0] * scale_mm, dim_loc[1] * scale_mm});
                    }
                    dims.push_back(std::move(dim_entry));
                }
            }
            ProArrayFree((ProArray *)&dids);
        }
        out["secdims"] = dims;
    }
    return out;
}

J sample_edge(ProEdge edge, int edge_id, double scale_mm) {
    J ej = {{"edge_id", edge_id}};
    double len = 0.0;
    if (ProEdgeLengthEval(edge, &len) == PRO_TK_NO_ERROR)
        ej["length_mm"] = len * scale_mm;
    ProVector mid = {}, d1 = {}, p0 = {}, p1 = {};
    if (ProEdgeXyzdataEval(edge, 0.5, mid, d1, nullptr, nullptr) == PRO_TK_NO_ERROR) {
        ej["near_mm"] = J::array({mid[0] * scale_mm, mid[1] * scale_mm, mid[2] * scale_mm});
        Vec3 u = {};
        if (v_normalize({d1[0], d1[1], d1[2]}, u))
            ej["dir"] = vec3_json(u);
    }
    if (ProEdgeXyzdataEval(edge, 0.0, p0, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR)
        ej["end1_mm"] = J::array({p0[0] * scale_mm, p0[1] * scale_mm, p0[2] * scale_mm});
    if (ProEdgeXyzdataEval(edge, 1.0, p1, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR)
        ej["end2_mm"] = J::array({p1[0] * scale_mm, p1[1] * scale_mm, p1[2] * scale_mm});
    ProGeomitemdata *gd = nullptr;
    if (ProEdgeDataGet(edge, &gd) == PRO_TK_NO_ERROR && gd && gd->data.p_curve_data) {
        auto ct = gd->data.p_curve_data->line.type;
        ej["curve_type_int"] = (int)ct;
        if (ct == PRO_ENT_ARC) {
            const auto &ar = gd->data.p_curve_data->arc;
            ej["geometry"] = "arc";
            ej["center_mm"] = J::array(
                {ar.origin[0] * scale_mm, ar.origin[1] * scale_mm, ar.origin[2] * scale_mm});
            ej["radius_mm"] = ar.radius * scale_mm;
            Vec3 az = {};
            if (v_normalize({ar.vector1[0], ar.vector1[1], ar.vector1[2]}, az)) {
                Vec3 ay = {};
                if (v_normalize({ar.vector2[0], ar.vector2[1], ar.vector2[2]}, ay)) {
                    Vec3 n = {};
                    if (v_normalize(v_cross(az, ay), n))
                        ej["axis"] = vec3_json(n);
                }
            }
        } else if (ct == PRO_ENT_LINE) {
            ej["geometry"] = "line";
        } else {
            ej["geometry"] = "other_" + std::to_string((int)ct);
        }
        ProGeomitemdataFree(&gd);
    }
    // Adjacent planar face normals (aids cross-kernel matching)
    ProEdge e1 = nullptr, e2 = nullptr;
    ProSurface f1 = nullptr, f2 = nullptr;
    if (ProEdgeNeighborsGet(edge, &e1, &e2, &f1, &f2) == PRO_TK_NO_ERROR) {
        J adj = J::array();
        for (ProSurface fs : {f1, f2}) {
            if (!fs)
                continue;
            ProGeomitemdata *sd = nullptr;
            if (ProSurfaceDataGet(fs, &sd) == PRO_TK_NO_ERROR && sd && sd->data.p_surface_data) {
                if (sd->data.p_surface_data->type == PRO_SRF_PLANE) {
                    const auto &pl = sd->data.p_surface_data->srf_shape.plane;
                    Vec3 n = {};
                    if (v_normalize({pl.e3[0], pl.e3[1], pl.e3[2]}, n))
                        adj.push_back(vec3_json(n));
                }
                ProGeomitemdataFree(&sd);
            }
        }
        if (!adj.empty())
            ej["adjacent_normals"] = adj;
    }
    return ej;
}

J sample_surface(ProSurface surface, int surface_id, double scale_mm) {
    J sj = {{"surface_id", surface_id}};
    double area = 0.0;
    if (ProSurfaceAreaEval(surface, &area) == PRO_TK_NO_ERROR && std::isfinite(area))
        sj["area_mm2"] = area * scale_mm * scale_mm;
    ProGeomitemdata *sd = nullptr;
    if (ProSurfaceDataGet(surface, &sd) == PRO_TK_NO_ERROR && sd && sd->data.p_surface_data) {
        auto *sdata = sd->data.p_surface_data;
        sj["surface_type"] = srf_type_name(sdata->type);
        sj["surface_type_int"] = (int)sdata->type;
        const char *orient_name = "none";
        if (sdata->orient == PRO_SURF_ORIENT_OUT)
            orient_name = "out";
        else if (sdata->orient == PRO_SURF_ORIENT_IN)
            orient_name = "in";
        sj["surface_orient"] = orient_name;
        const double orient_sign = (sdata->orient == PRO_SURF_ORIENT_IN) ? -1.0 : 1.0;
        if (sdata->type == PRO_SRF_PLANE) {
            const auto &pl = sdata->srf_shape.plane;
            sj["origin_mm"] = J::array(
                {pl.origin[0] * scale_mm, pl.origin[1] * scale_mm, pl.origin[2] * scale_mm});
            Vec3 n = {};
            if (v_normalize(
                    {pl.e3[0] * orient_sign, pl.e3[1] * orient_sign, pl.e3[2] * orient_sign}, n))
                sj["normal"] = vec3_json(n);
            Vec3 u = {};
            if (v_normalize({pl.e1[0], pl.e1[1], pl.e1[2]}, u))
                sj["u_axis"] = vec3_json(u);
            Vec3 v = {};
            if (v_normalize({pl.e2[0], pl.e2[1], pl.e2[2]}, v))
                sj["v_axis"] = vec3_json(v);
        } else if (sdata->type == PRO_SRF_CYL) {
            const auto &cy = sdata->srf_shape.cylinder;
            sj["origin_mm"] = J::array(
                {cy.origin[0] * scale_mm, cy.origin[1] * scale_mm, cy.origin[2] * scale_mm});
            Vec3 ax = {};
            if (v_normalize({cy.e3[0], cy.e3[1], cy.e3[2]}, ax))
                sj["axis"] = vec3_json(ax);
            sj["radius_mm"] = cy.radius * scale_mm;
        } else if (sdata->type == PRO_SRF_CONE) {
            const auto &co = sdata->srf_shape.cone;
            sj["origin_mm"] = J::array(
                {co.origin[0] * scale_mm, co.origin[1] * scale_mm, co.origin[2] * scale_mm});
            Vec3 ax = {};
            if (v_normalize({co.e3[0], co.e3[1], co.e3[2]}, ax))
                sj["axis"] = vec3_json(ax);
            sj["alpha_rad"] = co.alpha;
        }
        // Sample an interior/mid point using UV bounds
        ProUvParam uv_min = {sdata->uv_min[0], sdata->uv_min[1]};
        ProUvParam uv_max = {sdata->uv_max[0], sdata->uv_max[1]};
        if (std::isfinite(uv_min[0]) && std::isfinite(uv_max[0]) && std::isfinite(uv_min[1]) &&
            std::isfinite(uv_max[1])) {
            ProUvParam uv_mid = {0.5 * (uv_min[0] + uv_max[0]), 0.5 * (uv_min[1] + uv_max[1])};
            ProVector xyz = {}, deriv1[2] = {}, deriv2[3] = {};
            if (ProSurfaceXyzdataEval(surface, uv_mid, xyz, deriv1, deriv2, nullptr) ==
                PRO_TK_NO_ERROR) {
                sj["near_mm"] = J::array({xyz[0] * scale_mm, xyz[1] * scale_mm, xyz[2] * scale_mm});
                if (!sj.contains("normal")) {
                    Vec3 n = {};
                    if (v_normalize(v_cross({deriv1[0][0], deriv1[0][1], deriv1[0][2]},
                                            {deriv1[1][0], deriv1[1][1], deriv1[1][2]}),
                                    n))
                        sj["normal"] =
                            vec3_json({n[0] * orient_sign, n[1] * orient_sign, n[2] * orient_sign});
                }
            }
        }
        ProGeomitemdataFree(&sd);
    }
    // Fallback near_mm from surface bbox midpoint of boundary edge endpoints if missing
    if (!sj.contains("near_mm")) {
        ProVector bmin = {1e30, 1e30, 1e30}, bmax = {-1e30, -1e30, -1e30};
        bool any = false;
        auto cnt_cb = [](ProContour cnt, ProError, ProAppData d) -> ProError {
            static_cast<std::vector<ProContour> *>(d)->push_back(cnt);
            return PRO_TK_NO_ERROR;
        };
        auto edg_cb = [](ProEdge e, ProError, ProAppData d) -> ProError {
            static_cast<std::vector<ProEdge> *>(d)->push_back(e);
            return PRO_TK_NO_ERROR;
        };
        std::vector<ProContour> cnts;
        ProSurfaceContourVisit(surface, cnt_cb, nullptr, &cnts);
        for (ProContour c : cnts) {
            std::vector<ProEdge> edges;
            ProContourEdgeVisit(surface, c, edg_cb, nullptr, &edges);
            for (ProEdge e : edges) {
                for (double t : {0.0, 0.5, 1.0}) {
                    ProVector p = {};
                    if (ProEdgeXyzdataEval(e, t, p, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR) {
                        any = true;
                        for (int k = 0; k < 3; ++k) {
                            bmin[k] = std::min(bmin[k], p[k]);
                            bmax[k] = std::max(bmax[k], p[k]);
                        }
                    }
                }
            }
        }
        if (any) {
            sj["near_mm"] = J::array({0.5 * (bmin[0] + bmax[0]) * scale_mm,
                                      0.5 * (bmin[1] + bmax[1]) * scale_mm,
                                      0.5 * (bmin[2] + bmax[2]) * scale_mm});
        }
    }
    // For planes whose UV mid ended up at origin or far away, prefer edge-bbox midpoint if finite
    if (sj.value("surface_type", "") == "PLANE" && !sj.contains("near_mm") &&
        sj.contains("origin_mm")) {
        sj["near_mm"] = sj["origin_mm"];
    }
    return sj;
}

J sample_reference_selection(ProSelection sel, double scale_mm) {
    if (!sel)
        return nullptr;
    ProModelitem mi = {};
    if (ProSelectionModelitemGet(sel, &mi) != PRO_TK_NO_ERROR)
        return nullptr;
    J info = {{"item_id", mi.id}, {"item_type", (int)mi.type}};
    if (mi.type == PRO_AXIS) {
        ProGeomitemdata *gd = nullptr;
        if (ProGeomitemdataGet((ProGeomitem *)&mi, &gd) == PRO_TK_NO_ERROR && gd) {
            if (gd->data.p_curve_data && gd->data.p_curve_data->line.type == PRO_ENT_LINE) {
                const auto &ln = gd->data.p_curve_data->line;
                info["end1_mm"] =
                    J::array({ln.end1[0] * scale_mm, ln.end1[1] * scale_mm, ln.end1[2] * scale_mm});
                info["end2_mm"] =
                    J::array({ln.end2[0] * scale_mm, ln.end2[1] * scale_mm, ln.end2[2] * scale_mm});
                Vec3 d = {ln.end2[0] - ln.end1[0], ln.end2[1] - ln.end1[1],
                          ln.end2[2] - ln.end1[2]};
                Vec3 u = {};
                if (v_normalize(d, u))
                    info["direction"] = vec3_json(u);
                info["origin_mm"] = info["end1_mm"];
            }
            ProGeomitemdataFree(&gd);
        }
    } else if (mi.type == PRO_SURFACE) {
        ProSurface srf = nullptr;
        if (ProGeomitemToSurface((ProGeomitem *)&mi, &srf) == PRO_TK_NO_ERROR && srf) {
            J sj = sample_surface(srf, mi.id, scale_mm);
            info.update(sj);
        }
    } else if (mi.type == PRO_EDGE) {
        ProEdge edg = nullptr;
        if (ProGeomitemToEdge((ProGeomitem *)&mi, &edg) == PRO_TK_NO_ERROR && edg) {
            J ej = sample_edge(edg, mi.id, scale_mm);
            info.update(ej);
        }
    }
    return info;
}

J sample_element_reference(ProElement root, const std::vector<ProElemId> &ids, double scale_mm) {
    ProElement e = nullptr;
    if (elem_path(root, ids, &e) != PRO_TK_NO_ERROR || !e)
        return nullptr;
    ProReference ref = nullptr;
    if (ProElementReferenceGet(e, nullptr, &ref) != PRO_TK_NO_ERROR || !ref)
        return nullptr;
    ProSelection sel = nullptr;
    J out = nullptr;
    if (ProReferenceToSelection(ref, &sel) == PRO_TK_NO_ERROR && sel) {
        out = sample_reference_selection(sel, scale_mm);
        ProSelectionFree(&sel);
    } else {
        int rid = -1;
        ProType rtype = PRO_TYPE_UNUSED;
        ProReferenceIdGet(ref, &rid);
        ProReferenceTypeGet(ref, &rtype);
        out = {{"item_id", rid}, {"item_type", (int)rtype}, {"selection_unavailable", true}};
    }
    ProReferenceFree(ref);
    return out;
}

} // namespace irsrc
