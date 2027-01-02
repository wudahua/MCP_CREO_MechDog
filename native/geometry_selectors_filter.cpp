#include "pch.h"
#include "generic_api.h"
#include "edge_filter_plane.h"
#include "inspection_units.h"
#include "assembly_units.h"
#include "edge_dihedral.h"
#include "edge_tangent_chain.h"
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

// DEV-089 T1 assembly occurrences: a selector written in root-assembly
// coordinates is mapped into the component's own model frame with the inverse of
// the occurrence placement. ProMatrix rows are the local axes expressed in the
// parent frame and row 3 is the origin, so:
//   p_local = (p_assembly - origin) . row[axis]     for each axis row
// A direction only rotates. Nothing here assumes an identity placement.
static J occurrence_point_to_model(const J &item, const ProMatrix &position) {
    const double offset[3] = {item.at(0).get<double>() - position[3][0],
                              item.at(1).get<double>() - position[3][1],
                              item.at(2).get<double>() - position[3][2]};
    J result = J::array();
    for (int row = 0; row < 3; row++)
        result.push_back(offset[0] * position[row][0] + offset[1] * position[row][1] +
                         offset[2] * position[row][2]);
    return result;
}

static J occurrence_vector_to_model(const J &item, const ProMatrix &position) {
    const double vector[3] = {item.at(0).get<double>(), item.at(1).get<double>(),
                              item.at(2).get<double>()};
    double local[3] = {0, 0, 0};
    for (int row = 0; row < 3; row++)
        local[row] = vector[0] * position[row][0] + vector[1] * position[row][1] +
                     vector[2] * position[row][2];
    const double length =
        std::sqrt(local[0] * local[0] + local[1] * local[1] + local[2] * local[2]);
    if (length <= 1e-12)
        throw std::runtime_error(
            "geometry_selector axis became degenerate while mapping assembly coordinates into "
            "the component frame; check the occurrence placement");
    J result = J::array();
    for (double value : local)
        result.push_back(value / length);
    return result;
}

J selector_to_component_model(const J &selector, const ProMatrix &position) {
    J mapped = selector;
    for (const char *key : {"endpoints_mm", "points_mm"}) {
        if (!selector.contains(key))
            continue;
        J points = J::array();
        for (const auto &item : selector[key])
            points.push_back(occurrence_point_to_model(item, position));
        mapped[key] = points;
    }
    for (const char *key : {"point_mm", "center_mm"})
        if (selector.contains(key))
            mapped[key] = occurrence_point_to_model(selector[key], position);
    if (selector.contains("axis"))
        mapped["axis"] = occurrence_vector_to_model(selector["axis"], position);
    mapped["coordinate_space"] = "model";
    return mapped;
}

J model_point_to_assembly(const J &item, const ProMatrix &position) {
    const double local[3] = {item.at(0).get<double>(), item.at(1).get<double>(),
                             item.at(2).get<double>()};
    J result = J::array();
    for (int col = 0; col < 3; col++)
        result.push_back(position[3][col] + local[0] * position[0][col] +
                         local[1] * position[1][col] + local[2] * position[2][col]);
    return result;
}

J model_vector_to_assembly(const J &item, const ProMatrix &position) {
    const double local[3] = {item.at(0).get<double>(), item.at(1).get<double>(),
                             item.at(2).get<double>()};
    double world[3] = {0, 0, 0};
    for (int col = 0; col < 3; col++)
        world[col] =
            local[0] * position[0][col] + local[1] * position[1][col] + local[2] * position[2][col];
    const double length =
        std::sqrt(world[0] * world[0] + world[1] * world[1] + world[2] * world[2]);
    if (length <= 1e-12)
        return J::array({world[0], world[1], world[2]});
    return J::array({world[0] / length, world[1] / length, world[2] / length});
}

