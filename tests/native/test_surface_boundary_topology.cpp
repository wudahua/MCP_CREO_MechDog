// FEAT-271 Task 3.1 offline C++ tests for boundary_patch N-edge closed-chain topology.
#include "surface_boundary_topology.h"

#include <cmath>
#include <iostream>
#include <limits>
#include <string>
#include <vector>

using namespace boundary_patch;

static int checks = 0;
static int failures = 0;

static void check(bool ok, const std::string &name) {
    ++checks;
    if (!ok) {
        ++failures;
        std::cout << "[FAIL] " << name << "\n";
    }
}

static Point3 operator+(const Point3 &a, const Point3 &b) {
    return {a[0] + b[0], a[1] + b[1], a[2] + b[2]};
}
static Point3 operator-(const Point3 &a, const Point3 &b) {
    return {a[0] - b[0], a[1] - b[1], a[2] - b[2]};
}
static Point3 operator*(const Point3 &a, double s) {
    return {a[0] * s, a[1] * s, a[2] * s};
}

static ChainSegment make_side(int id, Point3 a, Point3 b, Point3 bulge, int samples = 17) {
    ChainSegment s;
    s.id = id;
    s.start = a;
    s.end = b;
    if (samples >= 2) {
        for (int k = 0; k < samples; ++k) {
            const double t = static_cast<double>(k) / (samples - 1);
            const Point3 base = a + (b - a) * t;
            s.polyline.push_back(base + bulge * std::sin(3.14159265358979323846 * t));
        }
        s.polyline.front() = a;
        s.polyline.back() = b;
    }
    return s;
}

static std::vector<ChainSegment> pentagon_sides() {
    const Point3 p0{0.0, 0.0, 0.0};
    const Point3 p1{50.0, 0.0, 4.0};
    const Point3 p2{34.0, 40.0, 16.0};
    const Point3 p3{-12.0, 36.0, -6.0};
    const Point3 p4{-8.0, 8.0, 12.0};
    return {
        make_side(101, p0, p1, {0.0, -9.0, 8.0}), make_side(102, p1, p2, {8.0, 0.0, -9.0}),
        make_side(103, p2, p3, {0.0, 6.0, 11.0}), make_side(104, p3, p4, {-7.0, 0.0, -8.0}),
        make_side(105, p4, p0, {5.0, -4.0, 9.0}),
    };
}

static bool order_forms_continuous_loop(const std::vector<ChainSegment> &segs,
                                        const ChainReport &rep) {
    if (rep.order.size() != segs.size())
        return false;
    std::vector<bool> seen(segs.size(), false);
    double max_joint_gap = 0.0;
    for (std::size_t k = 0; k < rep.order.size(); ++k) {
        const ChainLink &lk = rep.order[k];
        if (lk.input_index >= segs.size() || seen[lk.input_index])
            return false;
        seen[lk.input_index] = true;
        const ChainLink &next = rep.order[(k + 1) % rep.order.size()];
        const ChainSegment &s = segs[lk.input_index];
        const ChainSegment &ns = segs[next.input_index];
        const Point3 out_pt = lk.reversed ? s.start : s.end;
        const Point3 in_next = next.reversed ? ns.end : ns.start;
        const Point3 in_here = lk.reversed ? s.end : s.start;
        const std::size_t pk = (k + rep.order.size() - 1) % rep.order.size();
        const ChainLink &prev = rep.order[pk];
        const ChainSegment &ps = segs[prev.input_index];
        const Point3 out_prev = prev.reversed ? ps.start : ps.end;
        const double expected_gap = chain_detail::dist3(out_prev, in_here);
        if (std::fabs(lk.join_gap_mm - expected_gap) > 1e-9)
            return false;
        max_joint_gap = std::max(max_joint_gap, chain_detail::dist3(out_pt, in_next));
    }
    if (std::fabs(max_joint_gap - rep.max_gap_mm) > 1e-9)
        return false;
    return max_joint_gap <= rep.tolerance_mm && rep.order[0].input_index == 0 &&
           !rep.order[0].reversed;
}

