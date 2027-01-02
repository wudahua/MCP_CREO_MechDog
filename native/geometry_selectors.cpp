#include "pch.h"
#include "generic_api.h"
#include "edge_filter_plane.h"
#include "inspection_units.h"
#include "assembly_units.h"
#include "edge_dihedral.h"
// DEV-089 T1: geometric anchor selectors resolved against the current model.
//
// Included by generic.cpp after inspection() and the vector helpers, so this
// translation unit owns the whole matching rule for {kind:'geometry_selector'}.
// The request shape is frozen by creo_mechdog.geometry_selectors; this file is
// the second line of defence and never guesses a candidate.
//
// Coordinates in the inspection record are model length units, so every
// comparison converts model -> millimetres with the executor's own measured
// scale. An unknown scale refuses the selector instead of assuming millimetres
// (BUG-080).

// GeometrySelectorOutcome is declared in generic_api.h (shared with generic.cpp).

double selector_component_error(const V &actual, const V &expected) {
    return std::max(std::max(fabs(actual[0] - expected[0]), fabs(actual[1] - expected[1])),
                    fabs(actual[2] - expected[2]));
}

double selector_axis_distance(const V &point, const V &origin, const V &axis) {
    V offset = {point[0] - origin[0], point[1] - origin[1], point[2] - origin[2]};
    double along = dot(offset, axis);
    V perpendicular = {offset[0] - axis[0] * along, offset[1] - axis[1] * along,
                       offset[2] - axis[2] * along};
    return sqrt(dot(perpendicular, perpendicular));
}

static double selector_segment_distance(const V &point, const V &first, const V &second) {
    V direction = {second[0] - first[0], second[1] - first[1], second[2] - first[2]};
    double length_squared = dot(direction, direction);
    if (length_squared < 1e-18)
        return selector_component_error(point, first);
    V offset = {point[0] - first[0], point[1] - first[1], point[2] - first[2]};
    double t = dot(offset, direction) / length_squared;
    t = std::max(0.0, std::min(1.0, t));
    V nearest = {first[0] + direction[0] * t, first[1] + direction[1] * t,
                 first[2] + direction[2] * t};
    return sqrt(dot(V{point[0] - nearest[0], point[1] - nearest[1], point[2] - nearest[2]},
                    V{point[0] - nearest[0], point[1] - nearest[1], point[2] - nearest[2]}));
}

// BUG-216: curve edges (e.g. spline edges) carry sampled polylines in
// state["edge_near_polylines"][id] (or edge["curve_points"] in unit fixtures).
static const J *selector_edge_polyline(const J &state, const J &edge) {
    if (edge.contains("curve_points") && edge["curve_points"].is_array() &&
        edge["curve_points"].size() >= 2) {
        return &edge["curve_points"];
    }
    if (edge.contains("id") && edge["id"].is_number_integer() &&
        state.contains("edge_near_polylines") && state["edge_near_polylines"].is_object()) {
        const std::string key = std::to_string(edge["id"].get<int>());
        const auto &polylines = state["edge_near_polylines"];
        if (polylines.contains(key) && polylines[key].is_array() && polylines[key].size() >= 2)
            return &polylines[key];
    }
    return nullptr;
}

static double selector_polyline_distance(const V &point, const J &points, double mm_scale) {
    double best = std::numeric_limits<double>::infinity();
    for (size_t i = 0; i + 1 < points.size(); i++) {
        const V first = scale(vec(points[i]), mm_scale);
        const V second = scale(vec(points[i + 1]), mm_scale);
        const double dist = selector_segment_distance(point, first, second);
        if (std::isfinite(dist) && dist < best)
            best = dist;
    }
    return best;
}

std::string selector_id_list(const std::vector<int> &ids) {
    std::string text;
    for (int id : ids)
        text += (text.empty() ? "" : ", ") + std::to_string(id);
    return text;
}

std::string selector_surface_type_name(int type) {
    if (type == PRO_SRF_PLANE)
        return "plane";
    if (type == PRO_SRF_CYL)
        return "cylinder";
    return "type " + std::to_string(type);
}

static std::string selector_surface_list(const std::vector<int> &ids,
                                         const std::vector<int> &types) {
    std::string text;
    for (size_t index = 0; index < ids.size(); index++)
        text += (text.empty() ? "" : ", ") + std::to_string(ids[index]) + " (" +
                selector_surface_type_name(types[index]) + ")";
    return text;
}

double selector_vector_norm(const V &value) {
    return sqrt(dot(value, value));
}

V selector_cross(const V &first, const V &second) {
    return {first[1] * second[2] - first[2] * second[1],
            first[2] * second[0] - first[0] * second[2],
            first[0] * second[1] - first[1] * second[0]};
}

static std::string selector_edge_error(const std::string &form, const std::vector<int> &matches,
                                       int candidates, double tolerance, bool same_circle = false) {
    if (matches.empty()) {
        std::string text = "geometry_selector edge " + form + " matched none of the " +
                           std::to_string(candidates) +
                           " eligible model edges (tolerance_mm=" + std::to_string(tolerance) + ")";
        if (form == "point_mm") {
            text += "; a single point matches a finite straight edge, a circular arc edge, or a "
                    "sampled curve/spline edge (not the circle's centre point) - name a circular "
                    "edge with center_mm+radius_mm (+full_circle:true) instead of its centre point";
        } else if (form == "circular") {
            text += "; re-read creo_inspect_model edges[].arc origin/radius and pass current "
                    "model coordinates";
        } else {
            text += "; re-read creo_inspect_model edges[].start/end and pass current "
                    "coordinates, or use {kind:'edge',id:N}";
        }
        return text;
    }
    if (same_circle) {
        // FEAT-068 A0 / 0.27.0 feedback / BUG-176: one physical rim is reported as several
        // arcs of the same circle. Every one of them passes the centre + radius
        // filter by construction, so "use a smaller tolerance_mm" can never pick
        // one; the caller can pass full_circle:true (for round/chamfer propagation),
        // narrow by point_mm on the span, or select by edge id.
        return "geometry_selector edge " + form + " matched " + std::to_string(matches.size()) +
               " arcs of one circle (ids " + selector_id_list(matches) +
               "); the rim is reported as several arcs with the same centre and radius, so a "
               "smaller tolerance_mm cannot separate them - set full_circle:true to pick one "
               "deterministic arc of the circle, add point_mm on the span you want, "
               "or select one arc with {kind:'edge',id:N}";
    }
    return "geometry_selector edge " + form + " matched " + std::to_string(matches.size()) +
           " edges (ids " + selector_id_list(matches) +
           "); use a smaller tolerance_mm or an anchor that belongs to exactly one edge";
}

// RFC-004 P0-4: match optional adjacent_normals (1..2 unit 3D outward normals)
// against an edge's adjacent planar/cylindrical surfaces using multiset matching.
bool selector_edge_matches_adjacent_normals(const J &spec, const J &edge, const J &state,
                                            const V *probe_pt_mm, double mm_scale) {
    if (!spec.contains("adjacent_normals") || !spec.at("adjacent_normals").is_array() ||
        spec.at("adjacent_normals").empty())
        return true;
    if (!edge.contains("adjacent_surfaces") || !edge.at("adjacent_surfaces").is_array() ||
        !state.contains("surfaces") || !state.at("surfaces").is_array())
        return false;

    const double tol_deg = spec.value("axis_tolerance_deg", 5.0);
    const double cos_min = std::cos(tol_deg * 3.14159265358979323846 / 180.0);

    V ref_pt_mm = {0.0, 0.0, 0.0};
    bool has_ref_pt = false;
    if (probe_pt_mm != nullptr) {
        ref_pt_mm = *probe_pt_mm;
        has_ref_pt = true;
    } else if (edge.contains("start") && edge.contains("end") && edge.at("start").is_array() &&
               edge.at("end").is_array()) {
        const V a = scale(vec(edge["start"]), mm_scale);
        const V b = scale(vec(edge["end"]), mm_scale);
        ref_pt_mm = {0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]), 0.5 * (a[2] + b[2])};
        has_ref_pt = true;
    } else if (edge.contains("arc") && edge.at("arc").is_object()) {
        const J &arc = edge.at("arc");
        const V c = scale(vec(arc.at("origin")), mm_scale);
        const V u = normalized(vec(arc.at("v1")));
        const V v = normalized(vec(arc.at("v2")));
        const double r = arc.at("radius").get<double>() * mm_scale;
        const double mid = 0.5 * (arc.value("start_angle", 0.0) + arc.value("end_angle", 0.0));
        ref_pt_mm = {c[0] + r * (u[0] * std::cos(mid) + v[0] * std::sin(mid)),
                     c[1] + r * (u[1] * std::cos(mid) + v[1] * std::sin(mid)),
                     c[2] + r * (u[2] * std::cos(mid) + v[2] * std::sin(mid))};
        has_ref_pt = true;
    }

    struct FaceNormal {
        V unit;
        bool is_cylinder;
    };
    std::vector<FaceNormal> actual;
    for (const auto &sid_j : edge.at("adjacent_surfaces")) {
        if (!sid_j.is_number_integer())
            continue;
        const int sid = sid_j.get<int>();
        for (const auto &surf : state.at("surfaces")) {
            if (surf.value("id", -1) != sid)
                continue;
            const int stype = surf.value("type", -1);
            if (stype == PRO_SRF_PLANE && surf.contains("normal") && surf.at("normal").is_array()) {
                const V n = vec(surf.at("normal"));
                if (selector_vector_norm(n) > 1e-12)
                    actual.push_back({normalized(n), false});
            } else if (stype == PRO_SRF_CYL && has_ref_pt && surf.contains("origin") &&
                       surf.contains("axis")) {
                const V orig = scale(vec(surf.at("origin")), mm_scale);
                const V ax = normalized(vec(surf.at("axis")));
                const V d = {ref_pt_mm[0] - orig[0], ref_pt_mm[1] - orig[1],
                             ref_pt_mm[2] - orig[2]};
                const double along = dot(d, ax);
                const V radial = {d[0] - ax[0] * along, d[1] - ax[1] * along, d[2] - ax[2] * along};
                if (selector_vector_norm(radial) > 1e-9)
                    actual.push_back({normalized(radial), true});
            }
            break;
        }
    }

    std::vector<bool> used(actual.size(), false);
    for (const auto &want_j : spec.at("adjacent_normals")) {
        if (!want_j.is_array() || want_j.size() != 3)
            return false;
        const V raw_w = vec(want_j);
        if (selector_vector_norm(raw_w) <= 1e-12)
            return false;
        const V w = normalized(raw_w);
        bool matched_one = false;
        for (size_t i = 0; i < actual.size(); ++i) {
            if (used[i])
                continue;
            const double d = dot(actual[i].unit, w);
            // Directed match on cylinder radial distinguishes +/- sides of a 180-deg seam;
            // undirected match on plane handles opposite SDK plane orientation conventions.
            const bool ok = actual[i].is_cylinder ? (d >= cos_min) : (std::fabs(d) >= cos_min);
            if (ok) {
                used[i] = true;
                matched_one = true;
                break;
            }
        }
        if (!matched_one)
            return false;
    }
    return true;
}

