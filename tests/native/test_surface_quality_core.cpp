// FEAT-099: execute native/surface_quality_core.h offline with analytic
// stand-ins for the kernel evaluators. No Creo, no Toolkit.
//
// Specimens (all millimetres):
//   * rectangular plate 100x60 and the same plate with a R10 hole: the
//     inward direction of every edge points into the plate, the hole edge's
//     inward points away from the hole centre (into the material);
//   * strip pairs: fitted (0 gap, 0 deg), a tapered gap 0.1..0.5 mm, a fold
//     growing 0..30 deg along the seam, a partial overlap 30..50 mm and two
//     strips too far apart;
//   * faces: plane, R20 cylinder, slowly bending parabolic cylinder and a
//     plane carrying one local Gaussian ripple.
// Each failed check prints its name and the process exits non-zero.
#include <cstdio>
#include <string>

#include "../../native/surface_quality_core.h"
#include "../../native/merged_seam_core.h"

using sq::v3;
using sq::Vec3;

static int failures = 0;

static void check(bool ok, const std::string &name) {
    if (!ok) {
        failures++;
        std::printf("FAIL %s\n", name.c_str());
    }
}

static bool near(double a, double b, double tolerance) {
    return std::fabs(a - b) <= tolerance;
}

static bool near3(const Vec3 &a, const Vec3 &b, double tolerance) {
    return near(a.x, b.x, tolerance) && near(a.y, b.y, tolerance) && near(a.z, b.z, tolerance);
}

// ---------------------------------------------------------------------------
// Planar face with an arbitrary frame and a trim predicate in UV.

struct Plane {
    Vec3 origin, u_axis, v_axis;
    std::function<bool(double, double)> trim; // strictly inside
};

static sq::FaceEval plane_face(const Plane &plane) {
    sq::FaceEval face;
    face.project = [plane](const Vec3 &p, double uv[2]) {
        const Vec3 d = p - plane.origin;
        uv[0] = sq::dot(d, plane.u_axis);
        uv[1] = sq::dot(d, plane.v_axis);
        return true;
    };
    face.eval = [plane](const double uv[2], Vec3 &point, Vec3 &du, Vec3 &dv, Vec3 &normal) {
        point = plane.origin + plane.u_axis * uv[0] + plane.v_axis * uv[1];
        du = plane.u_axis;
        dv = plane.v_axis;
        normal = sq::cross(du, dv);
        return true;
    };
    face.inside = [plane](const double uv[2]) { return plane.trim(uv[0], uv[1]) ? 1 : 0; };
    return face;
}

static sq::EdgeEval line_edge(const Vec3 &a, const Vec3 &b) {
    sq::EdgeEval edge;
    edge.length = sq::norm(b - a);
    edge.eval = [a, b](double t, Vec3 &point, Vec3 &tangent) {
        point = a + (b - a) * t;
        tangent = b - a;
        return true;
    };
    return edge;
}

static sq::EdgeEval circle_edge(const Vec3 &centre, double radius, bool clockwise) {
    sq::EdgeEval edge;
    edge.length = 2.0 * sq::kPi * radius;
    edge.eval = [centre, radius, clockwise](double t, Vec3 &point, Vec3 &tangent) {
        const double a = (clockwise ? -1.0 : 1.0) * 2.0 * sq::kPi * t;
        point = centre + v3(std::cos(a), std::sin(a), 0.0) * radius;
        tangent = v3(-std::sin(a), std::cos(a), 0.0) * (clockwise ? -1.0 : 1.0);
        return true;
    };
    return edge;
}

static const double kEps = 1e-9;

static void plate_frames() {
    // 100x60 plate on XY. Same plate seen with a flipped frame (normal -Z).
    auto rect = [](double u, double v) {
        return u > kEps && u < 100 - kEps && v > kEps && v < 60 - kEps;
    };
    const Plane up{v3(0, 0, 0), v3(1, 0, 0), v3(0, 1, 0), rect};
    const Plane down{v3(0, 0, 0), v3(0, 1, 0), v3(1, 0, 0),
                     [rect](double u, double v) { return rect(v, u); }};
    struct Case {
        const char *name;
        Vec3 a, b, inward;
    } cases[] = {
        {"bottom", v3(0, 0, 0), v3(100, 0, 0), v3(0, 1, 0)},
        {"bottom_reversed", v3(100, 0, 0), v3(0, 0, 0), v3(0, 1, 0)},
        {"right", v3(100, 0, 0), v3(100, 60, 0), v3(-1, 0, 0)},
        {"top", v3(100, 60, 0), v3(0, 60, 0), v3(0, -1, 0)},
        {"left_reversed", v3(0, 0, 0), v3(0, 60, 0), v3(1, 0, 0)},
    };
    for (const Plane *plane : {&up, &down}) {
        const sq::FaceEval face = plane_face(*plane);
        const std::string frame_name = plane == &up ? "up/" : "down/";
        for (const auto &item : cases) {
            const sq::EdgeFrame frame = sq::edge_frame(line_edge(item.a, item.b), face, 0.5);
            const std::string name = "plate/" + frame_name + item.name;
            check(frame.inward_ok, name + " inward_ok");
            check(near3(frame.inward, item.inward, 1e-9), name + " inward");
            check(near3(frame.point, (item.a + item.b) * 0.5, 1e-12), name + " midpoint");
            check(near(std::fabs(frame.normal.z), 1.0, 1e-12), name + " normal");
            check(near(sq::dot(frame.inward, frame.normal), 0.0, 1e-12), name + " tangent plane");
        }
    }
}

