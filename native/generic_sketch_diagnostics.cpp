// generic_sketch.cpp - DEV-004 P3: one domain of the generic job.
// The split of generic.cpp; shared symbols live in generic_internal.h.
#include "pch.h"
#include "display_freeze.h"
#include "toolkit_raii.h"
#include "generic_api.h"
#include "section_diagnostics.h"
#include "generic_internal.h"

struct SectionEdge {
    int entity;
    int first;
    int second;
    std::vector<std::array<double, 2>> samples;
};
#include "endpoint_weld.h"
#include "sketch_analytic_plane.h"

static double polygon_signed_area_2d(const std::vector<std::array<double, 2>> &poly) {
    if (poly.size() < 3)
        return 0.0;
    double sum = 0.0;
    for (size_t i = 0; i < poly.size(); i++) {
        const auto &a = poly[i];
        const auto &b = poly[(i + 1) % poly.size()];
        sum += a[0] * b[1] - b[0] * a[1];
    }
    return 0.5 * sum;
}
static bool point_in_polygon_2d(const std::array<double, 2> &p,
                                const std::vector<std::array<double, 2>> &poly) {
    if (poly.size() < 3)
        return false;
    bool inside = false;
    for (size_t i = 0, j = poly.size() - 1; i < poly.size(); j = i++) {
        double xi = poly[i][0], yi = poly[i][1];
        double xj = poly[j][0], yj = poly[j][1];
        bool intersect = ((yi > p[1]) != (yj > p[1])) &&
                         (p[0] < (xj - xi) * (p[1] - yi) / ((yj - yi) + 1e-30) + xi);
        if (intersect)
            inside = !inside;
    }
    return inside;
}
static bool sample_section_entity_2d(ProSection section, int entity, int steps,
                                     std::vector<std::array<double, 2>> &out) {
    out.clear();
    out.reserve((size_t)steps + 1);
    for (int k = 0; k <= steps; k++) {
        double t = (double)k / (double)steps;
        ProVector pt = {0.0, 0.0, 0.0};
        if (ProSectionEntityEval(section, entity, t, pt, nullptr, nullptr) != PRO_TK_NO_ERROR)
            return false;
        if (!std::isfinite(pt[0]) || !std::isfinite(pt[1]))
            return false;
        out.push_back({pt[0], pt[1]});
    }
    return out.size() >= 2;
}
J section_profile_summary(ProSection section, const char *phase) {
    J summary = {{"available", false}, {"query_code", 0}};
    ProIntlist ids = nullptr;
    int count = 0;
    ProError code = ProSectionEntityIdsGet(section, &ids, &count);
    if (code) {
        summary["query_code"] = code;
        log("SECTION_PROFILE_UNAVAILABLE phase=%s code=%d\n", phase, code);
        return summary;
    }
    const bool intermediate = !strcmp(phase, "entity_add") || !strcmp(phase, "solved");
    const double tolerance = 1e-6;
    std::vector<std::array<double, 2>> points, representatives;
    std::vector<std::vector<int>> members;
    std::vector<int> node_entity;
    std::vector<SectionEdge> edges;
    std::vector<std::pair<std::vector<std::array<double, 2>>, double>> closed_geom;
    bool area_available = true;
    int curves = 0, standalone = 0, construction = 0, references = 0, unsupported = 0, bsplines = 0;
    auto node = [&](const std::array<double, 2> &point, int entity) {
        for (size_t index = 0; index < representatives.size(); index++) {
            if (hypot(point[0] - representatives[index][0], point[1] - representatives[index][1]) <=
                tolerance) {
                int position = (int)points.size();
                points.push_back(point);
                members[index].push_back(position);
                return (int)index;
            }
        }
        int position = (int)points.size();
        points.push_back(point);
        representatives.push_back(point);
        members.push_back({position});
        node_entity.push_back(entity);
        return (int)representatives.size() - 1;
    };
    auto edge = [&](int entity, const std::array<double, 2> &a, const std::array<double, 2> &b,
                    std::vector<std::array<double, 2>> samples) {
        curves++;
        if (samples.size() >= 2) {
            double d_fwd = hypot(samples.front()[0] - a[0], samples.front()[1] - a[1]) +
                           hypot(samples.back()[0] - b[0], samples.back()[1] - b[1]);
            double d_rev = hypot(samples.front()[0] - b[0], samples.front()[1] - b[1]) +
                           hypot(samples.back()[0] - a[0], samples.back()[1] - a[1]);
            if (d_rev < d_fwd)
                std::reverse(samples.begin(), samples.end());
        }
        edges.push_back({entity, node(a, entity), node(b, entity), std::move(samples)});
    };
    for (int index = 0; index < count; index++) {
        int entity = ids[index];
        ProBoolean is_construction = PRO_B_FALSE, is_projection = PRO_B_FALSE;
        if (!ProSectionEntityIsConstruction(section, entity, &is_construction) && is_construction) {
            construction++;
            continue;
        }
        if (!ProSectionEntityIsProjection(section, entity, &is_projection) && is_projection) {
            references++;
            continue;
        }
        Pro2dEntdef *def = nullptr;
        if (ProSectionEntityGet(section, entity, &def)) {
            unsupported++;
            continue;
        }
        if (def->type == PRO_2D_CENTER_LINE)
            continue; // Construction axis for revolve; never a profile boundary.
        if (def->type == PRO_2D_LINE) {
            auto line = (Pro2dLinedef *)def;
            std::array<double, 2> a = {line->end1[0], line->end1[1]};
            std::array<double, 2> b = {line->end2[0], line->end2[1]};
            edge(entity, a, b, {a, b});
        } else if (def->type == PRO_2D_ARC) {
            auto arc = (Pro2dArcdef *)def;
            auto at = [&](double angle) {
                return std::array<double, 2>{arc->center[0] + arc->radius * cos(angle),
                                             arc->center[1] + arc->radius * sin(angle)};
            };
            std::vector<std::array<double, 2>> samples;
            if (!sample_section_entity_2d(section, entity, 48, samples))
                area_available = false;
            edge(entity, at(arc->start_angle), at(arc->end_angle), std::move(samples));
        } else if (def->type == PRO_2D_CIRCLE) {
            standalone++;
            auto circle = (Pro2dCircledef *)def;
            double r = fabs(circle->radius);
            std::vector<std::array<double, 2>> poly;
            poly.reserve(64);
            const double two_pi = 2.0 * acos(-1.0);
            for (int k = 0; k < 64; k++) {
                double ang = two_pi * (double)k / 64.0;
                poly.push_back(
                    {circle->center[0] + r * cos(ang), circle->center[1] + r * sin(ang)});
            }
            closed_geom.push_back({std::move(poly), acos(-1.0) * r * r});
        } else if (def->type == PRO_2D_ELLIPSE) {
            standalone++;
            auto ellipse = (Pro2dEllipsedef *)def;
            std::vector<std::array<double, 2>> poly;
            if (!sample_section_entity_2d(section, entity, 64, poly))
                area_available = false;
            else
                closed_geom.push_back(
                    {std::move(poly), acos(-1.0) * fabs(ellipse->x_radius * ellipse->y_radius)});
        } else if (def->type == PRO_2D_SPLINE) {
            auto spline = (Pro2dSplinedef *)def;
            if (spline->n_points < 2)
                unsupported++;
            else if (spline->tangency_type == PRO_2D_SPLINE_TAN_PERIODIC &&
                     hypot(spline->point_arr[0][0] - spline->point_arr[spline->n_points - 1][0],
                           spline->point_arr[0][1] - spline->point_arr[spline->n_points - 1][1]) <=
                         tolerance) {
                standalone++;
                std::vector<std::array<double, 2>> poly;
                if (!sample_section_entity_2d(
                        section, entity,
                        intermediate ? 512 : std::max(512, (int)spline->n_points * 64), poly))
                    area_available = false;
                else
                    closed_geom.push_back({poly, fabs(polygon_signed_area_2d(poly))});
            } else {
                std::vector<std::array<double, 2>> samples;
                if (!sample_section_entity_2d(
                        section, entity,
                        intermediate ? 512 : std::max(512, (int)spline->n_points * 64), samples))
                    area_available = false;
                edge(entity, {spline->point_arr[0][0], spline->point_arr[0][1]},
                     {spline->point_arr[spline->n_points - 1][0],
                      spline->point_arr[spline->n_points - 1][1]},
                     std::move(samples));
            }
        } else if (def->type == PRO_2D_B_SPLINE) {
            bsplines++;
            // FEAT-066: a clamped B-spline interpolates its first and last
            // control point, so the profile contour endpoints are those two.
            auto bspline = (Pro2dBSplinedef *)def;
            if (bspline->num_c_points < 2 || !bspline->c_pnts)
                unsupported++;
            else {
                std::vector<std::array<double, 2>> samples;
                // BUG-343: 64 fixed chord segments understate a 10-cp B-spline
                // loop area by ~0.17% (set off the 0.05% drift warning).
                const int bs_steps = intermediate ? 512 : std::max(512, bspline->num_c_points * 64);
                if (!sample_section_entity_2d(section, entity, bs_steps, samples))
                    area_available = false;
                edge(entity, {bspline->c_pnts[0][0], bspline->c_pnts[0][1]},
                     {bspline->c_pnts[bspline->num_c_points - 1][0],
                      bspline->c_pnts[bspline->num_c_points - 1][1]},
                     std::move(samples));
            }
        } else if (def->type == PRO_2D_POLYLINE) {
            auto polyline = (Pro2dPolylinedef *)def;
            if (polyline->n_points < 2)
                unsupported++;
            else {
                std::vector<std::array<double, 2>> samples;
                samples.reserve((size_t)polyline->n_points);
                for (int k = 0; k < polyline->n_points; k++)
                    samples.push_back({polyline->point_arr[k][0], polyline->point_arr[k][1]});
                edge(entity, {polyline->point_arr[0][0], polyline->point_arr[0][1]},
                     {polyline->point_arr[polyline->n_points - 1][0],
                      polyline->point_arr[polyline->n_points - 1][1]},
                     std::move(samples));
            }
        }
    }
    std::vector<int> degrees(representatives.size(), 0);
    std::vector<std::vector<std::pair<int, int>>> adjacency(representatives.size());
    for (int index = 0; index < (int)edges.size(); index++) {
        degrees[edges[index].first]++;
        degrees[edges[index].second]++;
        adjacency[edges[index].first].push_back({index, edges[index].second});
        adjacency[edges[index].second].push_back({index, edges[index].first});
    }
    std::vector<bool> used(edges.size(), false);
    int contours = 0, closed = 0, open_ends = 0, branched = 0;
    std::string open_log;
    for (size_t seed = 0; seed < edges.size(); seed++) {
        if (used[seed])
            continue;
        contours++;
        bool all_closed = true;
        std::vector<int> stack = {(int)seed}, component_edges, component_nodes;
        while (!stack.empty()) {
            int current = stack.back();
            stack.pop_back();
            if (used[current])
                continue;
            used[current] = true;
            component_edges.push_back(current);
            int nodes[2] = {edges[current].first, edges[current].second};
            for (int end : nodes) {
                component_nodes.push_back(end);
                for (auto neighbour : adjacency[end])
                    if (!used[neighbour.first])
                        stack.push_back(neighbour.first);
            }
        }
        std::sort(component_nodes.begin(), component_nodes.end());
        component_nodes.erase(std::unique(component_nodes.begin(), component_nodes.end()),
                              component_nodes.end());
        for (int current : component_nodes) {
            if (degrees[current] != 2)
                all_closed = false;
            if (degrees[current] == 1) {
                open_ends++;
                char line[256];
                snprintf(line, sizeof(line),
                         "SECTION_PROFILE_OPEN phase=%s entity=%d point=%.9f,%.9f\n", phase,
                         node_entity[current], representatives[current][0],
                         representatives[current][1]);
                open_log += line;
            } else if (degrees[current] > 2)
                branched++;
        }
        if (all_closed) {
            closed++;
            if (area_available && !component_edges.empty()) {
                std::vector<bool> walked(edges.size(), false);
                std::vector<std::array<double, 2>> poly;
                int start_edge = component_edges[0];
                walked[start_edge] = true;
                int curr_node = edges[start_edge].second;
                const auto &s0 = edges[start_edge].samples;
                if (s0.size() < 2) {
                    area_available = false;
                } else {
                    for (size_t k = 0; k + 1 < s0.size(); k++)
                        poly.push_back(s0[k]);
                    size_t walked_count = 1;
                    while (walked_count < component_edges.size()) {
                        int next_edge = -1;
                        bool forward = true;
                        for (auto neighbour : adjacency[curr_node]) {
                            if (!walked[neighbour.first]) {
                                next_edge = neighbour.first;
                                forward = (edges[next_edge].first == curr_node);
                                break;
                            }
                        }
                        if (next_edge < 0) {
                            area_available = false;
                            break;
                        }
                        walked[next_edge] = true;
                        walked_count++;
                        const auto &sk = edges[next_edge].samples;
                        if (sk.size() < 2) {
                            area_available = false;
                            break;
                        }
                        if (forward) {
                            for (size_t k = 0; k + 1 < sk.size(); k++)
                                poly.push_back(sk[k]);
                            curr_node = edges[next_edge].second;
                        } else {
                            for (size_t k = sk.size() - 1; k > 0; k--)
                                poly.push_back(sk[k]);
                            curr_node = edges[next_edge].first;
                        }
                    }
                    if (area_available && poly.size() >= 3) {
                        double area = fabs(polygon_signed_area_2d(poly));
                        if (std::isfinite(area))
                            closed_geom.push_back({std::move(poly), area});
                        else
                            area_available = false;
                    }
                }
            }
        }
    }
    contours += standalone;
    closed += standalone;
    bool has_solved_area = false;
    double solved_section_area_mm2 = 0.0;
    if (area_available && unsupported == 0 && !closed_geom.empty()) {
        double total_area = 0.0;
        for (size_t i = 0; i < closed_geom.size(); i++) {
            int depth = 0;
            const auto &probe = closed_geom[i].first[0];
            for (size_t j = 0; j < closed_geom.size(); j++) {
                if (i == j)
                    continue;
                if (closed_geom[i].second >= closed_geom[j].second - 1e-9)
                    continue;
                if (point_in_polygon_2d(probe, closed_geom[j].first))
                    depth++;
            }
            total_area += closed_geom[i].second * (depth % 2 == 0 ? 1.0 : -1.0);
        }
        if (std::isfinite(total_area) && total_area > 0.0) {
            has_solved_area = true;
            solved_section_area_mm2 = total_area;
        }
    }
    // BUG-049/N03: bounded endpoint-gap diagnostics for the two-stage
    // comparison (input analysis vs solved section). The clustering tolerance
    // above is this diagnostic's own sampling value; it is never claimed to be
    // a kernel welding tolerance. Every open end keeps its total in
    // open_ends; the samples below are capped and flagged when truncated.
    double max_cluster_spread = 0.0;
    for (size_t cluster = 0; cluster < members.size(); cluster++) {
        const std::vector<int> &list = members[cluster];
        for (size_t a = 0; a < list.size(); a++)
            for (size_t b = a + 1; b < list.size(); b++)
                max_cluster_spread =
                    std::max(max_cluster_spread, hypot(points[list[a]][0] - points[list[b]][0],
                                                       points[list[a]][1] - points[list[b]][1]));
    }
    double max_endpoint_gap = 0.0;
    std::vector<J> all_open_samples;
    for (size_t current = 0; current < representatives.size(); current++) {
        if (degrees[current] != 1)
            continue;
        int nearest = -1;
        double nearest_gap = 0.0;
        for (size_t other = 0; other < representatives.size(); other++) {
            if (other == current)
                continue;
            double distance = hypot(representatives[current][0] - representatives[other][0],
                                    representatives[current][1] - representatives[other][1]);
            if (nearest < 0 || distance < nearest_gap) {
                nearest = (int)other;
                nearest_gap = distance;
            }
        }
        max_endpoint_gap = std::max(max_endpoint_gap, nearest_gap);
        // BUG-343: an open single-entity curve pairs with its OWN other end;
        // label that explicitly and clamp 1e-51 solver residue to 0.0.
        auto clean0 = [](double v) { return std::fabs(v) < 1e-12 ? 0.0 : v; };
        const bool same_entity = nearest >= 0 && node_entity[nearest] == node_entity[current];
        all_open_samples.push_back(
            {{"entity", node_entity[current]},
             {"point", {clean0(representatives[current][0]), clean0(representatives[current][1])}},
             {"nearest_entity", nearest < 0 ? J(nullptr) : J(node_entity[nearest])},
             {"nearest_point", nearest < 0 ? J(nullptr)
                                           : J::array({clean0(representatives[nearest][0]),
                                                       clean0(representatives[nearest][1])})},
             {"nearest_gap_mm", nearest_gap},
             {"same_entity", same_entity},
             {"nearest_point_role", nearest < 0   ? "none"
                                    : same_entity ? "other_endpoint_of_same_open_entity"
                                                  : "other_open_entity_endpoint"}});
    }
    std::sort(all_open_samples.begin(), all_open_samples.end(), [](const J &a, const J &b) {
        double ga = a.value("nearest_gap_mm", 0.0), gb = b.value("nearest_gap_mm", 0.0);
        if (ga != gb)
            return ga < gb;
        int ea = a.value("entity", 0), eb = b.value("entity", 0);
        if (ea != eb)
            return ea < eb;
        return a.value("nearest_entity", -1) < b.value("nearest_entity", -1);
    });
    J open_samples = J::array();
    const size_t max_open_samples = 20;
    bool open_samples_truncated = all_open_samples.size() > max_open_samples;
    for (size_t i = 0; i < std::min(all_open_samples.size(), max_open_samples); i++)
        open_samples.push_back(all_open_samples[i]);
    summary = {
        {"available", true},
        {"entities", curves + standalone},
        {"curves", curves},
        {"standalone_curves", standalone},
        {"contours", contours},
        {"closed_contours", closed},
        {"b_spline_entities", bsplines},
        {"solved_section_area_mm2", has_solved_area ? J(solved_section_area_mm2) : J(nullptr)},
        {"open_ends", open_ends},
        {"branched_points", branched},
        {"construction_entities", construction},
        {"reference_entities", references},
        {"unsupported_entities", unsupported},
        {"tolerance_mm", tolerance},
        {"tolerance_scope", "diagnostic_endpoint_clustering"},
        {"max_cluster_spread_mm", max_cluster_spread},
        {"max_endpoint_gap_mm", max_endpoint_gap},
        {"open_end_samples", open_samples},
        {"open_end_samples_truncated", open_samples_truncated}};
    log("SECTION_PROFILE phase=%s entities=%d curves=%d standalone=%d contours=%d closed=%d "
        "open_ends=%d branched=%d construction=%d references=%d unsupported=%d tolerance_mm=%.9g "
        "cluster_spread_mm=%.9g endpoint_gap_mm=%.9g\n",
        phase, curves + standalone, curves, standalone, contours, closed, open_ends, branched,
        construction, references, unsupported, tolerance, max_cluster_spread, max_endpoint_gap);
    if (!open_log.empty())
        log("%s", open_log.c_str());
    if (ids)
        ProArrayFree((ProArray *)&ids);
    return summary;
}
// FEAT-034/T02: report the stored section arc geometry as the user's logical
// start/end, tangents, direction and sweep in the sketch-local frame. A failed
// query keeps its raw code and null values; requested input values are never
// echoed as a measured result.
J arc_geometry_report(ProSection section, ProError unavailable_code, const J &entity_specs,
                      const std::map<std::string, int> &entities, const V &origin, const V &u,
                      const V &v, const ProMatrix &loc, bool mirrored) {
    J report = J::array();
    auto to_user = [&](const std::array<double, 2> &xy) {
        V w = {loc[3][0] + xy[0] * loc[0][0] + xy[1] * loc[1][0],
               loc[3][1] + xy[0] * loc[0][1] + xy[1] * loc[1][1],
               loc[3][2] + xy[0] * loc[0][2] + xy[1] * loc[1][2]};
        V offset = add(w, scale(origin, -1));
        return J::array({dot(offset, u), dot(offset, v)});
    };
    for (auto e : entity_specs) {
        if (!e.is_object() || e.value("type", "") != "arc")
            continue;
        std::string name = e.value("name", "");
        J entry = {{"name", name},
                   {"source", "unknown"},
                   {"query_code", nullptr},
                   {"frame", nullptr},
                   {"start_uv", nullptr},
                   {"end_uv", nullptr},
                   {"center_uv", nullptr},
                   {"radius_mm", nullptr},
                   {"start_tangent_uv", nullptr},
                   {"end_tangent_uv", nullptr},
                   {"dir", nullptr},
                   {"sweep_deg", nullptr}};
        auto known = entities.find(name);
        Pro2dEntdef *def = nullptr;
        ProError code = PRO_TK_E_NOT_FOUND;
        if (known != entities.end())
            code = section ? ProSectionEntityGet(section, known->second, &def) : unavailable_code;
        else
            code = unavailable_code;
        if (code == PRO_TK_NO_ERROR && def && def->type == PRO_2D_ARC) {
            auto arc = (Pro2dArcdef *)def;
            auto swapped_entry = arc_logical_swapped.find(name);
            bool flip = swapped_entry != arc_logical_swapped.end() && swapped_entry->second;
            auto at = [&](double angle) {
                return std::array<double, 2>{arc->center[0] + arc->radius * cos(angle),
                                             arc->center[1] + arc->radius * sin(angle)};
            };
            std::array<double, 2> s = flip ? at(arc->end_angle) : at(arc->start_angle),
                                  t = flip ? at(arc->start_angle) : at(arc->end_angle);
            J start_uv = to_user(s), end_uv = to_user(t),
              center = to_user({arc->center[0], arc->center[1]});
            double a0 = atan2(start_uv[1].get<double>() - center[1].get<double>(),
                              start_uv[0].get<double>() - center[0].get<double>()),
                   a1 = atan2(end_uv[1].get<double>() - center[1].get<double>(),
                              end_uv[0].get<double>() - center[0].get<double>());
            int dir = (flip ? -1 : 1) * (mirrored ? -1 : 1);
            auto tangent = [&](double angle) {
                return J::array(
                    {dir > 0 ? -sin(angle) : sin(angle), dir > 0 ? cos(angle) : -cos(angle)});
            };
            entry["source"] = "native";
            entry["query_code"] = 0;
            entry["frame"] = "sketch_local";
            entry["start_uv"] = start_uv;
            entry["end_uv"] = end_uv;
            // BUG-049/N03: measured center and radius for the two-stage
            // comparison against the input echo; null when not queryable.
            entry["center_uv"] = center;
            entry["radius_mm"] = arc->radius;
            entry["start_tangent_uv"] = tangent(a0);
            entry["end_tangent_uv"] = tangent(a1);
            entry["dir"] = dir;
            entry["sweep_deg"] = (arc->end_angle - arc->start_angle) * 180 / acos(-1.0);
        } else
            entry["query_code"] = code;
        report.push_back(entry);
    }
    return report;
}
