// DEV-078: Toolkit-free endpoint topology, shared by executor and offline tests.
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <map>
#include <numeric>
#include <stdexcept>
#include <string>
#include <vector>

namespace boundary_patch {
struct Curve {
    int id = -1;
    double start[3] = {0, 0, 0};
    double end[3] = {0, 0, 0};
};
inline double distance(const double *a, const double *b) {
    double sum = 0;
    for (int k = 0; k < 3; ++k)
        sum += (a[k] - b[k]) * (a[k] - b[k]);
    return std::sqrt(sum);
}
struct Layout {
    // Opposite sides; second pair order follows the first pair's start/end.
    int sides[2][2] = {{0, 2}, {3, 1}};
    bool reverse[4] = {};
    double max_gap = 0;
};
inline Layout layout(const std::vector<Curve> &curves, double tolerance) {
    if (curves.size() != 4 || !std::isfinite(tolerance) || tolerance <= 0)
        throw std::runtime_error("four curves and positive finite tolerance required");
    for (const auto &c : curves) {
        for (int k = 0; k < 3; ++k)
            if (!std::isfinite(c.start[k]) || !std::isfinite(c.end[k]))
                throw std::runtime_error("nonfinite boundary endpoint");
        if (distance(c.start, c.end) <= tolerance)
            throw std::runtime_error("collapsed or individually closed perimeter side");
    }
    double best_gap = -1;
    // Enumerate endpoint orientations; unlike closest-pair adjacency this
    // cannot reuse one endpoint for both neighbours (a star is not a loop).
    for (int candidate = 0; candidate < 16; ++candidate) {
        const int mask = candidate ^ 12;
        Layout result;
        bool connected = true;
        for (int i = 0; i < 4; ++i) {
            int next = (i + 1) % 4;
            double gap = distance((mask & (1 << i)) ? curves[i].start : curves[i].end,
                                  (mask & (1 << next)) ? curves[next].end : curves[next].start);
            result.max_gap = std::max(result.max_gap, gap);
            connected = connected && gap <= tolerance;
            // 2 and 3 are traversed opposite to perimeter winding to align
            // both pairs' parameter origins at the same patch corner.
            result.reverse[i] = bool(mask & (1 << i)) != (i >= 2);
        }
        if (best_gap < 0 || result.max_gap < best_gap)
            best_gap = result.max_gap;
        if (connected)
            return result;
    }
    throw std::runtime_error("boundary chain is open or not connected in the submitted order; "
                             "best maximum endpoint gap (model units) " +
                             std::to_string(best_gap));
}

// FEAT-271 Task 3.1 offline N-edge closed-chain topology core.
// Toolkit-free and self-contained; mirrors creo_mechdog.boundary_fill_probe.
using Point3 = std::array<double, 3>;

struct ChainSegment {
    int id = -1;
    Point3 start = {0.0, 0.0, 0.0};
    Point3 end = {0.0, 0.0, 0.0};
    std::vector<Point3> polyline;
};

struct ChainLink {
    std::size_t input_index = 0;
    bool reversed = false;
    // Endpoint gap at the joint immediately before this side (cycle-closing
    // gap for order[0]).
    double join_gap_mm = 0.0;
};

struct ChainReport {
    bool ok = false;
    std::string reason_code;
    std::string reason;
    std::size_t n_sides = 0;
    double tolerance_mm = 0.0;
    bool max_gap_known = false;
    double max_gap_mm = 0.0;
    bool planarity_known = false;
    double planarity_max_dev_mm = 0.0;
    bool is_planar_known = false;
    bool is_planar = false;
    bool closed_within_tolerance = false;
    bool self_intersects = false;
    std::vector<ChainLink> order;
};

inline constexpr double kMaxChainClosureToleranceMm = 10.0;
inline constexpr double kMinChainEdgeLengthMm = 1e-6;

namespace chain_detail {

inline Point3 sub(const Point3 &a, const Point3 &b) {
    return {a[0] - b[0], a[1] - b[1], a[2] - b[2]};
}
inline Point3 add(const Point3 &a, const Point3 &b) {
    return {a[0] + b[0], a[1] + b[1], a[2] + b[2]};
}
inline Point3 mul(const Point3 &a, double s) {
    return {a[0] * s, a[1] * s, a[2] * s};
}
inline double dot3(const Point3 &a, const Point3 &b) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}
inline Point3 cross3(const Point3 &a, const Point3 &b) {
    return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]};
}
inline double norm3(const Point3 &a) {
    return std::sqrt(dot3(a, a));
}
inline Point3 unit3(const Point3 &a) {
    const double n = norm3(a);
    return n > 0.0 ? mul(a, 1.0 / n) : Point3{0.0, 0.0, 0.0};
}
inline double dist3(const Point3 &a, const Point3 &b) {
    return norm3(sub(a, b));
}
inline double clamp01(double v) {
    return v < 0.0 ? 0.0 : (v > 1.0 ? 1.0 : v);
}