static void holed_plate_frames() {
    const Vec3 centre = v3(50, 30, 0);
    auto holed = [](double u, double v) {
        const double du = u - 50, dv = v - 30;
        return u > kEps && u < 100 - kEps && v > kEps && v < 60 - kEps &&
               du * du + dv * dv > 100.0 + 1e-7;
    };
    const sq::FaceEval face = plane_face({v3(0, 0, 0), v3(1, 0, 0), v3(0, 1, 0), holed});
    for (bool clockwise : {false, true}) {
        const sq::EdgeEval hole = circle_edge(centre, 10.0, clockwise);
        for (double t : {0.0, 0.125, 0.25, 0.5, 0.8}) {
            const sq::EdgeFrame frame = sq::edge_frame(hole, face, t);
            const std::string name =
                std::string("hole/") + (clockwise ? "cw" : "ccw") + "/t=" + std::to_string(t);
            check(frame.inward_ok, name + " inward_ok");
            Vec3 radial = frame.point - centre;
            sq::normalize(radial);
            // Into the plate material = away from the hole centre.
            check(near3(frame.inward, radial, 1e-9), name + " inward points into material");
        }
    }
    // The outer edge of the holed plate is unaffected by the hole.
    const sq::EdgeFrame outer = sq::edge_frame(line_edge(v3(0, 0, 0), v3(100, 0, 0)), face, 0.5);
    check(outer.inward_ok && near3(outer.inward, v3(0, 1, 0), 1e-9), "hole/outer bottom");
    // A probe off the face (no material on either side) is ambiguous, not guessed.
    const sq::EdgeFrame lost = sq::frame_at(face, v3(50, 30, 0), v3(1, 0, 0), 31.4);
    check(!lost.inward_ok && lost.reason != nullptr, "hole/centre ambiguous");
}

// ---------------------------------------------------------------------------
// Strip pairs.

// Strip A: z=0, x in [0,50], y in [-20,0]; its seam edge is y=0.
static sq::FaceEval strip_a_face() {
    return plane_face({v3(0, 0, 0), v3(1, 0, 0), v3(0, -1, 0), [](double u, double v) {
                           return u > kEps && u < 50 - kEps && v > kEps && v < 20 - kEps;
                       }});
}

// A ruled strip from the line (x0..x1, y0(x), 0) leaving at an angle that
// grows linearly with x: point(u=x, s) = (x, y0(x) + s cos th(x), s sin th(x)).
struct RuledStrip {
    double x0, x1;
    std::function<double(double)> y0;
    std::function<double(double)> theta; // radians
};

static sq::FaceEval ruled_face(const RuledStrip &strip) {
    sq::FaceEval face;
    face.project = [strip](const Vec3 &p, double uv[2]) {
        const double th = strip.theta(p.x);
        uv[0] = p.x;
        uv[1] = (p.y - strip.y0(p.x)) * std::cos(th) + p.z * std::sin(th);
        return true;
    };
    face.eval = [strip](const double uv[2], Vec3 &point, Vec3 &du, Vec3 &dv, Vec3 &normal) {
        const double h = 1e-6;
        auto at = [&](double u, double s) {
            const double th = strip.theta(u);
            return v3(u, strip.y0(u) + s * std::cos(th), s * std::sin(th));
        };
        point = at(uv[0], uv[1]);
        du = (at(uv[0] + h, uv[1]) - at(uv[0] - h, uv[1])) * (0.5 / h);
        const double th = strip.theta(uv[0]);
        dv = v3(0, std::cos(th), std::sin(th));
        normal = sq::cross(du, dv);
        return true;
    };
    face.inside = [strip](const double uv[2]) {
        return uv[0] > strip.x0 + kEps && uv[0] < strip.x1 - kEps && uv[1] > kEps &&
                       uv[1] < 20 - kEps
                   ? 1
                   : 0;
    };
    return face;
}

