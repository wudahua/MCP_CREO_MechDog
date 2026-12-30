// Offline pure-C++17 tests for native/wireframe_chain_math.h (FEAT-271 Task 2.1).
// Zero Creo Toolkit dependencies; units are mm. Mirrored by Python unit tests in
// tests/unit/test_feat271_task21_wireframe.py (same reason codes on same vectors).

#include "wireframe_chain_math.h"

#include <cmath>
#include <cstdio>
#include <limits>
#include <string>
#include <vector>

using mechdog::wireframe_math::BranchCandidate;
using mechdog::wireframe_math::ChainReport;
using mechdog::wireframe_math::chord_unit3;
using mechdog::wireframe_math::segment_segment_dist;
using mechdog::wireframe_math::SegmentInput;
using mechdog::wireframe_math::select_intersect_branches;
using mechdog::wireframe_math::validate_chain;

namespace {

int failures = 0;
int checks = 0;

void check(bool ok, const char *expr, int line) {
    ++checks;
    if (!ok) {
        ++failures;
        std::fprintf(stderr, "CHECK FAILED at line %d: %s\n", line, expr);
    }
}

#define CHECK(...) check((__VA_ARGS__), #__VA_ARGS__, __LINE__)

using P3 = std::array<double, 3>;

SegmentInput seg(const std::string &kind, int id, P3 a, P3 b, const std::string &dir = "auto") {
    SegmentInput s;
    s.kind = kind;
    s.id = id;
    s.start_mm = a;
    s.end_mm = b;
    s.direction = dir;
    return s;
}

std::vector<int> sorted_copy(std::vector<int> v) {
    std::sort(v.begin(), v.end());
    return v;
}

bool near(double a, double b, double eps = 1e-9) {
    return std::abs(a - b) <= eps;
}

BranchCandidate br(int id, P3 a, P3 b, bool len_known = true, double len = 10.0) {
    BranchCandidate c;
    c.curve_id = id;
    c.start_mm = a;
    c.end_mm = b;
    c.length_known = len_known;
    c.length_mm = len;
    return c;
}

} // namespace

