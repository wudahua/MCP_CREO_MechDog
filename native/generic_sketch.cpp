// generic_sketch.cpp - DEV-004 P3: one domain of the generic job.
// The split of generic.cpp; shared symbols live in generic_internal.h.
#include "pch.h"
#include "display_freeze.h"
#include "toolkit_raii.h"
#include "generic_api.h"
#include "section_diagnostics.h"
#include "generic_internal.h"
#include "endpoint_weld.h"
#include "sketch_analytic_plane.h"

static bool canonical_principal_normal(const J &reference, V &expected_normal) {
    if (!reference.is_object() || reference.value("kind", "") != "datum_plane")
        return false;
    auto it = reference.find("axis");
    if (it == reference.end() || !it->is_string())
        return false;
    const std::string axis = it->get<std::string>();
    if (axis == "z") {
        expected_normal = {0, 0, 1};
        return true;
    }
    if (axis == "y") {
        expected_normal = {0, -1, 0};
        return true;
    }
    if (axis == "x") {
        expected_normal = {1, 0, 0};
        return true;
    }
    return false;
}
ProFeature offset_plane(const J &reference, double offset, const std::wstring &name, double *angle,
                        const J *axis, bool flip, bool *effective_flip_out,
                        bool *canonical_aligned_out) {
    ProElement root = node(nullptr, PRO_E_FEATURE_TREE);
    integer(root, PRO_E_FEATURE_TYPE, PRO_FEAT_DATUM);
    text(root, PRO_E_STD_FEATURE_NAME, name.c_str());
    ProElement constraints = node(root, PRO_E_DTMPLN_CONSTRAINTS);
    ProElement c = node(constraints, PRO_E_DTMPLN_CONSTRAINT);
    ProSelection s = resolve(reference);
    // BUG-187: align non-angled offset datum planes created from principal
    // references (axis="x"|"y"|"z") to the canonical capabilities frames
    // (YZ=+X, XZ=-Y, XY=+Z) by default, so default XZ offsets do not silently
    // inherit Creo's +Y TOP normal and invert sketch v_axis/extrude direction.
    bool effective_flip = flip;
    bool canonical_aligned = false;
    V canonical_n = {};
    if (!angle && canonical_principal_normal(reference, canonical_n)) {
        ProModelitem ref_item;
        if (ProSelectionModelitemGet(s, &ref_item) == PRO_TK_NO_ERROR) {
            ProSurface ref_surface;
            if (ProSurfaceInit((ProSolid)board, ref_item.id, &ref_surface) == PRO_TK_NO_ERROR) {
                ProGeomitemdata *ref_data = nullptr;
                if (ProSurfaceDataGet(ref_surface, &ref_data) == PRO_TK_NO_ERROR && ref_data) {
                    auto ref_shape = ref_data->data.p_surface_data;
                    if (ref_shape && ref_shape->type == PRO_SRF_PLANE) {
                        V ref_n = normalized({ref_shape->srf_shape.plane.e3[0],
                                              ref_shape->srf_shape.plane.e3[1],
                                              ref_shape->srf_shape.plane.e3[2]});
                        if (dot(ref_n, canonical_n) < -0.9999) {
                            effective_flip = !flip;
                            canonical_aligned = true;
                        }
                    }
                    ProGeomitemdataFree(&ref_data);
                }
            }
        }
    }
    integer(c, PRO_E_DTMPLN_CONSTR_TYPE, angle ? PRO_DTMPLN_ANG : PRO_DTMPLN_OFFS);
    ref(c, PRO_E_DTMPLN_CONSTR_REF, s);
    real(c, angle ? PRO_E_DTMPLN_CONSTR_REF_ANGLE : PRO_E_DTMPLN_CONSTR_REF_OFFSET,
         angle ? *angle : offset);
    ProSelectionFree(&s);
    if (angle) {
        if (!axis)
            throw std::runtime_error("Angled plane requires an axis");
        ProElement through = node(constraints, PRO_E_DTMPLN_CONSTRAINT);
        integer(through, PRO_E_DTMPLN_CONSTR_TYPE, PRO_DTMPLN_THRU);
        s = resolve(*axis);
        ref(through, PRO_E_DTMPLN_CONSTR_REF, s);
        ProSelectionFree(&s);
    }
    if (effective_flip)
        integer(root, PRO_E_DTMPLN_FLIP_DIR, PRO_DTMPLN_FLIP_DIR_YES);
    if (effective_flip_out)
        *effective_flip_out = effective_flip;
    if (canonical_aligned_out)
        *canonical_aligned_out = canonical_aligned;
    ProFeature f = create(root);
    CK(ProElementFree(&root));
    return f;
}
// FEAT-053/BUG-097 L2: through_points supports have no exactly perpendicular
// datum plane on this SDK, and the kernel then parks the unfinished sketch on
// world XY (identity section location) until CompleteFeature fails with an
// empty ProErrorList. `orientation_exact` says whether the chosen orientation
// reference really is perpendicular, so sketch() can build helper planes.

static std::string helper_label();