static sq::EdgeEval ruled_seam(const RuledStrip &strip, bool reversed) {
    sq::EdgeEval edge;
    edge.eval = [strip, reversed](double t, Vec3 &point, Vec3 &tangent) {
        const double s = reversed ? 1.0 - t : t;
        const double x = strip.x0 + (strip.x1 - strip.x0) * s;
        point = v3(x, strip.y0(x), 0.0);
        const double h = 1e-6;
        tangent =
            v3(1.0, (strip.y0(x + h) - strip.y0(x - h)) / (2 * h), 0.0) * (reversed ? -1.0 : 1.0);
        return true;
    };
    edge.length = sq::polyline_arc_length(edge, 0.0, 1.0, 256);
    return edge;
}

static void endpoint_ambiguity_pair_case() {
    // Mimic ProSurfaceUvpntVerify returning PRO_UV_AMBIGUOUS (mapped to 0 by the
    // inside callback) within 0.06 mm of the face's end caps at x=0 and x=50.
    // The old 1e-4 endpoint shift (0.005 mm on a 50 mm edge) stays inside that
    // band and fails inward probing at all four endpoints.
    Plane pa{v3(0, 0, 0), v3(1, 0, 0), v3(0, 1, 0), [](double u, double v) {
                 return 0.06 < u && u < 50.0 - 0.06 && -20.0 < v && v < 0.0;
             }};
    Plane pb{v3(0, 0, 0), v3(1, 0, 0), v3(0, 1, 0),
             [](double u, double v) { return 0.06 < u && u < 50.0 - 0.06 && 0.0 < v && v < 20.0; }};
    const sq::FaceEval face_a = plane_face(pa);
    const sq::FaceEval face_b = plane_face(pb);
    const sq::EdgeEval edge_a = line_edge(v3(0, 0, 0), v3(50, 0, 0));
    const sq::EdgeEval edge_b = line_edge(v3(50, 0, 0), v3(0, 0, 0));
    const sq::PairResult r =
        sq::inspect_edge_pair(edge_a, face_a, edge_b, face_b, sq::PairOptions{});
    check(r.angle_samples == 66 && r.angle_failures == 0 && r.max_angle_deg < 1e-6,
          "endpoint ambiguity band still measures all 66 G1 angles");
    check(r.samples.size() == 66 && r.samples[0].angle_ok && r.samples[32].angle_ok &&
              r.samples[33].angle_ok && r.samples[65].angle_ok &&
              near3(r.samples[0].point_self, v3(0, 0, 0), 1e-12) &&
              near3(r.samples[32].point_self, v3(50, 0, 0), 1e-12) &&
              near3(r.samples[0].normal_self, v3(0, 0, 1), 1e-12),
          "endpoint inward directions use exact endpoint frame");
}