// FEAT-097: an edge adjacent to both named faces is their shared edge
// (intersection line). A face is reported in an edge's adjacent_surfaces exactly
// when the edge lies on that face's boundary.
bool selector_edge_on_faces(const J &selector, const J &edge) {
    if (!edge.contains("adjacent_surfaces") || !edge.at("adjacent_surfaces").is_array())
        return false;
    const J &wanted = selector.at("on_faces");
    const int id0 = wanted.at(0).at("id").get<int>();
    const int id1 = wanted.at(1).at("id").get<int>();
    bool has0 = false, has1 = false;
    for (const auto &face : edge.at("adjacent_surfaces")) {
        const int fid = face.get<int>();
        if (fid == id0)
            has0 = true;
        if (fid == id1)
            has1 = true;
    }
    return has0 && has1;
}

// FEAT-097: measured length of a straight or circular edge in millimetres, used
// by the on_faces length_range_mm filter and refusal diagnostics. Returns -1
// when the edge carries no measured length (for example a spline edge).
double selector_edge_length(const J &edge, double mm_scale) {
    if (edge.contains("start") && edge.contains("end")) {
        V a = scale(vec(edge["start"]), mm_scale);
        V b = scale(vec(edge["end"]), mm_scale);
        V d = {b[0] - a[0], b[1] - a[1], b[2] - a[2]};
        return sqrt(dot(d, d));
    }
    if (edge.contains("arc")) {
        const J &arc = edge.at("arc");
        const double radius = arc.at("radius").get<double>() * mm_scale;
        const double start = arc.at("start_angle").get<double>();
        const double finish = arc.at("end_angle").get<double>();
        return radius * fabs(finish - start);
    }
    if (edge.contains("length_mm") && edge.at("length_mm").is_number()) {
        const double len = edge.at("length_mm").get<double>();
        if (std::isfinite(len) && len >= 0.0)
            return len;
    }
    return -1.0;
}

static J selector_nearest_edges(const J &selector, const J &state, double mm_scale,
                                const std::string &form) {
    const double pi = 3.14159265358979323846;
    struct Row {
        double error;
        int id;
        J record;
    };
    std::vector<Row> rows;
    if (form == "circular") {
        const V center = vec(selector["center_mm"]);
        const double radius = selector["radius_mm"].get<double>();
        const bool filter_axis = selector.contains("axis");
        const V requested = filter_axis ? normalized(vec(selector["axis"])) : V{0, 0, 0};
        for (const auto &edge : state.value("edges", J::array())) {
            if (!selector_edge_on_face(selector, edge))
                continue;
            if (!edge.contains("arc"))
                continue;
            const J &arc = edge["arc"];
            const V arc_center = scale(vec(arc["origin"]), mm_scale);
            const double arc_radius = arc["radius"].get<double>() * mm_scale;
            const double radius_error = fabs(arc_radius - radius);
            const double center_error = selector_component_error(arc_center, center);
            J record = {{"id", edge["id"]},
                        {"center_mm", J::array({arc_center[0], arc_center[1], arc_center[2]})},
                        {"radius_mm", arc_radius},
                        {"radius_error_mm", radius_error},
                        {"center_error_mm", center_error}};
            double error = std::max(radius_error, center_error);
            if (filter_axis) {
                V arc_axis = selector_cross(vec(arc["v1"]), vec(arc["v2"]));
                const double axis_length = selector_vector_norm(arc_axis);
                if (axis_length > 1e-9) {
                    arc_axis = scale(arc_axis, 1.0 / axis_length);
                    const double cosine =
                        std::max(-1.0, std::min(1.0, fabs(dot(arc_axis, requested))));
                    const double axis_error = std::acos(cosine) * 180.0 / pi;
                    record["axis_error_deg"] = axis_error;
                }
            }
            record["error_mm"] = error;
            rows.push_back({error, edge["id"].get<int>(), record});
        }
    } else {
        const bool endpoints_form = form == "endpoints";
        const V wanted[2] = {vec(selector.contains("endpoints_mm")
                                     ? selector.at("endpoints_mm").at(0)
                                     : selector.at("point_mm")),
                             endpoints_form ? vec(selector.at("endpoints_mm").at(1)) : V{0, 0, 0}};
        const bool filter_point = selector.contains("point_mm");
        const V point = filter_point ? vec(selector["point_mm"]) : V{0, 0, 0};
        for (const auto &edge : state.value("edges", J::array())) {
            if (!selector_edge_on_face(selector, edge))
                continue;
            const J *polyline = nullptr;
            if ((!edge.contains("start") || !edge.contains("end")) &&
                (endpoints_form || !(polyline = selector_edge_polyline(state, edge)))) {
                continue;
            }
            if (polyline != nullptr) {
                const V first = scale(vec(polyline->front()), mm_scale);
                const V second = scale(vec(polyline->back()), mm_scale);
                const double point_error = selector_polyline_distance(point, *polyline, mm_scale);
                J record = {
                    {"id", edge["id"]},
                    {"endpoints_mm", J::array({J::array({first[0], first[1], first[2]}),
                                               J::array({second[0], second[1], second[2]})})},
                    {"point_error_mm", point_error},
                    {"error_mm", point_error}};
                rows.push_back({point_error, edge["id"].get<int>(), record});
                continue;
            }
            const V first = scale(vec(edge["start"]), mm_scale);
            const V second = scale(vec(edge["end"]), mm_scale);
            double endpoint_error = 0;
            J record = {{"id", edge["id"]},
                        {"endpoints_mm", J::array({J::array({first[0], first[1], first[2]}),
                                                   J::array({second[0], second[1], second[2]})})}};
            if (endpoints_form) {
                const double direct[2] = {selector_component_error(first, wanted[0]),
                                          selector_component_error(second, wanted[1])};
                const double reverse[2] = {selector_component_error(second, wanted[0]),
                                           selector_component_error(first, wanted[1])};
                const bool use_reverse =
                    std::max(reverse[0], reverse[1]) < std::max(direct[0], direct[1]);
                record["endpoint_errors_mm"] = J::array(
                    {use_reverse ? reverse[0] : direct[0], use_reverse ? reverse[1] : direct[1]});
                endpoint_error =
                    use_reverse ? std::max(reverse[0], reverse[1]) : std::max(direct[0], direct[1]);
            }
            double error = endpoint_error;
            if (filter_point) {
                const double point_error = selector_segment_distance(point, first, second);
                record["point_error_mm"] = point_error;
                error = std::max(error, point_error);
            }
            record["error_mm"] = error;
            rows.push_back({error, edge["id"].get<int>(), record});
        }
    }
    std::sort(rows.begin(), rows.end(), [](const Row &a, const Row &b) {
        if (a.error != b.error)
            return a.error < b.error;
        return a.id < b.id;
    });
    if (rows.size() > 5)
        rows.resize(5);
    J nearest = J::array();
    for (auto &row : rows) {
        row.record["suggested_reference"] = {{"kind", "edge"}, {"id", row.id}};
        nearest.push_back(std::move(row.record));
    }
    return nearest;
}

