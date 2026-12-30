// wireframe_chain_math.h — FEAT-271 Task 2.1 pure offline chain & branch core.
//
// Toolkit-free C++17 math and topology rules. All coordinates, gaps and lengths
// are millimetres (mm); the caller converts native lengths with length_scale_to_mm
// before calling and never substitutes a guessed scale. Mirrored by
// src/creo_mechdog/wireframe_chain.py (same reason codes and pass/fail rules).
// Unknown measurements use has_* flags (serialized as JSON null), never 0.
#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <numeric>
#include <string>
#include <utility>
#include <vector>

namespace mechdog {
namespace wireframe_math {

constexpr int kMinChainMembers = 2;
constexpr int kMaxChainMembers = 256;
constexpr double kMaxToleranceMm = 1000.0;

struct SegmentInput {
    std::string kind; // "curve" | "edge"
    int id = -1;
    std::array<double, 3> start_mm{};
    std::array<double, 3> end_mm{};
    std::string direction = "auto"; // "auto" | "forward" | "reverse"
};

struct ChainMemberAlignment {
    int index = -1;
    std::string kind;
    int id = -1;
    bool reversed = false; // true = traverse end_mm -> start_mm
    std::string direction = "auto";
};

struct ChainReport {
    bool passed = false;
    std::string code = "CHAIN_NOT_EVALUATED";
    std::string message;
    double tolerance_mm = 0.0;
    bool closed_required = false;
    bool endpoint_relation_known = false;
    bool closed = false;      // measured endpoint relation, only when known
    int component_count = -1; // -1 = unknown, never serialized as 0
    bool closure_gap_known = false;
    double closure_gap_mm = 0.0;              // end-to-start distance (0 only when truly touching)
    double open_end_nearest_gap_mm = -1.0;    // >=0 only when measured among degree-1 ends
    double min_cross_component_gap_mm = -1.0; // >=0 only when component_count >= 2
    bool component_indices_known = false;
    std::vector<std::vector<int>> component_indices;
    int failure_index = -1;
    int conflict_position = -1;
    int branch_vertex_degree = 0;
    bool branch_vertex_known = false;
    std::array<double, 3> branch_vertex_mm{};
    std::vector<int> branch_vertex_incident_indices;
    double branch_vertex_diameter_mm = 0.0;
    std::vector<int> self_crossing_pair;
    double self_crossing_chord_distance_mm = -1.0;
    std::vector<double> junction_gaps_mm;
    std::vector<ChainMemberAlignment> members;
    std::vector<int> suggested_order_indices; // advisory only on CHAIN_ORDER_MISMATCH
    bool global_reversal_equivalent = false;
    bool endpoints_mm_known = false;
    std::array<double, 3> start_mm{};
    std::array<double, 3> end_mm{};

    std::string endpoint_relation() const {
        if (!endpoint_relation_known)
            return "";
        return closed ? "closed" : "open";
    }
};

struct BranchCandidate {
    int curve_id = -1;
    std::array<double, 3> start_mm{};
    std::array<double, 3> end_mm{};
    bool length_known = false;
    double length_mm = 0.0;
};

struct BranchReport {
    bool passed = false;
    std::string code = "INTERSECT_BRANCH_NOT_EVALUATED";
    std::string message;
    int branch_count = 0;
    bool multiple_branches = false;
    bool ambiguous = true;
    bool unique_branch_resolved = false;
    bool never_merged = true;
    std::vector<int> selected_indices;
    std::vector<int> selected_curve_ids;
    bool distances_known = false;
    std::vector<double> distances_mm;
    bool margin_gap_known = false;
    double margin_gap_mm = 0.0;
};

inline double dist3(const std::array<double, 3> &a, const std::array<double, 3> &b) {
    const double dx = a[0] - b[0];
    const double dy = a[1] - b[1];
    const double dz = a[2] - b[2];
    return std::sqrt(dx * dx + dy * dy + dz * dz);
}

inline bool finite3(const std::array<double, 3> &p) {
    return std::isfinite(p[0]) && std::isfinite(p[1]) && std::isfinite(p[2]);
}

inline std::array<double, 3> midpoint3(const std::array<double, 3> &a,
                                       const std::array<double, 3> &b) {
    return {0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]), 0.5 * (a[2] + b[2])};
}