static void pair_cases() {
    const sq::FaceEval face_a = strip_a_face();
    const sq::EdgeEval edge_a = line_edge(v3(0, 0, 0), v3(50, 0, 0));
    sq::PairOptions options;

    // Fitted: B is the coplanar continuation on y>0, seam traversed backwards.
    {
        RuledStrip strip{0, 50, [](double) { return 0.0; }, [](double) { return 0.0; }};
        const sq::PairResult r = sq::inspect_edge_pair(edge_a, face_a, ruled_seam(strip, true),
                                                       ruled_face(strip), options);
        check(r.state && std::string(r.state) == "joined", "fitted state");
        check(r.gap_available && r.max_gap < 1e-9, "fitted gap");
        check(r.angle_available && r.max_angle_deg < 1e-6, "fitted angle");
        check(r.paired_samples == 66 && r.angle_samples == 66, "fitted valid samples");
        check(r.sides[0].ranges.size() == 1 && near(r.sides[0].covered_length, 50, 1e-6),
              "fitted coverage A");
        check(r.sides[1].ranges.size() == 1 && near(r.sides[1].covered_length, 50, 1e-6),
              "fitted coverage B");
    }
    // Known gap tapering 0.1 -> 0.5 mm along x; worst at x = 50.
    {
        RuledStrip strip{0, 50, [](double x) { return 0.1 + 0.4 * x / 50.0; },
                         [](double) { return 0.0; }};
        const sq::PairResult r = sq::inspect_edge_pair(edge_a, face_a, ruled_seam(strip, false),
                                                       ruled_face(strip), options);
        check(r.state && std::string(r.state) == "gap", "gap state");
        check(r.gap_available && near(r.max_gap, 0.5, 2e-3), "gap value ~0.5");
        const sq::PairSample &worst = r.samples[r.worst_gap_index];
        check(near(worst.point_self.x, 50, 0.5) || near(worst.point_other.x, 50, 0.5),
              "gap worst position at x=50");
        check(r.angle_available && r.max_angle_deg < 1e-3, "gap angle ~0");
        check(r.paired_samples == 66, "gap valid samples");
    }
    // Known fold growing 0 -> 30 deg along x; worst at x = 50.
    {
        RuledStrip strip{0, 50, [](double) { return 0.0; },
                         [](double x) { return (30.0 * x / 50.0) * sq::kPi / 180.0; }};
        const sq::PairResult r = sq::inspect_edge_pair(edge_a, face_a, ruled_seam(strip, false),
                                                       ruled_face(strip), options);
        check(r.state && std::string(r.state) == "crease", "crease state");
        check(r.gap_available && r.max_gap < 1e-9, "crease gap");
        check(r.angle_available && near(r.max_angle_deg, 30.0, 5e-3), "crease angle 30");
        const sq::PairSample &worst = r.samples[r.worst_angle_index];
        check(near(worst.point_self.x, 50, 1e-6), "crease worst position at x=50");
        // Uniform 30-degree fold: same angle everywhere.
        RuledStrip uniform{0, 50, [](double) { return 0.0; },
                           [](double) { return 30.0 * sq::kPi / 180.0; }};
        const sq::PairResult u = sq::inspect_edge_pair(edge_a, face_a, ruled_seam(uniform, true),
                                                       ruled_face(uniform), options);
        check(u.angle_available && near(u.max_angle_deg, 30.0, 1e-6), "uniform crease 30");
        // Folded back onto A (180 deg): an overlap, not a smooth seam.
        RuledStrip back{0, 50, [](double) { return 0.0; }, [](double) { return sq::kPi; }};
        const sq::PairResult b = sq::inspect_edge_pair(edge_a, face_a, ruled_seam(back, false),
                                                       ruled_face(back), options);
        check(b.angle_available && near(b.max_angle_deg, 180.0, 1e-6), "fold back 180");
    }
    // Partial overlap: B spans x 30..80 on the same line.
    {
        RuledStrip strip{30, 80, [](double) { return 0.0; }, [](double) { return 0.0; }};
        const sq::PairResult r = sq::inspect_edge_pair(edge_a, face_a, ruled_seam(strip, false),
                                                       ruled_face(strip), options);
        const double spacing = 1.0 / 32.0;
        check(r.state && std::string(r.state) == "joined", "partial state");
        check(r.sides[0].ranges.size() == 1, "partial A one range");
        if (!r.sides[0].ranges.empty()) {
            check(r.sides[0].ranges[0].t_start >= 0.6 - 1e-9 &&
                      r.sides[0].ranges[0].t_start <= 0.6 + spacing,
                  "partial A starts at x=30");
            check(near(r.sides[0].ranges[0].t_end, 1.0, 1e-12), "partial A ends at x=50");
        }
        check(r.sides[1].ranges.size() == 1, "partial B one range");
        if (!r.sides[1].ranges.empty()) {
            check(near(r.sides[1].ranges[0].t_start, 0.0, 1e-12), "partial B starts at x=30");
            check(r.sides[1].ranges[0].t_end <= 0.4 + 1e-9 &&
                      r.sides[1].ranges[0].t_end >= 0.4 - spacing,
                  "partial B ends at x=50");
        }
        check(r.sides[0].covered_length > 20.0 - 50 * spacing - 1e-6 &&
                  r.sides[0].covered_length <= 20.0 + 1e-6,
              "partial covered length ~20");
        check(r.paired_samples < 66 && r.paired_samples > 20, "partial unpaired samples counted");
    }
    // Far apart: nothing paired, no fabricated gap.
    {
        RuledStrip strip{0, 50, [](double) { return 5.0; }, [](double) { return 0.0; }};
        const sq::PairResult r = sq::inspect_edge_pair(edge_a, face_a, ruled_seam(strip, false),
                                                       ruled_face(strip), options);
        check(r.state && std::string(r.state) == "no_overlap", "far state");
        check(!r.gap_available && r.paired_samples == 0, "far no gap");
    }
}