int main() {
    {
        using mechdog::wireframe_math::validate_perimeter;
        const P3 a{0, 0, 0}, b{10, 0, 0}, c{10, 10, 0}, d{0, 10, 1};
        const std::vector<SegmentInput> first{seg("curve", 1, a, b), seg("curve", 2, b, c)};
        CHECK(validate_perimeter(
                  first, {seg("curve", 3, d, a, "reverse"), seg("curve", 4, c, d, "reverse")}, 0.01)
                  .passed);
        // Both rails independently valid, but an opposite chord crosses AB.
        const P3 x{0, -10, 0};
        CHECK(
            validate_perimeter(first, {seg("curve", 3, a, x), seg("curve", 4, x, c)}, 0.01).code ==
            "CHAIN_SELF_INTERSECTING");
        CHECK(validate_perimeter(first, first, 0.01).passed == false);
    }
    // 1. Open chain auto direction alignment and explicit direction conflicts.
    {
        // seg1 stored C<-B (start=B, end=C would be forward; here start=C, end=B so
        // traversal B->C must reverse it).
        auto r = validate_chain({seg("curve", 10, {0, 0, 0}, {20, 0, 0}),
                                 seg("edge", 11, {40, 0, 0}, {20, 0, 0}),
                                 seg("curve", 12, {40, 0, 0}, {40, 30, 5})},
                                0.01, false);
        CHECK(r.passed && r.code == "ok");
        CHECK(r.members.size() == 3);
        CHECK(!r.members[0].reversed && r.members[1].reversed && !r.members[2].reversed);
        CHECK(r.start_mm == P3{0, 0, 0} && r.end_mm == P3{40, 30, 5});
        CHECK(r.closure_gap_known && r.endpoint_relation() == "open" && !r.closed);
        CHECK(r.closure_gap_mm > 0.0 && r.closure_gap_mm < 1e9);

        auto c0 = validate_chain({seg("curve", 10, {0, 0, 0}, {20, 0, 0}, "reverse"),
                                  seg("curve", 11, {20, 0, 0}, {40, 0, 0})},
                                 0.01, false);
        CHECK(!c0.passed && c0.code == "CHAIN_DIRECTION_CONFLICT");
        CHECK(c0.conflict_position == 0 && c0.members.empty() && !c0.closure_gap_known);

        auto c1 = validate_chain({seg("curve", 10, {0, 0, 0}, {20, 0, 0}),
                                  seg("curve", 11, {40, 0, 0}, {20, 0, 0}, "forward")},
                                 0.01, false);
        CHECK(!c1.passed && c1.code == "CHAIN_DIRECTION_CONFLICT");
        CHECK(c1.conflict_position == 1 && c1.failure_index == 1);
    }

    // 2. Non-planar closed four-sided wireframe (skew quad) closure + parameter flips.
    const P3 A{0, 0, 0}, B{50, 0, 0}, C{50, 40, 20}, D{0, 40, 35};
    {
        auto r = validate_chain({seg("curve", 1, A, B), seg("curve", 2, B, C),
                                 seg("curve", 3, C, D), seg("curve", 4, D, A)},
                                0.01, true);
        CHECK(r.passed && r.code == "ok" && r.closed && r.endpoint_relation() == "closed");
        CHECK(r.closure_gap_known && r.closure_gap_mm <= 1e-12);
        CHECK(r.junction_gaps_mm.size() == 3);
        CHECK(r.global_reversal_equivalent);

        // w_bc stored C->B, w_cd stored D->C; auto must flip both.
        auto mixed = validate_chain({seg("curve", 1, A, B), seg("curve", 2, C, B),
                                     seg("curve", 3, C, D), seg("curve", 4, D, A)},
                                    0.01, true);
        CHECK(mixed.passed);
        CHECK(!mixed.members[0].reversed && mixed.members[1].reversed &&
              !mixed.members[2].reversed && !mixed.members[3].reversed);

        auto open_req = validate_chain({seg("curve", 1, A, B), seg("curve", 2, B, C),
                                        seg("curve", 3, C, D), seg("curve", 4, D, A)},
                                       0.01, false);
        CHECK(!open_req.passed && open_req.code == "CHAIN_CLOSED_UNEXPECTED");
        CHECK(open_req.closed && open_req.endpoint_relation() == "closed");

        // Segment 0 pinned "forward" in closed cycle vs "reverse" direction flip.
        auto rev_pin = validate_chain({seg("curve", 1, A, B, "reverse"), seg("curve", 4, A, D),
                                       seg("curve", 3, C, D), seg("curve", 2, B, C)},
                                      0.01, true);
        CHECK(rev_pin.passed && !rev_pin.global_reversal_equivalent);
        CHECK(rev_pin.members[0].reversed && !rev_pin.members[1].reversed &&
              rev_pin.members[2].reversed && rev_pin.members[3].reversed);
    }

    // 3. Two-segment lens closed loop (both native A->B vs opposite B->A).
    {
        auto lens = validate_chain({seg("curve", 21, A, B), seg("curve", 22, A, B)}, 0.01, true);
        CHECK(lens.passed && !lens.members[0].reversed && lens.members[1].reversed);
    }

    // 4. Closed-loop tolerance boundary (cluster merge threshold == tolerance_mm).
    {
        // Third edge returns to (0, gap, 0): at gap == tol endpoints merge in one
        // cluster and pass; at gap > tol endpoints stay distinct open ends -> LOOP_OPEN.
        const double inside = 0.05 - 1e-9;
        const double outside = 0.05 + 1e-4;
        auto ok = validate_chain({seg("curve", 31, {0, 0, 0}, {20, 0, 0}),
                                  seg("curve", 32, {20, 0, 0}, {40, 0, 0}),
                                  seg("curve", 33, {40, 0, 0}, {0, inside, 0})},
                                 0.05, true);
        CHECK(ok.passed && ok.closure_gap_known && ok.closure_gap_mm <= 0.05);

        auto ng = validate_chain({seg("curve", 31, {0, 0, 0}, {20, 0, 0}),
                                  seg("curve", 32, {20, 0, 0}, {40, 0, 0}),
                                  seg("curve", 33, {40, 0, 0}, {0, outside, 0})},
                                 0.05, true);
        CHECK(!ng.passed && ng.code == "CHAIN_LOOP_OPEN");
        CHECK(!ng.closed && ng.endpoint_relation() == "open" && !ng.closure_gap_known);
        CHECK(ng.junction_gaps_mm.empty());
        CHECK(ng.open_end_nearest_gap_mm >= 0.0);
    }

    // 5. Disconnected / non-copoint chains, branching hubs, duplicates, collapsed members.
    {
        auto disc = validate_chain(
            {seg("curve", 41, {0, 0, 0}, {10, 0, 0}), seg("curve", 42, {100, 0, 0}, {110, 0, 0})},
            0.01, false);
        CHECK(!disc.passed && disc.code == "CHAIN_DISCONNECTED");
        CHECK(disc.component_count == 2 && disc.component_indices_known);
        CHECK(near(disc.min_cross_component_gap_mm, 90.0));
        // Nearest pair of degree-1 endpoints are the two free ends of segment 0 (10 mm apart).
        CHECK(near(disc.open_end_nearest_gap_mm, 10.0));
        CHECK(!disc.closure_gap_known && disc.members.empty());

        // Two disjoint closed loops under closed=true -> CHAIN_DISCONNECTED.
        auto loops = validate_chain({seg("curve", 43, {0, 0, 0}, {10, 0, 0}),
                                     seg("curve", 44, {10, 0, 0}, {0, 0, 0}),
                                     seg("curve", 45, {100, 0, 0}, {110, 0, 0}),
                                     seg("curve", 46, {110, 0, 0}, {100, 0, 0})},
                                    0.01, true);
        CHECK(!loops.passed && loops.code == "CHAIN_DISCONNECTED");
        // NOTE: seg 43 and seg 44 have identical endpoints but distinct ids, forming
        // a lens pair; component separation is what is asserted here.

        // Star hub with 3 incident segment ends at origin (non-simple / non-copoint).
        auto star = validate_chain({seg("curve", 51, {-10, 0, 0}, {0, 0, 0}),
                                    seg("curve", 52, {0, 0, 0}, {10, 0, 0}),
                                    seg("curve", 53, {0, 10, 0}, {0, 0, 0})},
                                   0.01, false);
        CHECK(!star.passed && star.code == "CHAIN_BRANCHING_VERTEX");
        CHECK(star.branch_vertex_known && star.branch_vertex_degree == 3);
        CHECK(star.branch_vertex_incident_indices == std::vector<int>({0, 1, 2}));

        auto dup = validate_chain({seg("curve", 61, {0, 0, 0}, {10, 0, 0}),
                                   seg("curve", 62, {10, 0, 0}, {20, 0, 0}),
                                   seg("curve", 61, {20, 0, 0}, {30, 0, 0})},
                                  0.01, false);
        CHECK(!dup.passed && dup.code == "CHAIN_DUPLICATE_MEMBER" && dup.failure_index == 2);

        // Same numeric id on curve vs edge are different items -> NOT duplicate.
        auto kind_distinct = validate_chain(
            {seg("curve", 61, {0, 0, 0}, {10, 0, 0}), seg("edge", 61, {10, 0, 0}, {20, 0, 0})},
            0.01, false);
        CHECK(kind_distinct.passed);

        auto collapsed = validate_chain(
            {seg("curve", 71, {0, 0, 0}, {10, 0, 0}), seg("curve", 72, {10, 0, 0}, {10.002, 0, 0})},
            0.01, false);
        CHECK(!collapsed.passed && collapsed.code == "CHAIN_COLLAPSED_MEMBER");
        CHECK(collapsed.failure_index == 1);
    }

    // 6. Out-of-order submission refused with advisory only; never auto-reordered.
    {
        auto ord = validate_chain(
            {seg("curve", 81, A, B), seg("curve", 82, C, {40, 10, 30}), seg("curve", 83, B, C)},
            0.01, false);
        // Path A->B->C->P has segments [AB, CP, BC]: connected via C, out of order.
        CHECK(!ord.passed && ord.code == "CHAIN_ORDER_MISMATCH");
        CHECK(ord.conflict_position == 0 && ord.members.empty() && !ord.closure_gap_known);
        CHECK(ord.suggested_order_indices.size() == 3);
        CHECK(sorted_copy(ord.suggested_order_indices) == std::vector<int>({0, 1, 2}));
    }

    // 7. Tolerance bridging (diameter > 2*tol) refused rather than merged.
    {
        auto bridge_amb = validate_chain({seg("curve", 91, {0, 0, 0}, {-10, 0, 0}),
                                          seg("curve", 92, {0.09, 0, 0}, {10, 10, 0}),
                                          seg("curve", 93, {0.18, 0, 0}, {10, -10, 0}),
                                          seg("curve", 94, {0.27, 0, 0}, {0, 0, 50})},
                                         0.1, false);
        CHECK(!bridge_amb.passed && bridge_amb.code == "CHAIN_JUNCTION_AMBIGUOUS");
        CHECK(bridge_amb.branch_vertex_known);
        CHECK(near(bridge_amb.branch_vertex_diameter_mm, 0.27, 1e-9));
        CHECK(bridge_amb.branch_vertex_diameter_mm > 2.0 * 0.1);
        CHECK(bridge_amb.members.empty() && !bridge_amb.closure_gap_known);
    }

    // 8. Bow-tie self-crossing closed loop refused via straight chord distances.
    {
        auto bow = validate_chain(
            {seg("curve", 101, {0, 0, 0}, {10, 10, 0}), seg("curve", 102, {10, 10, 0}, {0, 10, 0}),
             seg("curve", 103, {0, 10, 0}, {10, 0, 0}), seg("curve", 104, {10, 0, 0}, {0, 0, 0})},
            0.01, true);
        CHECK(!bow.passed && bow.code == "CHAIN_SELF_INTERSECTING");
        CHECK(bow.self_crossing_pair == std::vector<int>({0, 2}));
        CHECK(bow.self_crossing_chord_distance_mm >= 0.0 &&
              bow.self_crossing_chord_distance_mm < 1e-6);
        CHECK(!bow.closure_gap_known && bow.junction_gaps_mm.empty());
    }

    // 9. Input boundary codes (tolerance, size, kind, id, NaN, direction string).
    {
        const std::vector<SegmentInput> base = {seg("curve", 1, {0, 0, 0}, {10, 0, 0}),
                                                seg("curve", 2, {10, 0, 0}, {20, 0, 0})};
        CHECK(validate_chain(base, 0.0, false).code == "CHAIN_TOLERANCE_INVALID");
        CHECK(validate_chain(base, -1.0, false).code == "CHAIN_TOLERANCE_INVALID");
        CHECK(validate_chain(base, 1000.1, false).code == "CHAIN_TOLERANCE_INVALID");
        CHECK(validate_chain(base, std::numeric_limits<double>::quiet_NaN(), false).code ==
              "CHAIN_TOLERANCE_INVALID");
        CHECK(validate_chain({base[0]}, 0.01, false).code == "CHAIN_SIZE_INVALID");
        CHECK(validate_chain(std::vector<SegmentInput>(257, base[0]), 0.01, false).code ==
              "CHAIN_SIZE_INVALID");
        CHECK(
            validate_chain({seg("surface", 1, {0, 0, 0}, {10, 0, 0}), base[1]}, 0.01, false).code ==
            "CHAIN_MEMBER_KIND_INVALID");
        CHECK(
            validate_chain({seg("curve", -1, {0, 0, 0}, {10, 0, 0}), base[1]}, 0.01, false).code ==
            "CHAIN_MEMBER_ID_INVALID");
        CHECK(validate_chain(
                  {seg("curve", 1, {0, 0, 0}, {std::numeric_limits<double>::infinity(), 0, 0}),
                   base[1]},
                  0.01, false)
                  .code == "CHAIN_MEMBER_NONFINITE");
        CHECK(validate_chain({seg("curve", 1, {0, 0, 0}, {10, 0, 0}, "sideways"), base[1]}, 0.01,
                             false)
                  .code == "CHAIN_DIRECTION_MODE_INVALID");
    }

    // 10. Branch selection policies, tie and margin boundaries.
    {
        const std::vector<BranchCandidate> two = {br(501, {0, 0, 0}, {2, 0, 0}),
                                                  br(502, {8, 0, 0}, {10, 0, 0})};
        auto empty = select_intersect_branches({}, "all_branches", nullptr, 0.5);
        CHECK(!empty.passed && empty.code == "INTERSECT_BRANCH_EMPTY" && empty.never_merged);

        auto all = select_intersect_branches(two, "all_branches", nullptr, 0.5);
        CHECK(all.passed && all.code == "ok" && all.selected_curve_ids.size() == 2);
        CHECK(all.multiple_branches && all.ambiguous && !all.unique_branch_resolved);

        auto req_fail = select_intersect_branches(two, "require_single", nullptr, 0.5);
        CHECK(!req_fail.passed && req_fail.code == "INTERSECT_BRANCH_AMBIGUOUS");
        CHECK(req_fail.selected_curve_ids.empty() && req_fail.ambiguous);
        auto req_ok = select_intersect_branches({two[0]}, "require_single", nullptr, 0.5);
        CHECK(req_ok.passed && req_ok.unique_branch_resolved &&
              req_ok.selected_curve_ids == std::vector<int>({501}));

        // midpoints at x=1 and x=9; near=0.6? Use near=(1.4,0,0): d1=0.4, d2=7.6 -> gap=7.2.
        P3 near_far{1.4, 0, 0};
        auto pick = select_intersect_branches(two, "nearest_midpoint", &near_far, 0.5);
        CHECK(pick.passed && pick.selected_curve_ids == std::vector<int>({501}));
        CHECK(pick.distances_known && near(pick.distances_mm[0], 0.4));
        CHECK(pick.margin_gap_known && near(pick.margin_gap_mm, 7.2, 1e-9));

        // Midpoint equidistant tie -> gap 0 <= margin -> refused even with unique ids.
        P3 mid_tie{5.0, 0, 0};
        auto tie = select_intersect_branches(two, "nearest_midpoint", &mid_tie, 0.5);
        CHECK(!tie.passed && tie.code == "INTERSECT_BRANCH_SELECTION_AMBIGUOUS");
        CHECK(tie.selected_curve_ids.empty() && tie.never_merged);

        // Exact margin gap boundary: near=(1.4,0,0) with branches midpoints x=1 and x=2.8?
        // Simpler: near=(0,0,0), branch midpoints x=2 (d=2) and x=4 (d=4) -> gap = 2.
        const std::vector<BranchCandidate> b24 = {br(601, {1, 0, 0}, {3, 0, 0}),
                                                  br(602, {3, 0, 0}, {5, 0, 0})};
        P3 zero{0, 0, 0};
        CHECK(!select_intersect_branches(b24, "nearest_midpoint", &zero, 2.0).passed &&
              select_intersect_branches(b24, "nearest_midpoint", &zero, 2.0).code ==
                  "INTERSECT_BRANCH_SELECTION_AMBIGUOUS");
        CHECK(select_intersect_branches(b24, "nearest_midpoint", &zero, 1.999).passed);

        CHECK(select_intersect_branches(two, "nearest_midpoint", nullptr, 0.5).code ==
              "INTERSECT_BRANCH_INPUT_INVALID");
        CHECK(select_intersect_branches(two, "nearest_midpoint", &zero, 0.0).code ==
              "INTERSECT_BRANCH_INPUT_INVALID");
        CHECK(select_intersect_branches(two, "unknown_policy", nullptr, 0.5).code ==
              "INTERSECT_BRANCH_POLICY_INVALID");
        CHECK(select_intersect_branches({two[0], two[0]}, "all_branches", nullptr, 0.5).code ==
              "INTERSECT_BRANCH_INPUT_INVALID");
        BranchCandidate bad_len = br(603, {0, 0, 0}, {1, 0, 0}, true, -3.0);
        CHECK(select_intersect_branches({bad_len}, "all_branches", nullptr, 0.5).code ==
              "INTERSECT_BRANCH_INPUT_INVALID");
    }

    // 11. Elementary geometry helpers.
    {
        P3 u{};
        CHECK(chord_unit3({0, 0, 0}, {0, 3, 4}, u) && near(u[1], 0.6) && near(u[2], 0.8));
        CHECK(!chord_unit3({1, 1, 1}, {1, 1, 1}, u));
        CHECK(near(segment_segment_dist({0, 0, 0}, {10, 0, 0}, {5, -5, 0}, {5, 5, 0}), 0.0, 1e-9));
        CHECK(near(segment_segment_dist({0, 0, 0}, {10, 0, 0}, {5, 0, 3}, {15, 0, 3}), 3.0, 1e-9));
    }

    std::printf("wireframe_chain_math C++ checks=%d failures=%d\n", checks, failures);
    return failures == 0 ? 0 : 1;
}