inline bool chord_unit3(const std::array<double, 3> &a, const std::array<double, 3> &b,
                        std::array<double, 3> &out) {
    const double dx = b[0] - a[0];
    const double dy = b[1] - a[1];
    const double dz = b[2] - a[2];
    const double n = std::sqrt(dx * dx + dy * dy + dz * dz);
    if (!(n > 1e-12) || !std::isfinite(n))
        return false;
    out = {dx / n, dy / n, dz / n};
    return true;
}

// Minimum distance between two straight 3D segments (Ericson, Real-Time Collision
// Detection, closest points of two line segments, clamped to [0,1] endpoints).
inline double segment_segment_dist(const std::array<double, 3> &p1, const std::array<double, 3> &q1,
                                   const std::array<double, 3> &p2,
                                   const std::array<double, 3> &q2) {
    const double ux = q1[0] - p1[0], uy = q1[1] - p1[1], uz = q1[2] - p1[2];
    const double vx = q2[0] - p2[0], vy = q2[1] - p2[1], vz = q2[2] - p2[2];
    const double wx = p1[0] - p2[0], wy = p1[1] - p2[1], wz = p1[2] - p2[2];
    const double a = ux * ux + uy * uy + uz * uz;
    const double b = ux * vx + uy * vy + uz * vz;
    const double c = vx * vx + vy * vy + vz * vz;
    const double d = ux * wx + uy * wy + uz * wz;
    const double e = vx * wx + vy * wy + vz * wz;
    const double denom = a * c - b * b;
    const double seg_eps = 1e-30;
    double s = 0.0, t = 0.0, s_numer = 0.0, s_denom = denom;
    double t_numer = 0.0, t_denom = denom;

    if (a <= seg_eps && c <= seg_eps) {
        return dist3(p1, p2);
    }
    if (a <= seg_eps) {
        s_numer = 0.0;
        s_denom = 1.0;
        t_numer = e;
        t_denom = c;
    } else if (c <= seg_eps) {
        t_numer = 0.0;
        t_denom = 1.0;
        s_numer = -d;
        s_denom = a;
    } else if (denom != 0.0) {
        s_numer = b * e - c * d;
        t_numer = a * e - b * d;
        if (s_numer < 0.0) {
            s_numer = 0.0;
            t_numer = e;
            t_denom = c;
        } else if (s_numer > s_denom) {
            s_numer = s_denom;
            t_numer = e + b;
            t_denom = c;
        }
    } else {
        s_numer = 0.0;
        s_denom = 1.0;
        t_numer = e;
        t_denom = c;
    }
    if (t_numer < 0.0) {
        t_numer = 0.0;
        if (-d < 0.0)
            s_numer = 0.0;
        else if (-d > a)
            s_numer = s_denom;
        else {
            s_numer = -d;
            s_denom = a;
        }
    } else if (t_numer > t_denom) {
        t_numer = t_denom;
        if (-d + b < 0.0)
            s_numer = 0.0;
        else if (-d + b > a)
            s_numer = s_denom;
        else {
            s_numer = -d + b;
            s_denom = a;
        }
    }
    s = std::abs(s_numer) < seg_eps ? 0.0 : s_numer / s_denom;
    t = std::abs(t_numer) < seg_eps ? 0.0 : t_numer / t_denom;
    const double cx = wx + s * ux - t * vx, cy = wy + s * uy - t * vy, cz = wz + s * uz - t * vz;
    return std::sqrt(cx * cx + cy * cy + cz * cz);
}

inline bool direction_allows(const std::string &mode, bool reversed) {
    if (mode == "auto")
        return true;
    if (mode == "forward")
        return !reversed;
    if (mode == "reverse")
        return reversed;
    return false;
}

namespace detail {

inline bool shares_cluster(const std::vector<std::array<int, 2>> &seg_clusters, int i, int j,
                           int *shared_out = nullptr) {
    for (int a = 0; a < 2; ++a) {
        for (int b = 0; b < 2; ++b) {
            if (seg_clusters[i][a] == seg_clusters[j][b]) {
                if (shared_out)
                    *shared_out = seg_clusters[i][a];
                return true;
            }
        }
    }
    return false;
}

} // namespace detail