static void g2_jet_cases() {
    // Plane and z=y²/40 meet at y=0 with equal tangent planes. The exact
    // transverse normal-curvature jump is 0.05/mm; the core must preserve both
    // second-derivative jets so the shared offline/online G2 assessor can read it.
    sq::FaceEval plane = strip_a_face();
    plane.eval_jet = [](const double uv[2], sq::SurfaceJet &jet) {
        jet.point = v3(uv[0], -uv[1], 0.0);
        jet.du = v3(1, 0, 0);
        jet.dv = v3(0, -1, 0);
        jet.duu = jet.duv = jet.dvv = v3(0, 0, 0);
        return true;
    };
    sq::FaceEval bend;
    bend.project = [](const Vec3 &p, double uv[2]) {
        uv[0] = p.x;
        uv[1] = p.y;
        return true;
    };
    bend.eval = [](const double uv[2], Vec3 &point, Vec3 &du, Vec3 &dv, Vec3 &normal) {
        point = v3(uv[0], uv[1], uv[1] * uv[1] / 40.0);
        du = v3(1, 0, 0);
        dv = v3(0, 1, uv[1] / 20.0);
        normal = sq::cross(du, dv);
        return true;
    };
    bend.inside = [](const double uv[2]) {
        return uv[0] > kEps && uv[0] < 50 - kEps && uv[1] > kEps && uv[1] < 20 - kEps ? 1 : 0;
    };
    bend.eval_jet = [](const double uv[2], sq::SurfaceJet &jet) {
        jet.point = v3(uv[0], uv[1], uv[1] * uv[1] / 40.0);
        jet.du = v3(1, 0, 0);
        jet.dv = v3(0, 1, uv[1] / 20.0);
        jet.duu = v3(0, 0, 0);
        jet.duv = v3(0, 0, 0);
        jet.dvv = v3(0, 0, 0.05);
        return true;
    };
    const sq::EdgeEval edge_a = line_edge(v3(0, 0, 0), v3(50, 0, 0));
    const sq::EdgeEval edge_b = line_edge(v3(50, 0, 0), v3(0, 0, 0));
    const sq::PairResult r = sq::inspect_edge_pair(edge_a, plane, edge_b, bend, sq::PairOptions{});
    check(r.angle_available && r.max_angle_deg < 1e-6, "g2 tangent planes are G1");
    check(r.samples.size() == 66 && r.samples[16].jet_self_ok && r.samples[16].jet_other_ok,
          "g2 jets captured at paired stations");
    if (r.samples.size() == 66) {
        check(near(r.samples[16].jet_other.dvv.z, 0.05, 1e-12), "g2 analytic dvv 0.05/mm");
        check(near3(r.samples[16].jet_other.point, r.samples[16].point_other, 1e-9),
              "g2 jet belongs to the paired point");
    }

    sq::FaceEval missing = bend;
    missing.eval_jet = nullptr;
    const sq::PairResult incomplete =
        sq::inspect_edge_pair(edge_a, plane, edge_b, missing, sq::PairOptions{});
    check(incomplete.samples.size() == 66 && incomplete.samples[16].jet_self_ok &&
              !incomplete.samples[16].jet_other_ok,
          "g2 missing second derivatives stays incomplete");
}

// ---------------------------------------------------------------------------
// Smoothness.

// Graph z = f(x, y) over a rectangle: principal curvatures from the
// fundamental forms (upward normal).
struct Graph {
    double x1, y1;
    std::function<void(double, double, double &f, double &fx, double &fy, double &fxx, double &fxy,
                       double &fyy)>
        f;
};

static sq::CurvatureFace graph_face(const Graph &graph) {
    sq::CurvatureFace face;
    face.u_min = 0;
    face.u_max = graph.x1;
    face.v_min = 0;
    face.v_max = graph.y1;
    face.inside = [](const double uv[2]) { return 1; };
    face.curvature = [graph](const double uv[2], Vec3 &point, double &kmax, double &kmin) {
        double f, fx, fy, fxx, fxy, fyy;
        graph.f(uv[0], uv[1], f, fx, fy, fxx, fxy, fyy);
        point = v3(uv[0], uv[1], f);
        const double w = std::sqrt(1 + fx * fx + fy * fy);
        const double E = 1 + fx * fx, F = fx * fy, G = 1 + fy * fy;
        const double L = fxx / w, M = fxy / w, N = fyy / w;
        const double den = E * G - F * F;
        const double K = (L * N - M * M) / den;
        const double H = (E * N - 2 * F * M + G * L) / (2 * den);
        const double root = std::sqrt(std::max(0.0, H * H - K));
        kmax = H + root;
        kmin = H - root;
        return true;
    };
    return face;
}