// DEV-098: zero-match surface selectors report the closest nameable faces the
// same way edges do. Only planar and cylindrical faces are listed: they are the
// only types a surface selector can name, and a wrong-type candidate is already
// reported in type_rejected_ids. Diagnostic only - never selected.
static J selector_nearest_surfaces(const J &selector, const J &state, double mm_scale) {
    const double pi = 3.14159265358979323846;
    struct Row {
        double error;
        int id;
        J record;
    };
    std::vector<Row> rows;
    const bool filter_axis = selector.contains("axis");
    const V requested = filter_axis ? normalized(vec(selector["axis"])) : V{0, 0, 0};
    const bool filter_radius = selector.contains("radius_mm");
    const double radius = filter_radius ? selector["radius_mm"].get<double>() : 0.0;
    const bool filter_center = selector.contains("center_mm");
    const V center = filter_center ? vec(selector["center_mm"]) : V{0, 0, 0};
    // radius_mm/center_mm only describe cylinders; a plane that carries the
    // requested direction is a wrong-type candidate reported elsewhere.
    const bool cylinder_only = filter_radius || filter_center;
    for (const auto &surface : state.value("surfaces", J::array())) {
        const int type = surface.value("type", -1);
        const bool plane = type == PRO_SRF_PLANE;
        const bool cylinder = type == PRO_SRF_CYL;
        if (!plane && !cylinder)
            continue;
        if (cylinder_only && !cylinder)
            continue;
        V axis = {0, 0, 0};
        bool has_axis = false;
        if (plane && surface.contains("normal")) {
            axis = normalized(vec(surface["normal"]));
            has_axis = true;
        }
        if (cylinder && surface.contains("axis")) {
            axis = normalized(vec(surface["axis"]));
            has_axis = true;
        }
        if (filter_axis && !has_axis)
            continue;
        const V origin =
            surface.contains("origin") ? scale(vec(surface["origin"]), mm_scale) : V{0, 0, 0};
        J record = {{"id", surface["id"]},
                    {"type", plane ? "plane" : "cylinder"},
                    {"coordinate_space", "model"},
                    {"suggested_reference", {{"kind", "surface"}, {"id", surface["id"]}}}};
        if (surface.contains("origin"))
            record["origin_mm"] = J::array({origin[0], origin[1], origin[2]});
        double error = 0;
        if (filter_axis) {
            const double cosine = std::max(-1.0, std::min(1.0, fabs(dot(axis, requested))));
            record["axis_error_deg"] = std::acos(cosine) * 180.0 / pi;
        }
        record[plane ? "normal" : "axis"] = J::array({axis[0], axis[1], axis[2]});
        if (cylinder && surface.contains("radius")) {
            const double measured = surface["radius"].get<double>() * mm_scale;
            record["radius_mm"] = measured;
            if (filter_radius) {
                const double radius_error = fabs(measured - radius);
                record["radius_error_mm"] = radius_error;
                error = std::max(error, radius_error);
            }
        }
        if (filter_center) {
            const double distance = selector_axis_distance(center, origin, axis);
            record["center_axis_distance_mm"] = distance;
            error = std::max(error, distance);
        }
        if (selector.contains("points_mm")) {
            double worst = 0;
            bool measurable = true;
            for (const auto &item : selector["points_mm"]) {
                const V point = vec(item);
                double offset = 0;
                if (plane && has_axis)
                    offset = fabs(dot(
                        V{point[0] - origin[0], point[1] - origin[1], point[2] - origin[2]}, axis));
                else if (cylinder && has_axis && surface.contains("radius"))
                    offset = fabs(selector_axis_distance(point, origin, axis) -
                                  surface["radius"].get<double>() * mm_scale);
                else {
                    measurable = false;
                    break;
                }
                worst = std::max(worst, offset);
            }
            if (!measurable)
                continue;
            record["points_offset_mm"] = worst;
            error = std::max(error, worst);
        }
        record["error_mm"] = error;
        rows.push_back({error, surface["id"].get<int>(), record});
    }
    std::sort(rows.begin(), rows.end(), [](const Row &a, const Row &b) {
        if (a.error != b.error)
            return a.error < b.error;
        return a.id < b.id;
    });
    if (rows.size() > 5)
        rows.resize(5);
    J nearest = J::array();
    for (auto &row : rows)
        nearest.push_back(std::move(row.record));
    return nearest;
}

// Distance to the finite measured arc, including a possible closest endpoint.
double selector_arc_distance(const J &arc, const V &point, double mm_scale) {
    const V center = scale(vec(arc.at("origin")), mm_scale);
    const V x = normalized(vec(arc.at("v1"))), y = normalized(vec(arc.at("v2")));
    if (selector_vector_norm(selector_cross(x, y)) <= 1e-9)
        return std::numeric_limits<double>::infinity();
    const V delta = {point[0] - center[0], point[1] - center[1], point[2] - center[2]};
    const double radius = arc.at("radius").get<double>() * mm_scale;
    const double start = arc.at("start_angle").get<double>();
    const double finish = arc.at("end_angle").get<double>();
    constexpr double full = 6.28318530717958647692;
    const double angle = std::atan2(dot(delta, y), dot(delta, x));
    double span = finish - start;
    if (span < 0)
        span += full;
    double offset = std::fmod(angle - start, full);
    if (offset < 0)
        offset += full;
    auto distance = [&](double at) {
        V difference{};
        for (int axis = 0; axis < 3; ++axis)
            difference[axis] =
                delta[axis] - radius * (x[axis] * std::cos(at) + y[axis] * std::sin(at));
        return selector_vector_norm(difference);
    };
    return offset <= span ? distance(angle) : std::min(distance(start), distance(finish));
}

// BUG-176: test whether a 3D point lies on a measured circular arc within tolerance.
static bool selector_point_on_arc(const J &arc, const V &point, double mm_scale, double tolerance,
                                  V *out_center = nullptr, double *out_radius = nullptr,
                                  V *out_normal = nullptr, double *out_error = nullptr) {
    V arc_center = scale(vec(arc["origin"]), mm_scale);
    const double arc_radius = arc["radius"].get<double>() * mm_scale;
    V arc_v1 = normalized(vec(arc["v1"]));
    V arc_v2 = normalized(vec(arc["v2"]));
    V normal = selector_cross(arc_v1, arc_v2);
    const double normal_length = selector_vector_norm(normal);
    if (normal_length <= 1e-9)
        return false;
    normal = scale(normal, 1.0 / normal_length);
    V radial = {point[0] - arc_center[0], point[1] - arc_center[1], point[2] - arc_center[2]};
    const double plane_err = fabs(dot(radial, normal));
    if (plane_err > tolerance)
        return false;
    const double rad_err = fabs(selector_vector_norm(radial) - arc_radius);
    if (rad_err > tolerance)
        return false;
    const double two_pi = 2.0 * 3.14159265358979323846;
    const double start_angle = arc["start_angle"].get<double>();
    const double raw_span = arc["end_angle"].get<double>() - start_angle;
    if (raw_span < two_pi - 1e-6) {
        double span = raw_span;
        if (span < 0)
            span += two_pi;
        double offset = std::atan2(dot(radial, arc_v2), dot(radial, arc_v1)) - start_angle;
        offset = std::fmod(offset, two_pi);
        if (offset < 0)
            offset += two_pi;
        const double angular_tolerance = tolerance / std::max(arc_radius, 1e-9) + 1e-6;
        if (offset > span + angular_tolerance && (two_pi - offset) > angular_tolerance)
            return false;
    }
    if (out_center)
        *out_center = arc_center;
    if (out_radius)
        *out_radius = arc_radius;
    if (out_normal)
        *out_normal = normal;
    if (out_error)
        *out_error = std::max(plane_err, rad_err);
    return true;
}