inline double segment_distance(const Point3 &p1, const Point3 &q1, const Point3 &p2,
                               const Point3 &q2, Point3 *closest_a, Point3 *closest_b) {
    const Point3 d1 = sub(q1, p1);
    const Point3 d2 = sub(q2, p2);
    const Point3 r = sub(p1, p2);
    const double a = dot3(d1, d1);
    const double e = dot3(d2, d2);
    const double f = dot3(d2, r);
    double s = 0.0;
    double t = 0.0;
    if (a <= 1e-24 && e <= 1e-24) {
        s = 0.0;
        t = 0.0;
    } else if (a <= 1e-24) {
        s = 0.0;
        t = clamp01(f / e);
    } else {
        const double c = dot3(d1, r);
        if (e <= 1e-24) {
            t = 0.0;
            s = clamp01(-c / a);
        } else {
            const double b = dot3(d1, d2);
            const double denom = a * e - b * b;
            s = denom > 1e-24 ? clamp01((b * f - c * e) / denom) : 0.0;
            t = (b * s + f) / e;
            if (t < 0.0) {
                t = 0.0;
                s = clamp01(-c / a);
            } else if (t > 1.0) {
                t = 1.0;
                s = clamp01((b - c) / a);
            }
        }
    }
    const Point3 pa = add(p1, mul(d1, s));
    const Point3 pb = add(p2, mul(d2, t));
    if (closest_a)
        *closest_a = pa;
    if (closest_b)
        *closest_b = pb;
    return dist3(pa, pb);
}

inline bool finite_point(const Point3 &p) {
    return std::isfinite(p[0]) && std::isfinite(p[1]) && std::isfinite(p[2]);
}

inline Point3 curve_start(const ChainSegment &s, bool reversed) {
    return reversed ? s.end : s.start;
}
inline Point3 curve_end(const ChainSegment &s, bool reversed) {
    return reversed ? s.start : s.end;
}

inline std::vector<Point3> oriented_polyline(const ChainSegment &s, bool reversed) {
    std::vector<Point3> pts =
        s.polyline.size() >= 2 ? s.polyline : std::vector<Point3>{s.start, s.end};
    if (reversed)
        std::reverse(pts.begin(), pts.end());
    pts.front() = curve_start(s, reversed);
    pts.back() = curve_end(s, reversed);
    return pts;
}

struct PolylineMinDistance {
    double distance = 0.0;
    Point3 on_a = {0.0, 0.0, 0.0};
    Point3 on_b = {0.0, 0.0, 0.0};
};

inline PolylineMinDistance polyline_min_distance(const std::vector<Point3> &a,
                                                 const std::vector<Point3> &b) {
    PolylineMinDistance best;
    best.distance = std::numeric_limits<double>::infinity();
    for (std::size_t i = 0; i + 1 < a.size(); ++i) {
        for (std::size_t j = 0; j + 1 < b.size(); ++j) {
            Point3 pa{}, pb{};
            const double d = segment_distance(a[i], a[i + 1], b[j], b[j + 1], &pa, &pb);
            if (d < best.distance) {
                best.distance = d;
                best.on_a = pa;
                best.on_b = pb;
            }
        }
    }
    return best;
}