static void smoothness_cases() {
    sq::SmoothOptions options;
    options.density = 20;
    // Plane.
    {
        Graph plane{100, 60,
                    [](double, double, double &f, double &fx, double &fy, double &fxx, double &fxy,
                       double &fyy) { f = fx = fy = fxx = fxy = fyy = 0; }};
        const sq::SmoothResult r = sq::inspect_smoothness(graph_face(plane), options);
        check(r.available && r.smooth && r.flagged_pairs == 0, "plane smooth");
        check(r.max_abs_curvature == 0.0 && r.max_jump == 0.0, "plane zero curvature");
        check(r.measured == 400, "plane all samples measured");
    }
    // R20 cylinder over a half turn: constant curvature, never flagged.
    {
        sq::CurvatureFace cylinder;
        cylinder.u_min = 0;
        cylinder.u_max = sq::kPi;
        cylinder.v_min = 0;
        cylinder.v_max = 50;
        cylinder.inside = [](const double uv[2]) { return 1; };
        cylinder.curvature = [](const double uv[2], Vec3 &p, double &kmax, double &kmin) {
            p = v3(20 * std::cos(uv[0]), 20 * std::sin(uv[0]), uv[1]);
            kmax = 0.0;
            kmin = -1.0 / 20.0;
            return true;
        };
        const sq::SmoothResult r = sq::inspect_smoothness(cylinder, options);
        check(r.available && r.smooth && r.flagged_pairs == 0, "cylinder smooth");
        check(near(r.max_abs_curvature, 0.05, 1e-12), "cylinder curvature 1/20");
    }
    // Parabolic cylinder z = x^2 / 800: curvature 1/400 easing off along x.
    {
        Graph bend{100, 60,
                   [](double x, double, double &f, double &fx, double &fy, double &fxx, double &fxy,
                      double &fyy) {
                       f = x * x / 800.0;
                       fx = x / 400.0;
                       fy = 0;
                       fxx = 1.0 / 400.0;
                       fxy = fyy = 0;
                   }};
        const sq::SmoothResult r = sq::inspect_smoothness(graph_face(bend), options);
        check(r.available && r.smooth && r.flagged_pairs == 0, "gentle bend smooth");
        check(r.max_abs_curvature > 0.002, "gentle bend is curved");
    }
    // Plane with a local ripple: Gaussian bump A=0.5 mm, sigma=5 mm at (50,30).
    {
        Graph bump{100, 60,
                   [](double x, double y, double &f, double &fx, double &fy, double &fxx,
                      double &fxy, double &fyy) {
                       const double s2 = 25.0, dx = x - 50, dy = y - 30;
                       const double g = 0.5 * std::exp(-(dx * dx + dy * dy) / (2 * s2));
                       f = g;
                       fx = -dx / s2 * g;
                       fy = -dy / s2 * g;
                       fxx = (dx * dx / (s2 * s2) - 1 / s2) * g;
                       fyy = (dy * dy / (s2 * s2) - 1 / s2) * g;
                       fxy = dx * dy / (s2 * s2) * g;
                   }};
        const sq::SmoothResult r = sq::inspect_smoothness(graph_face(bump), options);
        check(r.available && !r.smooth && r.flagged_pairs > 0, "ripple flagged");
        bool located = !r.hotspots.empty();
        for (const auto &hot : r.hotspots) {
            const Vec3 mid = (r.samples[hot.a].point + r.samples[hot.b].point) * 0.5;
            if (std::hypot(mid.x - 50, mid.y - 30) > 15.0)
                located = false;
        }
        check(located, "ripple hotspots within 15 mm of the ripple centre");
        check(r.hotspots.size() <= 16, "hotspot bound");
    }
    // Trimmed face: outside samples are counted, not measured.
    {
        Graph plane{100, 60,
                    [](double, double, double &f, double &fx, double &fy, double &fxx, double &fxy,
                       double &fyy) { f = fx = fy = fxx = fxy = fyy = 0; }};
        sq::CurvatureFace face = graph_face(plane);
        face.inside = [](const double uv[2]) { return uv[0] < 50 ? 1 : 0; };
        const sq::SmoothResult r = sq::inspect_smoothness(face, options);
        check(r.measured == 200 && r.outside == 200, "trimmed counts");
    }
}

static void curvature_distribution_and_risk_cases() {
    // z=x³/600+y²/40: K=(fxx*fyy-fxy²)/(EG-F²) changes from negative to
    // positive at x=0. H also changes sign in this domain. All expectations
    // come from those analytic derivatives, independently of the core.
    Graph changing{10, 5,
                   [](double x, double y, double &f, double &fx, double &fy, double &fxx,
                      double &fxy, double &fyy) {
                       f = x * x * x / 600.0 + y * y / 40.0;
                       fx = x * x / 200.0;
                       fy = y / 20.0;
                       fxx = x / 100.0;
                       fxy = 0.0;
                       fyy = 1.0 / 20.0;
                   }};
    sq::CurvatureFace face = graph_face(changing);
    face.u_min = -10;
    face.u_max = 10;
    sq::SmoothOptions options;
    options.density = 10;
    const sq::SmoothResult r = sq::inspect_smoothness(face, options);
    check(r.available && r.measured == 100, "K/H analytic graph measured");
    check(r.min_gaussian_index >= 0 && r.max_gaussian_index >= 0 &&
              r.samples[r.min_gaussian_index].gaussian_k < 0.0 &&
              r.samples[r.max_gaussian_index].gaussian_k > 0.0,
          "K extrema and saddle/concave signs");
    check(r.min_mean_h_index >= 0 && r.max_mean_h_index >= 0 &&
              r.samples[r.min_mean_h_index].mean_h < 0.0 &&
              r.samples[r.max_mean_h_index].mean_h > 0.0,
          "H extrema and signs");
    check(r.shape_counts[sq::SHAPE_SADDLE] > 0 && r.shape_counts[sq::SHAPE_CONCAVE] > 0,
          "shape distribution counts saddle and concave samples");
    bool k_change = false, h_change = false, located_k_change = false;
    for (const auto &change : r.sign_changes) {
        const Vec3 &a = r.samples[change.a].point;
        const Vec3 &b = r.samples[change.b].point;
        if (change.metric == sq::SIGN_CHANGE_GAUSSIAN) {
            k_change = true;
            located_k_change |= (a.x < 0.0 && b.x > 0.0) || (b.x < 0.0 && a.x > 0.0);
        }
        if (change.metric == sq::SIGN_CHANGE_MEAN_H)
            h_change = true;
    }
    check(k_change && h_change, "K and H sign changes recorded");
    check(located_k_change, "K sign-change pair straddles analytic x=0");

    auto constant_curvature = [](double radius) {
        sq::CurvatureFace out;
        out.u_min = out.v_min = 0;
        out.u_max = out.v_max = 10;
        out.inside = [](const double[2]) { return 1; };
        out.curvature = [radius](const double uv[2], Vec3 &point, double &kmax, double &kmin) {
            point = v3(uv[0], uv[1], 0);
            kmax = kmin = 1.0 / radius;
            return true;
        };
        return out;
    };
    for (const auto &item :
         {std::pair<double, const char *>{3.0, "pass"}, {2.25, "warning"}, {2.0, "hard_fail"}}) {
        const sq::SmoothResult risk =
            sq::inspect_smoothness(constant_curvature(item.first), options);
        check(risk.min_concave_index >= 0 && near(risk.local_min_concave_radius, item.first, 1e-12),
              std::string("local concave radius ") + item.second);
        check(risk.local_thicken_risk_level &&
                  risk.local_thicken_risk_level == std::string(item.second),
              std::string("local thicken risk ") + item.second);
    }
    sq::CurvatureFace partial = constant_curvature(3.0);
    partial.inside = [](const double uv[2]) { return uv[0] < 1.5 && uv[1] < 1.5 ? -1 : 1; };
    const sq::SmoothResult incomplete = sq::inspect_smoothness(partial, options);
    check(incomplete.available && incomplete.failures == 1 &&
              incomplete.local_thicken_risk_level == nullptr,
          "partial UV failures cannot publish a local risk pass");
}

