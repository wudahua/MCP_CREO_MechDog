#pragma once
// Split from stl_export.h (DEV-142): callbacks, stitching, reversal and I/O.

inline ProError surface_share_callback(ProSurface surface, ProError status, ProAppData data) {
    if (status != PRO_TK_NO_ERROR || !data)
        return PRO_TK_NO_ERROR;
    std::vector<RefineSurfaceShare> *shares = static_cast<std::vector<RefineSurfaceShare> *>(data);
    RefineSurfaceShare share;
    if (ProSurfaceIdGet(surface, &share.surface_id) != PRO_TK_NO_ERROR)
        return PRO_TK_NO_ERROR;
    double area = 0.0;
    // A surface whose area cannot be measured still has to be visited; it
    // falls back to an equal share, so one unreadable surface cannot block
    // the export.
    if (ProSurfaceAreaEval(surface, &area) == PRO_TK_NO_ERROR && std::isfinite(area) && area > 0.0)
        share.area = area;
    shares->push_back(share);
    return PRO_TK_NO_ERROR;
}

// Computes the area weight of every surface and the absolute number of
// vertices it may draw from the pool. The weight is the fraction of the model
// the surface represents, and the allowance is that fraction of the vertex
// budget, so the budget follows the work instead of the surface count.
inline void allocate_refine_budget(std::vector<RefineSurfaceShare> &shares,
                                   std::uint64_t total_budget) {
    double measured_area = 0.0;
    std::size_t measured_count = 0;
    for (const RefineSurfaceShare &share : shares) {
        if (!(share.area > 0.0))
            continue;
        measured_area += share.area;
        ++measured_count;
    }
    // A surface whose area cannot be measured gets the average measured
    // weight, so one unreadable surface neither blocks the export nor
    // starves the others.
    const double fallback_weight = measured_count > 0 ? measured_area / measured_count : 0.0;
    double total_weight = 0.0;
    for (RefineSurfaceShare &share : shares) {
        share.weight = share.area > 0.0 ? share.area : fallback_weight;
        if (share.weight > 0.0)
            total_weight += share.weight;
    }
    if (total_weight <= 0.0) {
        // Nothing could be measured: give every surface an equal share.
        const double equal = shares.empty() ? 0.0 : 1.0 / static_cast<double>(shares.size());
        for (RefineSurfaceShare &share : shares) {
            share.weight = equal;
            share.allowance = total_budget / (shares.empty() ? 1 : shares.size());
        }
        return;
    }
    std::uint64_t assigned = 0;
    for (RefineSurfaceShare &share : shares) {
        if (!(share.weight > 0.0))
            continue;
        share.weight = share.weight / total_weight;
        share.allowance =
            static_cast<std::uint64_t>(static_cast<double>(total_budget) * share.weight);
        assigned += share.allowance;
    }
    // The rounding remainder goes to the largest surface, which is also the
    // one whose deviation dominates the measured maximum.
    if (assigned < total_budget) {
        RefineSurfaceShare *largest = nullptr;
        for (RefineSurfaceShare &share : shares)
            if (largest == nullptr || share.weight > largest->weight)
                largest = &share;
        if (largest != nullptr)
            largest->allowance += total_budget - assigned;
    }
}