static GeometrySelectorOutcome match_geometry_edge_selector(const J &selector, const J &state,
                                                            double mm_scale, double tolerance) {
    GeometrySelectorOutcome outcome;
    // BUG-155: resolve() picks PRO_EDGE/PRO_SURFACE from this field. The surface
    // matcher always set it; the edge matcher did not, so a matched edge id was
    // initialised as a surface and failed with PRO_TK_NOT_EXIST (-23).
    outcome.target = "edge";
    const bool circular = selector.contains("center_mm") || selector.contains("radius_mm");
    const bool nearest = selector.value("ambiguity", "") == "nearest";
    std::string form = circular                            ? "circular"
                       : selector.contains("endpoints_mm") ? "endpoints"
                                                           : "point_mm";
    std::vector<int> matches;
    J matched = J::array();
    int candidates = 0;
    // Every matched arc keeps its measured circle: the refusal text has to tell
    // "one rim split into arcs" apart from "the tolerance let two circles in".
    std::vector<V> matched_centers;
    std::vector<double> matched_radii;
    std::vector<V> matched_normals;
    bool all_matches_are_arcs = true;
    if (selector.contains("on_faces")) {
        const J &faces = selector.at("on_faces");
        const int face_id0 = faces.at(0).at("id").get<int>();
        const int face_id1 = faces.at(1).at("id").get<int>();
        const bool filter_length = selector.contains("length_range_mm");
        double length_min = 0.0, length_max = 0.0;
        if (filter_length) {
            length_min = selector.at("length_range_mm").at(0).get<double>();
            length_max = selector.at("length_range_mm").at(1).get<double>();
        }
        const int expected = selector.value("expected_count", 1);
        for (const auto &edge : state.value("edges", J::array())) {
            if (!selector_edge_on_faces(selector, edge))
                continue;
            candidates++;
            const double length = selector_edge_length(edge, mm_scale);
            if (filter_length && (length < 0.0 || length < length_min || length > length_max))
                continue;
            const int edge_id = edge.value("id", -1);
            matches.push_back(edge_id);
            J record = {{"id", edge_id}};
            if (length >= 0.0)
                record["length_mm"] = length;
            if (edge.contains("adjacent_surfaces"))
                record["adjacent_surfaces"] = edge.at("adjacent_surfaces");
            matched.push_back(std::move(record));
        }
        if ((int)matches.size() == 1 && expected == 1) {
            outcome.matched = true;
            outcome.id = matches[0];
            outcome.diagnostic = {{"target", "edge"},
                                  {"form", "on_faces"},
                                  {"matched_geometry_id", matches[0]},
                                  {"candidate_count", candidates},
                                  {"tolerance_mm", tolerance},
                                  {"on_faces", faces}};
            return outcome;
        }
        outcome.diagnostic = {{"target", "edge"},
                              {"form", "on_faces"},
                              {"coordinate_space", "model"},
                              {"tolerance_mm", tolerance},
                              {"candidate_count", candidates},
                              {"on_faces", faces},
                              {"expected_count", expected},
                              {"matched_ids", J(matches)},
                              {"matched", matched}};
        if (matches.empty()) {
            outcome.error = "geometry_selector edge on_faces matched none of the " +
                            std::to_string(candidates) + " edges adjacent to both surfaces " +
                            std::to_string(face_id0) + " and " + std::to_string(face_id1) +
                            "; re-read creo_inspect_model edges[].adjacent_surfaces for the "
                            "current model";
        } else {
            // FEAT-097: matches.size()==expected_count is not "more or fewer";
            // it means the declaration was right but one reference still
            // resolves exactly one edge, so the caller must pick each edge.
            const bool count_as_declared = (int)matches.size() == expected;
            outcome.error =
                "geometry_selector edge on_faces matched " + std::to_string(matches.size()) +
                " edges (ids " + selector_id_list(matches) + ") between surfaces " +
                std::to_string(face_id0) + " and " + std::to_string(face_id1) + ", " +
                (count_as_declared
                     ? "exactly the declared expected_count=" + std::to_string(expected) +
                           "; one edge reference resolves one edge, so list one "
                           "{kind:'edge',id:N} reference per edge or narrow length_range_mm"
                     : "but expected_count=" + std::to_string(expected) +
                           "; the two faces share more (or fewer) edges than expected, so the "
                           "edge is ambiguous - narrow length_range_mm or select one edge with "
                           "{kind:'edge',id:N}");
        }
        return outcome;
    }
    if (circular) {
        V center = vec(selector["center_mm"]);
        const double radius = selector["radius_mm"].get<double>();
        const bool filter_axis = selector.contains("axis");
        const double axis_tolerance = selector.value("axis_tolerance_deg", 0.5);
        const double cosine_limit = std::cos(axis_tolerance * 3.14159265358979323846 / 180.0);
        const V requested = filter_axis ? normalized(vec(selector["axis"])) : V{0, 0, 0};
        for (const auto &edge : state.value("edges", J::array())) {
            if (!selector_edge_on_face(selector, edge))
                continue;
            if (!edge.contains("arc"))
                continue; // only measured circular edges are eligible
            candidates++;
            const J &arc = edge["arc"];
            V arc_center = scale(vec(arc["origin"]), mm_scale);
            const double arc_radius = arc["radius"].get<double>() * mm_scale;
            if (fabs(arc_radius - radius) > tolerance)
                continue;
            if (selector_component_error(arc_center, center) > tolerance)
                continue;
            V arc_axis = selector_cross(vec(arc["v1"]), vec(arc["v2"]));
            const double axis_length = selector_vector_norm(arc_axis);
            if (axis_length > 1e-9)
                arc_axis = scale(arc_axis, 1.0 / axis_length);
            if (filter_axis) {
                if (axis_length <= 1e-9)
                    continue; // no measured plane normal, so no axis filter can pass
                if (fabs(dot(arc_axis, requested)) < cosine_limit)
                    continue;
            }
            if (selector.contains("point_mm")) {
                // FEAT-068 A0 / BUG-176: a full rim is often split into two arcs with the
                // same centre and radius. The point selects the piece whose measured
                // angular span contains it; it must lie on the circle.
                V point = vec(selector["point_mm"]);
                if (!selector_point_on_arc(arc, point, mm_scale, tolerance))
                    continue;
            }
            {
                const V probe_pt = selector.contains("point_mm") ? vec(selector["point_mm"]) : V{};
                if (!selector_edge_matches_adjacent_normals(
                        selector, edge, state, selector.contains("point_mm") ? &probe_pt : nullptr,
                        mm_scale))
                    continue;
            }
            const double pi = 3.14159265358979323846;
            const double start_angle = arc.value("start_angle", 0.0);
            const double end_angle = arc.value("end_angle", 0.0);
            const double sweep_rad = fabs(end_angle - start_angle);
            const double sweep_deg = sweep_rad * 180.0 / pi;
            const double length_mm = arc_radius * sweep_rad;
            const bool is_closed = sweep_deg >= 359.0;
            matches.push_back(edge["id"].get<int>());
            matched_centers.push_back(arc_center);
            matched_radii.push_back(arc_radius);
            matched_normals.push_back(arc_axis);
            matched.push_back({{"id", edge["id"]},
                               {"radius_mm", arc_radius},
                               {"center_error_mm", selector_component_error(arc_center, center)},
                               {"length_mm", length_mm},
                               {"sweep_deg", sweep_deg},
                               {"is_closed", is_closed}});
        }
    } else {
        V expected[2] = {vec(selector.contains("endpoints_mm") ? selector.at("endpoints_mm").at(0)
                                                               : selector.at("point_mm")),
                         V{0, 0, 0}};
        if (selector.contains("endpoints_mm"))
            expected[1] = vec(selector.at("endpoints_mm").at(1));
        for (const auto &edge : state.value("edges", J::array())) {
            if (!selector_edge_on_face(selector, edge))
                continue;
            if (!selector.contains("endpoints_mm")) {
                const V adj_probe = selector.contains("point_mm") ? vec(selector["point_mm"]) : V{};
                if (!selector_edge_matches_adjacent_normals(
                        selector, edge, state, selector.contains("point_mm") ? &adj_probe : nullptr,
                        mm_scale))
                    continue;
            }
            if (edge.contains("start") && edge.contains("end")) {
                candidates++;
                V first = scale(vec(edge["start"]), mm_scale);
                V second = scale(vec(edge["end"]), mm_scale);
                double error = 0;
                if (selector.contains("endpoints_mm")) {
                    // Undirected: a straight edge has no meaningful start.
                    double forward = std::max(selector_component_error(first, expected[0]),
                                              selector_component_error(second, expected[1]));
                    double reverse = std::max(selector_component_error(second, expected[0]),
                                              selector_component_error(first, expected[1]));
                    error = std::min(forward, reverse);
                    if (error > tolerance)
                        continue;
                    if (selector.contains("point_mm")) {
                        V point = vec(selector["point_mm"]);
                        if (selector_segment_distance(point, first, second) > tolerance)
                            continue;
                    }
                } else {
                    // FEAT-068 A0: one point on one finite straight edge. The
                    // distance is measured to the segment, never to its infinite
                    // line, so a point beyond an endpoint cannot match.
                    error = selector_segment_distance(expected[0], first, second);
                    if (error > tolerance)
                        continue;
                }
                matches.push_back(edge["id"].get<int>());
                all_matches_are_arcs = false;
                matched.push_back({{"id", edge["id"]}, {"anchor_error_mm", error}});
            } else if (!selector.contains("endpoints_mm") && edge.contains("arc")) {
                // BUG-176: single point_mm also matches circular arc edges when the
                // point lies on the arc curve itself (not at the circle centre).
                candidates++;
                V arc_center = {0, 0, 0};
                double arc_radius = 0.0;
                V arc_normal = {0, 0, 0};
                double error = 0.0;
                if (nearest) {
                    error = selector_arc_distance(edge["arc"], expected[0], mm_scale);
                    if (!std::isfinite(error) || error > tolerance)
                        continue;
                } else if (!selector_point_on_arc(edge["arc"], expected[0], mm_scale, tolerance,
                                                  &arc_center, &arc_radius, &arc_normal, &error)) {
                    continue;
                }
                if (nearest) {
                    // Distance alone carries no circle geometry. Only exact rim hits
                    // can participate in the split-circle proof below.
                    selector_point_on_arc(edge["arc"], expected[0], mm_scale, 1e-6, &arc_center,
                                          &arc_radius, &arc_normal);
                }
                matches.push_back(edge["id"].get<int>());
                matched_centers.push_back(arc_center);
                matched_radii.push_back(arc_radius);
                matched_normals.push_back(arc_normal);
                const auto &a = edge["arc"];
                const double mid =
                    (a.at("start_angle").get<double>() + a.at("end_angle").get<double>()) / 2;
                const V u = normalized(vec(a["v1"])), v = normalized(vec(a["v2"]));
                const V radial = {u[0] * cos(mid) + v[0] * sin(mid),
                                  u[1] * cos(mid) + v[1] * sin(mid),
                                  u[2] * cos(mid) + v[2] * sin(mid)};
                matched.push_back({{"id", edge["id"]},
                                   {"anchor_error_mm", error},
                                   {"radius_mm", arc_radius},
                                   {"span", fabs(a.at("end_angle").get<double>() -
                                                 a.at("start_angle").get<double>())},
                                   {"radial", radial}});
            } else if (!selector.contains("endpoints_mm")) {
                if (const J *polyline = selector_edge_polyline(state, edge)) {
                    // BUG-216: single point_mm also matches spline/curve edges using
                    // their sampled curve polyline.
                    candidates++;
                    const double error =
                        selector_polyline_distance(expected[0], *polyline, mm_scale);
                    if (!std::isfinite(error) || error > tolerance)
                        continue;
                    matches.push_back(edge["id"].get<int>());
                    all_matches_are_arcs = false;
                    matched.push_back({{"id", edge["id"]}, {"anchor_error_mm", error}});
                } else if (edge.contains("curve_start") && edge.contains("curve_midpoint") &&
                           edge.contains("curve_end")) {
                    // BUG-350: fallback 3-point curve polyline when edge exceeded
                    // edge_near_polylines budget.
                    candidates++;
                    const J fallback_poly =
                        J::array({edge["curve_start"], edge["curve_midpoint"], edge["curve_end"]});
                    const double error =
                        selector_polyline_distance(expected[0], fallback_poly, mm_scale);
                    if (!std::isfinite(error) || error > tolerance)
                        continue;
                    matches.push_back(edge["id"].get<int>());
                    all_matches_are_arcs = false;
                    matched.push_back({{"id", edge["id"]}, {"anchor_error_mm", error}});
                }
            }
        }
    }
    // Only arcs sitting on one and the same circle prove that a tighter
    // tolerance cannot separate them: they pass the centre + radius filter by
    // construction. Two distinct circles that both fit inside the tolerance are
    // still separable, so they keep the generic advice.
    const double same_circle_epsilon = 1e-6;
    auto arcs_share_one_circle = [&]() -> bool {
        if (matched_centers.size() < 2)
            return false;
        for (size_t i = 1; i < matched_centers.size(); ++i) {
            if (fabs(matched_radii[i] - matched_radii[0]) > same_circle_epsilon ||
                selector_component_error(matched_centers[i], matched_centers[0]) >
                    same_circle_epsilon)
                return false;
            if (i < matched_normals.size() && selector_vector_norm(matched_normals[i]) > 1e-9 &&
                selector_vector_norm(matched_normals[0]) > 1e-9 &&
                fabs(dot(matched_normals[i], matched_normals[0])) < 1.0 - 1e-6)
                return false;
        }
        return true;
    };
    const bool matched_arcs_same_circle = arcs_share_one_circle();
    // BUG-245: Creo splits a circular hole rim into two semicircular arcs plus a
    // vertical cylinder seam edge meeting at the seam vertex (cx, y, cz - r).
    // When point_mm lands on that seam vertex, filter out the internal cylinder
    // seam edge (two coaxial half-cylinders of the exact same circle, parallel to
    // the circle normal) so the rim resolves to the circle cleanly.
    std::vector<int> filtered_seam_edge_ids;
    // Two complementary arcs must close, with opposite midpoint rays.
    // Reject overlapping copies, partial chains and competing non-seam edges.
    bool split_rim = false;
    if (nearest && matched_arcs_same_circle && matched_centers.size() == 2 &&
        matched_radii[0] > 1e-6 && matched_radii[1] > 1e-6) {
        double span = 0;
        std::vector<V> rays;
        bool tied = true;
        for (const auto &candidate : matched) {
            tied = tied && candidate.value("anchor_error_mm", 1.0) <= 1e-6;
            if (candidate.contains("radial")) {
                span += candidate.at("span").get<double>();
                rays.push_back(vec(candidate.at("radial")));
            }
        }
        split_rim = tied && rays.size() == 2 && fabs(span - 6.283185307179586) < 1e-6 &&
                    selector_component_error(rays[0], scale(rays[1], -1.0)) < 1e-6;
    }
    if (!circular && (!nearest || split_rim) && selector.contains("point_mm") &&
        !selector.contains("endpoints_mm") && !all_matches_are_arcs && matched_arcs_same_circle &&
        selector_vector_norm(matched_normals[0]) > 1e-9) {
        const V circle_center = matched_centers[0];
        const double circle_radius = matched_radii[0];
        const V circle_normal = normalized(matched_normals[0]);
        const J empty_array = J::array();
        const J &surfaces_arr = (state.contains("surfaces") && state["surfaces"].is_array())
                                    ? state["surfaces"]
                                    : empty_array;
        const J &edges_arr =
            (state.contains("edges") && state["edges"].is_array()) ? state["edges"] : empty_array;
        auto find_surface = [&](int sid) -> const J * {
            for (const auto &s : surfaces_arr)
                if (s.value("id", -1) == sid)
                    return &s;
            return nullptr;
        };
        auto find_edge = [&](int eid) -> const J * {
            for (const auto &e : edges_arr)
                if (e.value("id", -1) == eid)
                    return &e;
            return nullptr;
        };
        auto is_matching_cylinder = [&](const J *surf) -> bool {
            if (!surf || surf->value("type", -1) != PRO_SRF_CYL || !surf->contains("axis") ||
                !surf->contains("origin") || !surf->contains("radius"))
                return false;
            const double sr = (*surf)["radius"].get<double>() * mm_scale;
            if (fabs(sr - circle_radius) > 1e-4)
                return false;
            const V s_axis = normalized(vec((*surf)["axis"]));
            if (fabs(dot(s_axis, circle_normal)) < 1.0 - 1e-4)
                return false;
            const V s_orig = scale(vec((*surf)["origin"]), mm_scale);
            return selector_axis_distance(circle_center, s_orig, s_axis) <= 1e-4;
        };
        std::vector<int> arc_ids;
        std::vector<int> seam_ids;
        bool all_non_arcs_are_seams = true;
        for (const auto &cand : matched) {
            const int cid = cand.at("id").get<int>();
            if (cand.contains("radius_mm")) {
                arc_ids.push_back(cid);
                continue;
            }
            const J *edge = find_edge(cid);
            bool is_seam = false;
            if (edge && edge->contains("start") && edge->contains("end") &&
                edge->contains("adjacent_surfaces") && (*edge)["adjacent_surfaces"].is_array() &&
                (*edge)["adjacent_surfaces"].size() == 2 &&
                (*edge)["adjacent_surfaces"][0].is_number_integer() &&
                (*edge)["adjacent_surfaces"][1].is_number_integer()) {
                const int s1_id = (*edge)["adjacent_surfaces"][0].get<int>();
                const int s2_id = (*edge)["adjacent_surfaces"][1].get<int>();
                const V p0 = scale(vec((*edge)["start"]), mm_scale);
                const V p1 = scale(vec((*edge)["end"]), mm_scale);
                const V seg = {p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]};
                const double seg_len = selector_vector_norm(seg);
                if (s1_id != s2_id && seg_len > 1e-9 &&
                    fabs(dot(scale(seg, 1.0 / seg_len), circle_normal)) >= 1.0 - 1e-4 &&
                    is_matching_cylinder(find_surface(s1_id)) &&
                    is_matching_cylinder(find_surface(s2_id))) {
                    is_seam = true;
                }
            }
            if (is_seam) {
                seam_ids.push_back(cid);
            } else {
                all_non_arcs_are_seams = false;
                break;
            }
        }
        if (all_non_arcs_are_seams && !seam_ids.empty() && arc_ids.size() >= 2) {
            filtered_seam_edge_ids = seam_ids;
            matches = arc_ids;
            std::vector<J> kept;
            for (const auto &cand : matched)
                if (cand.contains("radius_mm"))
                    kept.push_back(cand);
            matched = std::move(kept);
            all_matches_are_arcs = true;
        }
    }
    bool same_circle = (!nearest || split_rim) && all_matches_are_arcs &&
                       matched_arcs_same_circle && matched_centers.size() == matches.size();
    // BUG-176: deterministically pick the smallest arc id of one physical circle
    // when either (a) full_circle:true is requested on a circular edge selector, or
    // (b) point_mm lands on the shared seam/extremum between complementary arcs of
    // the same circle.
    const bool full_circle_opt_in = circular && selector.value("full_circle", false);
    const bool seam_point_hit = selector.contains("point_mm");
    const bool resolved_same_circle =
        matches.size() > 1 && same_circle && (full_circle_opt_in || seam_point_hit);
    double total_sweep_deg = 0.0;
    double total_length_mm = 0.0;
    if (circular && (matches.size() == 1 || same_circle)) {
        for (const auto &candidate : matched) {
            total_sweep_deg += candidate.value("sweep_deg", 0.0);
            total_length_mm += candidate.value("length_mm", 0.0);
        }
    }
    const bool circle_is_full =
        circular && (matches.size() == 1 || same_circle) && total_sweep_deg >= 359.0;
    // BUG-232: full_circle:true must reject trimmed/partial arcs whose total
    // angular sweep does not close a 360 deg circle instead of silently
    // returning a partial edge. FEAT-132: circle_policy="largest_arc" is the
    // explicit opt-in that instead takes the longest remaining arc; that is
    // the documented way to round a rim whose circle is interrupted by a
    // neighbouring feature. No policy still means "refuse".
    if (full_circle_opt_in && (matches.size() == 1 || same_circle) && !circle_is_full) {
        const std::string circle_policy = selector.value("circle_policy", std::string("strict"));
        if (circle_policy == "largest_arc" || circle_policy == "all_arcs") {
            int best_id = -1;
            double best_sweep = -1.0;
            double best_length = 0.0;
            for (const auto &cand : matched) {
                const int cid = cand.value("id", -1);
                const double sweep = cand.value("sweep_deg", 0.0);
                if (cid < 0 || !std::isfinite(sweep))
                    continue;
                if (sweep > best_sweep + 1e-12 ||
                    (std::fabs(sweep - best_sweep) <= 1e-12 && best_id >= 0 && cid < best_id)) {
                    best_id = cid;
                    best_sweep = sweep;
                    best_length = cand.value("length_mm", 0.0);
                }
            }
            if (best_id >= 0) {
                outcome.matched = true;
                outcome.id = best_id;
                outcome.diagnostic = {{"target", "edge"},
                                      {"form", form},
                                      {"coordinate_space", "model"},
                                      {"tolerance_mm", tolerance},
                                      {"candidate_count", candidates},
                                      {"matched_geometry_id", best_id},
                                      {"matched_ids", J(matches)},
                                      {"circle_policy", circle_policy},
                                      {"same_circle", true},
                                      {"selected_sweep_deg", best_sweep},
                                      {"selected_length_mm", best_length},
                                      {"total_sweep_deg", total_sweep_deg},
                                      {"total_length_mm", total_length_mm},
                                      {"is_full_circle", false},
                                      {"partial_circle", "interrupted"}};
                if (selector.contains("on_face"))
                    outcome.diagnostic["on_face"] = selector.at("on_face");
                return outcome;
            }
        }
        const double expected_circ =
            2.0 * 3.14159265358979323846 * selector["radius_mm"].get<double>();
        J arc_endpoints = J::array();
        std::string endpoints_hint;
        for (const auto &cand : matched) {
            const int cid = cand.at("id").get<int>();
            ProEdge edge_h = nullptr;
            ProVector p0 = {}, p1 = {}, d1 = {}, d2 = {}, dir = {};
            if (ProEdgeInit((ProSolid)board, cid, &edge_h) != PRO_TK_NO_ERROR ||
                ProEdgeXyzdataEval(edge_h, 0.0, p0, d1, d2, dir) != PRO_TK_NO_ERROR ||
                ProEdgeXyzdataEval(edge_h, 1.0, p1, d1, d2, dir) != PRO_TK_NO_ERROR)
                continue;
            const V s_mm = {p0[0] * mm_scale, p0[1] * mm_scale, p0[2] * mm_scale};
            const V e_mm = {p1[0] * mm_scale, p1[1] * mm_scale, p1[2] * mm_scale};
            arc_endpoints.push_back({{"id", cid},
                                     {"sweep_deg", cand.value("sweep_deg", 0.0)},
                                     {"start_mm", J::array({s_mm[0], s_mm[1], s_mm[2]})},
                                     {"end_mm", J::array({e_mm[0], e_mm[1], e_mm[2]})}});
            if (endpoints_hint.size() < 240) {
                char ebuf[160];
                snprintf(ebuf, sizeof(ebuf), "%s#%d [%.3f,%.3f,%.3f]->[%.3f,%.3f,%.3f]",
                         endpoints_hint.empty() ? "" : "; ", cid, s_mm[0], s_mm[1], s_mm[2],
                         e_mm[0], e_mm[1], e_mm[2]);
                endpoints_hint += ebuf;
            }
        }
        outcome.matched = false;
        outcome.diagnostic = {{"target", "edge"},
                              {"form", form},
                              {"coordinate_space", "model"},
                              {"tolerance_mm", tolerance},
                              {"candidate_count", candidates},
                              {"matched_ids", J(matches)},
                              {"matched", matched},
                              {"full_circle", true},
                              {"is_full_circle", false},
                              {"total_sweep_deg", total_sweep_deg},
                              {"total_length_mm", total_length_mm},
                              {"expected_full_circumference_mm", expected_circ},
                              {"partial_arc_endpoints_mm", arc_endpoints}};
        char buf[640];
        snprintf(buf, sizeof(buf),
                 "geometry_selector edge circular with full_circle=true found only partial "
                 "arc(s) (ids %s, total_sweep_deg=%.2f, total_length_mm=%.3f vs full "
                 "circumference %.3f mm%s%s); the circle is trimmed or interrupted by adjacent "
                 "geometry. Omit full_circle (or set full_circle=false) or pass "
                 "{kind:'edge',id:%d} directly if you want the partial arc",
                 selector_id_list(matches).c_str(), total_sweep_deg, total_length_mm, expected_circ,
                 endpoints_hint.empty() ? "" : "; arc endpoints_mm: ", endpoints_hint.c_str(),
                 *std::min_element(matches.begin(), matches.end()));
        outcome.error = buf;
        return outcome;
    }
    int nearest_id = -1;
    double nearest_error = std::numeric_limits<double>::infinity();
    double second_error = nearest_error;
    if (nearest && matches.size() > 1) {
        for (const auto &candidate : matched) {
            const double error = candidate.at("anchor_error_mm").get<double>();
            if (error < nearest_error) {
                second_error = nearest_error;
                nearest_error = error;
                nearest_id = candidate.at("id").get<int>();
            } else {
                second_error = std::min(second_error, error);
            }
        }
    }
    const bool resolved_nearest = nearest_id >= 0 && second_error - nearest_error > 1e-6;
    if (matches.size() == 1 || resolved_same_circle || resolved_nearest) {
        const int chosen =
            resolved_nearest ? nearest_id : *std::min_element(matches.begin(), matches.end());
        outcome.matched = true;
        outcome.id = chosen;
        outcome.diagnostic = {{"target", "edge"},
                              {"form", form},
                              {"matched_geometry_id", chosen},
                              {"candidate_count", candidates},
                              {"tolerance_mm", tolerance}};
        if (selector.contains("on_face"))
            outcome.diagnostic["on_face"] = selector.at("on_face");
        if (circular) {
            for (const auto &candidate : matched) {
                if (candidate.value("id", -1) == chosen) {
                    outcome.diagnostic["length_mm"] = candidate.value("length_mm", 0.0);
                    outcome.diagnostic["sweep_deg"] = candidate.value("sweep_deg", 0.0);
                    outcome.diagnostic["is_closed"] = candidate.value("is_closed", false);
                    break;
                }
            }
            outcome.diagnostic["is_full_circle"] = circle_is_full;
            if (matches.size() > 1 && same_circle) {
                outcome.diagnostic["total_sweep_deg"] = total_sweep_deg;
                outcome.diagnostic["total_length_mm"] = total_length_mm;
            }
        }
        if (resolved_nearest) {
            outcome.diagnostic["matched_ids"] = J(matches);
            outcome.diagnostic["ambiguity_resolution"] = "nearest";
            outcome.diagnostic["distance_mm"] = nearest_error;
            outcome.diagnostic["next_distance_mm"] = second_error;
        }
        if (resolved_same_circle) {
            outcome.diagnostic["matched_ids"] = J(matches);
            outcome.diagnostic["same_circle"] = true;
            if (split_rim)
                outcome.diagnostic["ambiguity_resolution"] = "full_circle_chain";
            if (full_circle_opt_in)
                outcome.diagnostic["full_circle"] = true;
            if (seam_point_hit)
                outcome.diagnostic["seam_point_resolved"] = true;
            if (!filtered_seam_edge_ids.empty())
                outcome.diagnostic["filtered_seam_edge_ids"] = J(filtered_seam_edge_ids);
        }
        return outcome;
    }
    outcome.diagnostic = {{"target", "edge"},
                          {"form", form},
                          {"coordinate_space", "model"},
                          {"tolerance_mm", tolerance},
                          {"candidate_count", candidates},
                          {"matched_ids", J(matches)}};
    outcome.error = selector_edge_error(form, matches, candidates, tolerance, same_circle);
    if (matches.empty() && selector.contains("point_mm")) {
        const V qpt = vec(selector.at("point_mm"));
        struct NearCand {
            int id;
            double dist_mm;
            std::string type;
        };
        std::vector<NearCand> near_list;
        for (const auto &edge : state.value("edges", J::array())) {
            const int eid = edge.value("id", -1);
            if (eid < 0)
                continue;
            double best = std::numeric_limits<double>::infinity();
            if (edge.contains("start") && edge.contains("end")) {
                const V a = scale(vec(edge["start"]), mm_scale);
                const V b = scale(vec(edge["end"]), mm_scale);
                const double da =
                    selector_vector_norm({qpt[0] - a[0], qpt[1] - a[1], qpt[2] - a[2]});
                const double db =
                    selector_vector_norm({qpt[0] - b[0], qpt[1] - b[1], qpt[2] - b[2]});
                best = std::min(best, std::min(da, db));
                const V ab = {b[0] - a[0], b[1] - a[1], b[2] - a[2]};
                const double ab2 = dot(ab, ab);
                if (ab2 > 1e-18) {
                    const double t = std::clamp(
                        dot({qpt[0] - a[0], qpt[1] - a[1], qpt[2] - a[2]}, ab) / ab2, 0.0, 1.0);
                    const V proj = {a[0] + t * ab[0], a[1] + t * ab[1], a[2] + t * ab[2]};
                    best = std::min(best, selector_vector_norm({qpt[0] - proj[0], qpt[1] - proj[1],
                                                                qpt[2] - proj[2]}));
                }
            }
            if (edge.contains("center") && edge.contains("radius") && edge.contains("normal")) {
                const V c = scale(vec(edge["center"]), mm_scale);
                const double r = edge["radius"].get<double>() * mm_scale;
                const V n = normalized(vec(edge["normal"]));
                const V d = {qpt[0] - c[0], qpt[1] - c[1], qpt[2] - c[2]};
                const double axial = dot(d, n);
                const V rad = {d[0] - axial * n[0], d[1] - axial * n[1], d[2] - axial * n[2]};
                const double r_dist = fabs(selector_vector_norm(rad) - r);
                best = std::min(best, std::sqrt(axial * axial + r_dist * r_dist));
            }
            if (std::isfinite(best))
                near_list.push_back({eid, best, edge.value("type_name", std::string("edge"))});
        }
        std::sort(near_list.begin(), near_list.end(),
                  [](const NearCand &x, const NearCand &y) { return x.dist_mm < y.dist_mm; });
        if (!near_list.empty()) {
            const size_t keep = std::min<size_t>(near_list.size(), 3);
            J top = J::array();
            std::string hint = "; nearest edge(s): ";
            for (size_t k = 0; k < keep; ++k) {
                top.push_back({{"id", near_list[k].id},
                               {"distance_mm", near_list[k].dist_mm},
                               {"type", near_list[k].type}});
                char hbuf[96];
                snprintf(hbuf, sizeof(hbuf), "%s#%d (%.3f mm, %s)", k == 0 ? "" : ", ",
                         near_list[k].id, near_list[k].dist_mm, near_list[k].type.c_str());
                hint += hbuf;
            }
            outcome.diagnostic["nearest_distance_mm"] = near_list[0].dist_mm;
            outcome.diagnostic["nearest_candidates"] = top;
            outcome.error += hint + "; widen tolerance_mm or pass {kind:'edge',id:" +
                             std::to_string(near_list[0].id) + "}";
        }
    } else if (matches.empty() && selector.contains("endpoints_mm") &&
               selector["endpoints_mm"].is_array() && selector["endpoints_mm"].size() == 2) {
        const V p0 = vec(selector["endpoints_mm"][0]);
        const V p1 = vec(selector["endpoints_mm"][1]);
        struct EndCand {
            int id;
            double dist_mm;
            double length_mm;
            std::string type;
            V a;
            V b;
        };
        std::vector<EndCand> near_list;
        for (const auto &edge : state.value("edges", J::array())) {
            const int eid = edge.value("id", -1);
            if (eid < 0 || !edge.contains("start") || !edge.contains("end"))
                continue;
            const V a = scale(vec(edge["start"]), mm_scale);
            const V b = scale(vec(edge["end"]), mm_scale);
            const double d_fwd = selector_vector_norm({a[0] - p0[0], a[1] - p0[1], a[2] - p0[2]}) +
                                 selector_vector_norm({b[0] - p1[0], b[1] - p1[1], b[2] - p1[2]});
            const double d_rev = selector_vector_norm({a[0] - p1[0], a[1] - p1[1], a[2] - p1[2]}) +
                                 selector_vector_norm({b[0] - p0[0], b[1] - p0[1], b[2] - p0[2]});
            const double dist = std::min(d_fwd, d_rev);
            const double len = edge.contains("length_mm") && edge["length_mm"].is_number()
                                   ? edge["length_mm"].get<double>()
                                   : selector_vector_norm({b[0] - a[0], b[1] - a[1], b[2] - a[2]});
            if (std::isfinite(dist))
                near_list.push_back(
                    {eid, dist, len, edge.value("type_name", std::string("edge")), a, b});
        }
        std::sort(near_list.begin(), near_list.end(),
                  [](const EndCand &x, const EndCand &y) { return x.dist_mm < y.dist_mm; });
        if (!near_list.empty()) {
            const size_t keep = std::min<size_t>(near_list.size(), 3);
            J top = J::array();
            std::string hint = "; nearest edge(s): ";
            for (size_t k = 0; k < keep; ++k) {
                const auto &c = near_list[k];
                top.push_back(
                    {{"edge_id", c.id},
                     {"id", c.id},
                     {"endpoints_mm", {{c.a[0], c.a[1], c.a[2]}, {c.b[0], c.b[1], c.b[2]}}},
                     {"length_mm", c.length_mm},
                     {"curve_type", c.type},
                     {"endpoint_distance_mm", c.dist_mm}});
                char hbuf[160];
                snprintf(hbuf, sizeof(hbuf),
                         "%s#%d (dist=%.3f mm, len=%.3f mm, %s, [%.2f,%.2f,%.2f]-[%.2f,%.2f,%.2f])",
                         k == 0 ? "" : ", ", c.id, c.dist_mm, c.length_mm, c.type.c_str(), c.a[0],
                         c.a[1], c.a[2], c.b[0], c.b[1], c.b[2]);
                hint += hbuf;
            }
            outcome.diagnostic["nearest_distance_mm"] = near_list[0].dist_mm;
            outcome.diagnostic["nearest_candidates"] = top;
            outcome.error += hint;
        }
    }
    if (matches.size() > 1 && !same_circle) {
        std::string adj_hint;
        int first_surface_id = -1;
        for (int match_id : matches) {
            for (const auto &edge : state.value("edges", J::array())) {
                if (edge.value("id", -1) != match_id)
                    continue;
                if (edge.contains("adjacent_surfaces") && edge["adjacent_surfaces"].is_array()) {
                    if (!adj_hint.empty())
                        adj_hint += "; ";
                    adj_hint += "edge " + std::to_string(match_id) +
                                " adjacent_surfaces=" + edge["adjacent_surfaces"].dump();
                    if (first_surface_id < 0 && !edge["adjacent_surfaces"].empty() &&
                        edge["adjacent_surfaces"][0].is_number_integer())
                        first_surface_id = edge["adjacent_surfaces"][0].get<int>();
                }
                break;
            }
        }
        if (!adj_hint.empty()) {
            outcome.error += "; " + adj_hint;
            if (first_surface_id >= 0)
                outcome.error += "; disambiguate with on_face:{kind:'surface',id:" +
                                 std::to_string(first_surface_id) + "} or ambiguity:'nearest'";
        }
        if (matched_arcs_same_circle) {
            outcome.error += "; for a full circular hole/boss edge, use "
                             "{kind:'geometry_selector',target:'edge',center_mm:[x,y,z],"
                             "radius_mm:R,axis:[ax,ay,az],tolerance_mm:...,full_circle:true}";
        }
    }
    if (selector.contains("on_face")) {
        outcome.diagnostic["on_face"] = selector.at("on_face");
        outcome.error += "; restricted to edges adjacent to current surface " +
                         std::to_string(selector.at("on_face").at("id").get<int>());
    }
    if (nearest && matches.size() > 1) {
        outcome.diagnostic["ambiguity_resolution"] = "tied";
        outcome.diagnostic["distance_mm"] = nearest_error;
        outcome.diagnostic["next_distance_mm"] = second_error;
        outcome.error +=
            "; closest edges tie within 1e-6 mm - constrain on_face or use a current edge id";
    }
    if (matches.empty()) {
        outcome.diagnostic["nearest_edges"] =
            selector_nearest_edges(selector, state, mm_scale, form);
        outcome.error +=
            "; nearest eligible edges are listed in geometry_selector_diagnostic.nearest_edges "
            "(diagnostic only, never selected automatically)";
    }
    return outcome;
}