inline ChainReport validate_chain(const std::vector<SegmentInput> &segments, double tolerance_mm,
                                  bool closed_required) {
    ChainReport r;
    r.tolerance_mm = std::isfinite(tolerance_mm) ? tolerance_mm : -1.0;
    r.closed_required = closed_required;

    if (!std::isfinite(tolerance_mm) || tolerance_mm <= 0.0 || tolerance_mm > kMaxToleranceMm) {
        r.code = "CHAIN_TOLERANCE_INVALID";
        r.message = "tolerance_mm must be finite and in (0, 1000] mm";
        return r;
    }
    const int n = static_cast<int>(segments.size());
    if (n < kMinChainMembers || n > kMaxChainMembers) {
        r.code = "CHAIN_SIZE_INVALID";
        r.message = "chain member count must be in [2, 256]";
        return r;
    }

    std::vector<std::string> seen_keys;
    for (int i = 0; i < n; ++i) {
        const SegmentInput &s = segments[static_cast<std::size_t>(i)];
        r.failure_index = i;
        if (s.kind != "curve" && s.kind != "edge") {
            r.code = "CHAIN_MEMBER_KIND_INVALID";
            r.message = "chain member kind must be 'curve' or 'edge'";
            return r;
        }
        if (s.id < 0) {
            r.code = "CHAIN_MEMBER_ID_INVALID";
            r.message = "chain member id must be a nonnegative integer";
            return r;
        }
        if (s.direction != "auto" && s.direction != "forward" && s.direction != "reverse") {
            r.code = "CHAIN_DIRECTION_MODE_INVALID";
            r.message = "chain member direction must be auto, forward or reverse";
            return r;
        }
        if (!finite3(s.start_mm) || !finite3(s.end_mm)) {
            r.code = "CHAIN_MEMBER_NONFINITE";
            r.message = "chain member endpoints must be finite mm coordinates";
            return r;
        }
        const std::string key = s.kind + ":" + std::to_string(s.id);
        auto it = std::find(seen_keys.begin(), seen_keys.end(), key);
        if (it != seen_keys.end()) {
            r.code = "CHAIN_DUPLICATE_MEMBER";
            r.message = "chain member " + key + " is repeated at position " + std::to_string(i) +
                        "; duplicate edges/curves are refused";
            return r;
        }
        seen_keys.push_back(key);
        const double span = dist3(s.start_mm, s.end_mm);
        if (span <= tolerance_mm) {
            r.code = "CHAIN_COLLAPSED_MEMBER";
            r.message = "chain member endpoints coincide within tolerance_mm (span " +
                        std::to_string(span) + " mm); a closed curve cannot be one chain member";
            return r;
        }
    }
    r.failure_index = -1;

    // Endpoint clusters: connected components of pairwise dist <= tolerance_mm.
    // A component whose diameter exceeds 2*tolerance bridges non-coincident points
    // through tolerance chaining and is refused as ambiguous rather than merged.
    const int m = 2 * n;
    std::vector<double> px(m), py(m), pz(m);
    for (int i = 0; i < n; ++i) {
        px[2 * i] = segments[static_cast<std::size_t>(i)].start_mm[0];
        py[2 * i] = segments[static_cast<std::size_t>(i)].start_mm[1];
        pz[2 * i] = segments[static_cast<std::size_t>(i)].start_mm[2];
        px[2 * i + 1] = segments[static_cast<std::size_t>(i)].end_mm[0];
        py[2 * i + 1] = segments[static_cast<std::size_t>(i)].end_mm[1];
        pz[2 * i + 1] = segments[static_cast<std::size_t>(i)].end_mm[2];
    }
    const auto pt_at = [&](int k) -> std::array<double, 3> { return {px[k], py[k], pz[k]}; };

    std::vector<int> end_cluster(m, -1);
    std::vector<std::vector<int>> cluster_points;
    std::vector<double> cluster_x, cluster_y, cluster_z;
    for (int start = 0; start < m; ++start) {
        if (end_cluster[start] >= 0)
            continue;
        const int cid = static_cast<int>(cluster_points.size());
        std::vector<int> comp{start};
        end_cluster[start] = cid;
        for (std::size_t q = 0; q < comp.size(); ++q) {
            const int u = comp[q];
            for (int v = 0; v < m; ++v) {
                if (end_cluster[v] >= 0)
                    continue;
                if (dist3(pt_at(u), pt_at(v)) <= tolerance_mm) {
                    end_cluster[v] = cid;
                    comp.push_back(v);
                }
            }
        }
        double diam = 0.0;
        for (std::size_t a = 0; a < comp.size(); ++a)
            for (std::size_t b = a + 1; b < comp.size(); ++b)
                diam = std::max(diam, dist3(pt_at(comp[a]), pt_at(comp[b])));
        double sx = 0.0, sy = 0.0, sz = 0.0;
        for (int k : comp) {
            sx += px[k];
            sy += py[k];
            sz += pz[k];
        }
        cluster_points.push_back(comp);
        const double inv = 1.0 / static_cast<double>(comp.size());
        cluster_x.push_back(sx * inv);
        cluster_y.push_back(sy * inv);
        cluster_z.push_back(sz * inv);
        if (diam > 2.0 * tolerance_mm) {
            r.code = "CHAIN_JUNCTION_AMBIGUOUS";
            r.message = "tolerance_mm bridges non-coincident endpoints into an ambiguous "
                        "junction (component diameter exceeds 2*tolerance_mm)";
            r.branch_vertex_known = true;
            r.branch_vertex_diameter_mm = diam;
            r.branch_vertex_mm = {cluster_x.back(), cluster_y.back(), cluster_z.back()};
            std::vector<int> incident;
            for (int k : comp)
                incident.push_back(k / 2);
            std::sort(incident.begin(), incident.end());
            incident.erase(std::unique(incident.begin(), incident.end()), incident.end());
            r.branch_vertex_incident_indices = incident;
            return r;
        }
    }

    const int nc = static_cast<int>(cluster_points.size());
    std::vector<int> degree(nc, 0);
    std::vector<std::vector<int>> cluster_segments(nc);
    for (int k = 0; k < m; ++k) {
        const int cid = end_cluster[k];
        degree[cid] += 1;
        if (std::find(cluster_segments[cid].begin(), cluster_segments[cid].end(), k / 2) ==
            cluster_segments[cid].end())
            cluster_segments[cid].push_back(k / 2);
    }

    std::vector<std::array<int, 2>> seg_clusters(n);
    for (int i = 0; i < n; ++i)
        seg_clusters[i] = {end_cluster[2 * i], end_cluster[2 * i + 1]};

    // Segment adjacency components (via shared clusters).
    std::vector<int> seg_comp(n, -1);
    std::vector<std::vector<int>> comps;
    for (int start = 0; start < n; ++start) {
        if (seg_comp[start] >= 0)
            continue;
        const int cid = static_cast<int>(comps.size());
        std::vector<int> comp{start};
        seg_comp[start] = cid;
        for (std::size_t q = 0; q < comp.size(); ++q) {
            for (int v = 0; v < n; ++v) {
                if (seg_comp[v] < 0 && detail::shares_cluster(seg_clusters, comp[q], v)) {
                    seg_comp[v] = cid;
                    comp.push_back(v);
                }
            }
        }
        std::sort(comp.begin(), comp.end());
        comps.push_back(comp);
    }
    r.component_count = static_cast<int>(comps.size());
    r.component_indices_known = true;
    r.component_indices = comps;

    if (r.component_count >= 2) {
        double best = std::numeric_limits<double>::infinity();
        for (int a = 0; a < n; ++a) {
            for (int b = a + 1; b < n; ++b) {
                if (seg_comp[a] == seg_comp[b])
                    continue;
                const std::array<double, 3> pa[2] = {segments[static_cast<std::size_t>(a)].start_mm,
                                                     segments[static_cast<std::size_t>(a)].end_mm};
                const std::array<double, 3> pb[2] = {segments[static_cast<std::size_t>(b)].start_mm,
                                                     segments[static_cast<std::size_t>(b)].end_mm};
                for (int ea = 0; ea < 2; ++ea)
                    for (int eb = 0; eb < 2; ++eb)
                        best = std::min(best, dist3(pa[ea], pb[eb]));
            }
        }
        if (std::isfinite(best))
            r.min_cross_component_gap_mm = best;
    }

    std::vector<int> open_clusters;
    int degree_gt_two_cluster = -1;
    for (int c = 0; c < nc; ++c) {
        if (degree[c] == 1)
            open_clusters.push_back(c);
        if (degree[c] > 2 &&
            (degree_gt_two_cluster < 0 || degree[c] > degree[degree_gt_two_cluster] ||
             (degree[c] == degree[degree_gt_two_cluster] &&
              cluster_segments[c][0] < cluster_segments[degree_gt_two_cluster][0])))
            degree_gt_two_cluster = c;
    }
    if (!open_clusters.empty()) {
        double best = std::numeric_limits<double>::infinity();
        for (std::size_t a = 0; a < open_clusters.size(); ++a)
            for (std::size_t b = a + 1; b < open_clusters.size(); ++b)
                best =
                    std::min(best, dist3({cluster_x[open_clusters[a]], cluster_y[open_clusters[a]],
                                          cluster_z[open_clusters[a]]},
                                         {cluster_x[open_clusters[b]], cluster_y[open_clusters[b]],
                                          cluster_z[open_clusters[b]]}));
        if (std::isfinite(best))
            r.open_end_nearest_gap_mm = best;
    }

    if (degree_gt_two_cluster >= 0) {
        r.code = "CHAIN_BRANCHING_VERTEX";
        r.branch_vertex_known = true;
        r.branch_vertex_mm = {cluster_x[degree_gt_two_cluster], cluster_y[degree_gt_two_cluster],
                              cluster_z[degree_gt_two_cluster]};
        r.branch_vertex_degree = degree[degree_gt_two_cluster];
        r.branch_vertex_incident_indices = cluster_segments[degree_gt_two_cluster];
        r.message = "branching hub vertex has " + std::to_string(degree[degree_gt_two_cluster]) +
                    " incident segment ends (>2); non-simple chain is refused";
        return r;
    }

    if (closed_required) {
        if (!open_clusters.empty()) {
            r.endpoint_relation_known = true;
            r.closed = false;
            if (r.component_count != 1) {
                r.code = "CHAIN_DISCONNECTED";
                r.message = "closed=true chain is disconnected (" +
                            std::to_string(r.component_count) +
                            " components) and has open endpoints";
            } else {
                r.code = "CHAIN_LOOP_OPEN";
                r.message = "closed=true chain has open ends (not closed; "
                            "open-end nearest gap does not meet closure tolerance)";
            }
            return r;
        }
        if (r.component_count != 1) {
            r.code = "CHAIN_DISCONNECTED";
            r.message = "closed=true chain contains " + std::to_string(r.component_count) +
                        " disjoint closed components; non-copoint multi-loop chains are refused";
            return r;
        }
        r.endpoint_relation_known = true;
        r.closed = true;
    } else {
        if (open_clusters.empty()) {
            r.endpoint_relation_known = true;
            r.closed = true;
            if (r.component_count == 1) {
                r.code = "CHAIN_CLOSED_UNEXPECTED";
                r.message = "closed=false expects an open chain, but members form one closed loop; "
                            "pass closed=true to precheck a closed boundary";
            } else {
                r.code = "CHAIN_DISCONNECTED";
                r.message = "closed=false chain is split into " +
                            std::to_string(r.component_count) + " disjoint closed components";
            }
            return r;
        }
        r.endpoint_relation_known = true;
        r.closed = false;
        if (open_clusters.size() != 2 || r.component_count != 1) {
            r.code = "CHAIN_DISCONNECTED";
            r.message = "chain is disconnected / non-copoint (components=" +
                        std::to_string(r.component_count) +
                        ", open_end_count=" + std::to_string(open_clusters.size()) +
                        "); endpoints must form one continuous chain within tolerance_mm";
            return r;
        }
    }

    // Submitted positions must already follow traversal order; native collection
    // instruction order is preserved and never silently permuted.
    bool order_ok = true;
    int bad_pos = -1;
    for (int i = 0; i < n - 1; ++i) {
        if (!detail::shares_cluster(seg_clusters, i, i + 1)) {
            order_ok = false;
            bad_pos = i;
            break;
        }
    }
    if (order_ok && closed_required && n >= 3 && !detail::shares_cluster(seg_clusters, n - 1, 0)) {
        order_ok = false;
        bad_pos = n - 1;
    }
    if (!order_ok) {
        r.code = "CHAIN_ORDER_MISMATCH";
        r.conflict_position = bad_pos;
        r.message = "members form a connected non-branching chain but are out of traversal "
                    "order at position " +
                    std::to_string(bad_pos) +
                    "; resubmit in chain order (order is never silently permuted)";
        // Advisory topological order only (not applied to members).
        std::vector<bool> used(n, false);
        int cur = -1;
        for (int c = 0; c < nc && cur < 0; ++c) {
            if (!closed_required && degree[c] == 1 && !cluster_segments[c].empty())
                cur = cluster_segments[c][0];
        }
        if (cur < 0)
            cur = 0;
        int cur_cluster = seg_clusters[cur][0];
        for (int e = 0; e < 2; ++e) {
            const int cid = seg_clusters[cur][e];
            if (!closed_required && degree[cid] == 1)
                cur_cluster = cid;
        }
        for (int step = 0; step < n; ++step) {
            r.suggested_order_indices.push_back(cur);
            used[cur] = true;
            int next_cluster = -1;
            for (int e = 0; e < 2; ++e)
                if (seg_clusters[cur][e] != cur_cluster)
                    next_cluster = seg_clusters[cur][e];
            if (next_cluster < 0)
                break;
            int next_seg = -1;
            for (int v = 0; v < n; ++v) {
                if (used[v])
                    continue;
                if (seg_clusters[v][0] == next_cluster || seg_clusters[v][1] == next_cluster) {
                    next_seg = v;
                    break;
                }
            }
            if (next_seg < 0)
                break;
            cur = next_seg;
            cur_cluster = next_cluster;
        }
        return r;
    }

    std::vector<bool> rev(n, false);
    std::vector<int> entry_c(n, -1), exit_c(n, -1);

    if (!closed_required) {
        // Segment 0 must start at its degree-1 endpoint (the global open end).
        std::vector<bool> c0;
        for (bool cand : {false, true})
            if (degree[seg_clusters[0][cand ? 1 : 0]] == 1 &&
                direction_allows(segments[0].direction, cand))
                c0.push_back(cand);
        if (c0.empty()) {
            r.code = "CHAIN_DIRECTION_CONFLICT";
            r.conflict_position = 0;
            r.message = "segment 0 direction conflicts with open chain start endpoint";
            return r;
        }
        rev[0] = c0[0];
        entry_c[0] = rev[0] ? seg_clusters[0][1] : seg_clusters[0][0];
        exit_c[0] = seg_clusters[0][rev[0] ? 0 : 1];
    } else {
        // Closed cycle: pin segment 0 to explicit direction or native parameter direction.
        const bool r0 = (segments[0].direction == "reverse");
        rev[0] = r0;
        entry_c[0] = r0 ? seg_clusters[0][1] : seg_clusters[0][0];
        exit_c[0] = seg_clusters[0][r0 ? 0 : 1];
        r.global_reversal_equivalent = (segments[0].direction == "auto");
    }

    for (int i = 1; i < n; ++i) {
        std::vector<bool> candidates;
        for (bool cand : {false, true}) {
            const int in_c = cand ? seg_clusters[i][1] : seg_clusters[i][0];
            const int out_c = cand ? seg_clusters[i][0] : seg_clusters[i][1];
            if (in_c != exit_c[i - 1])
                continue;
            if (closed_required && n == 2 && out_c != entry_c[0])
                continue;
            if (direction_allows(segments[i].direction, cand))
                candidates.push_back(cand);
        }
        if (candidates.empty()) {
            r.code = "CHAIN_DIRECTION_CONFLICT";
            r.conflict_position = i;
            r.failure_index = i;
            r.message = "member direction='" + segments[i].direction + "' at position " +
                        std::to_string(i) +
                        " cannot connect to the aligned previous segment (direction_conflict)";
            return r;
        }
        if (candidates.size() > 1) {
            r.code = "CHAIN_JUNCTION_AMBIGUOUS";
            r.conflict_position = i;
            r.message = "both parameter orientations satisfy junction constraints at position " +
                        std::to_string(i);
            return r;
        }
        rev[i] = candidates[0];
        entry_c[i] = rev[i] ? seg_clusters[i][1] : seg_clusters[i][0];
        exit_c[i] = seg_clusters[i][rev[i] ? 0 : 1];
    }

    const auto oriented_entry_pt = [&](int i) -> std::array<double, 3> {
        return rev[i] ? segments[i].end_mm : segments[i].start_mm;
    };
    const auto oriented_exit_pt = [&](int i) -> std::array<double, 3> {
        return rev[i] ? segments[i].start_mm : segments[i].end_mm;
    };
    for (int i = 0; i < n - 1; ++i)
        r.junction_gaps_mm.push_back(dist3(oriented_exit_pt(i), oriented_entry_pt(i + 1)));
    r.closure_gap_mm = dist3(oriented_exit_pt(n - 1), oriented_entry_pt(0));
    r.closure_gap_known = true;
    for (double g : r.junction_gaps_mm) {
        if (g > tolerance_mm) {
            r.junction_gaps_mm.clear();
            r.closure_gap_known = false;
            r.code = "CHAIN_LOOP_OPEN";
            r.message = "junction gap exceeds tolerance_mm after alignment";
            return r;
        }
    }
    if (closed_required && r.closure_gap_mm > tolerance_mm) {
        r.junction_gaps_mm.clear();
        r.closure_gap_known = false;
        r.code = "CHAIN_LOOP_OPEN";
        r.message = "chain closure gap exceeds tolerance_mm (loop precheck refused)";
        return r;
    }

    if (closed_required && n >= 4) {
        for (int i = 0; i < n; ++i) {
            for (int j = i + 2; j < n; ++j) {
                if (i == 0 && j == n - 1)
                    continue;
                const double d = segment_segment_dist(segments[i].start_mm, segments[i].end_mm,
                                                      segments[j].start_mm, segments[j].end_mm);
                if (d <= tolerance_mm) {
                    r.junction_gaps_mm.clear();
                    r.closure_gap_known = false;
                    r.self_crossing_pair = {i, j};
                    r.self_crossing_chord_distance_mm = d;
                    r.code = "CHAIN_SELF_INTERSECTING";
                    r.message = "non-adjacent boundary chords intersect or touch within "
                                "tolerance_mm (bow-tie / self-crossing closed loop)";
                    return r;
                }
            }
        }
    }

    r.passed = true;
    r.code = "ok";
    r.message = "chain topology, direction alignment and tolerance precheck passed";
    for (int i = 0; i < n; ++i) {
        r.members.push_back({i, segments[i].kind, segments[i].id, rev[i], segments[i].direction});
    }
    r.endpoints_mm_known = true;
    r.start_mm = oriented_entry_pt(0);
    r.end_mm = oriented_exit_pt(n - 1);
    return r;
}