inline ProError surface_callback(ProSurface surface, ProError status, ProAppData data) {
    Context &context = *static_cast<Context *>(data);
    const auto phase_start = std::chrono::steady_clock::now();
    if (status != PRO_TK_NO_ERROR)
        return fail(context, -1, "surface_status", "surface visit reported an error", status);
    int surface_id = -1;
    ProError code = ProSurfaceIdGet(surface, &surface_id);
    if (code != PRO_TK_NO_ERROR)
        return fail(context, -1, "surface_id", "cannot read the surface id", code);
    ProSurfaceTessellationInput input = nullptr;
    code = ProSurfacetessellationinputAlloc(&input);
    if (code != PRO_TK_NO_ERROR || !input)
        return fail(context, surface_id, "input_alloc", "cannot allocate tessellation input", code);
    SurfaceInputGuard input_guard{input};
    code = ProSurfacetessellationinputChordheightSet(input, context.chord_height_native);
    if (code != PRO_TK_NO_ERROR)
        return fail(context, surface_id, "chord_height", "cannot set the chord height", code);
    code = ProSurfacetessellationinputAnglecontrolSet(input, context.angle_control);
    if (code != PRO_TK_NO_ERROR)
        return fail(context, surface_id, "angle_control", "cannot set the angle control", code);
    code = ProSurfacetessellationinputStepsizeSet(input, 0.0);
    if (code != PRO_TK_NO_ERROR)
        return fail(context, surface_id, "step_size", "cannot disable the step size", code);
    // Refinement needs the surface UV of every tessellation vertex. The
    // no-projection mode returns the unmodified surface parameters, which
    // ProSurfaceXyzdataEval accepts.
    if (context.refine_enabled) {
        code =
            ProSurfacetessellationinputUvprojectionSet(input, PRO_SRFTESS_NO_PROJECTION, nullptr);
        if (code != PRO_TK_NO_ERROR)
            return fail(context, surface_id, "uv_projection",
                        "cannot request the surface UV parameters", code);
    }
    ProTessellation tessellation = nullptr;
    code = ProSurfaceTessellationGet(surface, input, &tessellation);
    if (code == PRO_TK_INCOMPLETE_TESS)
        return fail(context, surface_id, "tessellate",
                    "Creo reported an incomplete surface tessellation", code);
    if (code != PRO_TK_NO_ERROR || !tessellation)
        return fail(context, surface_id, "tessellate", "surface tessellation failed", code);
    TessellationGuard tessellation_guard{tessellation};
    trace("tess surface=" + std::to_string(surface_id) +
          " ms=" + std::to_string(elapsed_ms(phase_start)));

    Pro3dPnt *vertices = nullptr;
    code = ProTessellationVerticesGet(tessellation, &vertices);
    if (code != PRO_TK_NO_ERROR)
        return fail(context, surface_id, "vertices_get", "cannot read tessellation vertices", code);
    ProArrayGuard vertices_guard{(ProArray)vertices};
    int vertex_count = 0;
    code = ProArraySizeGet((ProArray)vertices, &vertex_count);
    if (code != PRO_TK_NO_ERROR)
        return fail(context, surface_id, "vertices_size", "cannot size tessellation vertices",
                    code);
    if (vertex_count <= 0)
        return PRO_TK_NO_ERROR;

    ProVector *normals = nullptr;
    code = ProTessellationNormalsGet(tessellation, &normals);
    ProArrayGuard normals_guard{(ProArray)normals};
    bool surface_normals = false;
    if (code == PRO_TK_NO_ERROR && normals) {
        int normal_count = 0;
        surface_normals = ProArraySizeGet((ProArray)normals, &normal_count) == PRO_TK_NO_ERROR &&
                          normal_count == vertex_count;
    }
    if (surface_normals)
        ++context.normal_surfaces;

    ProTriangle *facets = nullptr;
    code = ProTessellationFacetsGet(tessellation, &facets);
    if (code != PRO_TK_NO_ERROR)
        return fail(context, surface_id, "facets_get", "cannot read tessellation facets", code);
    ProArrayGuard facets_guard{(ProArray)facets};
    int facet_count = 0;
    code = ProArraySizeGet((ProArray)facets, &facet_count);
    if (code != PRO_TK_NO_ERROR)
        return fail(context, surface_id, "facets_size", "cannot size tessellation facets", code);
    trace("mesh surface=" + std::to_string(surface_id) +
          " vertices=" + std::to_string(vertex_count) + " facets=" + std::to_string(facet_count) +
          " ms=" + std::to_string(elapsed_ms(phase_start)));

    // Pro3dPnt and ProTriangle are exactly three doubles/ints; the std::array
    // view is borrowed and never mutated or freed through this pointer.
    const StlMeshCheck check = validate_mesh_view(
        reinterpret_cast<const StlPoint *>(vertices), vertex_count,
        reinterpret_cast<const StlTriangle *>(facets), facet_count, surface_id, context.budget);
    if (!check.valid) {
        context.failed_facet_index = check.facet_index;
        if (!check.indices.empty()) {
            context.failed_indices = std::to_string(check.indices[0]) + "," +
                                     std::to_string(check.indices[1]) + "," +
                                     std::to_string(check.indices[2]);
        }
        return fail(context, surface_id, "mesh_check", check.reason, PRO_TK_GENERAL_ERROR);
    }
    // Work on a copy: the SDK arrays stay borrowed, and the winding decided
    // from the SDK vertex normals (scaled by B-rep face orientation) is settled
    // before refinement so every split triangle inherits its parent's outward orientation.
    std::vector<StlPoint> points(reinterpret_cast<const StlPoint *>(vertices),
                                 reinterpret_cast<const StlPoint *>(vertices) + vertex_count);
    std::vector<StlTriangle> faces(reinterpret_cast<const StlTriangle *>(facets),
                                   reinterpret_cast<const StlTriangle *>(facets) + facet_count);
    // BUG-400 (E1): respect B-rep face orientation (PRO_SURF_ORIENT_IN vs OUT).
    double orient_sign = 1.0;
    ProGeomitemdata *surf_data = nullptr;
    if (ProSurfaceDataGet(surface, &surf_data) == PRO_TK_NO_ERROR && surf_data) {
        if (surf_data->data.p_surface_data &&
            surf_data->data.p_surface_data->orient == PRO_SURF_ORIENT_IN) {
            orient_sign = -1.0;
        }
        ProGeomitemdataFree(&surf_data);
    }
    if (surface_normals) {
        for (StlTriangle &face : faces) {
            const StlPoint &a = points[face[0]];
            const StlPoint &b = points[face[1]];
            const StlPoint &c = points[face[2]];
            const std::array<double, 3> normal = safe_normal(a, b, c);
            const double sum[3] = {
                orient_sign * (normals[face[0]][0] + normals[face[1]][0] + normals[face[2]][0]),
                orient_sign * (normals[face[0]][1] + normals[face[1]][1] + normals[face[2]][1]),
                orient_sign * (normals[face[0]][2] + normals[face[1]][2] + normals[face[2]][2])};
            const double length = std::sqrt(sum[0] * sum[0] + sum[1] * sum[1] + sum[2] * sum[2]);
            if (length > 0.0 &&
                (normal[0] * sum[0] + normal[1] * sum[1] + normal[2] * sum[2]) < 0.0) {
                std::swap(face[1], face[2]);
                ++context.normal_flipped_facets;
            }
        }
    }
    const std::uint64_t input_facets = static_cast<std::uint64_t>(faces.size());
    // The vertex budget of this surface was fixed before the visit, in
    // proportion to the surface area. Splitting the budget equally across
    // the surfaces instead starves a model that has one large face and
    // several small ones: the small faces cannot use their share, and the
    // large face is cut off before it reaches the target chord height.
    // The share is matched by surface id, not by visit order, so the two
    // surface traversals cannot disagree about which share belongs to
    // which face.
    RefineSurfaceShare *share = nullptr;
    for (RefineSurfaceShare &candidate : context.refine_shares) {
        if (candidate.surface_id == surface_id && !candidate.matched) {
            candidate.matched = true;
            share = &candidate;
            break;
        }
    }
    if (context.refine_enabled && input_facets >= context.refine_min_facets) {
        const auto params_start = std::chrono::steady_clock::now();
        ProUvParam *params = nullptr;
        const ProError uv_code = ProTessellationParamsGet(tessellation, &params);
        ProArrayGuard params_guard{(ProArray)params};
        int param_count = 0;
        const bool have_uv = uv_code == PRO_TK_NO_ERROR && params &&
                             ProArraySizeGet((ProArray)params, &param_count) == PRO_TK_NO_ERROR &&
                             param_count == vertex_count;
        trace("params surface=" + std::to_string(surface_id) + " code=" +
              std::to_string(static_cast<int>(uv_code)) + " count=" + std::to_string(param_count) +
              " ms=" + std::to_string(elapsed_ms(params_start)));
        if (!have_uv) {
            ++context.refine_skipped_uv;
            ++context.refine_skipped_uv_query;
        } else if (!surface_normals) {
            // The refinement screen needs the SDK vertex normals.
            ++context.refine_skipped_normals;
        } else {
            std::vector<SurfaceUv> uvs(static_cast<std::size_t>(vertex_count));
            for (int index = 0; index < vertex_count; ++index)
                uvs[index] = {params[index][0], params[index][1]};
            std::vector<StlPoint> vertex_normals(static_cast<std::size_t>(vertex_count));
            for (int index = 0; index < vertex_count; ++index)
                for (int axis = 0; axis < 3; ++axis)
                    vertex_normals[static_cast<std::size_t>(index)][axis] = normals[index][axis];
            double mismatch = 0.0;
            // A UV round-trip error is also the placement error of a refined
            // vertex, so it must stay well below the chord height; a gross
            // parameterisation mistake (seam wrap) is far above it and is
            // rejected instead of refined.
            const double roundtrip_tolerance = std::max(1.0e-3, 0.25 * context.refine_target);
            const bool roundtrip_ok =
                surface_uv_roundtrip_ok(surface, points, uvs, roundtrip_tolerance, mismatch);
            context.refine_uv_max_mismatch = std::max(context.refine_uv_max_mismatch, mismatch);
            if (!roundtrip_ok) {
                ++context.refine_skipped_uv;
                ++context.refine_skipped_uv_mismatch;
            } else {
                const std::uint64_t remaining =
                    context.budget.max_facets > context.budget.accumulated_facets
                        ? context.budget.max_facets - context.budget.accumulated_facets
                        : 0;
                RefineStats refine_stats;
                // The budget is drawn from the pool in proportion to the
                // surface area, so it follows the work instead of the
                // surface count. Splitting the budget equally instead
                // starves a model that has one large face and several small
                // ones: the small faces cannot use their share, and the
                // large face is cut off before it reaches the target.
                // The surface draws from the pool round by round, so it can
                // take more when it still has triangles above the target and
                // it returns what it does not spend.
                // The surface draws from the pool round by round, so it can
                // take more when it still has triangles above the target.
                // The surface takes a first slice of its allowance and keeps
                // the rest for the rounds in which it still has triangles
                // above the target. Taking the whole allowance up front
                // would leave nothing to draw later.
                std::uint64_t surface_budget = 0;
                if (share != nullptr)
                    surface_budget = claim_refine_budget(*share, context.refine_vertex_budget,
                                                         first_refine_slice(input_facets));
                refine_surface_mesh(
                    surface, points, vertex_normals, uvs, faces, context.refine_target,
                    std::min(context.refine_max_output_facets, remaining), surface_budget,
                    context.refine_max_rounds, refine_stats, &context.refine_vertex_budget,
                    share != nullptr ? share->allowance : 0,
                    share != nullptr ? &share->drawn : nullptr,
                    share != nullptr ? share->weight : 0.0,
                    // A split puts the new vertex half an edge away from the
                    // two it joins, so the edge that is halved has to stay
                    // above the weld tolerance for the welded mesh to keep
                    // the two apart.
                    context.weld_tolerance * 8.0);
                // Whatever the surface did not spend goes back to the pool, so
                // the surfaces visited after it can still reach the target.
                context.refine_vertex_budget += surface_budget;
                if (share != nullptr) {
                    share->spent = refine_stats.created_vertices;
                    share->refined = true;
                    trace("share surface=" + std::to_string(surface_id) +
                          " allowance=" + std::to_string(share->allowance) + " drawn=" +
                          std::to_string(share->drawn) + " spent=" + std::to_string(share->spent) +
                          " local_left=" + std::to_string(surface_budget) +
                          " pool=" + std::to_string(context.refine_vertex_budget) +
                          " stop=" + describe_refine_stop(refine_stats) +
                          " candidates=" + std::to_string(refine_stats.remaining_candidates));
                }
                // The stop reason of the worst surface decides whether the
                // model reached the target chord height.
                context.refine_remaining_candidates += refine_stats.remaining_candidates;
                const std::string reason = describe_refine_stop(refine_stats);
                if (!reason.empty() && (context.refine_stop_reason.empty() || reason == "budget" ||
                                        context.refine_stop_reason == "converged"))
                    context.refine_stop_reason = reason;
                ++context.refined_surfaces;
                context.refine_input_facets += refine_stats.input_facets;
                context.refine_output_facets += refine_stats.output_facets;
                context.refine_created_vertices += refine_stats.created_vertices;
                context.refine_pinned_triangles += refine_stats.pinned_triangles;
                context.refine_rejected_edges += refine_stats.rejected_edges;
                context.refine_zero_area_facets += refine_stats.zero_area_facets;
                context.refine_max_level = std::max(context.refine_max_level, refine_stats.levels);
                context.refine_max_estimated_sag =
                    std::max(context.refine_max_estimated_sag, refine_stats.max_estimated_sag);
                if (refine_stats.limited)
                    ++context.refine_limited_surfaces;
                if (refine_stats.output_facets > refine_stats.input_facets)
                    context.budget.accumulated_facets +=
                        refine_stats.output_facets - refine_stats.input_facets;
                trace("refine_done surface=" + std::to_string(surface_id) +
                      " levels=" + std::to_string(refine_stats.levels) +
                      " facets=" + std::to_string(refine_stats.output_facets) +
                      " sag=" + std::to_string(refine_stats.max_estimated_sag) +
                      " limited=" + (refine_stats.limited ? "1" : "0") +
                      " ms=" + std::to_string(elapsed_ms(phase_start)));
            }
        }
    }
    // Sample the deviation per surface with a surface-relative stride, so a
    // surface visited late is not starved by the global sample cap.
    context.deviation_seen = 0;
    context.deviation_stride =
        std::max<std::uint64_t>(1, static_cast<std::uint64_t>(faces.size()) / 200);
    for (const StlTriangle &facet : faces) {
        const StlPoint &a = points[facet[0]];
        const StlPoint &b = points[facet[1]];
        const StlPoint &c = points[facet[2]];
        const std::array<double, 3> normal = safe_normal(a, b, c);
        const double cross[3] = {b[1] * c[2] - b[2] * c[1], b[2] * c[0] - b[0] * c[2],
                                 b[0] * c[1] - b[1] * c[0]};
        context.signed_volume += (a[0] * cross[0] + a[1] * cross[1] + a[2] * cross[2]) / 6.0;
        const int ids[3] = {weld_vertex(context, a), weld_vertex(context, b),
                            weld_vertex(context, c)};
        for (int pair = 0; pair < 3; ++pair) {
            const int first = ids[pair];
            const int second = ids[(pair + 1) % 3];
            BoundaryEdge &edge = context.edges[edge_key(first, second)];
            if (edge.count == 0) {
                edge.first = first;
                edge.second = second;
                edge.normal = normal;
            }
            ++edge.count;
        }
        // Diagnostic sampling for the chord-deviation check: triangle centroid
        // and edge midpoints are interior/off-surface points, unlike vertices
        // which lie exactly on the native surface.
        if (context.deviation_enabled) {
            const std::uint64_t seen = context.deviation_seen++;
            if (seen % context.deviation_stride == 0) {
                const std::array<double, 3> centroid = {(a[0] + b[0] + c[0]) / 3.0,
                                                        (a[1] + b[1] + c[1]) / 3.0,
                                                        (a[2] + b[2] + c[2]) / 3.0};
                for (const std::array<double, 3> &point :
                     {centroid,
                      std::array<double, 3>{(a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0,
                                            (a[2] + b[2]) / 2.0},
                      std::array<double, 3>{(b[0] + c[0]) / 2.0, (b[1] + c[1]) / 2.0,
                                            (b[2] + c[2]) / 2.0},
                      std::array<double, 3>{(c[0] + a[0]) / 2.0, (c[1] + a[1]) / 2.0,
                                            (c[2] + a[2]) / 2.0}}) {
                    if (context.deviation_samples.size() >= context.deviation_limit)
                        break;
                    context.deviation_samples.push_back({surface, surface_id, point, false});
                }
                // One vertex per sampled facet, as a projection self-check.
                if (context.deviation_samples.size() < context.deviation_limit)
                    context.deviation_samples.push_back({surface, surface_id, a, true});
            }
        }
        if (!write_facet(*context.out, normal, a, b, c))
            return fail(context, surface_id, "write", "STL write failed", PRO_TK_GENERAL_ERROR);
    }
    context.surface_facets.push_back({surface_id, static_cast<std::uint64_t>(faces.size())});
    trace("write surface=" + std::to_string(surface_id) + " facets=" +
          std::to_string(faces.size()) + " ms=" + std::to_string(elapsed_ms(phase_start)));
    ++context.surface_count;
    return PRO_TK_NO_ERROR;
}

// Splits the boundary graph into simple cycles by walking the edges. A walk
// that returns to a vertex of its own path closes a cycle; a walk that
// reaches a vertex it has already used is split there. The walk handles a
// branched component (a T-junction) where a depth-first search does not:
// every branch gets its own fan and therefore its own centroid, so no
// centroid edge becomes non-manifold. A component that does not close is
// returned as a path and closed by a fan over its own vertices.
// Closes boundary edges left by independently tessellated surfaces. Each
// boundary component receives a centroid fan whose triangles traverse the
// original boundary edge in the opposite direction, so the edge becomes
// manifold. The filled area is tiny (small end-face holes); the added
// triangles and inverted-normal count are reported, never hidden.
inline ProError stitch_boundaries(Context &context) {
    std::vector<BoundaryEdge> boundary;
    for (const auto &entry : context.edges)
        if (entry.second.count == 1)
            boundary.push_back(entry.second);
    if (boundary.empty())
        return PRO_TK_NO_ERROR;
    std::unordered_map<int, std::vector<std::size_t>> adjacency;
    for (std::size_t index = 0; index < boundary.size(); ++index) {
        adjacency[boundary[index].first].push_back(index);
        adjacency[boundary[index].second].push_back(index);
    }
    std::vector<bool> visited_edge(boundary.size(), false);
    // Decompose the boundary graph into simple cycles. Branched components
    // (T-junctions) are split so each fan has its own centroid; a single
    // component-wide centroid would make some centroid edges non-manifold.
    std::function<bool(int, int, std::vector<int> &, std::vector<std::size_t> &)> find_cycle;
    find_cycle = [&](int start, int current, std::vector<int> &vertices,
                     std::vector<std::size_t> &edges) -> bool {
        for (std::size_t edge_index : adjacency[current]) {
            if (visited_edge[edge_index])
                continue;
            if (!edges.empty() && edge_index == edges.back())
                continue;
            const int other = boundary[edge_index].first == current ? boundary[edge_index].second
                                                                    : boundary[edge_index].first;
            if (other == start && edges.size() >= 2) {
                edges.push_back(edge_index);
                return true;
            }
            if (std::find(vertices.begin(), vertices.end(), other) != vertices.end())
                continue;
            vertices.push_back(other);
            edges.push_back(edge_index);
            if (find_cycle(start, other, vertices, edges))
                return true;
            edges.pop_back();
            vertices.pop_back();
        }
        return false;
    };
    for (std::size_t start_edge = 0; start_edge < boundary.size(); ++start_edge) {
        if (visited_edge[start_edge])
            continue;
        std::vector<int> cycle_vertices{boundary[start_edge].first, boundary[start_edge].second};
        std::vector<std::size_t> cycle_edges{start_edge};
        if (!find_cycle(boundary[start_edge].first, boundary[start_edge].second, cycle_vertices,
                        cycle_edges)) {
            const auto &stuck_pt = context.welded_points[boundary[start_edge].first];
            char err_buf[384];
            std::snprintf(
                err_buf, sizeof(err_buf),
                "stitch: cannot form a boundary cycle (open_boundary_edges=%zu, "
                "anchor_mm=[%.3f, %.3f, %.3f]; solid likely contains degenerate or "
                "self-overlapping surfaces - inspect recent large-radius rounds or boolean cuts)",
                boundary.size(), stuck_pt[0], stuck_pt[1], stuck_pt[2]);
            context.error = err_buf;
            return PRO_TK_GENERAL_ERROR;
        }
        for (std::size_t edge_index : cycle_edges)
            visited_edge[edge_index] = true;
        std::array<double, 3> centroid = {0.0, 0.0, 0.0};
        for (int vertex : cycle_vertices)
            for (int axis = 0; axis < 3; ++axis)
                centroid[axis] += context.welded_points[vertex][axis];
        for (int axis = 0; axis < 3; ++axis)
            centroid[axis] /= static_cast<double>(cycle_vertices.size());
        // BUG-400 (E2): refuse to fan-cap macroscopic open loops (e.g. bore rims).
        // Compute loop perimeter and Newell fan area to estimate hydraulic width.
        double perimeter = 0.0;
        std::array<double, 3> area_vec = {0.0, 0.0, 0.0};
        for (std::size_t edge_index : cycle_edges) {
            const BoundaryEdge &edge = boundary[edge_index];
            const std::array<double, 3> &p0 = context.welded_points[edge.first];
            const std::array<double, 3> &p1 = context.welded_points[edge.second];
            const double dx = p1[0] - p0[0], dy = p1[1] - p0[1], dz = p1[2] - p0[2];
            perimeter += std::sqrt(dx * dx + dy * dy + dz * dz);
            const double a0 = p0[0] - centroid[0], a1 = p0[1] - centroid[1],
                         a2 = p0[2] - centroid[2];
            const double b0 = p1[0] - centroid[0], b1 = p1[1] - centroid[1],
                         b2 = p1[2] - centroid[2];
            area_vec[0] += 0.5 * (a1 * b2 - a2 * b1);
            area_vec[1] += 0.5 * (a2 * b0 - a0 * b2);
            area_vec[2] += 0.5 * (a0 * b1 - a1 * b0);
        }
        const double fan_area = std::sqrt(area_vec[0] * area_vec[0] + area_vec[1] * area_vec[1] +
                                          area_vec[2] * area_vec[2]);
        const double eff_width = (perimeter > 0.0) ? (2.0 * fan_area / perimeter) : 0.0;
        const double max_seam_width =
            std::max(4.0 * context.chord_height_native, 4.0 * context.weld_tolerance);
        if (eff_width > max_seam_width) {
            char err_buf[384];
            std::snprintf(
                err_buf, sizeof(err_buf),
                "stitch: refusing to cap macroscopic boundary loop (open_boundary_edges=%zu, "
                "cycle_edges=%zu, eff_width=%.4f, max_seam=%.4f, anchor_mm=[%.3f, %.3f, %.3f])",
                boundary.size(), cycle_edges.size(), eff_width, max_seam_width, centroid[0],
                centroid[1], centroid[2]);
            context.failed_stage = "stitch";
            context.failed_code = PRO_TK_GENERAL_ERROR;
            context.error = err_buf;
            return PRO_TK_GENERAL_ERROR;
        }
        // Keep each fan vertex distinct under the same welding tolerance used
        // by analysis tools; two coincident centroids would create a
        // non-manifold edge after welding.
        for (int attempt = 0; attempt < 16 && weld_collision(context, centroid); ++attempt)
            centroid[0] += context.weld_tolerance * 2.0;
        context.stitch_centers.push_back(centroid);
        for (std::size_t edge_index : cycle_edges) {
            const BoundaryEdge &edge = boundary[edge_index];
            const std::array<double, 3> &first = context.welded_points[edge.first];
            const std::array<double, 3> &second = context.welded_points[edge.second];
            // The owning facet traverses first -> second. A closing facet must
            // traverse the shared edge in the opposite direction, otherwise the
            // two facets have conflicting orientations.
            const std::array<double, 3> normal = safe_normal(second, first, centroid);
            const double alignment = normal[0] * edge.normal[0] + normal[1] * edge.normal[1] +
                                     normal[2] * edge.normal[2];
            if (alignment < 0.0)
                ++context.inverted_stitch_facets;
            if (!write_facet(*context.out, normal, second, first, centroid))
                return fail(context, -1, "stitch", "STL stitch write failed", PRO_TK_GENERAL_ERROR);
            context.signed_volume +=
                (second[0] * (first[1] * centroid[2] - first[2] * centroid[1]) +
                 second[1] * (first[2] * centroid[0] - first[0] * centroid[2]) +
                 second[2] * (first[0] * centroid[1] - first[1] * centroid[0])) /
                6.0;
            ++context.stitched_triangles;
        }
    }
    if (context.budget.accumulated_facets + context.stitched_triangles >
        context.budget.max_facets) {
        context.error = "stitch: facet budget exceeded";
        return PRO_TK_GENERAL_ERROR;
    }
    context.budget.accumulated_facets += context.stitched_triangles;
    return PRO_TK_NO_ERROR;
}

// Makes the winding of a welded closed mesh globally consistent and outward.
// Shared edges carry a direction per adjacent face; a BFS propagates a flip
// flag across the face graph. The rewritten file is then checked for a positive
// signed volume. Conflicts are reported instead of hidden.
// Reads three whitespace-separated coordinates from a line of the staged
// ASCII STL. std::from_chars parses them without a locale and without the
// overhead of a string stream, which matters when a whole model is read
// back for the winding repair.
inline bool read_coordinates(const char *text, const char *end, std::array<double, 3> &values) {
    for (int axis = 0; axis < 3; ++axis) {
        while (text < end && (*text == ' ' || *text == '\t'))
            ++text;
        double value = 0.0;
        const std::from_chars_result result = std::from_chars(text, end, value);
        if (result.ec != std::errc())
            return false;
        values[axis] = value;
        text = result.ptr;
    }
    return true;
}

inline bool fix_staged_winding(const std::filesystem::path &file, double tolerance,
                               std::string &error, std::uint64_t &flipped_faces,
                               std::uint64_t &conflicts, double &volume, bool &global_flipped,
                               bool trust_brep_normals = false) {
    std::ifstream input(file, std::ios::binary);
    if (!input) {
        error = "cannot reopen the staged STL for winding repair";
        return false;
    }
    Context weld;
    weld.weld_tolerance = tolerance;
    std::vector<StlTriangle> faces;
    // Raw corner coordinates are kept so the repair never snaps geometry: the
    // welded ids serve only for adjacency, and writing back snapped points was
    // observed to collapse sliver triangles into zero-area facets.
    std::vector<std::array<std::array<double, 3>, 3>> coordinates;
    std::vector<std::array<double, 3>> normals;
    std::string line;
    while (std::getline(input, line)) {
        if (line.rfind("facet normal", 0) != 0)
            continue;
        // The coordinates are parsed without a string stream: a large model
        // has hundreds of thousands of facets, and the stream formatting
        // dominates the repair of a file this size.
        const char *cursor = line.c_str() + 12;
        const char *end = line.c_str() + line.size();
        std::array<double, 3> normal = {0.0, 0.0, 0.0};
        if (!read_coordinates(cursor, end, normal)) {
            error = "non-numeric facet normal while repairing winding";
            return false;
        }
        std::array<double, 3> vertices[3];
        int count = 0;
        while (std::getline(input, line)) {
            // The staged file indents "vertex" lines and "endfacet", so match
            // on the first token instead of the raw prefix.
            const char *text = line.c_str();
            while (*text == ' ' || *text == '\t')
                ++text;
            if (std::strncmp(text, "endfacet", 8) == 0)
                break;
            if (std::strncmp(text, "vertex", 6) != 0)
                continue;
            if (count >= 3) {
                error = "extra vertex while repairing winding";
                return false;
            }
            if (!read_coordinates(text + 6, text + line.size(), vertices[count])) {
                error = "non-numeric vertex while repairing winding";
                return false;
            }
            ++count;
        }
        if (count != 3) {
            error = "malformed facet while repairing winding";
            return false;
        }
        faces.push_back({weld_vertex(weld, vertices[0]), weld_vertex(weld, vertices[1]),
                         weld_vertex(weld, vertices[2])});
        coordinates.push_back({vertices[0], vertices[1], vertices[2]});
        normals.push_back(normal);
    }
    input.close();
    if (faces.empty()) {
        error = "no facets while repairing winding";
        return false;
    }
    // Edge -> (face, direction). Direction +1 means low index -> high index.
    std::unordered_map<std::uint64_t, std::vector<std::pair<int, int>>> uses;
    for (int face = 0; face < static_cast<int>(faces.size()); ++face) {
        for (int pair = 0; pair < 3; ++pair) {
            const int first = faces[face][pair];
            const int second = faces[face][(pair + 1) % 3];
            uses[edge_key(first, second)].push_back({face, first < second ? 1 : -1});
        }
    }
    std::vector<int> flip(faces.size(), -1);
    conflicts = 0;
    std::queue<int> pending;
    for (int start = 0; start < static_cast<int>(faces.size()); ++start) {
        if (flip[start] != -1)
            continue;
        flip[start] = 0;
        pending.push(start);
        std::vector<int> component;
        std::uint64_t votes_keep = 0;
        std::uint64_t votes_flip = 0;
        while (!pending.empty()) {
            const int face = pending.front();
            pending.pop();
            component.push_back(face);
            if (flip[face] == 0)
                ++votes_keep;
            else
                ++votes_flip;
            for (int pair = 0; pair < 3; ++pair) {
                const int first = faces[face][pair];
                const int second = faces[face][(pair + 1) % 3];
                const auto found = uses.find(edge_key(first, second));
                if (found == uses.end() || found->second.size() != 2)
                    continue;
                const auto &entries = found->second;
                const int other = entries[0].first == face ? entries[1].first : entries[0].first;
                const int direction =
                    entries[0].first == face ? entries[0].second : entries[1].second;
                const int other_direction =
                    entries[0].first == face ? entries[1].second : entries[0].second;
                const int required = flip[face] ^ (direction == other_direction ? 1 : 0);
                if (flip[other] == -1) {
                    flip[other] = required;
                    pending.push(other);
                } else if (flip[other] != required) {
                    ++conflicts;
                }
            }
        }
        // BUG-400 (E3): when every surface was oriented from B-rep data,
        // align each connected component with its majority orientation rather
        // than an arbitrary BFS seed (preserving internal cavity normals).
        if (trust_brep_normals && votes_flip > votes_keep) {
            for (int face : component)
                flip[face] ^= 1;
        }
    }
    flipped_faces = 0;
    volume = 0.0;
    for (std::size_t index = 0; index < faces.size(); ++index) {
        if (flip[index] == 1) {
            std::swap(faces[index][1], faces[index][2]);
            std::swap(coordinates[index][1], coordinates[index][2]);
            for (double &value : normals[index])
                value = -value;
            ++flipped_faces;
        }
        const auto &a = coordinates[index][0];
        const auto &b = coordinates[index][1];
        const auto &c = coordinates[index][2];
        volume += (a[0] * (b[1] * c[2] - b[2] * c[1]) + a[1] * (b[2] * c[0] - b[0] * c[2]) +
                   a[2] * (b[0] * c[1] - b[1] * c[0])) /
                  6.0;
    }
    global_flipped = (!trust_brep_normals && volume < 0.0);
    if (global_flipped) {
        volume = -volume;
        for (std::size_t index = 0; index < faces.size(); ++index) {
            std::swap(faces[index][1], faces[index][2]);
            std::swap(coordinates[index][1], coordinates[index][2]);
            for (double &value : normals[index])
                value = -value;
        }
        // A global flip reverses the BFS set as well, so report the net change.
        flipped_faces = faces.size() - flipped_faces;
    }
    const std::filesystem::path temporary = file.string() + ".winding";
    std::ofstream output(temporary, std::ios::binary);
    if (!output) {
        error = "cannot open the winding-repaired STL";
        return false;
    }
    output.precision(12);
    output << "solid creo_native\n";
    for (std::size_t index = 0; index < faces.size(); ++index) {
        const auto &a = coordinates[index][0];
        const auto &b = coordinates[index][1];
        const auto &c = coordinates[index][2];
        if (!write_facet(output, normals[index], a, b, c)) {
            error = "writing the winding-repaired STL failed";
            return false;
        }
    }
    output << "endsolid creo_native\n";
    output.flush();
    output.close();
    if (!output) {
        error = "closing the winding-repaired STL failed";
        return false;
    }
    std::error_code rename_error;
    std::filesystem::rename(temporary, file, rename_error);
    if (rename_error) {
        error = "cannot replace the staged STL with the winding-repaired file: " +
                rename_error.message();
        return false;
    }
    return true;
}

// Reverses every facet of a staged ASCII STL (normal and vertex order). Used
// only when the whole mesh's signed volume is negative, i.e. the SDK surface
// orientation yielded inward-facing triangles.
inline bool reverse_staged_stl(const std::filesystem::path &file, std::string &error) {
    std::ifstream input(file, std::ios::binary);
    if (!input) {
        error = "cannot reopen the staged STL for normal reversal";
        return false;
    }
    const std::filesystem::path temporary = file.string() + ".reversed";
    std::ofstream output(temporary, std::ios::binary);
    if (!output) {
        error = "cannot open the reversed STL file";
        return false;
    }
    output.precision(12);
    std::string line;
    std::vector<std::string> block;
    bool in_facet = false;
    while (std::getline(input, line)) {
        if (!in_facet) {
            if (line.rfind("facet normal", 0) == 0) {
                std::istringstream stream(line);
                std::string keyword;
                double x = 0.0, y = 0.0, z = 0.0;
                stream >> keyword >> x >> y >> z;
                output << "facet normal " << -x << ' ' << -y << ' ' << -z << '\n';
                in_facet = true;
            } else {
                output << line << '\n';
            }
            continue;
        }
        block.push_back(line);
        if (line != "endfacet")
            continue;
        std::vector<std::size_t> vertices;
        for (std::size_t index = 0; index < block.size(); ++index)
            if (block[index].rfind("vertex", 0) == 0)
                vertices.push_back(index);
        if (vertices.size() != 3) {
            error = "malformed facet while reversing the STL";
            return false;
        }
        std::swap(block[vertices[1]], block[vertices[2]]);
        for (const std::string &entry : block)
            output << entry << '\n';
        block.clear();
        in_facet = false;
    }
    output.flush();
    output.close();
    input.close();
    if (!output) {
        error = "writing the reversed STL failed";
        return false;
    }
    std::error_code rename_error;
    std::filesystem::rename(temporary, file, rename_error);
    if (rename_error) {
        error = "cannot replace the staged STL with the reversed one: " + rename_error.message();
        return false;
    }
    return true;
}

} // namespace stl_surface_detail