static GeometrySelectorOutcome match_geometry_surface_selector(const J &selector, const J &state,
                                                               double mm_scale, double tolerance) {
    GeometrySelectorOutcome outcome;
    outcome.target = "surface";
    const double axis_tolerance = selector.value("axis_tolerance_deg", 0.5);
    const double cosine_limit = std::cos(axis_tolerance * 3.14159265358979323846 / 180.0);
    std::vector<int> matches;
    std::vector<int> match_types;
    // BUG-132: candidates that matched the measured direction (or a points_mm
    // anchor) but cannot be the requested type. They are reported separately so
    // "wrong type" is not confused with "nothing matched".
    std::vector<int> rejected;
    std::vector<int> rejected_types;
    // Track planar/cylindrical faces that satisfied direction/radius/center and
    // lay on the infinite surface (offset <= tolerance) but failed the trimmed
    // face bbox check, so failure diagnostics point directly to the bbox overflow.
    std::vector<J> bbox_rejected;
    int eligible = 0;
    for (const auto &surface : state.value("surfaces", J::array())) {
        int type = surface.value("type", -1);
        const bool plane = type == PRO_SRF_PLANE;
        const bool cylinder = type == PRO_SRF_CYL;
        if (plane || cylinder)
            eligible++;
        V axis = {0, 0, 0};
        bool has_axis = false;
        if (plane && surface.contains("normal")) {
            axis = normalized(vec(surface["normal"]));
            has_axis = true;
        }
        if (cylinder && surface.contains("axis")) {
            axis = normalized(vec(surface["axis"]));
            has_axis = true;
        }
        // Normal/axis direction is compared sign-insensitively: the same planar
        // face reports opposite normals depending on which body is queried.
        if (selector.contains("axis")) {
            if (!has_axis)
                continue;
            V requested = normalized(vec(selector["axis"]));
            if (fabs(dot(axis, requested)) < cosine_limit)
                continue;
        }
        if (!plane && !cylinder) {
            // Only planar and cylindrical faces can be named. A points_mm anchor
            // inside this face's box is still evidence that the selector aimed at
            // it, so report the real type instead of "nothing matched".
            if (!selector.contains("points_mm"))
                continue;
            bool near_anchor = false;
            if (surface.contains("bbox") && surface["bbox"].is_array() &&
                surface["bbox"].size() == 2) {
                V low = scale(vec(surface["bbox"][0]), mm_scale);
                V high = scale(vec(surface["bbox"][1]), mm_scale);
                for (const auto &item : selector["points_mm"]) {
                    V point = vec(item);
                    bool inside_box = true;
                    for (int axis_index = 0; axis_index < 3; axis_index++)
                        if (point[axis_index] < low[axis_index] - tolerance ||
                            point[axis_index] > high[axis_index] + tolerance) {
                            inside_box = false;
                            break;
                        }
                    if (inside_box) {
                        near_anchor = true;
                        break;
                    }
                }
            }
            if (near_anchor) {
                rejected.push_back(surface["id"].get<int>());
                rejected_types.push_back(type);
            }
            continue;
        }
        if ((selector.contains("radius_mm") || selector.contains("center_mm")) && !cylinder) {
            // radius_mm/center_mm are cylinder filters. A plane that already
            // passed the direction filter is the classic wrong-type candidate.
            rejected.push_back(surface["id"].get<int>());
            rejected_types.push_back(type);
            continue;
        }
        if (selector.contains("radius_mm")) {
            if (!surface.contains("radius"))
                continue;
            if (fabs(surface["radius"].get<double>() * mm_scale -
                     selector["radius_mm"].get<double>()) > tolerance)
                continue;
        }
        V origin =
            surface.contains("origin") ? scale(vec(surface["origin"]), mm_scale) : V{0, 0, 0};
        if (selector.contains("center_mm")) {
            // The cylinder's parameter origin is not unique along its axis, so
            // only the perpendicular distance to the axis line is meaningful.
            if (!has_axis)
                continue;
            if (selector_axis_distance(vec(selector["center_mm"]), origin, axis) > tolerance)
                continue;
        }
        if (selector.contains("points_mm")) {
            bool all_on_surface = true;
            bool all_in_bbox = true;
            double max_surface_offset = 0.0;
            double max_bbox_overflow = 0.0;
            V box_low = {0, 0, 0};
            V box_high = {0, 0, 0};
            bool has_bbox = surface.contains("bbox") && surface["bbox"].is_array() &&
                            surface["bbox"].size() == 2;
            if (has_bbox) {
                box_low = scale(vec(surface["bbox"][0]), mm_scale);
                box_high = scale(vec(surface["bbox"][1]), mm_scale);
            }
            for (const auto &item : selector["points_mm"]) {
                V point = vec(item);
                double offset = 0;
                if (plane) {
                    offset = fabs(dot(
                        V{point[0] - origin[0], point[1] - origin[1], point[2] - origin[2]}, axis));
                } else if (has_axis && surface.contains("radius")) {
                    offset = fabs(selector_axis_distance(point, origin, axis) -
                                  surface["radius"].get<double>() * mm_scale);
                } else {
                    all_on_surface = false;
                    break;
                }
                if (offset > tolerance) {
                    all_on_surface = false;
                    break;
                }
                max_surface_offset = std::max(max_surface_offset, offset);
                // A coaxial cylinder is often reported as several pieces (and a
                // large plane can also be split); the infinite-surface offset is
                // identical for all of them. Require the point to be inside the
                // reported piece's own bounding box so one anchor names one piece.
                if (has_bbox) {
                    for (int axis_idx = 0; axis_idx < 3; axis_idx++) {
                        if (point[axis_idx] < box_low[axis_idx] - tolerance) {
                            all_in_bbox = false;
                            max_bbox_overflow =
                                std::max(max_bbox_overflow, box_low[axis_idx] - point[axis_idx]);
                        } else if (point[axis_idx] > box_high[axis_idx] + tolerance) {
                            all_in_bbox = false;
                            max_bbox_overflow =
                                std::max(max_bbox_overflow, point[axis_idx] - box_high[axis_idx]);
                        }
                    }
                }
            }
            if (!all_on_surface)
                continue;
            if (!all_in_bbox) {
                J entry = {{"id", surface["id"].get<int>()},
                           {"type", plane ? "plane" : "cylinder"},
                           {"on_surface_error_mm", max_surface_offset},
                           {"bbox_overflow_mm", max_bbox_overflow}};
                if (has_bbox) {
                    entry["bbox_mm"] =
                        J::array({J::array({box_low[0], box_low[1], box_low[2]}),
                                  J::array({box_high[0], box_high[1], box_high[2]})});
                }
                bbox_rejected.push_back(std::move(entry));
                continue;
            }
        }
        matches.push_back(surface["id"].get<int>());
        match_types.push_back(type);
    }
    const bool coaxial_any = selector.value("coaxial", std::string()) == "any";
    if (matches.size() > 1 && coaxial_any) {
        // BUG-132: a full cylinder is often reported as two coaxial half faces.
        // insert/concentric only needs the axis, so every matched cylinder piece
        // is geometrically equivalent. This stays opt-in (the default still needs
        // one exact face) and the smallest id keeps the choice deterministic and
        // visible in the diagnostic.
        bool all_cylinders = true;
        for (int type : match_types)
            all_cylinders = all_cylinders && type == PRO_SRF_CYL;
        if (all_cylinders) {
            int chosen = matches[0];
            for (int id : matches)
                chosen = std::min(chosen, id);
            outcome.matched = true;
            outcome.id = chosen;
            outcome.diagnostic = {{"target", "surface"},
                                  {"matched_geometry_id", chosen},
                                  {"candidate_count", eligible},
                                  {"tolerance_mm", tolerance},
                                  {"coaxial_any", true},
                                  {"matched_ids", J(matches)},
                                  {"matched_types", J(match_types)}};
            return outcome;
        }
    }
    if (matches.size() == 1) {
        outcome.matched = true;
        outcome.id = matches[0];
        outcome.diagnostic = {{"target", "surface"},
                              {"matched_geometry_id", matches[0]},
                              {"candidate_count", eligible},
                              {"tolerance_mm", tolerance}};
        return outcome;
    }
    outcome.diagnostic = {{"target", "surface"},
                          {"coordinate_space", "model"},
                          {"tolerance_mm", tolerance},
                          {"candidate_count", eligible},
                          {"matched_ids", J(matches)},
                          {"matched_types", J(match_types)},
                          {"type_rejected_ids", J(rejected)},
                          {"type_rejected_types", J(rejected_types)}};
    if (matches.empty()) {
        outcome.diagnostic["nearest_surfaces"] =
            selector_nearest_surfaces(selector, state, mm_scale);
        if (!bbox_rejected.empty()) {
            std::sort(bbox_rejected.begin(), bbox_rejected.end(), [](const J &a, const J &b) {
                const double oa = a.value("bbox_overflow_mm", 0.0);
                const double ob = b.value("bbox_overflow_mm", 0.0);
                if (oa != ob)
                    return oa < ob;
                return a.value("id", 0) < b.value("id", 0);
            });
            J limited = J::array();
            for (size_t i = 0; i < bbox_rejected.size() && i < 5; ++i)
                limited.push_back(bbox_rejected[i]);
            outcome.diagnostic["bbox_rejected_surfaces"] = limited;
        }
    }
    if (!matches.empty()) {
        bool has_plane = false;
        bool has_cyl = false;
        for (int t : match_types) {
            if (t == PRO_SRF_PLANE)
                has_plane = true;
            else if (t == PRO_SRF_CYL)
                has_cyl = true;
        }
        outcome.error =
            "geometry_selector surface filters matched " + std::to_string(matches.size()) +
            " faces (ids " + selector_surface_list(matches, match_types) +
            "); a full cylinder is often reported as several coaxial pieces, so "
            "center_mm/radius_mm/axis alone cannot name one. Add points_mm that lies inside "
            "exactly one piece's bbox, use {kind:'surface',id:N}, or (insert/concentric only) "
            "set coaxial:'any'. radius_mm filters a cylinder's radius; it is not a surface-type "
            "filter.";
        if (has_plane && has_cyl) {
            outcome.error +=
                " Matched faces mix plane and cylinder types; pass 'axis' or move 'points_mm' "
                "away from the shared boundary curve.";
        }
        return outcome;
    }
    if (!rejected.empty()) {
        outcome.error =
            "geometry_selector surface filters matched no usable face, but " +
            std::to_string(rejected.size()) +
            " candidate(s) had the requested direction or anchor and the wrong type (ids " +
            selector_surface_list(rejected, rejected_types) +
            "); radius_mm/center_mm require a cylinder and radius_mm is not a type filter. A "
            "points_mm anchor that lies on a cylinder's planar end face resolves to that plane; "
            "move it onto the cylindrical wall, pass {kind:'surface',id:N}, or (insert/concentric "
            "only) set coaxial:'any'. The closest nameable faces are listed in "
            "geometry_selector_diagnostic.nearest_surfaces (diagnostic only, never selected "
            "automatically).";
        return outcome;
    }
    outcome.error =
        "geometry_selector surface filters matched none of the " + std::to_string(eligible) +
        " planar/cylindrical model faces (tolerance_mm=" + std::to_string(tolerance) +
        ", axis_tolerance_deg=" + std::to_string(axis_tolerance) +
        "); re-read creo_inspect_model surfaces[] and pass current normal/origin/radius, or use "
        "{kind:'surface',id:N}. radius_mm filters a cylinder's radius; it is not a surface-type "
        "filter. The closest nameable faces are listed in "
        "geometry_selector_diagnostic.nearest_surfaces (diagnostic only, never selected "
        "automatically).";
    if (outcome.diagnostic.contains("bbox_rejected_surfaces") &&
        outcome.diagnostic["bbox_rejected_surfaces"].is_array() &&
        !outcome.diagnostic["bbox_rejected_surfaces"].empty()) {
        const J &top_bbox = outcome.diagnostic["bbox_rejected_surfaces"][0];
        outcome.error +=
            " Closest on-surface face rejected by face bbox: {kind:'surface',id:" +
            std::to_string(top_bbox["id"].get<int>()) + "} (" + top_bbox.value("type", "surface") +
            ", on_surface_error_mm=" + std::to_string(top_bbox.value("on_surface_error_mm", 0.0)) +
            ", bbox_overflow_mm=" + std::to_string(top_bbox.value("bbox_overflow_mm", 0.0)) +
            "); move points_mm inside the trimmed face bbox or pass {kind:'surface',id:" +
            std::to_string(top_bbox["id"].get<int>()) + "}.";
    } else if (outcome.diagnostic.contains("nearest_surfaces") &&
               outcome.diagnostic["nearest_surfaces"].is_array() &&
               !outcome.diagnostic["nearest_surfaces"].empty()) {
        const J &top = outcome.diagnostic["nearest_surfaces"][0];
        outcome.error +=
            " Closest candidate: {kind:'surface',id:" + std::to_string(top["id"].get<int>()) +
            "} (" + top.value("type", "surface") +
            ", error_mm=" + std::to_string(top.value("error_mm", 0.0)) + ").";
    }
    if (selector.contains("points_mm") && selector["points_mm"].is_array()) {
        double max_abs_pt = 0.0;
        for (const auto &pt_j : selector["points_mm"]) {
            if (!pt_j.is_array())
                continue;
            for (const auto &c : pt_j)
                if (c.is_number())
                    max_abs_pt = std::max(max_abs_pt, fabs(c.get<double>()));
        }
        if (max_abs_pt > 10000.0) {
            double max_model_coord = 0.0;
            bool saw_model_coord = false;
            for (const auto &surf : state.value("surfaces", J::array())) {
                if (surf.contains("origin") && surf["origin"].is_array()) {
                    for (const auto &c : surf["origin"])
                        if (c.is_number()) {
                            max_model_coord =
                                std::max(max_model_coord, fabs(c.get<double>() * mm_scale));
                            saw_model_coord = true;
                        }
                }
                if (surf.contains("bbox") && surf["bbox"].is_array()) {
                    for (const auto &corner : surf["bbox"])
                        if (corner.is_array())
                            for (const auto &c : corner)
                                if (c.is_number()) {
                                    max_model_coord =
                                        std::max(max_model_coord, fabs(c.get<double>() * mm_scale));
                                    saw_model_coord = true;
                                }
                }
            }
            if (saw_model_coord && max_model_coord < 5000.0) {
                outcome.error +=
                    " Note: points_mm contains coordinates > 10000 mm; verify mm values were not "
                    "passed into a meter-based CrossCAD-IR anchor (which multiplies by 1000).";
            }
        }
    }
    return outcome;
}

GeometrySelectorOutcome match_geometry_selector(const J &selector, const J &state,
                                                double mm_scale) {
    const std::string target = selector.at("target").get<std::string>();
    const double tolerance = selector.at("tolerance_mm").get<double>();
    if (target == "edge")
        return match_geometry_edge_selector(selector, state, mm_scale, tolerance);
    if (target == "surface")
        return match_geometry_surface_selector(selector, state, mm_scale, tolerance);
    GeometrySelectorOutcome outcome;
    outcome.error = "geometry_selector target must be 'edge' or 'surface', not '" + target + "'";
    return outcome;
}