// Returns minimum non-joint overlap distance, or -1 when every touching pair
// stays inside tolerance_mm of the shared joint J.
inline double adjacent_overlap_distance(const std::vector<Point3> &a, const std::vector<Point3> &b,
                                        const Point3 &joint, double tolerance_mm, bool *overlaps) {
    *overlaps = false;
    double worst_touch = -1.0;
    for (std::size_t i = 0; i + 1 < a.size(); ++i) {
        for (std::size_t j = 0; j + 1 < b.size(); ++j) {
            Point3 pa{}, pb{};
            const double d = segment_distance(a[i], a[i + 1], b[j], b[j + 1], &pa, &pb);
            if (dist3(pa, joint) <= tolerance_mm && dist3(pb, joint) <= tolerance_mm)
                continue;
            if (d <= tolerance_mm) {
                *overlaps = true;
                worst_touch = worst_touch < 0.0 ? d : std::min(worst_touch, d);
            }
        }
    }
    return worst_touch;
}

struct PlanarityResult {
    double max_dev_mm = 0.0;
    bool is_planar = false;
};

inline PlanarityResult assess_planarity(const std::vector<Point3> &loop_pts, double tolerance_mm) {
    PlanarityResult out;
    if (loop_pts.empty())
        return out;
    Point3 centroid{0.0, 0.0, 0.0};
    Point3 newell{0.0, 0.0, 0.0};
    for (std::size_t i = 0; i < loop_pts.size(); ++i) {
        centroid = add(centroid, loop_pts[i]);
        const Point3 &p = loop_pts[i];
        const Point3 &q = loop_pts[(i + 1) % loop_pts.size()];
        newell[0] += (p[1] - q[1]) * (p[2] + q[2]);
        newell[1] += (p[2] - q[2]) * (p[0] + q[0]);
        newell[2] += (p[0] - q[0]) * (p[1] + q[1]);
    }
    centroid = mul(centroid, 1.0 / static_cast<double>(loop_pts.size()));
    Point3 normal = norm3(newell) > 1e-12 ? unit3(newell) : Point3{0.0, 0.0, 0.0};
    if (norm3(normal) == 0.0) {
        double best_area2 = 0.0;
        for (std::size_t i = 1; i + 1 < loop_pts.size(); ++i) {
            for (std::size_t j = i + 1; j < loop_pts.size(); ++j) {
                const Point3 cr =
                    cross3(sub(loop_pts[i], loop_pts[0]), sub(loop_pts[j], loop_pts[0]));
                const double area2 = dot3(cr, cr);
                if (area2 > best_area2) {
                    best_area2 = area2;
                    normal = unit3(cr);
                }
            }
        }
        if (best_area2 <= 1e-24)
            normal = Point3{0.0, 0.0, 1.0};
    }
    double max_dev = 0.0;
    for (const Point3 &p : loop_pts)
        max_dev = std::max(max_dev, std::fabs(dot3(sub(p, centroid), normal)));
    out.max_dev_mm = max_dev;
    out.is_planar = max_dev <= tolerance_mm;
    return out;
}

} // namespace chain_detail