int main() {
    // 1. Legacy 4-curve layout() regression stays byte-compatible in behavior.
    {
        std::vector<Curve> c = {{1, {0, 0, 0}, {10, 0, 0}},
                                {2, {10, 0, 0}, {10, 10, 1}},
                                {3, {0, 10, 0}, {10, 10, 1}},
                                {4, {0, 0, 0}, {0, 10, 0}}};
        const Layout a = layout(c, 0.01);
        check(a.sides[0][0] == 0 && a.sides[0][1] == 2 && a.sides[1][0] == 3 && a.sides[1][1] == 1,
              "legacy_layout_sides");
        check(!a.reverse[0] && !a.reverse[1] && !a.reverse[2] && !a.reverse[3],
              "legacy_layout_reverse");
        check(a.max_gap <= 0.01, "legacy_layout_gap");
    }

    // 2. Valid nonplanar 3-edge curved loop.
    {
        auto s0 = make_side(1, {0, 0, 0}, {40, 5, 4}, {0.0, -8.0, 10.0});
        auto s1 = make_side(2, {40, 5, 4}, {12, 38, 12}, {6.0, 4.0, -9.0});
        auto s2 = make_side(3, {12, 38, 12}, {0, 0, 0}, {-6.0, 3.0, 11.0});
        std::vector<ChainSegment> tri = {s0, s1, s2};
        const ChainReport r = analyze_closed_chain(tri, 0.01, true);
        check(r.ok && r.reason_code == "ok" && r.n_sides == 3, "valid_3edge_nonplanar");
        check(r.planarity_known && !r.is_planar && r.planarity_max_dev_mm > 3.0,
              "valid_3edge_nonplanar_deviation");
        check(r.closed_within_tolerance && r.max_gap_known && r.max_gap_mm <= 0.01,
              "valid_3edge_closed_within_tol");
        check(r.order.size() == 3 && order_forms_continuous_loop(tri, r),
              "valid_3edge_order_continuous");
    }

    // 3. Valid nonplanar 4-edge and 5-edge loops, straight pentagon and 8-edge loop.
    {
        auto tri = std::vector<ChainSegment>{
            make_side(11, {0, 0, 0}, {30, 0, 5}, {0, -6, 9}),
            make_side(12, {30, 0, 5}, {30, 30, -4}, {6, 0, 8}),
            make_side(13, {30, 30, -4}, {0, 30, 12}, {0, 6, -7}),
            make_side(14, {0, 30, 12}, {0, 0, 0}, {-5, 0, 10}),
        };
        check(analyze_closed_chain(tri, 0.01, true).ok, "valid_4edge_nonplanar");
    }
    {
        std::vector<Point3> v = {{40.0, 0.0, 0.0},
                                 {12.0, 38.0, 7.0},
                                 {-30.0, 24.0, -5.0},
                                 {-34.0, -18.0, 9.0},
                                 {8.0, -36.0, 3.0}};
        std::vector<ChainSegment> straight5;
        for (int i = 0; i < 5; ++i)
            straight5.push_back(make_side(200 + i, v[i], v[(i + 1) % 5], {0, 0, 0}, 2));
        const ChainReport r = analyze_closed_chain(straight5, 0.01, true);
        check(r.ok && r.is_planar_known && !r.is_planar, "valid_5edge_straight_nonplanar");

        auto curved5 = pentagon_sides();
        const ChainReport r5 = analyze_closed_chain(curved5, 0.01, true);
        check(r5.ok && r5.order.size() == 5 && order_forms_continuous_loop(curved5, r5),
              "valid_5edge_curved_nonplanar");
    }
    {
        std::vector<ChainSegment> oct;
        for (int i = 0; i < 8; ++i) {
            const double a0 = 2.0 * 3.14159265358979323846 * i / 8.0;
            const double a1 = 2.0 * 3.14159265358979323846 * (i + 1) / 8.0;
            const Point3 p0{50.0 * std::cos(a0), 50.0 * std::sin(a0), (i % 2 == 0) ? 0.0 : 8.0};
            const Point3 p1{50.0 * std::cos(a1), 50.0 * std::sin(a1),
                            ((i + 1) % 2 == 0) ? 0.0 : 8.0};
            oct.push_back(make_side(300 + i, p0, p1, {0, 0, (i % 2 == 0) ? 3.0 : -3.0}));
        }
        check(analyze_closed_chain(oct, 0.01, true).ok, "valid_8edge_nonplanar");
    }

    // 4. Shuffled input order and flipped start/end recover one directed cycle.
    {
        auto base = pentagon_sides();
        std::vector<ChainSegment> perm = {base[3], base[0], base[4], base[1], base[2]};
        const int flip_mask = 0x15; // flip positions 0, 2, 4 in perm
        std::vector<ChainSegment> mixed = perm;
        for (int i = 0; i < 5; ++i) {
            if (flip_mask & (1 << i)) {
                std::swap(mixed[i].start, mixed[i].end);
                std::reverse(mixed[i].polyline.begin(), mixed[i].polyline.end());
            }
        }
        const ChainReport r = analyze_closed_chain(mixed, 0.01, true);
        check(r.ok && r.order.size() == 5, "shuffled_flipped_5edge_ok");
        check(order_forms_continuous_loop(mixed, r), "shuffled_flipped_joint_gaps_honest");
        bool rev_seen = false;
        for (const auto &lk : r.order)
            rev_seen = rev_seen || lk.reversed;
        check(rev_seen, "shuffled_flipped_sets_reversed_flags");
    }

    // 5. Closure tolerance boundaries: exact measured max_gap_mm, never fabricated.
    {
        auto pent = pentagon_sides();
        pent[1].start[0] += 0.008; // 0.8 * tol at joint p1
        const ChainReport ok_gap = analyze_closed_chain(pent, 0.01, true);
        check(ok_gap.ok && ok_gap.max_gap_known && std::fabs(ok_gap.max_gap_mm - 0.008) < 1e-9,
              "closure_gap_0_8tol_accepted_exact_max_gap");

        auto pent2 = pentagon_sides();
        pent2[1].start[0] += 0.015; // 1.5 * tol
        const ChainReport bad_gap = analyze_closed_chain(pent2, 0.01, true);
        check(!bad_gap.ok && bad_gap.reason_code == "open_chain" &&
                  !bad_gap.closed_within_tolerance,
              "closure_gap_1_5tol_open_chain");
        check(bad_gap.max_gap_known && std::fabs(bad_gap.max_gap_mm - 0.015) < 1e-9,
              "closure_gap_1_5tol_measured_not_zero");
    }

    // 6. Missing side, disconnected loops, branching stars and self-closed curves.
    {
        auto pent = pentagon_sides();
        pent.pop_back();
        const ChainReport r = analyze_closed_chain(pent, 0.01, false, 3, 200);
        check(!r.ok && r.reason_code == "open_chain" && r.max_gap_known && r.max_gap_mm > 0.01,
              "missing_side_open_chain");

        auto t1 = std::vector<ChainSegment>{make_side(1, {0, 0, 0}, {10, 0, 0}, {0, 0, 0}, 2),
                                            make_side(2, {10, 0, 0}, {0, 10, 0}, {0, 0, 0}, 2),
                                            make_side(3, {0, 10, 0}, {0, 0, 0}, {0, 0, 0}, 2)};
        auto t2 = std::vector<ChainSegment>{make_side(4, {100, 0, 0}, {110, 0, 0}, {0, 0, 0}, 2),
                                            make_side(5, {110, 0, 0}, {100, 10, 0}, {0, 0, 0}, 2),
                                            make_side(6, {100, 10, 0}, {100, 0, 0}, {0, 0, 0}, 2)};
        t1.insert(t1.end(), t2.begin(), t2.end());
        const ChainReport dis = analyze_closed_chain(t1, 0.01);
        check(!dis.ok && dis.reason_code == "open_chain" && dis.max_gap_known &&
                  dis.max_gap_mm > 50.0,
              "two_disconnected_loops_rejected");
    }
    {
        std::vector<ChainSegment> star3 = {make_side(1, {0, 0, 0}, {10, 0, 0}, {0, 0, 0}, 2),
                                           make_side(2, {0, 0, 0}, {0, 10, 0}, {0, 0, 0}, 2),
                                           make_side(3, {0, 0, 0}, {-10, 0, 0}, {0, 0, 0}, 2)};
        const ChainReport r3 = analyze_closed_chain(star3, 0.01);
        check(!r3.ok && r3.reason_code == "branching_vertex", "star_3_way_branching_vertex");

        std::vector<ChainSegment> star4 = star3;
        star4.push_back(make_side(4, {0, 0, 0}, {0, -10, 0}, {0, 0, 0}, 2));
        check(analyze_closed_chain(star4, 0.01).reason_code == "branching_vertex",
              "star_4_way_branching_vertex");

        ChainSegment closed;
        closed.id = 9;
        closed.start = {0, 0, 0};
        closed.end = {0, 0, 0};
        for (int k = 0; k <= 16; ++k) {
            const double a = 2.0 * 3.14159265358979323846 * k / 16.0;
            closed.polyline.push_back({10.0 * std::cos(a), 10.0 * std::sin(a), 0.0});
        }
        std::vector<ChainSegment> with_closed = {
            closed, make_side(10, {20, 0, 0}, {30, 0, 0}, {0, 0, 0}, 2),
            make_side(11, {30, 0, 0}, {20, 10, 0}, {0, 0, 0}, 2)};
        check(analyze_closed_chain(with_closed, 0.01).reason_code == "branching_vertex",
              "closed_single_curve_self_vertex_rejected");
    }

    // 7. Duplicate ids, non-finite values, degenerate short edges and bounds.
    {
        auto pent = pentagon_sides();
        pent[2].id = pent[0].id;
        check(analyze_closed_chain(pent, 0.01).reason_code == "duplicate_edge",
              "duplicate_edge_id_rejected");

        auto bad_nan = pentagon_sides();
        bad_nan[0].start[1] = std::numeric_limits<double>::quiet_NaN();
        check(analyze_closed_chain(bad_nan, 0.01).reason_code == "non_finite_endpoint",
              "nan_endpoint_rejected");
        auto bad_inf = pentagon_sides();
        bad_inf[1].polyline[3][2] = std::numeric_limits<double>::infinity();
        check(analyze_closed_chain(bad_inf, 0.01).reason_code == "non_finite_endpoint",
              "inf_polyline_rejected");

        ChainSegment tiny;
        tiny.id = 77;
        tiny.start = {0, 0, 0};
        tiny.end = {0, 0, 0};
        std::vector<ChainSegment> short_chain = {
            tiny, make_side(78, {0, 0, 0}, {10, 0, 0}, {0, 0, 0}, 2),
            make_side(79, {10, 0, 0}, {0, 10, 0}, {0, 0, 0}, 2)};
        check(analyze_closed_chain(short_chain, 0.01).reason_code == "short_edge",
              "short_edge_rejected");

        auto tri = std::vector<ChainSegment>{make_side(1, {0, 0, 0}, {40, 0, 0}, {0, 0, 0}, 2),
                                             make_side(2, {40, 0, 0}, {0, 30, 5}, {0, 0, 0}, 2),
                                             make_side(3, {0, 30, 5}, {0, 0, 0}, {0, 0, 0}, 2)};
        for (double bad_tol : {0.0, -0.1, std::numeric_limits<double>::quiet_NaN(),
                               std::numeric_limits<double>::infinity(), 10.5}) {
            check(analyze_closed_chain(tri, bad_tol).reason_code == "invalid_tolerance",
                  "invalid_tolerance_" + std::to_string(bad_tol));
        }
        check(analyze_closed_chain(tri, 10.0).ok, "max_tolerance_10mm_accepted");
        check(analyze_closed_chain(tri, 0.01, false, 2, 200).reason_code == "invalid_bounds",
              "invalid_min_sides_bounds");
        check(analyze_closed_chain(tri, 0.01).ok, "planar_tri_ok_by_default");
        std::vector<ChainSegment> two = {tri[0], tri[1]};
        check(analyze_closed_chain(two, 0.01).reason_code == "too_few_curves",
              "too_few_curves_rejected");
    }

    // 8. Count ceiling 200 and N=200 acceptance.
    {
        std::vector<ChainSegment> ring200;
        for (int i = 0; i < 201; ++i) {
            const double a0 = 2.0 * 3.14159265358979323846 * i / 200.0;
            const double a1 = 2.0 * 3.14159265358979323846 * (i + 1) / 200.0;
            ring200.push_back(make_side(500 + i, {100.0 * std::cos(a0), 100.0 * std::sin(a0), 0.0},
                                        {100.0 * std::cos(a1), 100.0 * std::sin(a1), 0.0},
                                        {0, 0, 0}, 2));
        }
        std::vector<ChainSegment> first200(ring200.begin(), ring200.begin() + 200);
        check(analyze_closed_chain(first200, 0.01).ok, "max_200_curves_accepted");
        check(analyze_closed_chain(ring200, 0.01).reason_code == "too_many_curves",
              "over_200_curves_rejected");
    }

    // 9. Non-adjacent self-intersection and adjacent fold-back overlap.
    {
        std::vector<ChainSegment> bowtie = {make_side(1, {0, 0, 0}, {40, 0, 0}, {0, 0, 0}, 2),
                                            make_side(2, {40, 0, 0}, {0, 40, 0}, {0, 0, 0}, 2),
                                            make_side(3, {0, 40, 0}, {40, 40, 0}, {0, 0, 0}, 2),
                                            make_side(4, {40, 40, 0}, {0, 0, 0}, {0, 0, 0}, 2)};
        const ChainReport b1 = analyze_closed_chain(bowtie, 0.01, false);
        check(!b1.ok && b1.reason_code == "self_intersection" && b1.self_intersects &&
                  b1.closed_within_tolerance,
              "bowtie_self_intersection_detected");
        const ChainReport b2 = analyze_closed_chain(bowtie, 0.01, true);
        check(!b2.ok && b2.reason_code == "self_intersection",
              "self_intersection_precedes_planar_check");

        std::vector<ChainSegment> foldback = {
            make_side(1, {0, 0, 0}, {20, 0, 0}, {0, 0, 0}, 2),
            make_side(2, {20, 0, 0}, {5, 0, 0}, {0, 0, 0}, 2),
            make_side(3, {5, 0, 0}, {0, 0, 0}, {0.0, 0.0, 8.0}, 17)};
        const ChainReport fb = analyze_closed_chain(foldback, 0.01, false);
        check(!fb.ok && fb.reason_code == "adjacent_overlap" && fb.self_intersects,
              "adjacent_foldback_overlap_detected");
    }

    // 10. Planar loop refusal only when require_nonplanar=true.
    {
        std::vector<ChainSegment> planar_tri = {make_side(1, {0, 0, 0}, {40, 0, 0}, {0, 0, 0}, 2),
                                                make_side(2, {40, 0, 0}, {20, 30, 0}, {0, 0, 0}, 2),
                                                make_side(3, {20, 30, 0}, {0, 0, 0}, {0, 0, 0}, 2)};
        check(analyze_closed_chain(planar_tri, 0.01, false).ok,
              "planar_triangle_allowed_when_nonplanar_not_required");
        const ChainReport rp = analyze_closed_chain(planar_tri, 0.01, true);
        check(!rp.ok && rp.reason_code == "loop_is_planar" && rp.is_planar &&
                  rp.closed_within_tolerance,
              "planar_triangle_rejected_when_nonplanar_required");
    }

    std::cout << "checks=" << checks << " failures=" << failures << "\n";
    return failures == 0 ? 0 : 1;
}