static void draft_cases() {
    Graph slope{10, 10,
                [](double x, double, double &f, double &fx, double &fy, double &fxx, double &fxy,
                   double &fyy) {
                    f = x;
                    fx = 1;
                    fy = fxx = fxy = fyy = 0;
                }};
    sq::CurvatureFace face = graph_face(slope);
    face.normal = [](const double[2], Vec3 &normal) {
        normal = v3(-1, 0, 1);
        return true;
    };
    sq::SmoothOptions options;
    options.density = 5;
    options.draft_requested = true;
    options.pull_direction = v3(0, 0, 2);
    options.draft_tolerance_deg = 46;
    const sq::SmoothResult r = sq::inspect_smoothness(face, options);
    check(r.draft_available && r.draft_measured == 25 && r.draft_failures == 0,
          "draft uses every valid UV sample");
    check(near(r.pull_direction.z, 1.0, 1e-12), "pull direction normalized");
    check(r.min_draft_index >= 0 && near(r.samples[r.min_draft_index].draft_angle, 45.0, 1e-9) &&
              near(r.samples[r.max_draft_index].draft_angle, 45.0, 1e-9),
          "analytic inclined plane draft 45 degrees");
    check(r.negative_draft_samples == 0 && r.below_draft_samples == 25,
          "draft tolerance counts below-threshold samples");

    face.normal = [](const double[2], Vec3 &normal) {
        normal = v3(0, 0, -1);
        return true;
    };
    options.draft_tolerance_deg = 0;
    const sq::SmoothResult undercut = sq::inspect_smoothness(face, options);
    check(undercut.draft_available && undercut.negative_draft_samples == 25 &&
              undercut.below_draft_samples == 25 &&
              near(undercut.samples[undercut.min_draft_index].draft_angle, -90.0, 1e-9),
          "opposed kernel normal is negative undercut");

    face.normal = nullptr;
    const sq::SmoothResult missing = sq::inspect_smoothness(face, options);
    check(missing.available && !missing.draft_available && missing.draft_failures == 25,
          "missing normals fail draft closed without hiding K/H");
}