static Frame sketch_frame(const J &op) {
    Frame f = {};
    J p = op.at("plane");
    bool analytic_plane = false;
    V analytic_requested_n = {};
    if (p.is_string()) {
        std::string name = p;
        int axis = name == "XY" ? 2 : name == "XZ" ? 1 : 0;
        f.n = axis == 2 ? V{0, 0, 1} : axis == 1 ? V{0, -1, 0} : V{1, 0, 0};
        f.u = axis == 0 ? V{0, 1, 0} : V{1, 0, 0};
        double offset = op.value("offset", 0.0);
        J reference = {{"kind", "datum_plane"},
                       {"axis", axis == 0   ? "x"
                                : axis == 1 ? "y"
                                            : "z"},
                       {"offset", 0}};
        if (fabs(offset) > 1e-9) {
            auto df =
                offset_plane(reference, offset, wide(op.at("label").get<std::string>() + "_plane"));
            planes.clear();
            CK(ProFeatureGeomitemVisit(&df, PRO_SURFACE, geom_cb, nullptr, nullptr));
            if (planes.size() != 1)
                throw PRO_TK_GENERAL_ERROR;
            f.surface = planes[0].id;
        } else {
            ProSelection s = resolve(reference);
            ProModelitem mi;
            CK(ProSelectionModelitemGet(s, &mi));
            f.surface = mi.id;
            ProSelectionFree(&s);
        }
    } else if (!p.contains("reference") || p.at("reference").is_null()) {
        // FEAT-158 (P1-1) / BUG-294: reference-free analytic sketch plane.
        analytic_plane = true;
        f.analytic_plane = true;
        f.surface = build_analytic_sketch_plane_surface(
            p, helper_label(), helper_label(), analytic_requested_n, &f.plane_reused,
            &f.reused_principal_plane, &f.origin_normal_offset_mm);
    } else {
        ProSelection s = resolve(p.at("reference"));
        ProModelitem mi;
        CK(ProSelectionModelitemGet(s, &mi));
        f.surface = mi.id;
        ProSelectionFree(&s);
    }
    // Read the actual selected support once for both named and explicit forms.
    // The reported frame is the frame used to build the section, not an echo
    // of the input selection or an assumed world-XY plane.
    ProSurface support;
    CK(ProSurfaceInit((ProSolid)board, f.surface, &support));
    ProGeomitemdata *data = nullptr;
    CK(ProSurfaceDataGet(support, &data));
    auto shape = data ? data->data.p_surface_data : nullptr;
    bool planar = shape && shape->type == PRO_SRF_PLANE;
    V support_normal = {}, support_origin = {};
    if (planar) {
        support_normal = {shape->srf_shape.plane.e3[0], shape->srf_shape.plane.e3[1],
                          shape->srf_shape.plane.e3[2]};
        support_origin = {shape->srf_shape.plane.origin[0], shape->srf_shape.plane.origin[1],
                          shape->srf_shape.plane.origin[2]};
    }
    if (data)
        ProGeomitemdataFree(&data);
    if (!planar)
        throw std::runtime_error("Sketch support must be planar");
    support_normal = normalized(support_normal);
    if (p.is_string()) {
        if (fabs(fabs(dot(support_normal, f.n)) - 1) > 1e-7)
            throw std::runtime_error("Named sketch plane does not match the resolved support");
        f.n = scale(support_normal, dot(support_normal, f.n) < 0 ? -1 : 1);
        f.origin = support_origin;
        f.u = normalized(add(f.u, scale(f.n, -dot(f.u, f.n))));
    } else {
        // BUG-187 / FEAT-158: for analytic planes, align the support normal to
        // the caller's requested normal direction (which already accounts for flip).
        // For support-referenced dict planes, flip reverses the support normal.
        if (analytic_plane) {
            f.n = dot(support_normal, analytic_requested_n) < 0 ? scale(support_normal, -1)
                                                                : support_normal;
        } else {
            f.n = p.value("flip", false) ? scale(support_normal, -1) : support_normal;
        }
        f.origin = p.contains("origin") ? vec(p["origin"]) : support_origin;
        // BUG-095: an explicit origin is rejected against the actual support
        // plane, and the rejection now carries the measured evidence instead
        // of a bare message. signed_distance is n·(origin - support_origin)
        // with the normalized support normal the sketch frame actually uses;
        // constant_mm completes the plane equation n·x = constant. The
        // suggested origin is an explicit projection of the requested point
        // onto that plane: advice only, never an applied modification. The
        // 1e-6 mm admission threshold is unchanged.
        V origin_delta = add(f.origin, scale(support_origin, -1));
        double signed_distance = dot(f.n, origin_delta);
        if (fabs(signed_distance) > 1e-6) {
            char message[256];
            std::snprintf(message, sizeof(message),
                          "Sketch origin is outside support plane: signed distance %.9g mm "
                          "exceeds the 1e-06 mm tolerance; see sketch_origin_diagnostics in "
                          "the operation result",
                          signed_distance);
            V suggested = add(f.origin, scale(f.n, -signed_distance));
            stage_operation_result(
                {{"sketch_origin_diagnostics",
                  {{"status", "origin_outside_support_plane"},
                   {"distance_to_plane_mm", fabs(signed_distance)},
                   {"signed_distance_to_plane_mm", signed_distance},
                   {"origin_tolerance_mm", 1e-6},
                   {"support_plane",
                    {{"normal", J::array({f.n[0], f.n[1], f.n[2]})},
                     {"constant_mm", dot(f.n, support_origin)}}},
                   {"requested_origin", J::array({f.origin[0], f.origin[1], f.origin[2]})},
                   {"suggested_origin", J::array({suggested[0], suggested[1], suggested[2]})}}}});
            throw std::runtime_error(message);
        }
        V preferred = p.contains("u_axis") ? vec(p["u_axis"])
                                           : (fabs(f.n[0]) < 0.9 ? V{1, 0, 0} : V{0, 1, 0});
        double magnitude = sqrt(dot(preferred, preferred));
        if (magnitude < 1e-9)
            throw std::runtime_error("Sketch u_axis must be a nonzero direction vector");
        V in_plane = add(preferred, scale(f.n, -dot(preferred, f.n)));
        if (sqrt(dot(in_plane, in_plane)) < 1e-9 * magnitude)
            throw std::runtime_error("Sketch u_axis is parallel to the support plane normal");
        f.u = normalized(in_plane);
    }
    f.v = normalized(cross(f.n, f.u));
    if (!p.is_string() && p.contains("v_axis")) {
        // BUG-187: pin the sketch v_axis instead of accepting whatever the
        // support normal implies. When both u_axis and v_axis are supplied,
        // verify orthogonality in the plane and derive normal = u_axis x v_axis
        // so an inverted support normal cannot silently flip v_axis.
        V requested_v = vec(p["v_axis"]);
        double v_magnitude = sqrt(dot(requested_v, requested_v));
        if (v_magnitude < 1e-9)
            throw std::runtime_error("Sketch v_axis must be a nonzero direction vector");
        V v_in_plane = add(requested_v, scale(f.n, -dot(requested_v, f.n)));
        if (sqrt(dot(v_in_plane, v_in_plane)) < 1e-9 * v_magnitude)
            throw std::runtime_error("Sketch v_axis is parallel to the support plane normal");
        f.v = normalized(v_in_plane);
        if (p.contains("u_axis")) {
            if (fabs(dot(f.u, f.v)) > 1e-6)
                throw std::runtime_error(
                    "Sketch u_axis and v_axis must be orthogonal in the plane");
            f.n = normalized(cross(f.u, f.v));
        } else {
            f.u = normalized(cross(f.v, f.n));
        }
    }
    double best = 10;
    f.orientation = -1;
    collect_datum_planes_quiet();
    for (auto p : planes) {
        V normal = {p.n[0], p.n[1], p.n[2]};
        double d = fabs(dot(f.n, normal));
        if (d < best && d < 0.95) {
            best = d;
            f.orientation = p.id;
        }
    }
    if (f.orientation < 0)
        throw std::runtime_error("No sketch orientation reference");
    f.orientation_exact = best < 1e-6;
    return f;
}
// Declared here so sketch() can create the helper support features without
// moving the whole feature group; generic_points() is defined in surfaces.cpp.
// through_points_plane() is defined in generic_pattern.cpp; generic_internal.h
// declares it.
static std::string helper_label() {
    static int sequence = 0;
    for (;;) {
        std::string label = "mdo" + std::to_string(++sequence);
        if (!aliases.contains(label))
            return label;
    }
}
// BUG-097 L2: two datum planes exactly perpendicular to an oblique support
// fully determine the sketch frame (one orientation reference, one projection
// anchor). They are ordinary datum_point/datum_plane features so the sketch
// keeps a native, editable support instead of a hand-built matrix.
static int build_helper_orientation(Frame &frame) {
    V locations[4] = {frame.origin, add(frame.origin, frame.u), add(frame.origin, frame.v),
                      add(frame.origin, frame.n)};
    std::string labels[4];
    for (int i = 0; i < 4; i++) {
        labels[i] = helper_label();
        J op = {{"op", "datum_points"},
                {"label", labels[i]},
                {"reference", {{"kind", "default_csys"}}},
                {"points", J::array({J{{"name", "p"}, {"position", xyz(locations[i].data())}}})}};
        generic_points(op);
    }
    auto plane = [&](int a, int b, int c) {
        J op = {{"op", "datum_plane"},
                {"label", helper_label()},
                {"reference",
                 {{"kind", "through_points"},
                  {"points", J::array({labels[a], labels[b], labels[c]})}}}};
        J details = through_points_plane(op);
        return details["plane_frame"]["surface_id"].get<int>();
    };
    int normal_u = plane(0, 2, 3);
    plane(0, 1, 3);
    return normal_u;
}
// BUG-173: compute the mean 2D coordinate of the requested sketch entities so a
// helper anchor plane passes through the profile region rather than far away.
static std::array<double, 2> sketch_entity_centroid(const J &op) {
    double sum_u = 0.0, sum_v = 0.0;
    int count = 0;
    auto push_pt = [&](const J &pt) {
        if (pt.is_array() && pt.size() >= 2 && pt[0].is_number() && pt[1].is_number()) {
            const double u = pt[0].get<double>(), v = pt[1].get<double>();
            if (std::isfinite(u) && std::isfinite(v)) {
                sum_u += u;
                sum_v += v;
                count++;
            }
        }
    };
    if (op.contains("entities") && op["entities"].is_array()) {
        for (const auto &e : op["entities"]) {
            if (!e.is_object())
                continue;
            for (const char *key : {"start", "end", "min", "max", "center"})
                if (e.contains(key))
                    push_pt(e[key]);
            for (const char *list_key : {"points", "control_points"})
                if (e.contains(list_key) && e[list_key].is_array())
                    for (const auto &pt : e[list_key])
                        push_pt(pt);
        }
    }
    if (count == 0)
        return {0.0, 0.0};
    return {sum_u / count, sum_v / count};
}
// BUG-173: when a singly-tilted support plane is perpendicular to one existing
// datum plane (so orientation_exact=true and build_helper_orientation did not
// run), no second perpendicular datum plane may exist in the model. Creo's
// ProSectionEntityFromProjection returns PRO_TK_BAD_INPUTS (-2) on oblique
// datum planes, leaving the section with only one reference and causing
// ProSectionSolve to fail with -1 and zero section errors. Build one
// deterministic datum plane perpendicular to BOTH frame.n and orient_normal,
// passing through the profile centroid, before creating the incomplete sketch.
static int build_helper_anchor_plane(const Frame &frame, const V &orient_normal, const J &op) {
    V orient_unit = normalized(orient_normal);
    V anchor_normal = normalized(cross(frame.n, orient_unit));
    const auto centroid = sketch_entity_centroid(op);
    V base = add(frame.origin, add(scale(frame.u, centroid[0]), scale(frame.v, centroid[1])));
    V locations[3] = {base, add(base, scale(orient_unit, 100.0)), add(base, scale(frame.n, 100.0))};
    std::string labels[3];
    for (int i = 0; i < 3; i++) {
        labels[i] = helper_label();
        J pt_op = {
            {"op", "datum_points"},
            {"label", labels[i]},
            {"reference", {{"kind", "default_csys"}}},
            {"points", J::array({J{{"name", "p"}, {"position", xyz(locations[i].data())}}})}};
        generic_points(pt_op);
    }
    J pl_op = {
        {"op", "datum_plane"},
        {"label", helper_label()},
        {"reference",
         {{"kind", "through_points"}, {"points", J::array({labels[0], labels[1], labels[2]})}}}};
    J details = through_points_plane(pl_op);
    int surface_id = details["plane_frame"]["surface_id"].get<int>();
    log("SKETCH_ANCHOR_HELPER=1 support=%d anchor=%d normal=%.6f,%.6f,%.6f\n", frame.surface,
        surface_id, anchor_normal[0], anchor_normal[1], anchor_normal[2]);
    return surface_id;
}
ProSectionPointType point_type(const std::string &s) {
    if (s == "start")
        return PRO_ENT_START;
    if (s == "end")
        return PRO_ENT_END;
    if (s == "center")
        return PRO_ENT_CENTER;
    if (s == "left_tangent")
        return PRO_ENT_LEFT_TANGENT;
    if (s == "right_tangent")
        return PRO_ENT_RIGHT_TANGENT;
    if (s == "top_tangent")
        return PRO_ENT_TOP_TANGENT;
    if (s == "bottom_tangent")
        return PRO_ENT_BOTTOM_TANGENT;
    return PRO_ENT_WHOLE;
}
// FEAT-034/T02: one explicit direction field. dir=+1 sweeps counterclockwise
// from the logical start to the logical end in the user's sketch frame (the
// legacy meaning of start/end); dir=-1 sweeps clockwise. A stored Pro2dArcdef
// is always counterclockwise, so a clockwise arc or a mirrored section frame
// stores the two angles swapped; the swap map keeps the user's logical
// endpoints under their own names and start/end dimension references.
std::map<int, bool> arc_endpoint_swapped;
std::map<std::string, bool> arc_logical_swapped;
int arc_direction(const J &e) {
    if (!e.contains("dir"))
        return 1;
    const J &value = e.at("dir");
    if (!value.is_number_integer())
        throw std::runtime_error(
            "Arc dir must be the strict integer +1 (counterclockwise) or -1 (clockwise)");
    int dir = value.get<int>();
    if (dir != 1 && dir != -1)
        throw std::runtime_error(
            "Arc dir must be the strict integer +1 (counterclockwise) or -1 (clockwise)");
    return dir;
}
// ArcRepresentation is declared in generic_api.h so sketch_edit.cpp shares it.
ArcRepresentation arc_representation(double logical_start, double logical_end, int dir,
                                     bool mirrored) {
    double start = logical_start, end = logical_end;
    bool swapped = false;
    if (dir == -1) {
        std::swap(start, end);
        swapped = !swapped;
    }
    if (mirrored) {
        std::swap(start, end);
        swapped = !swapped;
    }
    double turn = 2 * acos(-1.0);
    if (fabs(remainder(end - start, turn)) < 1e-12)
        throw std::runtime_error("Arc sweep must be strictly between 0 and 360 degrees; "
                                 "use circle for a complete circle");
    start = fmod(start + turn, turn);
    end = fmod(end + turn, turn);
    if (fabs(start) < 1e-12)
        start = 0;
    if (fabs(end) < 1e-12)
        end = 0;
    if (end <= start)
        end += turn;
    return {start, end, swapped};
}
// FEAT-034/T02: a user start/end reference must stay on the user's own
// endpoint even when the stored representation is swapped.
ProSectionPointType logical_point(int entity, ProSectionPointType type) {
    if (type != PRO_ENT_START && type != PRO_ENT_END)
        return type;
    auto swapped = arc_endpoint_swapped.find(entity);
    if (swapped != arc_endpoint_swapped.end() && swapped->second)
        return type == PRO_ENT_START ? PRO_ENT_END : PRO_ENT_START;
    return type;
}
// Constraint references need a real location on the referenced entity; the
// section origin degenerates with arcs centered there (BUG-068) and idx_pnt
// must stay unused for non-spline entities per the Toolkit contract.
ProSelection selected(ProSection section, int id, ProSectionPointType type) {
    type = logical_point(id, type);
    Pro2dEntdef *def = nullptr;
    CK(ProSectionEntityGet(section, id, &def));
    Pro2dPnt p;
    bool have = false;
    if (def->type == PRO_2D_LINE || def->type == PRO_2D_CENTER_LINE) {
        auto line = (Pro2dLinedef *)def;
        if (type == PRO_ENT_END) {
            p[0] = line->end2[0];
            p[1] = line->end2[1];
        } else if (type == PRO_ENT_START) {
            p[0] = line->end1[0];
            p[1] = line->end1[1];
        } else {
            p[0] = (line->end1[0] + line->end2[0]) / 2;
            p[1] = (line->end1[1] + line->end2[1]) / 2;
        }
        have = true;
    } else if (def->type == PRO_2D_COORD_SYS) {
        p[0] = 0.0;
        p[1] = 0.0;
        have = true;
    } else if (def->type == PRO_2D_POINT) {
        auto pt = (Pro2dPointdef *)def;
        p[0] = pt->pnt[0];
        p[1] = pt->pnt[1];
        have = true;
    } else if (def->type == PRO_2D_CIRCLE) {
        auto circle = (Pro2dCircledef *)def;
        if (type == PRO_ENT_CENTER) {
            p[0] = circle->center[0];
            p[1] = circle->center[1];
        } else if (type == PRO_ENT_LEFT_TANGENT) {
            p[0] = circle->center[0] - circle->radius;
            p[1] = circle->center[1];
        } else if (type == PRO_ENT_RIGHT_TANGENT) {
            p[0] = circle->center[0] + circle->radius;
            p[1] = circle->center[1];
        } else if (type == PRO_ENT_TOP_TANGENT) {
            p[0] = circle->center[0];
            p[1] = circle->center[1] + circle->radius;
        } else if (type == PRO_ENT_BOTTOM_TANGENT) {
            p[0] = circle->center[0];
            p[1] = circle->center[1] - circle->radius;
        } else {
            p[0] = circle->center[0] + circle->radius;
            p[1] = circle->center[1];
        }
        have = true;
    } else if (def->type == PRO_2D_ARC) {
        auto arc = (Pro2dArcdef *)def;
        if (type == PRO_ENT_START || type == PRO_ENT_END) {
            double a = type == PRO_ENT_START ? arc->start_angle : arc->end_angle;
            p[0] = arc->center[0] + arc->radius * cos(a);
            p[1] = arc->center[1] + arc->radius * sin(a);
        } else if (type == PRO_ENT_CENTER) {
            p[0] = arc->center[0];
            p[1] = arc->center[1];
        } else if (type == PRO_ENT_LEFT_TANGENT) {
            p[0] = arc->center[0] - arc->radius;
            p[1] = arc->center[1];
        } else if (type == PRO_ENT_RIGHT_TANGENT) {
            p[0] = arc->center[0] + arc->radius;
            p[1] = arc->center[1];
        } else if (type == PRO_ENT_TOP_TANGENT) {
            p[0] = arc->center[0];
            p[1] = arc->center[1] + arc->radius;
        } else if (type == PRO_ENT_BOTTOM_TANGENT) {
            p[0] = arc->center[0];
            p[1] = arc->center[1] - arc->radius;
        } else {
            double a = (arc->start_angle + arc->end_angle) / 2;
            p[0] = arc->center[0] + arc->radius * cos(a);
            p[1] = arc->center[1] + arc->radius * sin(a);
        }
        have = true;
    } else if (def->type == PRO_2D_B_SPLINE) {
        auto bs = (Pro2dBSplinedef *)def;
        if (bs->num_c_points >= 2 && bs->c_pnts) {
            if (type == PRO_ENT_END) {
                p[0] = bs->c_pnts[bs->num_c_points - 1][0];
                p[1] = bs->c_pnts[bs->num_c_points - 1][1];
            } else if (type == PRO_ENT_START) {
                p[0] = bs->c_pnts[0][0];
                p[1] = bs->c_pnts[0][1];
            } else {
                int mid = bs->num_c_points / 2;
                p[0] = bs->c_pnts[mid][0];
                p[1] = bs->c_pnts[mid][1];
            }
            have = true;
        }
    } else if (def->type == PRO_2D_SPLINE) {
        auto sp = (Pro2dSplinedef *)def;
        if (sp->n_points >= 2 && sp->point_arr) {
            if (type == PRO_ENT_END) {
                p[0] = sp->point_arr[sp->n_points - 1][0];
                p[1] = sp->point_arr[sp->n_points - 1][1];
            } else if (type == PRO_ENT_START) {
                p[0] = sp->point_arr[0][0];
                p[1] = sp->point_arr[0][1];
            } else {
                unsigned mid = sp->n_points / 2;
                p[0] = sp->point_arr[mid][0];
                p[1] = sp->point_arr[mid][1];
            }
            have = true;
        }
    }
    ProSelection s = nullptr;
    CK(ProSectionEntityGetSelected(section, id, type, have ? p : nullptr, PRO_VALUE_UNUSED, &s));
    return s;
}
// BUG-097 L2: structured failure receipt for feature completion. The
// ProErrorlist traversal in errors() (geometry.cpp) has always logged and
// concatenated element errors; the actual loss point was downstream �?a failed
// CompleteFeature only surfaced "Toolkit call CompleteFeature failed with code
// -1", leaving the element/type/error triples and the original section solver
// messages in native.log. The report below is bounded (element sample cap 20,
// section sample cap 20, totals kept) and every missing piece stays explicitly
// unavailable instead of being fabricated.
J last_feature_error_report = nullptr;
J feature_error_report(const char *api, ProError code, const char *failed_stage) {
    J sample = J::array();
    for (const auto &entry : feature_error_entries)
        sample.push_back(
            {{"element", entry.element}, {"type", entry.type}, {"error", entry.error}});
    J section = J::array();
    for (const auto &message : section_error_messages)
        section.push_back(message);
    J section_errors = {{"available", section_error_captured},
                        {"total", section_error_captured ? J(section_error_total) : J(nullptr)},
                        {"truncated", section_error_captured &&
                                          section_error_total > (int)section_error_messages.size()},
                        {"sample", section}};
    if (!section_error_captured)
        section_errors["unavailable_reason"] = "no section solve ran before this failure";
    return {{"api", api},
            {"code", code},
            {"failed_stage", failed_stage},
            {"element_errors",
             {{"total", feature_error_total},
              {"truncated", feature_error_total > (int)feature_error_entries.size()},
              {"sample", sample}}},
            {"section_errors", section_errors}};
}
void redefine(ProFeature *f, ProElement root) {
    mechdog::raii::ProArrayHandle<ProFeatureCreateOptions> options;
    CK(options.allocate(1));
    options[0] = mechdog::effective_default_create_opt();
    ProErrorlist es = {};
    ProError e =
        ProFeatureWithoptionsRedefine(nullptr, f, root, options.get(), PRO_REGEN_NO_FLAGS, &es);
    errors(es);
    if (e != PRO_TK_NO_ERROR)
        last_feature_error_report =
            feature_error_report("ProFeatureWithoptionsRedefine", e, "CompleteFeature");
    check(e, "CompleteFeature");
}
// BUG-064/T05: datum-plane projections into a sketch only succeed when the
// plane is orthogonal to the support plane. On a tilted support every
// principal datum plane is oblique, so the sketch is left with the single
// orientation projection and ProSectionSolve fails. A datum axis parallel to
// the support plane still projects to a line reference; collect those axes.
struct AxisRef {
    int id;
    V direction;
};
static std::vector<AxisRef> axis_refs;
static ProError axis_ref_cb(ProGeomitem *item, ProError status, ProAppData) {
    if (status)
        return PRO_TK_NO_ERROR;
    AxisGeometry geometry = inspect_axis_geometry(item);
    if (geometry.known)
        axis_refs.push_back(
            {item->id, {geometry.direction[0], geometry.direction[1], geometry.direction[2]}});
    return PRO_TK_NO_ERROR;
}
static ProError axis_feat_cb(ProFeature *f, ProError status, ProAppData) {
    ProFeattype type;
    if (!status && ProFeatureTypeGet(f, &type) == PRO_TK_NO_ERROR &&
        (type == PRO_FEAT_DATUM_AXIS || type == PRO_FEAT_DATUM))
        ProFeatureGeomitemVisit(f, PRO_AXIS, axis_ref_cb, nullptr, nullptr);
    return PRO_TK_NO_ERROR;
}
// DEV-047 T06: describe the solved section with the entities the kernel will
// actually use. A failed feature creation can then distinguish an open or
// branched contour from a geometry or feature-tree problem without guessing
// the cause from a bare Toolkit code.
static J bspline_polyline_points(const J &entity, int segments) {
    const J &control = entity.at("control_points");
    const auto knots = entity.at("knots").get<std::vector<double>>();
    const J raw_weights = entity.value("weights", J(nullptr));
    const auto weights = raw_weights.is_null() ? std::vector<double>(control.size(), 1.0)
                                               : raw_weights.get<std::vector<double>>();
    const int degree = entity.at("degree");
    const int count = (int)control.size();
    const double first = knots.at(degree), last = knots.at(count);
    std::vector<V> homogeneous;
    for (int i = 0; i < count; i++) {
        const double w = weights.at(i);
        homogeneous.push_back(
            {control[i][0].get<double>() * w, control[i][1].get<double>() * w, w});
    }
    J points = J::array({control.front()});
    std::vector<V> work(degree + 1);
    for (int i = 1; i < segments; i++) {
        const double t = first + (last - first) * ((double)i / segments);
        const int span = (int)(std::upper_bound(knots.begin(), knots.end(), t) - knots.begin()) - 1;
        if (span < degree || span >= count)
            throw std::runtime_error("B-spline approximation could not resolve the knot span");
        for (int j = 0; j <= degree; j++)
            work[j] = homogeneous[span - degree + j];
        for (int level = 1; level <= degree; level++)
            for (int j = degree; j >= level; j--) {
                const int index = span - degree + j;
                const double alpha =
                    (t - knots[index]) / (knots[index + degree - level + 1] - knots[index]);
                work[j] = add(scale(work[j - 1], 1.0 - alpha), scale(work[j], alpha));
            }
        const auto &p = work[degree];
        const double x = p[0] / p[2], y = p[1] / p[2];
        if (!std::isfinite(x) || !std::isfinite(y))
            throw std::runtime_error("B-spline approximation produced a nonfinite coordinate");
        points.push_back({x, y});
    }
    points.push_back(control.back());
    return points;
}