// Analyzes an N-edge closed chain (default N in [3, 200]):
// - validates tolerance, count, finite endpoints, distinct ids and non-degenerate sides;
// - clusters endpoints within tolerance_mm and rejects star/self-closed vertices
//   ("branching_vertex"), unpaired ends or disconnected loops ("open_chain") with honest
//   measured max_gap_mm (never fabricated zero when unmeasured: max_gap_known=false);
// - traverses one deterministic head-to-tail cycle starting at input_index 0 forward,
//   producing order[] with per-side reversed flag and measured join_gap_mm;
// - computes Newell planarity deviation, non-adjacent self-intersection
//   ("self_intersection") and adjacent fold-back overlap away from the shared joint
//   ("adjacent_overlap");
// - optionally refuses planar loops when require_nonplanar=true ("loop_is_planar").
inline ChainReport analyze_closed_chain(const std::vector<ChainSegment> &segments,
                                        double tolerance_mm, bool require_nonplanar = false,
                                        std::size_t min_sides = 3, std::size_t max_sides = 200) {
    using namespace chain_detail;
    ChainReport rep;
    rep.n_sides = segments.size();
    rep.tolerance_mm = tolerance_mm;
    auto fail = [&](const std::string &code, const std::string &why) {
        rep.ok = false;
        rep.reason_code = code;
        rep.reason = why;
        return rep;
    };
    if (!std::isfinite(tolerance_mm) || tolerance_mm <= 0.0 ||
        tolerance_mm > kMaxChainClosureToleranceMm)
        return fail("invalid_tolerance", "closure tolerance_mm must be finite and in (0, 10] mm");
    if (min_sides < 3 || max_sides < min_sides)
        return fail("invalid_bounds", "chain bounds must satisfy 3 <= min_sides <= max_sides");
    const std::size_t n = segments.size();
    if (n < min_sides)
        return fail("too_few_curves", "closed chain needs at least " + std::to_string(min_sides) +
                                          " perimeter curves, got " + std::to_string(n));
    if (n > max_sides)
        return fail("too_many_curves", "closed chain supports at most " +
                                           std::to_string(max_sides) + " perimeter curves, got " +
                                           std::to_string(n));
    for (std::size_t i = 0; i < n; ++i) {
        const ChainSegment &s = segments[i];
        if (!finite_point(s.start) || !finite_point(s.end) ||
            std::any_of(s.polyline.begin(), s.polyline.end(),
                        [](const Point3 &p) { return !finite_point(p); }))
            return fail("non_finite_endpoint",
                        "curve at input index " + std::to_string(i) +
                            " has a non-finite endpoint or polyline coordinate");
    }
    std::map<int, std::size_t> id_counts;
    for (const ChainSegment &s : segments)
        id_counts[s.id]++;
    for (const auto &entry : id_counts) {
        if (entry.second > 1)
            return fail("duplicate_edge", "duplicate curve id " + std::to_string(entry.first) +
                                              " appears more than once in the closed chain");
    }
    for (std::size_t i = 0; i < n; ++i) {
        const ChainSegment &s = segments[i];
        double arc_len = 0.0;
        if (s.polyline.size() >= 2) {
            for (std::size_t k = 0; k + 1 < s.polyline.size(); ++k)
                arc_len += dist3(s.polyline[k], s.polyline[k + 1]);
        } else {
            arc_len = dist3(s.start, s.end);
        }
        if (dist3(s.start, s.end) <= kMinChainEdgeLengthMm && arc_len <= kMinChainEdgeLengthMm)
            return fail("short_edge", "curve id " + std::to_string(s.id) + " at input index " +
                                          std::to_string(i) + " has degenerate length <= 1e-6 mm");
    }

    const std::size_t m = 2 * n;
    std::vector<Point3> ep(m);
    std::vector<std::size_t> ep_seg(m);
    for (std::size_t i = 0; i < n; ++i) {
        ep[2 * i] = segments[i].start;
        ep[2 * i + 1] = segments[i].end;
        ep_seg[2 * i] = i;
        ep_seg[2 * i + 1] = i;
    }
    std::vector<std::size_t> parent(m);
    std::iota(parent.begin(), parent.end(), 0);
    auto find_root = [&](std::size_t x) {
        std::size_t r = x;
        while (parent[r] != r)
            r = parent[r];
        while (parent[x] != r) {
            const std::size_t next = parent[x];
            parent[x] = r;
            x = next;
        }
        return r;
    };
    for (std::size_t a = 0; a < m; ++a) {
        for (std::size_t b = a + 1; b < m; ++b) {
            if (dist3(ep[a], ep[b]) <= tolerance_mm) {
                const std::size_t ra = find_root(a);
                const std::size_t rb = find_root(b);
                if (ra != rb)
                    parent[ra] = rb;
            }
        }
    }
    std::map<std::size_t, std::vector<std::size_t>> cluster_map;
    for (std::size_t i = 0; i < m; ++i)
        cluster_map[find_root(i)].push_back(i);
    std::vector<std::vector<std::size_t>> clusters;
    for (const auto &entry : cluster_map)
        clusters.push_back(entry.second);

    auto nearest_other_segment_gap = [&](std::size_t node) {
        double best = std::numeric_limits<double>::infinity();
        for (std::size_t v = 0; v < m; ++v) {
            if (ep_seg[v] == ep_seg[node])
                continue;
            best = std::min(best, dist3(ep[node], ep[v]));
        }
        return best;
    };

    std::vector<std::size_t> unpaired;
    bool branching = false;
    for (const auto &cl : clusters) {
        if (cl.size() > 2)
            branching = true;
        else if (cl.size() == 2 && ep_seg[cl[0]] == ep_seg[cl[1]])
            branching = true;
        else if (cl.size() == 1)
            unpaired.push_back(cl[0]);
    }
    if (branching)
        return fail("branching_vertex",
                    "endpoint cluster joins more than two curve ends or two ends of the "
                    "same curve (star vertex, closed single curve or non-manifold junction)");

    std::vector<ChainLink> order;
    std::vector<Point3> ord_in;
    std::vector<Point3> ord_out;
    order.reserve(n);
    ord_in.reserve(n);
    ord_out.reserve(n);

    if (!unpaired.empty()) {
        double worst = 0.0;
        for (std::size_t node : unpaired)
            worst = std::max(worst, nearest_other_segment_gap(node));
        rep.max_gap_known = true;
        rep.max_gap_mm = worst;
        return fail("open_chain",
                    "open chain: " + std::to_string(unpaired.size()) +
                        " unpaired curve endpoint(s); worst nearest-other-curve endpoint gap " +
                        std::to_string(worst) + " mm exceeds tolerance " +
                        std::to_string(tolerance_mm) + " mm");
    }

    std::vector<bool> used(n, false);
    std::size_t current = 0;
    bool current_rev = false;
    for (std::size_t step = 0; step < n; ++step) {
        used[current] = true;
        const Point3 in_pt = curve_start(segments[current], current_rev);
        const Point3 out_pt = curve_end(segments[current], current_rev);
        double gap_from_prev = 0.0;
        if (!ord_out.empty())
            gap_from_prev = dist3(ord_out.back(), in_pt);
        order.push_back(ChainLink{current, current_rev, gap_from_prev});
        ord_in.push_back(in_pt);
        ord_out.push_back(out_pt);

        if (order.size() == n) {
            const double closing_gap = dist3(out_pt, ord_in[0]);
            order[0].join_gap_mm = closing_gap;
            double max_gap = 0.0;
            for (const ChainLink &lk : order)
                max_gap = std::max(max_gap, lk.join_gap_mm);
            rep.max_gap_known = true;
            rep.max_gap_mm = max_gap;
            if (closing_gap <= tolerance_mm) {
                rep.closed_within_tolerance = true;
                rep.order = order;
                break;
            }
            return fail("open_chain",
                        "submitted curves closed onto an already-used vertex before forming "
                        "one single loop; closing endpoint gap " +
                            std::to_string(closing_gap) + " mm exceeds tolerance " +
                            std::to_string(tolerance_mm) + " mm");
        }

        bool found = false;
        std::size_t next_seg = 0;
        bool next_rev = false;
        for (std::size_t j = 0; j < n && !found; ++j) {
            if (used[j])
                continue;
            if (dist3(out_pt, segments[j].start) <= tolerance_mm) {
                found = true;
                next_seg = j;
                next_rev = false;
            } else if (dist3(out_pt, segments[j].end) <= tolerance_mm) {
                found = true;
                next_seg = j;
                next_rev = true;
            }
        }
        if (!found) {
            double best_unused = std::numeric_limits<double>::infinity();
            for (std::size_t v = 0; v < m; ++v) {
                if (used[ep_seg[v]])
                    continue;
                best_unused = std::min(best_unused, dist3(out_pt, ep[v]));
            }
            double max_gap = 0.0;
            for (const ChainLink &lk : order)
                max_gap = std::max(max_gap, lk.join_gap_mm);
            if (std::isfinite(best_unused))
                max_gap = std::max(max_gap, best_unused);
            rep.max_gap_known = true;
            rep.max_gap_mm = max_gap;
            rep.closed_within_tolerance = false;
            return fail("open_chain",
                        "chain visits " + std::to_string(order.size()) + " of " +
                            std::to_string(n) +
                            " curves before closing (disconnected loops or open sub-chain); "
                            "measured gap to next unvisited endpoint is " +
                            std::to_string(best_unused) + " mm");
        }
        current = next_seg;
        current_rev = next_rev;
    }

    if (!rep.closed_within_tolerance || rep.order.size() != n)
        return fail("open_chain", "boundary chain is not closed within tolerance");

    std::vector<Point3> loop_pts;
    std::vector<std::vector<Point3>> side_lines(n);
    for (std::size_t k = 0; k < n; ++k) {
        side_lines[k] =
            oriented_polyline(segments[rep.order[k].input_index], rep.order[k].reversed);
        for (const Point3 &p : side_lines[k])
            loop_pts.push_back(p);
    }
    const PlanarityResult planarity = assess_planarity(loop_pts, tolerance_mm);
    rep.planarity_known = true;
    rep.planarity_max_dev_mm = planarity.max_dev_mm;
    rep.is_planar_known = true;
    rep.is_planar = planarity.is_planar;

    if (n >= 4) {
        for (std::size_t k = 0; k < n; ++k) {
            for (std::size_t j = k + 1; j < n; ++j) {
                if ((j - k) == 1 || (k == 0 && j == n - 1))
                    continue;
                const PolylineMinDistance md = polyline_min_distance(side_lines[k], side_lines[j]);
                if (md.distance <= tolerance_mm) {
                    rep.self_intersects = true;
                    return fail("self_intersection",
                                "non-adjacent perimeter sides " + std::to_string(k) + " and " +
                                    std::to_string(j) + " in loop order approach/intersect to " +
                                    std::to_string(md.distance) + " mm (<= tolerance " +
                                    std::to_string(tolerance_mm) + " mm)");
                }
            }
        }
    }

    for (std::size_t k = 0; k < n; ++k) {
        const std::size_t kn = (k + 1) % n;
        bool overlaps = false;
        const double d = adjacent_overlap_distance(side_lines[k], side_lines[kn], ord_in[kn],
                                                   tolerance_mm, &overlaps);
        if (overlaps) {
            rep.self_intersects = true;
            return fail("adjacent_overlap", "adjacent perimeter sides " + std::to_string(k) +
                                                " and " + std::to_string(kn) +
                                                " overlap/fold back away from their shared "
                                                "joint (min overlap distance " +
                                                std::to_string(d) + " mm <= tolerance " +
                                                std::to_string(tolerance_mm) + " mm)");
        }
    }

    if (require_nonplanar && rep.is_planar) {
        return fail("loop_is_planar",
                    "closed chain is planar within tolerance (max plane deviation " +
                        std::to_string(rep.planarity_max_dev_mm) + " mm <= " +
                        std::to_string(tolerance_mm) + " mm) but nonplanar geometry is required");
    }

    rep.ok = true;
    rep.reason_code = "ok";
    rep.reason = "ok";
    return rep;
}

} // namespace boundary_patch