// FEAT-125 (MCP-4): expand a batch geometric edge_filter into matching edge IDs.
std::vector<int> expand_edge_filter_ids(const J &filter, const J &state, double mm_scale,
                                        J &diag_out) {
    const double tol_mm = filter.value("tolerance_mm", 0.05);
    const std::string curve_type = filter.value("curve_type", "any");
    // FEAT-141: deduplicate split arcs lying on the same circle (keeping the
    // smallest edge ID per circle). Defaults to true when curve_type=='circle',
    // and can be explicitly enabled for 'arc'/'any' or disabled with false.
    const bool merge_same_circle =
        (filter.contains("merge_same_circle") && filter.at("merge_same_circle").is_boolean())
            ? filter.at("merge_same_circle").get<bool>()
            : (curve_type == "circle");
    const bool exclude_tangent_edges = filter.contains("exclude_tangent_edges") &&
                                       filter.at("exclude_tangent_edges").is_boolean() &&
                                       filter.at("exclude_tangent_edges").get<bool>();
    const bool propagate_tangent_chain = filter.contains("propagate_tangent_chain") &&
                                         filter.at("propagate_tangent_chain").is_boolean() &&
                                         filter.at("propagate_tangent_chain").get<bool>();
    const bool need_dihedral_eval = edge_filter_needs_dihedral(filter);
    std::vector<double> wanted_radii;
    for (const char *rkey : {"circle_radius_mm", "radius_mm"}) {
        if (!filter.contains(rkey) || filter.at(rkey).is_null())
            continue;
        if (filter.at(rkey).is_array()) {
            for (const auto &v : filter.at(rkey))
                if (v.is_number())
                    wanted_radii.push_back(v.get<double>());
        } else if (filter.at(rkey).is_number()) {
            wanted_radii.push_back(filter.at(rkey).get<double>());
        }
    }
    const bool has_radii = !wanted_radii.empty();
    const bool has_rad_range =
        filter.contains("radius_range_mm") && filter.at("radius_range_mm").is_array();
    const bool has_len_range =
        filter.contains("length_range_mm") && filter.at("length_range_mm").is_array();
    const bool has_x = filter.contains("x_range_mm") && filter.at("x_range_mm").is_array();
    const bool has_y = filter.contains("y_range_mm") && filter.at("y_range_mm").is_array();
    const bool has_z = filter.contains("z_range_mm") && filter.at("z_range_mm").is_array();
    const bool has_adj =
        filter.contains("adjacent_surface_ids") && filter.at("adjacent_surface_ids").is_array();
    // FEAT-167 (N8): optional adjacent surface type filter (see edge_filter_plane.h).
    const auto wanted_adj_types = parse_wanted_adjacent_surface_types(filter);
    const auto surface_type_by_id =
        wanted_adj_types.empty() ? std::map<int, int>{} : build_surface_type_map(state);

    // BUG-263: expected_count_mode compares expected_count to the matched set —
    // exact (default), at_least, or closest (rank by near_point_mm distance).
    // FEAT-178: an omitted expected_count_mode is derived as 'closest' from
    // near_point_mm; an explicit value always wins (exact/at_least unchanged).
    const bool has_near = filter.contains("near_point_mm") &&
                          filter.at("near_point_mm").is_array() &&
                          filter.at("near_point_mm").size() == 3;
    const bool mode_explicit = filter.contains("expected_count_mode");
    const std::string count_mode = mode_explicit
                                       ? filter.value("expected_count_mode", std::string("exact"))
                                       : (has_near ? std::string("closest") : std::string("exact"));
    if (count_mode != "exact" && count_mode != "at_least" && count_mode != "closest") {
        throw std::runtime_error(
            "edge_filter expected_count_mode must be 'exact', 'at_least', or 'closest' (got '" +
            count_mode + "')");
    }
    if (count_mode == "closest" && !has_near)
        throw std::runtime_error(
            "edge_filter expected_count_mode='closest' requires near_point_mm:[x,y,z] to rank "
            "matched edges by distance");
    if (has_near && count_mode != "closest") {
        throw std::runtime_error(
            "edge_filter near_point_mm is only meaningful with expected_count_mode='closest'");
    }
    if (count_mode == "closest" &&
        (!filter.contains("expected_count") || filter.at("expected_count").is_null())) {
        const std::string derived_note =
            mode_explicit ? std::string()
                          : std::string("; expected_count_mode was derived as 'closest' from "
                                        "near_point_mm (FEAT-178), so also declare "
                                        "expected_count or pass expected_count_mode explicitly");
        throw std::runtime_error(
            "edge_filter expected_count_mode='closest' requires expected_count (how many "
            "nearest edges to keep)" +
            derived_note);
    }
    V near_point{};
    if (has_near)
        near_point = vec(filter.at("near_point_mm"));

    // BUG-263: per-match summaries in receipts/count-mismatch refusals name every
    // candidate edge so a rejected filter can be rewritten as explicit id references.
    struct MatchRow {
        int id;
        std::string curve_type;
        double length_mm;
        double distance_mm;
        J endpoints_mm;
    };
    std::vector<MatchRow> rows;

    auto point_to_segment_mm = [&](const V &p0, const V &p1) {
        V d = {p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]};
        const double dd = dot(d, d);
        double t = 0.0;
        if (dd > 1e-12) {
            V w = {near_point[0] - p0[0], near_point[1] - p0[1], near_point[2] - p0[2]};
            t = dot(w, d) / dd;
            t = std::max(0.0, std::min(1.0, t));
        }
        V proj = {p0[0] + t * d[0], p0[1] + t * d[1], p0[2] + t * d[2]};
        V diff = {near_point[0] - proj[0], near_point[1] - proj[1], near_point[2] - proj[2]};
        return selector_vector_norm(diff);
    };

    std::vector<int> matches;
    int scanned = 0;

    auto point_in_ranges = [&](const V &p, double t) -> bool {
        if (has_x && (p[0] < filter["x_range_mm"][0].get<double>() - t ||
                      p[0] > filter["x_range_mm"][1].get<double>() + t))
            return false;
        if (has_y && (p[1] < filter["y_range_mm"][0].get<double>() - t ||
                      p[1] > filter["y_range_mm"][1].get<double>() + t))
            return false;
        if (has_z && (p[2] < filter["z_range_mm"][0].get<double>() - t ||
                      p[2] > filter["z_range_mm"][1].get<double>() + t))
            return false;
        return true;
    };

    std::set<int> allowed_feature_edges;
    const bool has_feature_filter = filter.contains("feature") && !filter.at("feature").is_null();
    if (has_feature_filter) {
        ProFeature feat = feature(filter.at("feature"));
        J feat_edges = J::array();
        ProFeatureGeomitemVisit(&feat, PRO_EDGE, collect_geom_ids, nullptr, &feat_edges);
        for (const auto &item : feat_edges) {
            if (item.contains("id") && item["id"].is_number_integer())
                allowed_feature_edges.insert(item["id"].get<int>());
        }
    }

    const J empty_edges = J::array();
    const J &edges =
        (state.contains("edges") && state.at("edges").is_array()) ? state.at("edges") : empty_edges;
    const auto on_face_plane_ids =
        filter.contains("on_face")
            ? resolve_on_face_plane_ids(filter.at("on_face"), state, mm_scale)
            : std::set<int>{};

    for (const auto &edge : edges) {
        scanned++;
        if (has_feature_filter) {
            if (!edge.contains("id") || !edge.at("id").is_number_integer() ||
                allowed_feature_edges.find(edge.at("id").get<int>()) == allowed_feature_edges.end())
                continue;
        }
        if (need_dihedral_eval && edge.contains("id") && edge.at("id").is_number_integer()) {
            if (!edge_passes_dihedral_filter(filter,
                                             eval_edge_dihedral_info(edge.at("id").get<int>())))
                continue;
        }
        if (filter.contains("on_face") &&
            !edge_matches_on_face(filter.at("on_face"), edge, &on_face_plane_ids))
            continue;
        if (has_adj) {
            bool adj_ok = false;
            if (edge.contains("adjacent_surfaces") && edge.at("adjacent_surfaces").is_array()) {
                for (const auto &want : filter.at("adjacent_surface_ids")) {
                    const int wid = want.get<int>();
                    for (const auto &got : edge.at("adjacent_surfaces")) {
                        if (got.is_number_integer() && got.get<int>() == wid) {
                            adj_ok = true;
                            break;
                        }
                    }
                    if (adj_ok)
                        break;
                }
            }
            if (!adj_ok)
                continue;
        }
        if (!edge_matches_adjacent_surface_types(edge, wanted_adj_types, surface_type_by_id))
            continue;
        if (!selector_edge_matches_adjacent_normals(filter, edge, state,
                                                    has_near ? &near_point : nullptr, mm_scale))
            continue;
        const bool is_arc = edge.contains("arc") && edge.at("arc").is_object();
        const bool has_start_end = edge.contains("start") && edge.contains("end") &&
                                   edge.at("start").is_array() && edge.at("end").is_array();
        const bool is_line = !is_arc && has_start_end;
        if (curve_type == "arc" || curve_type == "circle") {
            if (!is_arc)
                continue;
        } else if (curve_type == "line") {
            if (!is_line)
                continue;
        } else if (curve_type == "spline") {
            if (is_arc || is_line)
                continue;
        }
        if (has_radii || has_rad_range) {
            if (!is_arc)
                continue;
            const double r = edge.at("arc").at("radius").get<double>() * mm_scale;
            if (has_radii) {
                bool r_ok = false;
                for (double want_r : wanted_radii) {
                    if (std::fabs(r - want_r) <= tol_mm) {
                        r_ok = true;
                        break;
                    }
                }
                if (!r_ok)
                    continue;
            }
            if (has_rad_range) {
                const double rmin = filter["radius_range_mm"][0].get<double>() - tol_mm;
                const double rmax = filter["radius_range_mm"][1].get<double>() + tol_mm;
                if (r < rmin || r > rmax)
                    continue;
            }
        }
        if (has_len_range) {
            double len = selector_edge_length(edge, mm_scale);
            if (len < 0.0 && edge.contains("length_mm") && edge.at("length_mm").is_number())
                len = edge.at("length_mm").get<double>();
            const double lmin = filter["length_range_mm"][0].get<double>() - tol_mm;
            const double lmax = filter["length_range_mm"][1].get<double>() + tol_mm;
            if (len < 0.0 || len < lmin || len > lmax)
                continue;
        }
        if ((has_x || has_y || has_z) &&
            !edge_in_xyz_ranges(edge, has_start_end, is_arc, mm_scale, tol_mm, point_in_ranges)) {
            continue;
        }
        const int eid = edge.value("id", -1);
        if (eid >= 0) {
            matches.push_back(eid);
            MatchRow row;
            row.id = eid;
            row.curve_type = is_arc ? "arc" : (is_line ? "line" : "other");
            row.length_mm = selector_edge_length(edge, mm_scale);
            row.distance_mm = std::numeric_limits<double>::infinity();
            J endpoints = J::array();
            if (is_line && has_start_end) {
                const V p0 = scale(vec(edge["start"]), mm_scale);
                const V p1 = scale(vec(edge["end"]), mm_scale);
                endpoints.push_back(J::array({p0[0], p0[1], p0[2]}));
                endpoints.push_back(J::array({p1[0], p1[1], p1[2]}));
            } else if (is_arc) {
                const J &arc = edge.at("arc");
                const V c = scale(vec(arc.at("origin")), mm_scale);
                const V x = normalized(vec(arc.at("v1")));
                const V y = normalized(vec(arc.at("v2")));
                const double r = arc.at("radius").get<double>() * mm_scale;
                const double a0 = arc.at("start_angle").get<double>();
                const double a1 = arc.at("end_angle").get<double>();
                auto arc_pt = [&](double a) {
                    return J::array({c[0] + r * (x[0] * std::cos(a) + y[0] * std::sin(a)),
                                     c[1] + r * (x[1] * std::cos(a) + y[1] * std::sin(a)),
                                     c[2] + r * (x[2] * std::cos(a) + y[2] * std::sin(a))});
                };
                endpoints.push_back(arc_pt(a0));
                endpoints.push_back(arc_pt(a1));
            }
            row.endpoints_mm = endpoints;
            if (has_near) {
                if (is_line && has_start_end) {
                    const V p0 = scale(vec(edge["start"]), mm_scale);
                    const V p1 = scale(vec(edge["end"]), mm_scale);
                    row.distance_mm = point_to_segment_mm(p0, p1);
                } else if (is_arc) {
                    row.distance_mm = selector_arc_distance(edge.at("arc"), near_point, mm_scale);
                } else {
                    // BUG-332: evaluate spline/freeform edge distance to near_point_mm
                    // instead of leaving distance_mm = +inf.
                    double best_d = std::numeric_limits<double>::infinity();
                    auto consider_pt = [&](const V &pt) {
                        const V diff = {near_point[0] - pt[0], near_point[1] - pt[1],
                                        near_point[2] - pt[2]};
                        best_d = std::min(best_d, selector_vector_norm(diff));
                    };
                    if (board) {
                        ProEdge pe = nullptr;
                        if (ProEdgeInit((ProSolid)board, eid, &pe) == PRO_TK_NO_ERROR && pe) {
                            const double ts[5] = {0.0, 0.25, 0.5, 0.75, 1.0};
                            for (double t : ts) {
                                ProVector xyz = {};
                                if (ProEdgeXyzdataEval(pe, t, xyz, nullptr, nullptr, nullptr) ==
                                    PRO_TK_NO_ERROR) {
                                    consider_pt(
                                        {xyz[0] * mm_scale, xyz[1] * mm_scale, xyz[2] * mm_scale});
                                }
                            }
                        }
                    }
                    for (const char *pk : {"curve_start", "curve_midpoint", "curve_end"}) {
                        if (edge.contains(pk) && edge.at(pk).is_array() &&
                            edge.at(pk).size() == 3) {
                            consider_pt(scale(vec(edge.at(pk)), mm_scale));
                        }
                    }
                    row.distance_mm = best_d;
                }
            }
            rows.push_back(std::move(row));
        }
    }

    // BUG-332: when count_mode == "closest" is paired with propagate_tangent_chain,
    // pick the expected_count nearest SEED edges first, then propagate along G1
    // tangent chains from those seeds so closest does not truncate away propagated edges.
    bool closest_applied_before_propagation = false;
    if (propagate_tangent_chain && count_mode == "closest" && filter.contains("expected_count") &&
        !filter.at("expected_count").is_null() &&
        !(filter.at("expected_count").is_string() &&
          filter.at("expected_count").get<std::string>() == "all")) {
        const int expected = filter.at("expected_count").get<int>();
        if ((int)matches.size() < expected) {
            throw std::runtime_error(
                "edge_filter matched " + std::to_string(matches.size()) + " edges (ids " +
                selector_id_list(matches) + "), but expected_count=" + std::to_string(expected) +
                " (mode=closest) needs at least that many candidates; widen the filter or "
                "tolerance_mm before using mode=closest");
        }
        std::stable_sort(rows.begin(), rows.end(), [](const MatchRow &a, const MatchRow &b) {
            if (a.distance_mm != b.distance_mm)
                return a.distance_mm < b.distance_mm;
            return a.id < b.id;
        });
        rows.resize((size_t)expected);
        matches.clear();
        for (const MatchRow &row : rows)
            matches.push_back(row.id);
        closest_applied_before_propagation = true;
    }

    // FEAT-210: optional BFS propagation along G1-tangent-continuous neighbor edges
    // sharing an adjacent surface (and honoring face/dihedral/convexity scope).
    const int seed_matched_count = (int)matches.size();
    std::vector<int> propagated_edge_ids;
    if (propagate_tangent_chain && !matches.empty()) {
        std::vector<EdgeEndpointGeom> all_geoms;
        std::vector<const J *> all_edges_ptr;
        all_geoms.reserve(edges.size());
        all_edges_ptr.reserve(edges.size());
        std::map<int, size_t> geom_idx_by_id;
        for (const auto &edge : edges) {
            EdgeEndpointGeom g = extract_edge_endpoint_geom(edge, mm_scale);
            if (g.valid) {
                geom_idx_by_id[g.id] = all_geoms.size();
                all_geoms.push_back(std::move(g));
                all_edges_ptr.push_back(&edge);
            }
        }
        std::set<int> visited(matches.begin(), matches.end());
        std::queue<int> q;
        for (int sid : matches)
            q.push(sid);
        while (!q.empty()) {
            const int cur_id = q.front();
            q.pop();
            auto it_cur = geom_idx_by_id.find(cur_id);
            if (it_cur == geom_idx_by_id.end())
                continue;
            const EdgeEndpointGeom &cg = all_geoms[it_cur->second];
            for (size_t i = 0; i < all_geoms.size(); ++i) {
                const EdgeEndpointGeom &ng = all_geoms[i];
                if (visited.count(ng.id))
                    continue;
                if (!edges_g1_chain_compatible(cg, ng))
                    continue;
                if (!edges_are_g1_tangent(cg, ng))
                    continue;
                const J &nedge = *all_edges_ptr[i];
                if (filter.contains("on_face") &&
                    !edge_matches_on_face(filter.at("on_face"), nedge, &on_face_plane_ids))
                    continue;
                if (!edge_matches_adjacent_surface_types(nedge, wanted_adj_types,
                                                         surface_type_by_id))
                    continue;
                if (has_adj) {
                    bool adj_ok = false;
                    if (nedge.contains("adjacent_surfaces") &&
                        nedge.at("adjacent_surfaces").is_array()) {
                        for (const auto &want : filter.at("adjacent_surface_ids")) {
                            const int wid = want.get<int>();
                            for (const auto &got : nedge.at("adjacent_surfaces")) {
                                if (got.is_number_integer() && got.get<int>() == wid) {
                                    adj_ok = true;
                                    break;
                                }
                            }
                            if (adj_ok)
                                break;
                        }
                    }
                    if (!adj_ok)
                        continue;
                }
                if (need_dihedral_eval) {
                    if (!edge_passes_dihedral_filter(filter, eval_edge_dihedral_info(ng.id)))
                        continue;
                } else {
                    const EdgeDihedralInfo dinfo = eval_edge_dihedral_info(ng.id);
                    if (dinfo.valid && (dinfo.dihedral_deg <= 1.0 || dinfo.dihedral_deg >= 179.0))
                        continue;
                }
                visited.insert(ng.id);
                q.push(ng.id);
                matches.push_back(ng.id);
                propagated_edge_ids.push_back(ng.id);
                MatchRow nrow;
                nrow.id = ng.id;
                const bool nis_arc = nedge.contains("arc") && nedge.at("arc").is_object();
                const bool nhas_se = nedge.contains("start") && nedge.contains("end") &&
                                     nedge.at("start").is_array() && nedge.at("end").is_array();
                nrow.curve_type = nis_arc ? "arc" : (nhas_se ? "line" : "other");
                nrow.length_mm = selector_edge_length(nedge, mm_scale);
                nrow.distance_mm = std::numeric_limits<double>::infinity();
                nrow.endpoints_mm = J::array({J::array({ng.p[0][0], ng.p[0][1], ng.p[0][2]}),
                                              J::array({ng.p[1][0], ng.p[1][1], ng.p[1][2]})});
                rows.push_back(std::move(nrow));
            }
        }
        std::sort(propagated_edge_ids.begin(), propagated_edge_ids.end());
    }

    // FEAT-141: deduplicate complementary split arcs of the same circle.
    std::vector<int> dropped_same_circle_ids;
    if (merge_same_circle && matches.size() > 1) {
        std::vector<int> sorted_matches = matches;
        std::sort(sorted_matches.begin(), sorted_matches.end());
        std::vector<int> deduped;
        std::vector<V> seen_centers;
        std::vector<double> seen_radii;
        for (int eid : sorted_matches) {
            const J *found = nullptr;
            for (const auto &edge : edges) {
                if (edge.value("id", -1) == eid) {
                    found = &edge;
                    break;
                }
            }
            if (!found || !found->contains("arc")) {
                deduped.push_back(eid);
                continue;
            }
            const V c = scale(vec((*found)["arc"]["origin"]), mm_scale);
            const double r = (*found)["arc"]["radius"].get<double>() * mm_scale;
            bool dup = false;
            for (size_t i = 0; i < seen_centers.size(); ++i) {
                if (std::fabs(r - seen_radii[i]) <= tol_mm &&
                    selector_component_error(c, seen_centers[i]) <= tol_mm) {
                    dup = true;
                    break;
                }
            }
            if (!dup) {
                seen_centers.push_back(c);
                seen_radii.push_back(r);
                deduped.push_back(eid);
            } else {
                dropped_same_circle_ids.push_back(eid);
            }
        }
        matches = std::move(deduped);
        // Keep the BUG-263 summaries aligned with the deduplicated id list.
        std::vector<MatchRow> kept;
        kept.reserve(rows.size());
        for (int eid : matches) {
            for (MatchRow &row : rows) {
                if (eid == row.id) {
                    kept.push_back(std::move(row));
                    break;
                }
            }
        }
        rows = std::move(kept);
    }

    auto summaries_json = [&](size_t cap) {
        J arr = J::array();
        for (size_t i = 0; i < rows.size() && i < cap; ++i) {
            J record = {{"id", rows[i].id}, {"curve_type", rows[i].curve_type}};
            if (rows[i].length_mm >= 0.0)
                record["length_mm"] = rows[i].length_mm;
            if (rows[i].endpoints_mm.size() == 2)
                record["endpoints_mm"] = rows[i].endpoints_mm;
            if (has_near && std::isfinite(rows[i].distance_mm))
                record["distance_mm"] = rows[i].distance_mm;
            arr.push_back(std::move(record));
        }
        return arr;
    };

    auto disambiguation_hint = [&]() -> std::string {
        if (rows.empty())
            return "";
        double min_len = 1e30, max_len = -1.0;
        double min_xyz[3] = {1e30, 1e30, 1e30};
        double max_xyz[3] = {-1e30, -1e30, -1e30};
        bool have_xyz = false;
        std::map<std::string, int> type_counts;
        for (const auto &r : rows) {
            type_counts[r.curve_type]++;
            if (r.length_mm >= 0.0) {
                min_len = std::min(min_len, r.length_mm);
                max_len = std::max(max_len, r.length_mm);
            }
            if (r.endpoints_mm.is_array()) {
                for (const auto &pt : r.endpoints_mm) {
                    if (pt.is_array() && pt.size() == 3) {
                        have_xyz = true;
                        for (int a = 0; a < 3; ++a) {
                            double v = pt[a].get<double>();
                            min_xyz[a] = std::min(min_xyz[a], v);
                            max_xyz[a] = std::max(max_xyz[a], v);
                        }
                    }
                }
            }
        }
        std::string hint = "; narrow with";
        bool added = false;
        if (type_counts.size() > 1) {
            hint += " curve_type (";
            bool first_t = true;
            for (const auto &kv : type_counts) {
                if (!first_t)
                    hint += ", ";
                hint += kv.first + ":" + std::to_string(kv.second);
                first_t = false;
            }
            hint += ")";
            added = true;
        }
        if (max_len > min_len + 1e-3) {
            char buf[128];
            std::snprintf(buf, sizeof(buf), "%s length_range_mm (span %.3f..%.3f mm)",
                          added ? "," : "", min_len, max_len);
            hint += buf;
            added = true;
        }
        if (have_xyz) {
            char buf[192];
            std::snprintf(buf, sizeof(buf),
                          "%s x/y/z_range_mm (X[%.2f,%.2f] Y[%.2f,%.2f] Z[%.2f,%.2f])",
                          added ? "," : "", min_xyz[0], max_xyz[0], min_xyz[1], max_xyz[1],
                          min_xyz[2], max_xyz[2]);
            hint += buf;
            added = true;
        }
        return added ? hint : "";
    };

    diag_out = {{"kind", "edge_filter"},
                {"scanned_edges", scanned},
                {"matched_count", (int)matches.size()},
                {"matched_edge_ids", J(matches)},
                {"tolerance_mm", tol_mm},
                {"expected_count_mode", count_mode},
                {"merge_same_circle", merge_same_circle},
                {"exclude_tangent_edges", exclude_tangent_edges},
                {"propagate_tangent_chain", propagate_tangent_chain}};
    if (has_len_range) {
        diag_out["effective_length_window_mm"] =
            J::array({filter["length_range_mm"][0].get<double>() - tol_mm,
                      filter["length_range_mm"][1].get<double>() + tol_mm});
    }
    {
        double m_min_len = 1e30, m_max_len = -1.0;
        for (const auto &r : rows) {
            if (r.length_mm >= 0.0) {
                m_min_len = std::min(m_min_len, r.length_mm);
                m_max_len = std::max(m_max_len, r.length_mm);
            }
        }
        if (m_max_len >= 0.0)
            diag_out["matched_length_range_mm"] = J::array({m_min_len, m_max_len});
    }
    if (propagate_tangent_chain) {
        diag_out["seed_matched_count"] = seed_matched_count;
        diag_out["propagated_edge_count"] = (int)propagated_edge_ids.size();
        diag_out["propagated_edge_ids"] = J(propagated_edge_ids);
    }
    // FEAT-178: receipt marks a mode derived from near_point_mm, not declared.
    if (!mode_explicit && count_mode == "closest")
        diag_out["expected_count_mode_source"] = "derived_near_point";
    if (!dropped_same_circle_ids.empty()) {
        diag_out["dropped_same_circle_ids"] = J(dropped_same_circle_ids);
        diag_out["merged_same_circle_count"] = (int)dropped_same_circle_ids.size();
    }
    if (!rows.empty())
        diag_out["matched_edge_summaries"] = summaries_json(200);
    if (matches.empty()) {
        throw std::runtime_error(
            "edge_filter matched 0 of " + std::to_string(scanned) +
            " edges; inspect edges[] with creo_inspect_model and widen tolerance_mm or ranges");
    }
    if (filter.contains("expected_count") && !filter.at("expected_count").is_null() &&
        !(filter.at("expected_count").is_string() &&
          filter.at("expected_count").get<std::string>() == "all")) {
        const int expected = filter.at("expected_count").get<int>();
        if (count_mode == "closest") {
            if (closest_applied_before_propagation) {
                diag_out["selected_edge_ids"] = J(matches);
                diag_out["selected_count"] = (int)matches.size();
                diag_out["matched_edge_summaries"] = summaries_json(200);
            } else {
                if ((int)matches.size() < expected) {
                    throw std::runtime_error(
                        "edge_filter matched " + std::to_string(matches.size()) + " edges (ids " +
                        selector_id_list(matches) +
                        "), but expected_count=" + std::to_string(expected) +
                        " (mode=closest) needs at least that many candidates; matched edges: " +
                        summaries_json(6).dump() +
                        "; widen the filter or tolerance_mm before using mode=closest");
                }
                std::stable_sort(rows.begin(), rows.end(),
                                 [](const MatchRow &a, const MatchRow &b) {
                                     if (a.distance_mm != b.distance_mm)
                                         return a.distance_mm < b.distance_mm;
                                     return a.id < b.id;
                                 });
                rows.resize((size_t)expected);
                matches.clear();
                for (const MatchRow &row : rows)
                    matches.push_back(row.id);
                diag_out["selected_edge_ids"] = J(matches);
                diag_out["selected_count"] = expected;
                diag_out["matched_edge_summaries"] = summaries_json(200);
            }
        } else if (count_mode == "at_least") {
            if ((int)matches.size() < expected) {
                throw std::runtime_error(
                    "edge_filter matched " + std::to_string(matches.size()) + " edges (ids " +
                    selector_id_list(matches) +
                    "), but expected_count=" + std::to_string(expected) +
                    " (mode=at_least) requires at least that many; matched edges: " +
                    summaries_json(6).dump() + "; widen the filter ranges or tolerance_mm");
            }
        } else if ((int)matches.size() != expected) {
            const std::string prop_note =
                propagate_tangent_chain ? (" (after propagate_tangent_chain: seed_matched_count=" +
                                           std::to_string(seed_matched_count) +
                                           "; expected_count applies to post-propagation total)")
                                        : "";
            throw std::runtime_error(
                "edge_filter matched " + std::to_string(matches.size()) + " edges (ids " +
                selector_id_list(matches) + "), but expected_count=" + std::to_string(expected) +
                " (mode=exact)" + prop_note + disambiguation_hint() +
                "; first matches: " + summaries_json(6).dump() +
                " (full list in edge_filter_matches); or set expected_count_mode='closest' with "
                "near_point_mm to keep the " +
                std::to_string(expected) + " nearest");
        }
    }
    return matches;
}