void delete_feature_quiet(int feat_id);

struct SketchAutodimSolveFailed : std::runtime_error {
    using std::runtime_error::runtime_error;
};

struct SketchIntentDrift : std::runtime_error {
    J receipt;
    explicit SketchIntentDrift(J evidence)
        : std::runtime_error("Sketch intent displaced geometry after regeneration"),
          receipt(std::move(evidence)) {
    }
};

static J sketch_attempt(const J &op, const J &approximations, const char *force_mode,
                        const std::string &fallback_from, const std::string &autodim_error) {
    Frame frame = sketch_frame(op);
    if (!frame.orientation_exact) {
        log("SKETCH_ORIENTATION_HELPER=1 support=%d\n", frame.surface);
        frame.orientation = build_helper_orientation(frame);
    }
    // BUG-173: before opening an incomplete sketch feature, make sure at least
    // one datum plane perpendicular to BOTH the support plane and the
    // orientation plane exists. Standard XY/XZ/YZ supports already satisfy this
    // via the template datum planes (zero extra features created); singly-tilted
    // through_points planes get one reusable helper anchor plane so
    // ProSectionEntityFromProjection succeeds deterministically and
    // pin_coordinate_origin can pin both section axes.
    collect_datum_planes_quiet();
    V orient_normal = frame.n;
    for (const auto &p : planes)
        if (p.id == frame.orientation)
            orient_normal = normalized(V{p.n[0], p.n[1], p.n[2]});
    int helper_anchor_surface_id = -1;
    bool has_orthogonal_anchor = false;
    for (const auto &p : planes) {
        if (p.id == frame.orientation)
            continue;
        V n = normalized(V{p.n[0], p.n[1], p.n[2]});
        if (fabs(dot(n, frame.n)) < 1e-5 && fabs(dot(n, orient_normal)) < 1e-5) {
            has_orthogonal_anchor = true;
            break;
        }
    }
    if (!has_orthogonal_anchor && fabs(dot(orient_normal, frame.n)) < 1e-5) {
        helper_anchor_surface_id = build_helper_anchor_plane(frame, orient_normal, op);
    }
    ProSelection plane_ref = selection(frame.surface, PRO_SURFACE),
                 orient = selection(frame.orientation, PRO_SURFACE);
    ProElement root = node(nullptr, PRO_E_FEATURE_TREE);
    integer(root, PRO_E_FEATURE_TYPE, PRO_FEAT_CURVE);
    integer(root, PRO_E_CURVE_TYPE, PRO_CURVE_TYPE_SKETCHED);
    std::wstring label = wide(op.at("label"));
    text(root, PRO_E_STD_FEATURE_NAME, label.c_str());
    ProElement setup = node(node(root, PRO_E_STD_SECTION), PRO_E_STD_SEC_SETUP_PLANE);
    ref(setup, PRO_E_STD_SEC_PLANE, plane_ref);
    integer(setup, PRO_E_STD_SEC_PLANE_VIEW_DIR, PRO_SEC_VIEW_DIR_SIDE_ONE);
    integer(setup, PRO_E_STD_SEC_PLANE_ORIENT_DIR, PRO_SEC_ORIENT_DIR_UP);
    ref(setup, PRO_E_STD_SEC_PLANE_ORIENT_REF, orient);
    ProFeature f = {};
    bool root_extracted = false;
    bool in_solve = false;
    bool fallback_eligible = false;
    try {
        f = create(root, PRO_FEAT_CR_INCOMPLETE_FEAT);
        CK(ProElementFree(&root));
        root = nullptr;
        CK(ProFeatureElemtreeExtract(&f, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &root));
        root_extracted = true;
        ProElement sk = get(root, {PRO_E_STD_SECTION, PRO_E_SKETCHER});
        ProSection section = nullptr;
        CK(ProElementSpecialvalueGet(sk, nullptr, (ProAppData *)&section));
        int projected;
        CK(ProSectionEntityFromProjection(section, orient, &projected));
        std::vector<int> coordinate_anchors = {projected};
        collect_datum_planes_quiet();
        // BUG-087 + BUG-173: order candidate datum planes so planes perpendicular
        // to both support and orientation (including any helper anchor just built)
        // are tried first, followed by planes perpendicular to the support, and
        // finally general non-parallel planes as a last resort. This avoids
        // hundreds of guaranteed PRO_TK_BAD_INPUTS (-2) calls on oblique planes.
        for (const auto &p : planes)
            if (p.id == frame.orientation)
                orient_normal = normalized(V{p.n[0], p.n[1], p.n[2]});
        std::vector<int> tier0, tier1, tier2;
        for (const auto &p : planes) {
            V n = normalized(V{p.n[0], p.n[1], p.n[2]});
            if (p.id == frame.orientation || fabs(dot(n, frame.n)) >= 0.95)
                continue;
            double to_orientation = fabs(dot(n, orient_normal));
            if (to_orientation >= 1 - 1e-6) {
                log("SKETCH_ANCHOR_SKIPPED=%d parallel_to_orientation=%.9f\n", p.id,
                    to_orientation);
                continue;
            }
            double to_support = fabs(dot(n, frame.n));
            if (p.id == helper_anchor_surface_id)
                tier0.insert(tier0.begin(), p.id);
            else if (to_support < 1e-5 && to_orientation < 1e-5)
                tier0.push_back(p.id);
            else if (to_support < 1e-4)
                tier1.push_back(p.id);
            else
                tier2.push_back(p.id);
        }
        auto try_anchor_planes = [&](const std::vector<int> &ids) {
            for (int pid : ids) {
                if (coordinate_anchors.size() >= 2)
                    return;
                ProSelection s = selection(pid, PRO_SURFACE);
                ProError e = ProSectionEntityFromProjection(section, s, &projected);
                ProSelectionFree(&s);
                log("PROJECT_REFERENCE=%d code=%d entity=%d\n", pid, e, projected);
                if (!e) {
                    coordinate_anchors.push_back(projected);
                    log("SKETCH_ANCHOR_PLANE=%d\n", pid);
                    return;
                }
            }
        };
        // RFC-003 P0-A5-2: optional associative origin_point projected into section
        // BEFORE anchor planes so associative sketches anchor to the moving datum point
        // rather than fixed world datum planes.
        int projected_origin_point_id = -1;
        const bool has_associative_origin_point =
            op.contains("origin_point") && !op["origin_point"].is_null();
        if (has_associative_origin_point) {
            ProSelection opt_sel = resolve(op["origin_point"]);
            ProError proj_err =
                ProSectionEntityFromProjection(section, opt_sel, &projected_origin_point_id);
            ProSelectionFree(&opt_sel);
            log("PROJECT_ORIGIN_POINT code=%d entity=%d\n", (int)proj_err,
                projected_origin_point_id);
            check(proj_err, "ProSectionEntityFromProjection(origin_point)");
            coordinate_anchors.push_back(projected_origin_point_id);
        }
        if (!has_associative_origin_point) {
            try_anchor_planes(tier0);
            try_anchor_planes(tier1);
            try_anchor_planes(tier2);
        }
        if (coordinate_anchors.size() == 1) {
            // No usable datum plane existed, so the section carries only the
            // orientation reference and ProSectionSolve fails. Fall back to a
            // datum axis parallel to the support plane; its projection is a line
            // reference. An oblique axis would project to a point and is skipped.
            V orient_line = cross(frame.n, orient_normal);
            double length = sqrt(dot(orient_line, orient_line));
            axis_refs.clear();
            CK(ProSolidFeatVisit((ProSolid)board, axis_feat_cb, nullptr, nullptr));
            for (auto &a : axis_refs) {
                if (fabs(dot(a.direction, frame.n)) > 1e-6)
                    continue;
                if (length > 1e-9 && fabs(dot(a.direction, orient_line)) / length > 1 - 1e-6)
                    continue;
                ProSelection s = selection(a.id, PRO_AXIS);
                ProError e = ProSectionEntityFromProjection(section, s, &projected);
                ProSelectionFree(&s);
                log("PROJECT_REFERENCE_AXIS=%d code=%d entity=%d\n", a.id, e, projected);
                if (!e) {
                    coordinate_anchors.push_back(projected);
                    log("SKETCH_ANCHOR_AXIS=%d\n", a.id);
                    break;
                }
            }
            if (coordinate_anchors.size() == 1)
                log("SKETCH_REFERENCE_INCOMPLETE axes=%d\n", (int)axis_refs.size());
        }
        ProMatrix loc;
        CK(ProSectionLocationGet(section, loc));
        for (int row = 0; row < 4; row++)
            log("SECTION_MATRIX_%d=%.9f,%.9f,%.9f,%.9f\n", row, loc[row][0], loc[row][1],
                loc[row][2], loc[row][3]);
        // BUG-097 L1: on an incomplete feature over an oblique support,
        // ProSectionLocationGet has been observed returning the identity while the
        // sketch is placed on a plane where the identity cannot be the true
        // location: a true identity would mean the section coordinate system is
        // the world axes with the section plane at world Z=0 through the origin.
        // Mapping world coordinates through that placeholder writes world XY into
        // the section. Detect the full 4x4 identity, but only fall back to the
        // placement frame basis when the identity is actually impossible for this
        // sketch; on a support where identity is a legitimate placement (world XY
        // through the origin, e.g. the named XY plane) the location matrix keeps
        // the mapping and the two projections coincide there anyway. This is not
        // the external patch pasted in: the plausibility guard and diagnostics are
        // derived from the current source and the frame semantics above.
        const bool loc_is_identity = [&]() {
            for (int row = 0; row < 4; row++)
                for (int col = 0; col < 4; col++)
                    if (fabs(loc[row][col] - (row == col ? 1.0 : 0.0)) > 1e-12)
                        return false;
            return true;
        }();
        const bool identity_plausible =
            fabs(frame.n[0]) < 1e-9 && fabs(frame.n[1]) < 1e-9 && fabs(frame.n[2] - 1) < 1e-9 &&
            fabs(frame.origin[0]) < 1e-9 && fabs(frame.origin[1]) < 1e-9 &&
            fabs(frame.origin[2]) < 1e-9;
        const bool use_frame_basis = loc_is_identity && !identity_plausible;
        log("SECTION_LOCATION_IDENTITY=%d using_%s identity_plausible=%d\n",
            loc_is_identity ? 1 : 0, use_frame_basis ? "frame_basis" : "location_matrix",
            identity_plausible ? 1 : 0);
        J section_location = {{"matrix_identity", loc_is_identity},
                              {"identity_plausible", identity_plausible},
                              {"uv_mapping", use_frame_basis ? "frame_basis" : "location_matrix"}};
        // The inverse mapping used by the arc/round-trip reports must mirror the
        // projection above: with the frame-basis fallback the location matrix is a
        // placeholder, so report against the placement frame itself instead of the
        // meaningless identity.
        ProMatrix effective_loc;
        if (use_frame_basis) {
            for (int col = 0; col < 3; col++) {
                effective_loc[0][col] = frame.u[col];
                effective_loc[1][col] = frame.v[col];
                effective_loc[2][col] = frame.n[col];
                effective_loc[3][col] = frame.origin[col];
            }
            effective_loc[0][3] = effective_loc[1][3] = effective_loc[2][3] = 0.0;
            effective_loc[3][3] = 1.0;
        } else
            memcpy(effective_loc, loc, sizeof(effective_loc));
        const bool mirrored =
            use_frame_basis ? false : dot(V{loc[2][0], loc[2][1], loc[2][2]}, frame.n) < 0;
        arc_endpoint_swapped.clear();
        arc_logical_swapped.clear();
        auto project = [&](const J &p, double *out) {
            V w = add(frame.origin, add(scale(frame.u, p.at(0).get<double>()),
                                        scale(frame.v, p.at(1).get<double>())));
            if (use_frame_basis) {
                // The location matrix is a placeholder, so project with the exact
                // frame the sketch was placed with: the section coordinates are the
                // user's own frame coordinates until the kernel reports otherwise.
                V d = add(w, scale(frame.origin, -1));
                out[0] = dot(d, frame.u);
                out[1] = dot(d, frame.v);
                return;
            }
            for (int i = 0; i < 2; i++)
                out[i] = (w[0] - loc[3][0]) * loc[i][0] + (w[1] - loc[3][1]) * loc[i][1] +
                         (w[2] - loc[3][2]) * loc[i][2];
        };
        CK(ProSectionIntentManagerModeSet(section, PRO_B_FALSE));
        Pro2dCoordSysdef cs = {};
        cs.type = PRO_2D_COORD_SYS;
        if (has_associative_origin_point && projected_origin_point_id >= 0) {
            Pro2dEntdef *pt_def = nullptr;
            if (ProSectionEntityGet(section, projected_origin_point_id, &pt_def) ==
                    PRO_TK_NO_ERROR &&
                pt_def && pt_def->type == PRO_2D_POINT) {
                auto *p2d = (Pro2dPointdef *)pt_def;
                cs.pnt[0] = p2d->pnt[0];
                cs.pnt[1] = p2d->pnt[1];
                log("SKETCH_CSYS_AT_ORIGIN_POINT=%.9f,%.9f\n", cs.pnt[0], cs.pnt[1]);
            }
        }
        int csid;
        CK(ProSectionEntityAdd(section, (Pro2dEntdef *)&cs, &csid));
        std::map<std::string, int> entities;
        auto add_line = [&](const std::string &name, const J &a, const J &b, bool centerline,
                            bool construction) {
            Pro2dLinedef l = {};
            l.type = centerline ? PRO_2D_CENTER_LINE : PRO_2D_LINE;
            project(a, l.end1);
            project(b, l.end2);
            log("LINE_%s=%.9f,%.9f -> %.9f,%.9f\n", name.c_str(), l.end1[0], l.end1[1], l.end2[0],
                l.end2[1]);
            int id;
            CK(ProSectionEntityAdd(section, (Pro2dEntdef *)&l, &id));
            if (!centerline)
                CK(ProSectionEntityConstructionSet(section, id,
                                                   construction ? PRO_B_TRUE : PRO_B_FALSE));
            entities[name] = id;
        };
        // FEAT-039/W01: a controlled weld regularises the request coordinates
        // before anything is written, so the move is bounded by construction.
        J spec = op.at("entities");
        J weld_report = apply_endpoint_weld(op, spec);
        // BUG-165: for multi-entity B-spline profiles, unify micro-gap shared
        // vertices (<= 1e-4 mm) involving b_spline entities before projection
        // so bitwise-identical endpoints reach ProSectionEntityAdd.
        bool spec_has_bspline = false;
        for (const auto &item : spec) {
            if (item.value("type", std::string()) == "b_spline" &&
                !item.value("construction", false)) {
                spec_has_bspline = true;
                break;
            }
        }
        int bspline_native_vertex_merges = 0;
        if (spec_has_bspline && op.value("endpoint_policy", "report") != "reject") {
            const double merge_tol = 1e-4;
            struct BsEndRef {
                size_t idx;
                std::string type;
                bool is_start;
                bool anchor_fixed;
                double x;
                double y;
            };
            std::vector<BsEndRef> ends;
            for (size_t i = 0; i < spec.size(); ++i) {
                const auto &item = spec[i];
                if (item.value("construction", false))
                    continue;
                const std::string t = item.value("type", std::string());
                if (t == "b_spline" && item.contains("control_points") &&
                    item["control_points"].is_array() && item["control_points"].size() >= 2) {
                    const auto &pts = item["control_points"];
                    ends.push_back({i, t, true, false, pts.front()[0].get<double>(),
                                    pts.front()[1].get<double>()});
                    ends.push_back({i, t, false, false, pts.back()[0].get<double>(),
                                    pts.back()[1].get<double>()});
                } else if (t == "line" && item.contains("start") && item.contains("end")) {
                    ends.push_back({i, t, true, false, item["start"][0].get<double>(),
                                    item["start"][1].get<double>()});
                    ends.push_back({i, t, false, false, item["end"][0].get<double>(),
                                    item["end"][1].get<double>()});
                } else if (t == "arc" && item.contains("center") && item.contains("radius") &&
                           item.contains("start_angle") && item.contains("end_angle")) {
                    const double cx = item["center"][0].get<double>();
                    const double cy = item["center"][1].get<double>();
                    const double r = item["radius"].get<double>();
                    const double sa = item["start_angle"].get<double>() * acos(-1.0) / 180.0;
                    const double ea = item["end_angle"].get<double>() * acos(-1.0) / 180.0;
                    ends.push_back({i, t, true, true, cx + r * cos(sa), cy + r * sin(sa)});
                    ends.push_back({i, t, false, true, cx + r * cos(ea), cy + r * sin(ea)});
                }
            }
            std::vector<bool> visited(ends.size(), false);
            for (size_t i = 0; i < ends.size(); ++i) {
                if (visited[i])
                    continue;
                std::vector<size_t> cluster = {i};
                visited[i] = true;
                for (size_t q = 0; q < cluster.size(); ++q) {
                    const auto &cur = ends[cluster[q]];
                    for (size_t j = 0; j < ends.size(); ++j) {
                        if (visited[j])
                            continue;
                        if (std::hypot(cur.x - ends[j].x, cur.y - ends[j].y) <= merge_tol) {
                            visited[j] = true;
                            cluster.push_back(j);
                        }
                    }
                }
                if (cluster.size() < 2)
                    continue;
                bool touches_bspline = false;
                double tx = 0.0, ty = 0.0;
                bool has_fixed = false;
                for (size_t c : cluster) {
                    if (ends[c].type == "b_spline")
                        touches_bspline = true;
                    if (ends[c].anchor_fixed && !has_fixed) {
                        tx = ends[c].x;
                        ty = ends[c].y;
                        has_fixed = true;
                    }
                }
                if (!touches_bspline)
                    continue;
                if (!has_fixed) {
                    for (size_t c : cluster) {
                        tx += ends[c].x;
                        ty += ends[c].y;
                    }
                    tx /= (double)cluster.size();
                    ty /= (double)cluster.size();
                }
                bool any_moved = false;
                for (size_t c : cluster) {
                    if (ends[c].anchor_fixed)
                        continue;
                    if (ends[c].x == tx && ends[c].y == ty)
                        continue;
                    any_moved = true;
                    auto &ent = spec[ends[c].idx];
                    if (ends[c].type == "b_spline") {
                        if (ends[c].is_start)
                            ent["control_points"].front() = J::array({tx, ty});
                        else
                            ent["control_points"].back() = J::array({tx, ty});
                    } else if (ends[c].type == "line") {
                        ent[ends[c].is_start ? "start" : "end"] = J::array({tx, ty});
                    }
                }
                if (any_moved)
                    bspline_native_vertex_merges++;
            }
        }
        for (auto e : spec) {
            std::string type = e.at("type"), name = e.at("name");
            bool construction = e.value("construction", false);
            int id = -1;
            if (type == "line" || type == "centerline") {
                add_line(name, e["start"], e["end"], type == "centerline", construction);
                continue;
            }
            if (type == "rectangle" || type == "polyline") {
                J points;
                if (type == "rectangle") {
                    auto a = e["min"], b = e["max"];
                    points = J::array({a, J::array({b[0], a[1]}), b, J::array({a[0], b[1]})});
                } else
                    points = e["points"];
                int count = (int)points.size(),
                    segments =
                        count - 1 + ((type == "rectangle" || e.value("closed", false)) ? 1 : 0);
                for (int i = 0; i < segments; i++)
                    add_line(name + "_" + std::to_string(i), points[i], points[(i + 1) % count],
                             false, construction);
                continue;
            }
            if (type == "circle") {
                Pro2dCircledef c = {};
                c.type = PRO_2D_CIRCLE;
                project(e["center"], c.center);
                c.radius = e["radius"];
                CK(ProSectionEntityAdd(section, (Pro2dEntdef *)&c, &id));
            } else if (type == "point") {
                Pro2dPointdef pt = {};
                pt.type = PRO_2D_POINT;
                project(e["position"], pt.pnt);
                CK(ProSectionEntityAdd(section, (Pro2dEntdef *)&pt, &id));
            } else if (type == "arc") {
                Pro2dArcdef a = {};
                a.type = PRO_2D_ARC;
                project(e["center"], a.center);
                a.radius = e["radius"];
                double start = e["start_angle"].get<double>() * acos(-1.0) / 180,
                       end = e["end_angle"].get<double>() * acos(-1.0) / 180;
                double p[2], q[2];
                J center = e["center"];
                project(J::array({center[0].get<double>() + a.radius * cos(start),
                                  center[1].get<double>() + a.radius * sin(start)}),
                        p);
                project(J::array({center[0].get<double>() + a.radius * cos(end),
                                  center[1].get<double>() + a.radius * sin(end)}),
                        q);
                ArcRepresentation rep = arc_representation(
                    atan2(p[1] - a.center[1], p[0] - a.center[0]),
                    atan2(q[1] - a.center[1], q[0] - a.center[0]), arc_direction(e), mirrored);
                a.start_angle = rep.start_angle;
                a.end_angle = rep.end_angle;
                CK(ProSectionEntityAdd(section, (Pro2dEntdef *)&a, &id));
                arc_endpoint_swapped[id] = rep.swapped;
                arc_logical_swapped[name] = rep.swapped;
            } else if (type == "spline") {
                auto points = e["points"];
                if (e.value("closed", false) && points.front() != points.back())
                    points.push_back(J(points.front()));
                std::vector<std::array<double, 2>> xy(points.size());
                for (size_t i = 0; i < xy.size(); i++)
                    project(points[i], xy[i].data());
                Pro2dSplinedef s = {};
                s.type = PRO_2D_SPLINE;
                s.tangency_type =
                    e.value("closed", false) ? PRO_2D_SPLINE_TAN_PERIODIC : PRO_2D_SPLINE_TAN_NONE;
                s.n_points = (unsigned)xy.size();
                s.point_arr = (Pro2dPnt *)xy.data();
                CK(ProSectionEntityAdd(section, (Pro2dEntdef *)&s, &id));
            } else if (type == "b_spline") {
                id = add_section_bspline(section, e, project);
            } else if (type == "ellipse") {
                Pro2dEllipsedef ell = {};
                ell.type = PRO_2D_ELLIPSE;
                project(e["center"], ell.origin);
                // Under the frame-basis fallback the location matrix is a
                // placeholder; the alignment check then follows the assumed
                // section axes (the placement frame) instead of the identity.
                double align = fabs(
                    dot(frame.u, V{effective_loc[0][0], effective_loc[0][1], effective_loc[0][2]}));
                if (align > 0.99999) {
                    ell.x_radius = e["x_radius"];
                    ell.y_radius = e["y_radius"];
                } else if (align < 0.00001) {
                    ell.x_radius = e["y_radius"];
                    ell.y_radius = e["x_radius"];
                } else
                    throw std::runtime_error("Ellipse axes must align with the section axes");
                CK(ProSectionEntityAdd(section, (Pro2dEntdef *)&ell, &id));
            } else
                throw std::runtime_error("Unknown sketch entity type");
            if (type != "point")
                CK(ProSectionEntityConstructionSet(section, id,
                                                   construction ? PRO_B_TRUE : PRO_B_FALSE));
            entities[name] = id;
        }
        const bool intent_sandbox = op.contains("intent_sandbox") &&
                                    op["intent_sandbox"].is_boolean() &&
                                    op["intent_sandbox"].get<bool>();
        J design_intent_receipt = nullptr;
        auto resolve_entity_id = [&](const std::string &ename) -> int {
            return ename == "@origin" ? csid : entities.at(ename);
        };
        if (!intent_sandbox && !op.value("constraints", J::array()).empty()) {
            CK(ProSectionIntentManagerModeSet(section, PRO_B_TRUE));
            for (auto c : op["constraints"]) {
                const std::string ctype_name = c["type"].get<std::string>();
                ProConstraintType ctype_enum = PRO_CONSTRAINT_TYPE_UNKNOWN;
                if (!resolve_sketch_constraint_type(ctype_name, c["refs"].size(), ctype_enum))
                    throw std::runtime_error("Unsupported sketch constraint type: " + ctype_name);
                std::vector<ProSelection> refs;
                for (auto r : c["refs"]) {
                    int eid = resolve_entity_id(r["entity"].get<std::string>());
                    ProSelection s = selected(section, eid, point_type(r.value("point", "whole")));
                    refs.push_back(s);
                }
                int cid;
                ProError err = ProSectionConstraintCreate(section, refs.data(), (int)refs.size(),
                                                          ctype_enum, &cid);
                for (auto s : refs)
                    ProSelectionFree(&s);
                if (err != PRO_TK_E_FOUND)
                    check(err, "CreateSketchConstraint");
            }
            CK(ProSectionIntentManagerModeSet(section, PRO_B_FALSE));
        }
        std::map<std::string, ProSecdimType> dt = {
            {"length", PRO_TK_DIM_LINE},
            {"radius", PRO_TK_DIM_RAD},
            {"diameter", PRO_TK_DIM_DIA},
            {"distance", PRO_TK_DIM_PNT_PNT},
            {"horizontal", PRO_TK_DIM_PNT_PNT_HORIZ},
            {"vertical", PRO_TK_DIM_PNT_PNT_VERT},
            {"line_distance", PRO_TK_DIM_LINE_LINE},
            {"angle", PRO_TK_DIM_LINES_ANGLE},
            {"arc_angle", PRO_TK_DIM_ARC_ANGLE},
            {"ellipse_x_radius", PRO_TK_DIM_ELLIPSE_X_RADIUS},
            {"ellipse_y_radius", PRO_TK_DIM_ELLIPSE_Y_RADIUS}};
        J dims = J::object();
        J coordinate_plan;
        J solving_op = op;
        const J &profile = op.at("entities").front();
        const bool single_profile =
            op.at("entities").size() == 1 && !profile.value("construction", false);
        const bool closed_bs =
            single_profile && profile["type"] == "b_spline" && profile.contains("control_points") &&
            points_coincide_2d(profile["control_points"].front(), profile["control_points"].back());
        const bool closed_chain =
            single_profile && profile["type"] == "polyline" && profile.value("closed", false);
        const bool require_loop =
            closed_bs || closed_chain ||
            (single_profile && profile["type"] == "spline" && profile.value("closed", false));
        const bool trace_loop = require_loop || (single_profile && profile["type"] == "circle");
        J loop_stages = J::object();
        auto record_loop = [&](ProSection current, const char *phase, const J &summary) {
            if (!trace_loop)
                return;
            const auto points = section_target_snapshot(current, entities);
            log("LOOP_STAGE=%s POINTS=%s\n", phase, points.dump().c_str());
            loop_stages[phase] = {
                {"closed_contours", summary.value("closed_contours", -1)},
                {"open_ends", summary.value("open_ends", -1)},
                {"area_mm2", summary.value("solved_section_area_mm2", J(nullptr))}};
        };
        if (trace_loop)
            record_loop(section, "entity_add", section_profile_summary(section, "entity_add"));
        if (force_mode != nullptr) {
            last_sketch_solver_info = {
                {"requested", op.value("dimensioning", "auto")},
                {"used", force_mode},
                {"selection_reason", "autodim_failed_fallback_to_coordinates"}};
        } else {
            last_sketch_solver_info = profile_dimensioning_choice(op);
        }
        if ((closed_chain || closed_bs) && op.value("dimensions", J::array()).empty() &&
            op.value("constraints", J::array()).empty() &&
            last_sketch_solver_info["used"] == "autodim") {
            last_sketch_solver_info["used"] = "coordinates";
            last_sketch_solver_info["selection_reason"] = "pin_closed_profile_vertices";
        }
        solving_op["dimensioning"] = last_sketch_solver_info["used"];
        fallback_eligible = (force_mode == nullptr && op.value("dimensioning", "auto") == "auto" &&
                             last_sketch_solver_info["used"] == "autodim" &&
                             op.value("dimensions", J::array()).empty() &&
                             op.value("constraints", J::array()).empty());
        if (fallback_eligible) {
            for (const auto &entity : op.at("entities")) {
                if (entity.value("type", "") == "spline") {
                    fallback_eligible = false;
                    break;
                }
            }
        }
        // FEAT-010/BUG-049/BUG-284: resolve the deviation policy before solving so a
        // malformed explicit tolerance fails before any mutation, and oblique planes
        // get a 0.01 mm floor when geometry_tolerance_mm is omitted.
        const bool inclined_plane = std::max({std::fabs(frame.n[0]), std::fabs(frame.n[1]),
                                              std::fabs(frame.n[2])}) < 1.0 - 1e-6;
        const DeviationPolicy deviation_policy = resolve_geometry_tolerance(
            op, solving_op["dimensioning"].get<std::string>(), inclined_plane);
        const char *deviation_context = std::string(deviation_policy.source) == "request"
                                            ? "geometry_tolerance_mm"
                                            : "Coordinate dimensioning";
        J deviation_targets;
        last_sketch_reference_info = {
            {"anchor_count", (int)coordinate_anchors.size()},
            {"reference_incomplete", coordinate_anchors.size() < 2},
            {"helper_orientation_created", !frame.orientation_exact},
            {"helper_anchor_created", helper_anchor_surface_id >= 0},
            {"entity_count", (int)entities.size()},
            {"origin_pin_u", nullptr},
            {"origin_pin_v", nullptr},
            {"origin_pin_available", nullptr},
        };
        if (has_associative_origin_point && projected_origin_point_id >= 0) {
            CK(ProSectionIntentManagerModeSet(section, PRO_B_TRUE));
            ProSelection c_refs[2] = {selected(section, csid, PRO_ENT_CENTER),
                                      selected(section, projected_origin_point_id, PRO_ENT_WHOLE)};
            int cid = -1;
            ProError cerr =
                ProSectionConstraintCreate(section, c_refs, 2, PRO_CONSTRAINT_SAME_POINT, &cid);
            ProSelectionFree(&c_refs[0]);
            ProSelectionFree(&c_refs[1]);
            CK(ProSectionIntentManagerModeSet(section, PRO_B_FALSE));
            log("SKETCH_ORIGIN_POINT_LOCK csid=%d proj=%d code=%d cid=%d\n", csid,
                projected_origin_point_id, (int)cerr, cid);
            if (cerr != PRO_TK_NO_ERROR && cerr != PRO_TK_E_FOUND)
                check(cerr, "LockSketchOriginPoint");
        }
        if (solving_op["dimensioning"] == "coordinates") {
            if (!op.value("dimensions", J::array()).empty() ||
                !op.value("constraints", J::array()).empty())
                throw std::runtime_error("Coordinate dimensioning cannot be combined with supplied "
                                         "dimensions/constraints");
            // The section axes are whatever Creo picked for the support plane and its
            // orientation reference; the sketch u axis may meet them at any angle.
            // Coordinate dimensions are created and verified in native section
            // coordinates either way, so name the input u/v components after their
            // dominant section axis instead of rejecting unaligned frames. Under
            // the frame-basis fallback the assumed section x axis is frame.u, so
            // the effective matrix (not the placeholder identity) answers here.
            double u_to_section_x =
                dot(frame.u, V{effective_loc[0][0], effective_loc[0][1], effective_loc[0][2]});
            std::array<int, 2> axes = fabs(u_to_section_x) >= sqrt(0.5) ? std::array<int, 2>{0, 1}
                                                                        : std::array<int, 2>{1, 0};
            log("COORDINATE_AXES u_to_section_x=%.9f axes=%d,%d\n", u_to_section_x, axes[0],
                axes[1]);
            // BUG-242 / BUG-244: a closed multi-arc profile makes ProSectionSolve
            // infer coincidence/tangency constraints that fight the coordinate
            // dimensions, moving arc centres by up to 0.126 mm. Per Creo 10 SDK
            // ProSection.h and pt_section/TestSect.c, ProSectionSolveRigid fixes all
            // entity coordinates relative to the first section csys and goes straight
            // to ProSectionRegenerate without calling ProSectionAutodim (which can
            // hang or crash Creo 10 with -11 PRO_TK_COMM_ERROR on dense multi-arc
            // closed loops). Capture the target snapshot BEFORE solving so post-solve
            // geometry deviation measures against the authored input.
            pre_solved_with_autodim = false;
            bool has_arc_or_bspline = false;
            for (const auto &entity : op.at("entities")) {
                const auto &et = entity.at("type").get_ref<const std::string &>();
                if (et == "arc" || et == "b_spline")
                    has_arc_or_bspline = true;
            }
            // BUG-295: inclined analytic planes (!frame.orientation_exact) can trigger
            // redundant inferred constraints in ProSectionSolve and fall back to
            // ProSectionAutodim with tens of mm of drift on large-coordinate polygons.
            // Lock them rigidly via ProSectionSolveRigid before falling back to
            // coordinate dimensions, matching arc/b_spline profiles.
            // When origin_point is associatively locked to csid via SAME_POINT,
            // ProSectionSolveRigid locks the entire profile rigidly to csid without
            // adding fixed world-datum dimensions, so the profile tracks origin_point
            // associatively across upstream edits (RFC-003 P0-A5-2).
            const bool prefer_rigid_solve =
                has_associative_origin_point || has_arc_or_bspline || !frame.orientation_exact;
            bool rigid_solved = false;
            bool origin_pinned_for_rigid = has_associative_origin_point;
            ProError last_rigid_code = PRO_TK_NO_ERROR;
            J rigid_error_messages = J::array();
            J pre_rigid_targets = nullptr;
            auto capture_rigid_errors = [&](ProWSecerror err, const char *tag) {
                int err_count = 0;
                if (!err || ProSecerrorCount(&err, &err_count) != PRO_TK_NO_ERROR)
                    return;
                log("SKETCH_RIGID_ERRORS tag=%s count=%d\n", tag, err_count);
                for (int i = 0; i < err_count && i < 5; i++) {
                    ProMsg msg = {};
                    if (ProSecerrorMsgGet(err, i, msg) == PRO_TK_NO_ERROR) {
                        char utf8[4096] = {};
                        WideCharToMultiByte(CP_UTF8, 0, msg, -1, utf8, sizeof(utf8), nullptr,
                                            nullptr);
                        log("SKETCH_RIGID_ERROR tag=%s message=%s\n", tag, utf8);
                        if (rigid_error_messages.size() < 5)
                            rigid_error_messages.push_back(std::string(utf8));
                    }
                }
            };
            if (prefer_rigid_solve) {
                // BUG-278: set tight 1e-9 mm epsilon BEFORE ProSectionSolveRigid
                // so high-precision (6-decimal) arc centres, B-spline control points,
                // and inclined-plane vertices are not shifted by Creo's looser default epsilon.
                CK(ProSectionEpsilonSet(section, 0.000000001));
                pre_rigid_targets = section_target_snapshot(section, entities);
                auto run_rigid_once = [&](const char *tag) -> ProError {
                    ProWSecerror rigid_error = nullptr;
                    if (ProSecerrorAlloc(&rigid_error) != PRO_TK_NO_ERROR)
                        return PRO_TK_GENERAL_ERROR;
                    ProError code = ProSectionSolveRigid(section, &rigid_error);
                    log("SKETCH_RIGID_SOLVE tag=%s code=%d\n", tag, (int)code);
                    if (code != PRO_TK_NO_ERROR)
                        capture_rigid_errors(rigid_error, tag);
                    ProSecerrorFree(&rigid_error);
                    return code;
                };
                last_rigid_code = run_rigid_once("initial");
                if (last_rigid_code != PRO_TK_NO_ERROR && !has_associative_origin_point) {
                    // BUG-339: on inclined analytical planes where a helper anchor plane
                    // passes through the profile centroid rather than section (0,0), the
                    // coordinate system csid is unpinned along that anchor axis; pin csid
                    // to the projected reference lines and retry rigid solve before falling
                    // back to coordinate dimensions.
                    pin_coordinate_origin(section, csid, coordinate_anchors, dims);
                    origin_pinned_for_rigid = true;
                    last_rigid_code = run_rigid_once("pinned_origin");
                }
                if (last_rigid_code != PRO_TK_NO_ERROR) {
                    // BUG-295: on meter-scale sketches (e.g. 4.5 m frigate plates at
                    // X=80 m), 1e-9 mm epsilon can underflow Creo's rigid solver; retry
                    // with 1e-4 mm epsilon before falling back to coordinate dimensions.
                    CK(ProSectionEpsilonSet(section, 0.0001));
                    last_rigid_code = run_rigid_once("relaxed_epsilon");
                }
                rigid_solved = last_rigid_code == PRO_TK_NO_ERROR;
            }
            if (rigid_solved) {
                pre_solved_with_autodim = true;
                deviation_targets = pre_rigid_targets;
                coordinate_plan = {
                    {"dimension_ids", dims}, {"targets", deviation_targets}, {"origin_id", csid}};
            } else {
                coordinate_plan = coordinate_dimensions(
                    section, csid, entities, axes, coordinate_anchors, origin_pinned_for_rigid);
                if (origin_pinned_for_rigid && dims.is_object()) {
                    for (auto it = dims.begin(); it != dims.end(); ++it)
                        coordinate_plan["dimension_ids"][it.key()] = it.value();
                }
                dims = coordinate_plan["dimension_ids"];
                deviation_targets = coordinate_plan["targets"];
            }
            last_sketch_solver_info["rigid_solve"] = {
                {"attempted", prefer_rigid_solve},
                {"succeeded", rigid_solved},
                {"code", (int)last_rigid_code},
                {"pinned_origin_retry", origin_pinned_for_rigid},
                {"error_messages", rigid_error_messages}};
        } else if (op.value("dimensions", J::array()).empty() &&
                   op.value("constraints", J::array()).empty()) {
            // BUG-278: unconstrained interpolating spline profiles in autodim
            // mode previously lost ~0.683 mm to ProSectionAutodim. Solve them
            // rigidly first so the authored interpolation points stay exact.
            bool has_spline = false;
            for (const auto &entity : op.at("entities")) {
                if (entity.at("type").get_ref<const std::string &>() == "spline") {
                    has_spline = true;
                    break;
                }
            }
            if (has_spline) {
                CK(ProSectionEpsilonSet(section, 0.000000001));
                deviation_targets = section_target_snapshot(section, entities);
                ProWSecerror rigid_error = nullptr;
                if (ProSecerrorAlloc(&rigid_error) == PRO_TK_NO_ERROR) {
                    ProError rigid_code = ProSectionSolveRigid(section, &rigid_error);
                    log("SKETCH_SPLINE_RIGID_SOLVE=%d\n", (int)rigid_code);
                    if (rigid_code == PRO_TK_NO_ERROR)
                        pre_solved_with_autodim = true;
                    ProSecerrorFree(&rigid_error);
                }
            }
        }
        if (intent_sandbox) {
            design_intent_receipt =
                run_sketch_intent_sandbox(section, csid, op, entities, dt, project,
                                          deviation_policy, dims, deviation_targets);
        } else {
            for (auto d : op.value("dimensions", J::array())) {
                std::vector<int> ids;
                std::vector<ProSectionPointType> senses;
                for (auto r : d["refs"]) {
                    int eid = resolve_entity_id(r["entity"].get<std::string>());
                    ids.push_back(eid);
                    senses.push_back(logical_point(eid, point_type(r.value("point", "whole"))));
                }
                double place[2];
                project(d["position"], place);
                int id;
                CK(ProSecdimCreate(section, ids.data(), senses.data(), (int)ids.size(),
                                   dt.at(d["type"]), place, &id));
                CK(ProSecdimValueSet(section, id, d["value"]));
                dims[d["name"].get<std::string>()] = id;
            }
        }
        // Non-coordinates modes snapshot the pre-solve section so the solved
        // geometry can be measured against the same named entities afterwards.
        if (deviation_targets.is_null())
            deviation_targets = section_target_snapshot(section, entities);
        in_solve = true;
        J solver_info = solve_profile(section, solving_op, [&]() {
            if (trace_loop) {
                record_loop(section, "solved", section_profile_summary(section, "solved"));
                loop_stages["solved"]["deviation"] =
                    geometry_deviation_stage(section, deviation_targets, deviation_policy);
            }
        });
        in_solve = false;
        // BUG-165: verify multi-entity B-spline closure post-solve; if the kernel
        // still reports open endpoints within <= 1e-3 mm, apply explicit
        // PRO_CONSTRAINT_SAME_POINT + bounded rigid-solve convergence retry and
        // emit structured pre-failure diagnostics.
        J bspline_closure_diag = nullptr;
        if (spec_has_bspline) {
            J post_rep = section_profile_summary(section, "post_solve_bspline");
            int open_before = post_rep.value("open_ends", 0);
            bool recovery_attempted = false;
            bool recovery_succeeded = false;
            int constraints_added = 0;
            if (open_before > 0) {
                recovery_attempted = true;
                std::set<std::pair<int, int>> constrained_pairs;
                for (const auto &sample : post_rep.value("open_end_samples", J::array())) {
                    const double gap = sample.value("nearest_gap_mm", 1e9);
                    const int ea = sample.value("entity", -1);
                    const int eb = sample.value("nearest_entity", -1);
                    if (ea < 0 || eb < 0 || ea == eb || gap > 1e-3)
                        continue;
                    auto key = std::minmax(ea, eb);
                    if (constrained_pairs.count(key))
                        continue;
                    constrained_pairs.insert(key);
                    const auto &pa = sample.at("point");
                    const auto &pb = sample.at("nearest_point");
                    auto pick_end = [&](int eid, double px, double py) -> ProSectionPointType {
                        Pro2dEntdef *def = nullptr;
                        if (ProSectionEntityGet(section, eid, &def) != PRO_TK_NO_ERROR || !def)
                            return PRO_ENT_START;
                        double sx = 0.0, sy = 0.0, ex = 0.0, ey = 0.0;
                        if (def->type == PRO_2D_B_SPLINE) {
                            auto *bs = (Pro2dBSplinedef *)def;
                            if (bs->num_c_points >= 2 && bs->c_pnts) {
                                sx = bs->c_pnts[0][0];
                                sy = bs->c_pnts[0][1];
                                ex = bs->c_pnts[bs->num_c_points - 1][0];
                                ey = bs->c_pnts[bs->num_c_points - 1][1];
                            }
                        } else if (def->type == PRO_2D_LINE) {
                            auto *ln = (Pro2dLinedef *)def;
                            sx = ln->end1[0];
                            sy = ln->end1[1];
                            ex = ln->end2[0];
                            ey = ln->end2[1];
                        } else if (def->type == PRO_2D_ARC) {
                            auto *ar = (Pro2dArcdef *)def;
                            sx = ar->center[0] + ar->radius * cos(ar->start_angle);
                            sy = ar->center[1] + ar->radius * sin(ar->start_angle);
                            ex = ar->center[0] + ar->radius * cos(ar->end_angle);
                            ey = ar->center[1] + ar->radius * sin(ar->end_angle);
                        }
                        return std::hypot(px - sx, py - sy) <= std::hypot(px - ex, py - ey)
                                   ? PRO_ENT_START
                                   : PRO_ENT_END;
                    };
                    ProSectionPointType pt_a =
                        pick_end(ea, pa[0].get<double>(), pa[1].get<double>());
                    ProSectionPointType pt_b =
                        pick_end(eb, pb[0].get<double>(), pb[1].get<double>());
                    ProSelection sa = nullptr, sb = nullptr;
                    try {
                        sa = selected(section, ea, pt_a);
                        sb = selected(section, eb, pt_b);
                        ProSelection pair_refs[2] = {sa, sb};
                        int cid = 0;
                        ProError cerr = ProSectionConstraintCreate(section, pair_refs, 2,
                                                                   PRO_CONSTRAINT_SAME_POINT, &cid);
                        if (cerr == PRO_TK_NO_ERROR || cerr == PRO_TK_E_FOUND)
                            constraints_added++;
                    } catch (...) {
                    }
                    if (sa)
                        ProSelectionFree(&sa);
                    if (sb)
                        ProSelectionFree(&sb);
                }
                if (constraints_added > 0) {
                    ProWSecerror rerr = nullptr;
                    if (ProSecerrorAlloc(&rerr) == PRO_TK_NO_ERROR) {
                        ProError rcode = ProSectionSolveRigid(section, &rerr);
                        if (rcode != PRO_TK_NO_ERROR) {
                            ProSectionEpsilonSet(section, 0.0001);
                            rcode = ProSectionSolveRigid(section, &rerr);
                        }
                        ProSecerrorFree(&rerr);
                        if (rcode == PRO_TK_NO_ERROR) {
                            ProSectionRegenerate(section, nullptr);
                        }
                    }
                }
                J after_rep = section_profile_summary(section, "post_recovery_bspline");
                int open_after = after_rep.value("open_ends", 0);
                recovery_succeeded = (open_after == 0);
                bspline_closure_diag = {
                    {"native_vertex_merges", bspline_native_vertex_merges},
                    {"open_ends_before_recovery", open_before},
                    {"open_ends_after_recovery", open_after},
                    {"recovery_attempted", recovery_attempted},
                    {"recovery_succeeded", recovery_succeeded},
                    {"same_point_constraints_added", constraints_added},
                    {"max_endpoint_gap_mm", after_rep.value("max_endpoint_gap_mm", 0.0)},
                    {"open_end_samples", after_rep.value("open_end_samples", J::array())},
                };
            } else if (bspline_native_vertex_merges > 0) {
                bspline_closure_diag = {
                    {"native_vertex_merges", bspline_native_vertex_merges},
                    {"open_ends_before_recovery", 0},
                    {"open_ends_after_recovery", 0},
                    {"recovery_attempted", false},
                    {"recovery_succeeded", true},
                };
            }
        }
        solver_info["requested"] = op.value("dimensioning", "auto");
        if (last_sketch_solver_info.is_object() && last_sketch_solver_info.contains("rigid_solve"))
            solver_info["rigid_solve"] = last_sketch_solver_info["rigid_solve"];
        if (!fallback_from.empty()) {
            solver_info["fallback_from"] = fallback_from;
            solver_info["autodim_error"] = autodim_error;
            solver_info["selection_reason"] = "autodim_failed_fallback_to_coordinates";
        }
        J deviation_regenerate =
            geometry_deviation_stage(section, deviation_targets, deviation_policy);
        // Some constraints move geometry only when leaving Intent Manager.
        // Reject the uncommitted section before any downstream feature sees it.
        if (intent_sandbox && deviation_regenerate.is_object() &&
            deviation_regenerate.contains("max_deviation_mm") &&
            deviation_regenerate["max_deviation_mm"].is_number() &&
            deviation_regenerate["max_deviation_mm"].get<double>() >
                design_intent_receipt.at("rollback_tol_mm").get<double>()) {
            design_intent_receipt["post_solve_deviation_mm"] =
                deviation_regenerate["max_deviation_mm"];
            throw SketchIntentDrift(design_intent_receipt);
        }
        // FEAT-039/W01: the weld residual is read back while the solved section is
        // still the one the entities were written into.
        double weld_residual = -1.0;
        if (weld_report.value("applied_pairs", 0) > 0)
            weld_residual = endpoint_weld_residual(section, entities, weld_report);
        solver_info["section_location"] = section_location;
        if (!coordinate_plan.is_null())
            solver_info["coordinate_geometry"] =
                verify_coordinate_plan(section, coordinate_plan["targets"],
                                       coordinate_plan["origin_id"], deviation_policy);
        CK(ProElementSpecialvalueSet(sk, (ProAppData)section));
        redefine(&f, root);
        CK(ProFeatureElemtreeFree(&f, root));
        root = nullptr;
        ProSelectionFree(&plane_ref);
        plane_ref = nullptr;
        ProSelectionFree(&orient);
        orient = nullptr;
        ProSection saved = nullptr;
        ProError copy_code = ProFeatureSectionCopy(&f, 0, &saved);
        J native_section = {{"available", false}, {"query_code", copy_code}};
        J arc_geometry = J::array();
        J deviation_feature;
        if (!copy_code) {
            try {
                native_section = section_profile_summary(saved, "sketch");
                record_loop(saved, "complete_feature", native_section);
                arc_geometry =
                    arc_geometry_report(saved, copy_code, op["entities"], entities, frame.origin,
                                        frame.u, frame.v, effective_loc, mirrored);
                if (!coordinate_plan.is_null())
                    solver_info["coordinate_geometry_after_creation"] =
                        verify_coordinate_plan(saved, coordinate_plan["targets"],
                                               coordinate_plan["origin_id"], deviation_policy);
                deviation_feature =
                    geometry_deviation_stage(saved, deviation_targets, deviation_policy);
            } catch (...) {
                ProSectionFree(&saved);
                throw;
            }
            CK(ProSectionFree(&saved));
        } else if (!coordinate_plan.is_null())
            check(copy_code, "CopySketchSection");
        else {
            log("SECTION_PROFILE_UNAVAILABLE phase=sketch copy_code=%d\n", copy_code);
            deviation_feature = unavailable_deviation_stage(
                "the solved feature section could not be copied (code " +
                std::to_string((int)copy_code) + ")");
        }
        if (arc_geometry.empty())
            arc_geometry =
                arc_geometry_report(nullptr, copy_code, op["entities"], entities, frame.origin,
                                    frame.u, frame.v, effective_loc, mirrored);
        solver_info["native_section"] = native_section;
        if (require_loop) {
            solver_info["loop_stages"] = loop_stages;
            if (native_section.value("closed_contours", 0) != 1 ||
                native_section.value("open_ends", -1) != 0 ||
                native_section.value("branched_points", -1) != 0) {
                stage_operation_result(
                    {{"native_section", native_section}, {"solver", solver_info}});
                throw std::runtime_error(
                    "SKETCH_CLOSURE_UNVERIFIED: expected one closed contour after regeneration");
            }
        }
        // FEAT-010/BUG-049: publish the two-stage fidelity report on the
        // operation result; an enforced policy rejects before the feature ships.
        J geometry_deviation = geometry_deviation_report(
            deviation_regenerate, deviation_feature, deviation_policy.tolerance,
            deviation_policy.enforce, deviation_policy.source);
        // BUG-108: publish the shift verdict next to geometry_deviation before the
        // policy is enforced, so the coordinates verdict is the one the shape gate
        // sees. A deformed sketch is still rejected; a provable rigid translation
        // inside the limit is accepted and says so.
        J sketch_shifted;
        if (!coordinate_plan.is_null()) {
            const J &verification = solver_info.contains("coordinate_geometry_after_creation")
                                        ? solver_info["coordinate_geometry_after_creation"]
                                        : solver_info["coordinate_geometry"];
            sketch_shifted = sketch_shift_block(verification, deviation_policy);
            geometry_deviation["shift_detected"] = sketch_shifted["detected"];
            geometry_deviation["accepted_by_request"] = sketch_shifted["accepted_by_request"];
            geometry_deviation["accepted_rigid"] = sketch_shifted["accepted_rigid"];
            if (sketch_shifted["rigid"].is_boolean()) {
                geometry_deviation["rigid"] = sketch_shifted["rigid"];
                geometry_deviation["translation_mm"] = sketch_shifted["translation_mm"];
                geometry_deviation["translation_magnitude_mm"] =
                    sketch_shifted["translation_magnitude_mm"];
                if (sketch_shifted["residual_mm"].is_number()) {
                    geometry_deviation["shape_deviation_mm"] = sketch_shifted["residual_mm"];
                    geometry_deviation["residual_mm"] = sketch_shifted["residual_mm"];
                }
            }
        } else {
            geometry_deviation["shift_detected"] = nullptr;
            geometry_deviation["accepted_by_request"] = nullptr;
            // Only a measured coordinates solve can prove a rigid translation.
            geometry_deviation["accepted_rigid"] = false;
        }
        enforce_geometry_deviation(geometry_deviation, deviation_policy, deviation_context);
        solver_info["geometry_deviation"] = geometry_deviation;
        solver_info["sketch_shifted"] = sketch_shifted;
        J ids = J::object();
        for (auto item : entities)
            ids[item.first] = item.second;
        remember(
            op, f,
            {{"feature_id", (int)f.id},
             {"entity_ids", ids},
             {"dimension_ids", dims},
             {"solver", solver_info},
             {"geometry", spec},
             {"geometry_stale", false},
             {"last_dimensioning", op.value("dimensioning", "auto")},
             {"surface_id", frame.surface},
             {"normal", frame.n},
             {"origin", frame.origin},
             {"u_axis", frame.u},
             {"v_axis", frame.v},
             {"section_normal_sign",
              use_frame_basis ? 1
                              : (dot(V{loc[2][0], loc[2][1], loc[2][2]}, frame.n) > 0 ? 1 : -1)}});
        if (op.contains("profile"))
            aliases[op["label"].get<std::string>()]["airfoil"] = op["profile"];
        // FEAT-008/T09B: publish the section entity ids on the operation record so
        // the reported revolve_axis.id for an internal centerline is verifiable
        // from the client-visible result (same id space, no guessing).
        // BUG-120/T2-B: the curves this section actually owns, read one by one. T2 on
        // Creo 10 showed one straight line reporting two curve-type items (43/45) plus a
        // third non-curve entry (44), and nothing in the public inspect output says which
        // is which. These facts use the same calls the panel route uses, so a client can
        // see why a position has more than one candidate id instead of guessing.
        J curve_facts = J::array();
        {
            J owned = J::array();
            if (!ProFeatureGeomitemVisit(&f, PRO_CURVE, collect_geom_ids, nullptr, &owned))
                for (auto &entry : owned) {
                    const int owned_id = entry.value("id", 0);
                    ProCurve owned_curve;
                    if (ProCurveInit((ProSolid)board, owned_id, &owned_curve) != PRO_TK_NO_ERROR) {
                        curve_facts.push_back({{"id", owned_id}, {"readable", false}});
                        continue;
                    }
                    ProEnttype owned_kind = (ProEnttype)0;
                    const ProError kind_code = ProCurveTypeGet(owned_curve, &owned_kind);
                    double owned_length = 0.0;
                    const ProError length_code = ProCurveLengthEval(owned_curve, &owned_length);
                    curve_facts.push_back(
                        {{"id", owned_id},
                         {"readable", true},
                         {"type", kind_code == PRO_TK_NO_ERROR ? J((int)owned_kind) : J(nullptr)},
                         {"type_code", (int)kind_code},
                         {"composite", kind_code == PRO_TK_NO_ERROR
                                           ? J(owned_kind == PRO_ENT_CMP_CRV)
                                           : J(nullptr)},
                         {"length_mm",
                          length_code == PRO_TK_NO_ERROR ? J(owned_length) : J(nullptr)},
                         {"length_code", (int)length_code}});
                }
        }
        J sketch_result = {{"feature_id", (int)f.id},
                           {"curve_facts", curve_facts},
                           {"surface_id", frame.surface},
                           {"solver", sketch_solver_receipt(solver_info)},
                           {"section_references", last_sketch_reference_info},
                           {"origin", frame.origin},
                           {"normal", frame.n},
                           {"u_axis", frame.u},
                           {"v_axis", frame.v},
                           {"native_section", native_section},
                           {"arc_geometry", arc_geometry},
                           {"geometry_deviation", geometry_deviation},
                           {"section_location", section_location},
                           {"entity_ids", ids}};
        if (trace_loop)
            sketch_result["loop_stages"] = loop_stages;
        if (!design_intent_receipt.is_null())
            sketch_result["design_intent_receipt"] = design_intent_receipt;
        append_analytic_plane_receipt(sketch_result, frame);
        // BUG-187: warn when an implicit dictionary sketch plane (no explicit
        // v_axis and no flip=true) resolves to the opposite normal of one of the
        // canonical principal frames (XY=+Z, XZ=-Y, YZ=+X), preventing silent
        // v_axis/extrusion sign inversion.
        if (!op.at("plane").is_string() && !op.at("plane").contains("v_axis") &&
            !op.at("plane").value("flip", false)) {
            struct PrincipalFrameSpec {
                const char *name;
                V normal;
                V v_axis;
            };
            static const PrincipalFrameSpec kCanonicalFrames[] = {
                {"XY", {0, 0, 1}, {0, 1, 0}},
                {"XZ", {0, -1, 0}, {0, 0, 1}},
                {"YZ", {1, 0, 0}, {0, 0, 1}},
            };
            for (const auto &spec_frame : kCanonicalFrames) {
                if (dot(frame.n, spec_frame.normal) < -1.0 + 1e-6) {
                    sketch_result["frame_warning"] = {
                        {"code", "frame_mismatch"},
                        {"principal_frame", spec_frame.name},
                        {"canonical_normal", xyz(spec_frame.normal.data())},
                        {"canonical_v_axis", xyz(spec_frame.v_axis.data())},
                        {"actual_normal", frame.n},
                        {"actual_v_axis", frame.v},
                        {"message",
                         std::string("Dictionary sketch plane normal is opposite to frames.") +
                             spec_frame.name +
                             " canonical normal; pass explicit v_axis or flip=true if you intended "
                             "the canonical frame orientation."}};
                    break;
                }
            }
        }
        // FEAT-039/W01: the endpoint weld is reported with what the native side
        // actually did. The coordinates were regularised before the entities were
        // written, so the move is bounded by the request, and the residual is
        // measured on the solved section.
        if (solver_info.contains("weld_requested")) {
            weld_report["epsilon_mm"] = solver_info.value("epsilon_mm", J(nullptr));
            weld_report["epsilon_source"] = solver_info.value("epsilon_source", J(nullptr));
            weld_report["max_residual_mm"] = weld_residual >= 0.0 ? J(weld_residual) : J(nullptr);
            weld_report["applied"] = weld_report.value("applied_pairs", 0) > 0;
            weld_report["note"] =
                "the endpoints were regularised before the entities were written, so the move is "
                "bounded by max_endpoint_move_mm; the residual is measured on the solved section";
            sketch_result["endpoint_weld_native"] = weld_report;
        }
        if (!sketch_shifted.is_null())
            sketch_result["sketch_shifted"] = sketch_shifted;
        if (!approximations.empty())
            sketch_result["b_spline_approximations"] = std::move(approximations);
        if (!bspline_closure_diag.is_null())
            sketch_result["bspline_closure_diagnostic"] = std::move(bspline_closure_diag);
        return sketch_result;
    } catch (const std::exception &ex) {
        log("BUG220_TRACE catch_std id=%d message=%s\n", (int)f.id, ex.what());
        if (root) {
            if (root_extracted)
                ProFeatureElemtreeFree(&f, root);
            else
                ProElementFree(&root);
            root = nullptr;
        }
        // BUG-220: the normal path frees these before the deviation check runs;
        // freeing an already-freed selection hangs the Toolkit, so the catch
        // only releases handles that are still owned.
        if (plane_ref)
            ProSelectionFree(&plane_ref);
        if (orient)
            ProSelectionFree(&orient);
        if (f.id > 0) // BUG-220: roll back the feature this attempt created, committed or not
            delete_feature_quiet(f.id);
        log("BUG220_TRACE catch_std cleanup done id=%d\n", (int)f.id);
        if (in_solve && fallback_eligible)
            throw SketchAutodimSolveFailed(ex.what());
        throw;
    } catch (ProError code) {
        // BUG-207: check() throws the bare ProError, not a std::exception, so the
        // std::exception handler never saw the very failures the auto->coordinates
        // fallback exists for (AutodimensionSketch=-1 went straight to the
        // caller and the fallback log line was unreachable from Toolkit codes).
        if (root) {
            if (root_extracted)
                ProFeatureElemtreeFree(&f, root);
            else
                ProElementFree(&root);
            root = nullptr;
        }
        // BUG-220: the normal path frees these before the deviation check runs;
        // freeing an already-freed selection hangs the Toolkit, so the catch
        // only releases handles that are still owned.
        if (plane_ref)
            ProSelectionFree(&plane_ref);
        if (orient)
            ProSelectionFree(&orient);
        if (f.id > 0) // BUG-220: roll back the feature this attempt created, committed or not
            delete_feature_quiet(f.id);
        if (in_solve && fallback_eligible)
            throw SketchAutodimSolveFailed("Toolkit call " + last_toolkit_error + "=" +
                                           std::to_string((int)code) + " during sketch solve");
        throw;
    } catch (...) {
        if (root) {
            if (root_extracted)
                ProFeatureElemtreeFree(&f, root);
            else
                ProElementFree(&root);
            root = nullptr;
        }
        // BUG-220: the normal path frees these before the deviation check runs;
        // freeing an already-freed selection hangs the Toolkit, so the catch
        // only releases handles that are still owned.
        if (plane_ref)
            ProSelectionFree(&plane_ref);
        if (orient)
            ProSelectionFree(&orient);
        if (f.id > 0) // BUG-220: roll back the feature this attempt created, committed or not
            delete_feature_quiet(f.id);
        if (in_solve && fallback_eligible)
            throw SketchAutodimSolveFailed("non-Toolkit exception during sketch solve");
        throw;
    }
}

