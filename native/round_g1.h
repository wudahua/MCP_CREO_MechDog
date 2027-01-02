#pragma once
#include "round_per_edge.h"

// BUG-422: use outward normals, never the absolute cosine used by edge filters.
enum class RoundEdgeClass {
    Smooth,
    Sharp,
    Unknown
};

constexpr RoundEdgeClass classify_round_edge(double a, double b, double c) {
    constexpr double parallel = 0.9998476951563913; // cos(1 degree)
    if (a >= parallel && b >= parallel && c >= parallel)
        return RoundEdgeClass::Smooth;
    // Restrict chain deduplication to confirmed right-angle rims.
    constexpr double perpendicular = 1e-6;
    if (a >= -perpendicular && a <= perpendicular && b >= -perpendicular && b <= perpendicular &&
        c >= -perpendicular && c <= perpendicular)
        return RoundEdgeClass::Sharp;
    return RoundEdgeClass::Unknown;
}

static_assert(classify_round_edge(1, 0.9999, 1) == RoundEdgeClass::Smooth);
static_assert(classify_round_edge(1, 0.999, 1) == RoundEdgeClass::Unknown);
static_assert(classify_round_edge(-1, -1, -1) == RoundEdgeClass::Unknown);
static_assert(classify_round_edge(0, 0, 0) == RoundEdgeClass::Sharp);

inline RoundEdgeClass sample_round_edge(int id) {
    double dots[3];
    for (int i = 0; i < 3; ++i) {
        const auto sample = eval_edge_dihedral_info(id, 0.25 * (i + 1));
        if (!sample.valid)
            return RoundEdgeClass::Unknown;
        dots[i] = sample.normal_dot;
    }
    return classify_round_edge(dots[0], dots[1], dots[2]);
}

inline J prefilter_round_g1(J &refs, bool chain, double scale_mm) {
    J seams = J::array(), redundant = J::array(), kept = J::array();
    std::map<int, EdgeEndpointGeom> candidates;
    std::set<int> smooth;
    for (const auto &ref : refs) {
        int id;
        if (!edge_ref_id(ref, id))
            continue;
        const auto kind = sample_round_edge(id);
        if (kind == RoundEdgeClass::Smooth)
            smooth.insert(id);
        else if (chain && kind == RoundEdgeClass::Sharp)
            candidates[id] = {};
    }
    // Collapse only selected line/arc rims on a common face, with strict endpoint
    // and tangent agreement. A sharp junction or missing topology breaks the chain.
    std::map<int, int> owner;
    if (candidates.size() > 1) {
        const auto &state = inspection();
        for (const auto &edge : state.at("edges")) {
            int id = edge.value("id", -1);
            if (candidates.count(id) && (edge.contains("arc") || edge.contains("start")))
                candidates[id] = extract_edge_endpoint_geom(edge, scale_mm);
        }
        for (const auto &ref : refs) {
            int id;
            if (!edge_ref_id(ref, id) || !candidates.count(id) || owner.count(id))
                continue;
            owner[id] = id;
            std::queue<int> todo;
            todo.push(id);
            while (!todo.empty()) {
                const auto &a = candidates.at(todo.front());
                todo.pop();
                for (const auto &[other, b] : candidates) {
                    if (!owner.count(other) && edges_share_adjacent_surface(a, b) &&
                        edges_share_adjacent_surface(candidates.at(id), b) &&
                        edges_are_g1_tangent(a, b, 1e-5, -0.99999999)) {
                        owner[other] = id;
                        todo.push(other);
                    }
                }
            }
        }
    }
    for (const auto &ref : refs) {
        int id = -1;
        edge_ref_id(ref, id);
        if (smooth.count(id))
            seams.push_back(id);
        else if (owner.count(id) && owner.at(id) != id)
            redundant.push_back({{"edge_id", id}, {"representative", owner.at(id)}});
        else
            kept.push_back(ref);
    }
    if (seams.empty() && redundant.empty())
        return J::object();
    refs = std::move(kept);
    return {{"smooth_seam_ids", seams},
            {"tangent_chain_duplicates", redundant},
            {"remaining_count", refs.size()}};
}