// Rails have already been validated in their declared order and paired start-to-start.
// Walk the second rail backwards only for perimeter analysis, never for tree emission.
inline ChainReport validate_perimeter(std::vector<SegmentInput> first,
                                      const std::vector<SegmentInput> &second,
                                      double tolerance_mm) {
    for (auto it = second.rbegin(); it != second.rend(); ++it) {
        auto member = *it;
        std::swap(member.start_mm, member.end_mm);
        first.push_back(member);
    }
    return validate_chain(first, tolerance_mm, true);
}

inline BranchReport select_intersect_branches(const std::vector<BranchCandidate> &branches,
                                              const std::string &policy,
                                              const std::array<double, 3> *near_point_mm,
                                              double selection_margin_mm) {
    BranchReport r;
    r.branch_count = static_cast<int>(branches.size());
    r.multiple_branches = r.branch_count > 1;
    r.ambiguous = (r.branch_count != 1);
    r.never_merged = true;

    std::vector<int> seen_ids;
    for (const BranchCandidate &b : branches) {
        if (b.curve_id < 0 || !finite3(b.start_mm) || !finite3(b.end_mm) ||
            (b.length_known && (!std::isfinite(b.length_mm) || b.length_mm < 0.0)) ||
            std::find(seen_ids.begin(), seen_ids.end(), b.curve_id) != seen_ids.end()) {
            r.code = "INTERSECT_BRANCH_INPUT_INVALID";
            r.message = "branch candidates must have finite mm endpoints, valid curve_id and "
                        "distinct curve_ids";
            return r;
        }
        seen_ids.push_back(b.curve_id);
    }
    if (branches.empty()) {
        r.code = "INTERSECT_BRANCH_EMPTY";
        r.message = "no simple curve branches measured on the result feature";
        return r;
    }

    if (policy == "all_branches") {
        r.passed = true;
        r.code = "ok";
        for (int i = 0; i < r.branch_count; ++i) {
            r.selected_indices.push_back(i);
            r.selected_curve_ids.push_back(branches[i].curve_id);
        }
        r.unique_branch_resolved = (r.branch_count == 1);
        r.ambiguous = (r.branch_count != 1);
        r.message = r.unique_branch_resolved
                        ? "one branch measured and selected"
                        : "multiple branches reported individually; none were merged or dropped";
        return r;
    }
    if (policy == "require_single") {
        if (r.branch_count != 1) {
            r.code = "INTERSECT_BRANCH_AMBIGUOUS";
            r.message = "branch_policy='require_single' expected 1 branch, measured " +
                        std::to_string(r.branch_count) +
                        "; refusing arbitrary selection or silent merging";
            return r;
        }
        r.passed = true;
        r.code = "ok";
        r.selected_indices = {0};
        r.selected_curve_ids = {branches[0].curve_id};
        r.unique_branch_resolved = true;
        r.ambiguous = false;
        r.message = "exactly one branch measured";
        return r;
    }
    if (policy == "nearest_midpoint") {
        if (!near_point_mm || !finite3(*near_point_mm) || !std::isfinite(selection_margin_mm) ||
            selection_margin_mm <= 0.0) {
            r.code = "INTERSECT_BRANCH_INPUT_INVALID";
            r.message =
                "nearest_midpoint requires finite near_point_mm and selection_margin_mm > 0";
            return r;
        }
        r.distances_known = true;
        for (const BranchCandidate &b : branches) {
            r.distances_mm.push_back(dist3(midpoint3(b.start_mm, b.end_mm), *near_point_mm));
        }
        std::vector<int> order(r.branch_count);
        std::iota(order.begin(), order.end(), 0);
        std::sort(order.begin(), order.end(), [&](int a, int b) {
            if (r.distances_mm[a] != r.distances_mm[b])
                return r.distances_mm[a] < r.distances_mm[b];
            return branches[a].curve_id < branches[b].curve_id;
        });
        if (r.branch_count >= 2) {
            const double gap = r.distances_mm[order[1]] - r.distances_mm[order[0]];
            r.margin_gap_known = true;
            r.margin_gap_mm = gap;
            if (gap <= selection_margin_mm) {
                r.code = "INTERSECT_BRANCH_SELECTION_AMBIGUOUS";
                r.message = "nearest_midpoint best/runner-up midpoint distance gap (" +
                            std::to_string(gap) + " mm) <= selection_margin_mm (" +
                            std::to_string(selection_margin_mm) +
                            " mm); refusing ambiguous multi-solution selection";
                return r;
            }
        }
        const int best = order[0];
        r.passed = true;
        r.code = "ok";
        r.selected_indices = {best};
        r.selected_curve_ids = {branches[best].curve_id};
        r.unique_branch_resolved = true;
        r.ambiguous = false;
        r.message = "branch selected by unique nearest chord midpoint";
        return r;
    }

    r.code = "INTERSECT_BRANCH_POLICY_INVALID";
    r.message = "branch policy must be all_branches, require_single or nearest_midpoint";
    return r;
}

} // namespace wireframe_math
} // namespace mechdog