J sketch(J op) {
    J approximations = J::array();
    for (auto &entity : op.at("entities")) {
        if (entity.value("type", "") != "b_spline" || !entity.contains("approximation_segments") ||
            entity["approximation_segments"].is_null())
            continue;
        const int segments = entity.at("approximation_segments");
        const J name = entity.at("name");
        J points = bspline_polyline_points(entity, segments);
        entity = {{"type", "polyline"},
                  {"name", name},
                  {"points", std::move(points)},
                  {"construction", entity.value("construction", false)}};
        approximations.push_back({{"entity", name}, {"segments", segments}});
    }
    try {
        return sketch_attempt(op, approximations, nullptr, "", "");
    } catch (const SketchIntentDrift &drift) {
        // The first attempt has released its tree and deleted its feature.
        // Recreate from the original coordinates, never the distorted section.
        J evidence = drift.receipt;
        double tolerance = evidence.at("rollback_tol_mm");
        if (op.contains("geometry_tolerance_mm") && op["geometry_tolerance_mm"].is_number())
            tolerance = std::min(tolerance, op["geometry_tolerance_mm"].get<double>());
        op["geometry_tolerance_mm"] = tolerance;
        op["intent_sandbox"] = false;
        op["dimensions"] = J::array();
        op["constraints"] = J::array();
        op["dimensioning"] = "coordinates";
        J result = sketch_attempt(op, approximations, "coordinates", "", "");
        evidence["constraints_retained"] = 0;
        evidence["auxiliary_added"] = 0;
        evidence["auxiliary_spans"] = J::array();
        evidence["dimensions_retained"] = 0;
        evidence["constraints_rolled_back"] = evidence.at("constraints_exported");
        evidence["dimensions_rolled_back"] = evidence.at("dimensions_exported");
        evidence["fully_defined"] = false;
        evidence["rollback_events"].push_back(
            {{"kind", "section"}, {"reason", "post_solve_displacement_exceeded"}});
        result["design_intent_receipt"] = std::move(evidence);
        return result;
    } catch (const SketchAutodimSolveFailed &autodim_err) {
        log("SKETCH_AUTO_FALLBACK_TO_COORDINATES reason=%s\n", autodim_err.what());
        try {
            return sketch_attempt(op, approximations, "coordinates", "autodim", autodim_err.what());
        } catch (const std::exception &coord_err) {
            throw std::runtime_error(std::string(autodim_err.what()) +
                                     "; coordinates fallback also failed: " + coord_err.what());
        }
    }
}
// ProFeatureWithoptionsCreate reports an invalid section only as a bare code;
// Toolkit validation stays authoritative. Report the native section counts
// when they are available and say plainly when they do not identify the cause
// instead of naming one (R3 §4.2: the old text implied an invalid profile).
std::string section_create_failure(const J &op, bool revolve, ProError error, const J &section) {
    return build_section_create_failure(op, revolve, error, section);
}
// BUG-083: a malformed revolve axis must fail with an actionable message before
// any keyed access; the Python precheck normally rejects these earlier.