// Per-surface export candidate (BUG-130 Task 4). Only active solid bodies are
// visited; each surface owns its input/tessellation/array handles and releases
// them exactly once. Facets are streamed immediately, so the worker never owns
// a copy of the whole mesh. Nothing is published unless the whole file passes
// validation.
inline StlPerSurfaceReport write_stl_per_surface(ProMdl model,
                                                 const std::filesystem::path &destination,
                                                 const std::filesystem::path &staging_directory,
                                                 const std::wstring &staging_name,
                                                 const StlExportOptions &options,
                                                 double length_scale_to_mm,
                                                 const StlOutputLimits &limits = {}) {
    using namespace stl_export_detail;
    using namespace stl_surface_detail;
    StlPerSurfaceReport report;
    report.requested_chord_height_mm = options.chord_height_mm;
    report.requested_angle_control = options.angle_control;
    report.length_scale_to_mm = length_scale_to_mm;
    if (!std::isfinite(length_scale_to_mm) || length_scale_to_mm <= 0.0) {
        report.error = "the model length unit scale is unknown; refusing to guess STL quality";
        return report;
    }
    if (!std::isfinite(options.chord_height_mm) || options.chord_height_mm <= 0.0) {
        report.error = "chord_height_mm must be a finite positive number";
        return report;
    }
    if (!std::isfinite(options.angle_control) || options.angle_control < 0.0 ||
        options.angle_control > 1.0) {
        report.error = "angle_control must be finite and within 0.0..1.0";
        return report;
    }
    report.passed_chord_height_native = options.chord_height_mm / length_scale_to_mm;
    report.passed_angle_control = options.angle_control;
    std::error_code directory_error;
    std::filesystem::create_directories(staging_directory, directory_error);
    if (directory_error) {
        report.error = "cannot create the STL staging directory: " + directory_error.message();
        return report;
    }
    const std::filesystem::path staging_file = staging_directory / staging_name;
    std::ofstream out(staging_file, std::ios::binary);
    if (!out) {
        report.error = "cannot open the staged STL file";
        return report;
    }
    out << "solid creo_native\n";
    if (!out) {
        report.error = "cannot write the staged STL header";
        return report;
    }
    Context context;
    context.out = &out;
    context.chord_height_native = report.passed_chord_height_native;
    context.angle_control = report.passed_angle_control;
    context.budget.max_facets = limits.max_facets;
    const char *deviation_probe = std::getenv("MECHDOG_STL_DEVIATION");
    context.deviation_enabled = deviation_probe && *deviation_probe == '1';
    report.deviation_requested = context.deviation_enabled;
    // Refinement is on by default: the SDK tessellation is left coarse on the
    // largest faces, so the requested chord height is checked and restored
    // here. MECHDOG_STL_REFINE=0 keeps the unrefined mesh for comparison.
    const char *refine_probe = std::getenv("MECHDOG_STL_REFINE");
    context.refine_enabled =
        options.refine_capped_surfaces && !(refine_probe && *refine_probe == '0');
    context.refine_target = context.chord_height_native;
    context.refine_min_facets = options.refine_min_facets;
    context.refine_max_output_facets = options.refine_max_output_facets;
    context.refine_vertex_budget = options.refine_max_new_vertices;
    context.refine_max_rounds = options.refine_max_rounds;
    report.refine_enabled = context.refine_enabled;
    report.refine_target_native = context.refine_target;

    options.stage("stl_collect_surfaces");
    ProSolidBody *bodies = nullptr;
    ProError code = ProSolidBodiesCollect((ProSolid)model, &bodies);
    if (code != PRO_TK_NO_ERROR || !bodies) {
        report.error = "cannot collect the solid bodies (code " + std::to_string(code) + ")";
        return report;
    }
    ProArrayGuard bodies_guard{(ProArray)bodies};
    int body_count = 0;
    code = ProArraySizeGet((ProArray)bodies, &body_count);
    if (code != PRO_TK_NO_ERROR) {
        report.error = "cannot size the solid body array (code " + std::to_string(code) + ")";
        return report;
    }
    int active_bodies = 0;
    // Collect the surfaces first, with their areas, so the refinement vertex
    // budget can be shared in proportion to the work each surface needs.
    // Splitting it equally instead starves a model that has one large face
    // and several small ones: the small faces cannot use their share, and
    // the large face is cut off before it reaches the target chord height.
    std::vector<RefineSurfaceShare> shares;
    for (int index = 0; context.refine_enabled && index < body_count; ++index) {
        ProSolidBodyState state;
        code = ProSolidBodyStateGet(&bodies[index], &state);
        if (code != PRO_TK_NO_ERROR) {
            report.error = "cannot read a solid body state (code " + std::to_string(code) + ")";
            return report;
        }
        if (state != PRO_BODY_STATE_ACTIVE)
            continue;
        code = ProSolidBodySurfaceVisit(&bodies[index], surface_share_callback, &shares);
        if (code != PRO_TK_NO_ERROR) {
            report.error = "cannot measure the surfaces (code " + std::to_string(code) + ")";
            return report;
        }
    }
    allocate_refine_budget(shares, context.refine_vertex_budget);
    context.refine_shares = std::move(shares);
    options.stage("stl_tessellate_and_write");
    for (int index = 0; index < body_count; ++index) {
        ProSolidBodyState state;
        code = ProSolidBodyStateGet(&bodies[index], &state);
        if (code != PRO_TK_NO_ERROR) {
            report.error = "cannot read a solid body state (code " + std::to_string(code) + ")";
            return report;
        }
        if (state != PRO_BODY_STATE_ACTIVE)
            continue;
        ++active_bodies;
        code = ProSolidBodySurfaceVisit(&bodies[index], surface_callback, &context);
        if (code != PRO_TK_NO_ERROR || !context.error.empty()) {
            report.error = context.error.empty()
                               ? "surface visit failed (code " + std::to_string(code) + ")"
                               : context.error;
            report.failed_surface_id = context.failed_surface_id;
            report.failed_facet_index = context.failed_facet_index;
            report.failed_indices = context.failed_indices;
            report.failed_stage = context.failed_stage;
            report.failed_code = context.failed_code;
            return report;
        }
    }
    if (active_bodies == 0) {
        report.error = "the model has no active solid bodies";
        return report;
    }
    if (context.deviation_enabled && !context.deviation_samples.empty()) {
        double total = 0.0;
        std::uint64_t counted = 0;
        std::vector<double> distances;
        distances.reserve(context.deviation_samples.size());
        for (const DeviationSample &sample : context.deviation_samples) {
            ProUvParam uv = {0.0, 0.0};
            ProVector point = {sample.point[0], sample.point[1], sample.point[2]};
            ProVector closest = {0.0, 0.0, 0.0};
            ProVector deriv1[2] = {};
            ProVector deriv2[3] = {};
            ProVector normal = {0.0, 0.0, 0.0};
            if (ProSurfaceParamEval((ProSolid)model, sample.surface, point, uv) !=
                    PRO_TK_NO_ERROR ||
                ProSurfaceXyzdataEval(sample.surface, uv, closest, deriv1, deriv2, normal) !=
                    PRO_TK_NO_ERROR) {
                ++report.deviation_failed;
                continue;
            }
            const double dx = sample.point[0] - closest[0];
            const double dy = sample.point[1] - closest[1];
            const double dz = sample.point[2] - closest[2];
            const double distance = std::sqrt(dx * dx + dy * dy + dz * dz) * length_scale_to_mm;
            if (!std::isfinite(distance)) {
                ++report.deviation_failed;
                continue;
            }
            if (sample.vertex) {
                ++report.deviation_vertex_samples;
                report.deviation_vertex_max_mm = std::max(report.deviation_vertex_max_mm, distance);
                continue;
            }
            if (distances.empty() || distance > report.deviation_max_mm) {
                report.deviation_max_mm = distance;
                report.deviation_worst_surface_id = sample.surface_id;
                report.deviation_worst_point = sample.point;
            }
            distances.push_back(distance);
            total += distance;
            ++counted;
        }
        report.deviation_samples = counted;
        report.deviation_mean_mm = counted ? total / static_cast<double>(counted) : 0.0;
        if (!distances.empty()) {
            std::sort(distances.begin(), distances.end());
            const std::size_t index =
                static_cast<std::size_t>(0.99 * static_cast<double>(distances.size() - 1));
            report.deviation_p99_mm = distances[index];
        }
    }
    if (options.stitch_seams) {
        options.stage("stl_stitch_mesh");
        code = stitch_boundaries(context);
        if (code != PRO_TK_NO_ERROR) {
            report.error = context.error;
            report.failed_stage = context.failed_stage;
            report.failed_code = context.failed_code;
            return report;
        }
    }
    out << "endsolid creo_native\n";
    out.flush();
    if (!out) {
        report.error = "STL write/flush failed";
        return report;
    }
    out.close();
    if (!out) {
        report.error = "STL close failed";
        return report;
    }
    report.staging_file_written = std::filesystem::is_regular_file(staging_file);
    report.surface_count = context.surface_count;
    report.facet_count = context.budget.accumulated_facets;
    report.zero_area_facets = context.budget.zero_area_facets;
    report.normal_surfaces = context.normal_surfaces;
    report.normal_flipped_facets = context.normal_flipped_facets;
    report.stitched_triangles = context.stitched_triangles;
    report.inverted_stitch_facets = context.inverted_stitch_facets;
    report.surface_facets = context.surface_facets;
    for (const RefineSurfaceShare &share : context.refine_shares) {
        if (!share.refined)
            continue;
        report.refine_shares.push_back({static_cast<double>(share.surface_id), share.weight,
                                        static_cast<double>(share.spent),
                                        static_cast<double>(share.drawn)});
    }
    report.refined_surfaces = context.refined_surfaces;
    report.refine_input_facets = context.refine_input_facets;
    report.refine_output_facets = context.refine_output_facets;
    report.refine_created_vertices = context.refine_created_vertices;
    report.refine_pinned_triangles = context.refine_pinned_triangles;
    report.refine_rejected_edges = context.refine_rejected_edges;
    report.refine_skipped_uv = context.refine_skipped_uv;
    report.refine_skipped_uv_query = context.refine_skipped_uv_query;
    report.refine_skipped_uv_mismatch = context.refine_skipped_uv_mismatch;
    report.refine_skipped_normals = context.refine_skipped_normals;
    report.refine_uv_max_mismatch = context.refine_uv_max_mismatch;
    report.refine_max_estimated_sag = context.refine_max_estimated_sag;
    report.refine_limited_surfaces = context.refine_limited_surfaces;
    report.refine_zero_area_facets = context.refine_zero_area_facets;
    report.refine_max_level = context.refine_max_level;
    report.refine_remaining_candidates = context.refine_remaining_candidates;
    report.refine_stop_reason = context.refine_stop_reason;
    std::string winding_error;
    double fixed_volume = 0.0;
    bool global_flipped = false;
    // Adjacency for winding repair must match the coordinates actually written.
    // The 0.001 mm stitching tolerance is used only to find holes; reusing it
    // here merges genuinely distinct vertices (observed at 5e-4 mm apart) and
    // hides winding conflicts that external tools still see.
    //
    // The tolerance still has to be larger than the resolution the file
    // itself carries, otherwise two facets that share a vertex are read back
    // as two different points and the adjacency breaks apart. The file
    // keeps fifteen significant digits, which is about 1e-10 mm at the size
    // of this model, so this tolerance has a decade of room above it and
    // stays far below the 5e-4 mm separation that has to survive.
    constexpr double winding_weld_tolerance = 1.0e-9;
    const bool trust_brep_normals =
        (context.surface_count > 0 && context.normal_surfaces == context.surface_count);
    options.stage("stl_repair_winding");
    if (!fix_staged_winding(staging_file, winding_weld_tolerance, winding_error,
                            report.winding_flipped_facets, report.winding_conflicts, fixed_volume,
                            global_flipped, trust_brep_normals)) {
        report.error = winding_error;
        return report;
    }
    report.signed_volume_mm3 = fixed_volume;
    report.global_flipped = global_flipped;
    options.stage("stl_validate_mesh");
    try {
        report.file = validate_ascii_stl(staging_file, limits);
        if (limits.volume_check && !limits.volume_check->accepts(report.file.signed_volume)) {
            if (limits.volume_check->kernel <= 0) {
                report.error = "STL kernel volume unavailable; cannot verify mesh";
                return report;
            }
            report.error = "STL volume consistency failed before publication: mesh=" +
                           std::to_string(report.file.signed_volume) +
                           ", kernel=" + std::to_string(limits.volume_check->kernel) +
                           " (model units cubed)";
            return report;
        }
    } catch (const StlFileError &error) {
        report.file_error = error.what();
        return report;
    }
    std::error_code output_error;
    std::filesystem::create_directories(destination.parent_path(), output_error);
    if (output_error) {
        report.error = "cannot create the STL output directory: " + output_error.message();
        return report;
    }
    options.stage("stl_publish_verified_mesh");
    const std::string publish_error = publish(staging_file, destination);
    if (!publish_error.empty()) {
        report.error = publish_error;
        return report;
    }
    report.published = true;
    report.success = true;
    return report;
}