// Graph patches parameterized by physical x,y. The plane cut is x=0.
static sq::FaceEval graph_patch(int shape, int side, double slope = 0) {
    sq::FaceEval f;
    f.project = [](Vec3 p, double uv[2]) {
        uv[0] = p.x;
        uv[1] = p.y;
        return true;
    };
    f.inside = [side](const double uv[2]) {
        return int((side == 0 || side * uv[0] > 0) && std::abs(uv[1]) < 5);
    };
    f.eval_jet = [=](const double uv[2], sq::SurfaceJet &j) {
        double x = uv[0], y = uv[1], z = x * slope, a = slope, b = 0, c = 0, d = 0, e = 0;
        if (shape == 1 || shape == 2) {
            double v = shape == 2 ? y : 0;
            double h = std::sqrt(400 - x * x - v * v);
            z = 20 - h;
            a = x / h;
            b = v / h;
            c = 1 / h + x * x / (h * h * h);
            d = x * v / (h * h * h);
            e = shape == 2 ? 1 / h + v * v / (h * h * h) : 0;
        } else if (shape == 3) {
            z = (x * x - y * y) / 40;
            a = x / 20;
            b = -y / 20;
            c = .05;
            e = -.05;
        }
        j = {v3(x, y, z), v3(1, 0, a), v3(0, 1, b), v3(0, 0, c), v3(0, 0, d), v3(0, 0, e)};
        return true;
    };
    f.eval = [f](const double uv[2], Vec3 &p, Vec3 &u, Vec3 &v, Vec3 &n) {
        sq::SurfaceJet j;
        if (!f.eval_jet(uv, j))
            return false;
        p = j.point;
        u = j.du;
        v = j.dv;
        n = sq::cross(u, v);
        return sq::normalize(n);
    };
    return f;
}

static void merged_cases() {
    sq::SectionPlane plane{{}, {1, 0, 0}};
    auto edge = line_edge({0, -5, 0}, {0, 5, 0});
    for (int k = 0; k < 4; k++) {
        auto f = graph_patch(k, 0);
        auto path = sq::section_path(f, plane, {0, -5, 0}, {0, 5, 0});
        for (int i = 0; i <= 32; i++) {
            auto r = sq::section_station(path, f, f, i / 32., &plane, true);
            check(r.position && r.a.valid && r.b.valid && r.angle < 2e-6, "analytic cut angle");
            check(r.a.jet_ok && r.b.jet_ok && near3(r.a.jet.duu, r.b.jet.duu, 1e-8) &&
                      near3(r.a.jet.duv, r.b.jet.duv, 1e-8) &&
                      near3(r.a.jet.dvv, r.b.jet.dvv, 1e-8),
                  "analytic cut curvature");
        }
    }
    for (auto cut : {static_cast<sq::SectionPlane *>(nullptr), &plane}) {
        auto a = graph_patch(0, 1), b = graph_patch(0, -1);
        for (int i = 0; i <= 32; i++) {
            auto r = sq::section_station(edge, a, b, i / 32., cut, false);
            check(r.a.valid && r.b.valid && r.angle == 0 && r.a.jet_ok && r.b.jet_ok &&
                      sq::norm(r.a.jet.duu - r.b.jet.duu) == 0,
                  "shared plane");
        }
        auto fold = sq::section_station(edge, graph_patch(0, 1, .5), graph_patch(0, -1, -.5), .5,
                                        cut, false);
        check(fold.a.valid && fold.b.valid && near(fold.angle, 53.130102354, 1e-6),
              "fold fails G1 before curvature");
        auto jump = sq::section_station(edge, graph_patch(1, 1), b, .5, cut, false);
        check(jump.a.jet_ok && jump.b.jet_ok && jump.angle == 0 &&
                  near(jump.a.jet.duu.z - jump.b.jet.duu.z, .05, 1e-9),
              "R20 tangent jump");
        b.inside = [](const double *) { return 0; };
        auto partial = sq::section_station(edge, a, b, .5, cut, false);
        check(partial.a.valid && !partial.b.valid, "missing side cannot measure");
    }
    std::vector<Vec3> roots;
    sq::SectionPlane outside{{100, 0, 0}, {1, 0, 0}};
    check(sq::section_crossings(edge, outside, roots) && roots.empty(), "no trim crossing");
    auto f = graph_patch(0, 1);
    auto single = sq::section_station(edge, f, f, .5, &plane, true);
    check(!single.b.valid, "one-sided cut");
}
static void fit_cases() {
    for (auto n : {v3(0, 0, 2), v3(3, 4, 0), v3(2, 3, 6), v3(1, 0, 0)}) {
        Vec3 u, v;
        check(sq::sketch_frame(n, u, v), "analytic frame");
        check(sq::norm(sq::cross(u, v) - n) < 1e-10, "right-handed");
        check(std::abs(sq::norm(u) - 1) < 1e-10 && std::abs(sq::dot(u, v)) < 1e-10, "orthonormal");
        auto a = n * 10;
        auto b = n * 10.3;
        check(std::abs(sq::norm(a - b) - 0.3) < 1e-4, "concentric radial gap");
    }
    Vec3 zero{}, u, v;
    check(!sq::sketch_frame(zero, u, v), "degenerate normal");
}

int main() {
    fit_cases();
    merged_cases();
    plate_frames();
    holed_plate_frames();
    pair_cases();
    endpoint_ambiguity_pair_case();
    g2_jet_cases();
    smoothness_cases();
    curvature_distribution_and_risk_cases();
    draft_cases();
    if (failures)
        std::printf("%d check(s) failed\n", failures);
    else
        std::printf("surface quality core: all checks passed\n");
    return failures ? 1 : 0;
}
