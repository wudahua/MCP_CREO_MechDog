// section_regions.h - Pure C++17 2D sketch loop & multi-region interior anchor analyzer (MIT).
// Zero Creo TOOLKIT dependencies so it compiles cleanly under MSVC /W3 /we4552 and standalone tests.
#pragma once

#include "third_party/json.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <limits>
#include <map>
#include <set>
#include <tuple>
#include <utility>
#include <vector>

namespace section_regions {

using J = nlohmann::json;

inline constexpr double kPi = 3.1415926535897932384626433832795;
inline constexpr double kTwoPi = 2.0 * kPi;
inline constexpr double kWeldEpsMm = 1e-3;
inline constexpr double kGeomEpsMm = 1e-6;
inline constexpr double kMinClearanceMm = 1e-3;

struct Pt2 {
    double u = 0.0;
    double v = 0.0;
};

enum Kind { Line, Arc, Circle };

struct Curve2D {
    Kind kind = Line;
    int entity_id = -1;
    Pt2 p1;
    Pt2 p2;
    Pt2 center;
    double radius = 0.0;
    double start_ang = 0.0; // rad, [0, 2pi)
    double sweep = 0.0;     // rad, positive CCW in (0, 2pi]

    double length() const {
        if (kind == Line) {
            return std::hypot(p2.u - p1.u, p2.v - p1.v);
        }
        return radius * std::fabs(sweep);
    }

    Curve2D reversed() const {
        Curve2D r = *this;
        if (kind == Line) {
            std::swap(r.p1, r.p2);
        } else if (kind == Arc) {
            std::swap(r.p1, r.p2);
            r.start_ang = start_ang + sweep;
            r.sweep = -sweep;
        }
        return r;
    }

    double twice_signed_area() const {
        if (kind == Circle) {
            return kTwoPi * radius * radius;
        }
        double a = p1.u * p2.v - p2.u * p1.v;
        if (kind == Arc) {
            a += radius * radius * (sweep - std::sin(sweep));
        }
        return a;
    }
};

struct Loop2D {
    std::vector<Curve2D> curves;
    std::vector<int> entity_ids;
    double signed_area_mm2 = 0.0;
    double area_mm2 = 0.0;
    double perimeter_mm = 0.0;
    Pt2 bmin;
    Pt2 bmax;
    int parent = -1;
    int depth = 0;
    std::vector<int> children;
};

inline double norm_angle(double a) {
    double r = std::fmod(a, kTwoPi);
    if (r < 0.0)
        r += kTwoPi;
    return r;
}

inline bool angle_in_arc(double ang, double start_ang, double sweep) {
    if (sweep >= kTwoPi - 1e-9)
        return true;
    double a = norm_angle(ang);
    if (sweep >= 0.0) {
        double d = norm_angle(a - start_ang);
        return d <= sweep + 1e-7 || d >= kTwoPi - 1e-7;
    }
    double d = norm_angle(start_ang - a);
    return d <= (-sweep) + 1e-7 || d >= kTwoPi - 1e-7;
}

inline bool angle_strictly_in_arc_ccw(double ang, double s, double sw) {
    if (sw >= kTwoPi - 1e-9)
        return true;
    double d = norm_angle(ang - s);
    return d <= sw + 1e-7 || d >= kTwoPi - 1e-7;
}

inline bool pt_near(const Pt2 &a, const Pt2 &b, double eps) {
    return std::hypot(a.u - b.u, a.v - b.v) <= eps;
}

inline double point_to_curve_distance(const Pt2 &p, const Curve2D &c) {
    if (c.kind == Line) {
        double dx = c.p2.u - c.p1.u;
        double dy = c.p2.v - c.p1.v;
        double len2 = dx * dx + dy * dy;
        if (len2 < 1e-24)
            return std::hypot(p.u - c.p1.u, p.v - c.p1.v);
        double t = ((p.u - c.p1.u) * dx + (p.v - c.p1.v) * dy) / len2;
        t = std::max(0.0, std::min(1.0, t));
        return std::hypot(p.u - (c.p1.u + t * dx), p.v - (c.p1.v + t * dy));
    }
    double dist = std::hypot(p.u - c.center.u, p.v - c.center.v);
    if (c.kind == Circle)
        return std::fabs(dist - c.radius);
    if (dist > 1e-12) {
        double ang = std::atan2(p.v - c.center.v, p.u - c.center.u);
        if (angle_in_arc(ang, c.start_ang, c.sweep))
            return std::fabs(dist - c.radius);
    }
    return std::min(std::hypot(p.u - c.p1.u, p.v - c.p1.v),
                    std::hypot(p.u - c.p2.u, p.v - c.p2.v));
}

inline double point_to_loop_distance(const Pt2 &p, const Loop2D &loop) {
    double best = std::numeric_limits<double>::infinity();
    for (const auto &c : loop.curves) {
        best = std::min(best, point_to_curve_distance(p, c));
    }
    return best;
}

inline void curve_bbox(const Curve2D &c, Pt2 &bmin, Pt2 &bmax) {
    auto expand = [&](double u, double v) {
        bmin.u = std::min(bmin.u, u);
        bmin.v = std::min(bmin.v, v);
        bmax.u = std::max(bmax.u, u);
        bmax.v = std::max(bmax.v, v);
    };
    if (c.kind == Circle) {
        expand(c.center.u - c.radius, c.center.v - c.radius);
        expand(c.center.u + c.radius, c.center.v + c.radius);
        return;
    }
    expand(c.p1.u, c.p1.v);
    expand(c.p2.u, c.p2.v);
    if (c.kind == Arc) {
        const double card[4] = {0.0, 0.5 * kPi, kPi, 1.5 * kPi};
        for (double a : card) {
            if (angle_in_arc(a, c.start_ang, c.sweep)) {
                expand(c.center.u + c.radius * std::cos(a), c.center.v + c.radius * std::sin(a));
            }
        }
    }
}

// Horizontal line y = y0 intersections with curve (returns x values).
inline void curve_horizontal_hits(const Curve2D &c, double y0, std::vector<double> &xs) {
    if (c.kind == Line) {
        double y1 = c.p1.v, y2 = c.p2.v;
        if ((y1 <= y0 && y2 > y0) || (y2 <= y0 && y1 > y0)) {
            double t = (y0 - y1) / (y2 - y1);
            xs.push_back(c.p1.u + t * (c.p2.u - c.p1.u));
        }
        return;
    }
    double dy = y0 - c.center.v;
    double r = c.radius;
    if (std::fabs(dy) >= r)
        return;
    double dx = std::sqrt(std::max(0.0, r * r - dy * dy));
    if (c.kind == Circle) {
        xs.push_back(c.center.u - dx);
        xs.push_back(c.center.u + dx);
        return;
    }
    // Split CCW representation into angle-checked crossings using half-open vertical perturbation
    // check so horizontal tangencies and shared endpoints are counted consistently once.
    double s = c.sweep >= 0.0 ? norm_angle(c.start_ang) : norm_angle(c.start_ang + c.sweep);
    double sw = std::fabs(c.sweep);
    double candidates[2] = {c.center.u - dx, c.center.u + dx};
    for (double x : candidates) {
        double ang = norm_angle(std::atan2(dy, x - c.center.u));
        if (!angle_strictly_in_arc_ccw(ang, s, sw))
            continue;
        // Check endpoint half-open rule: skip if point equals lower/upper endpoint with dY<=0
        double eps_ang = 1e-7;
        double d_from_start = norm_angle(ang - s);
        double d_to_end = norm_angle(s + sw - ang);
        if (d_from_start < eps_ang) {
            // Tangent in +v direction at start of CCW arc is cos(ang)
            double sin_t = std::cos(ang);
            if (sin_t <= 0.0)
                continue;
        } else if (d_to_end < eps_ang) {
            // Tangent moving into end of CCW arc has dY/dt = cos(ang); going backwards = -cos(ang)
            double sin_t = -std::cos(ang);
            if (sin_t <= 0.0)
                continue;
        }
        xs.push_back(x);
    }
}

// Vertical line x = x0 intersections with curve (returns y values).
inline void curve_vertical_hits(const Curve2D &c, double x0, std::vector<double> &ys) {
    if (c.kind == Line) {
        double x1 = c.p1.u, x2 = c.p2.u;
        if ((x1 <= x0 && x2 > x0) || (x2 <= x0 && x1 > x0)) {
            double t = (x0 - x1) / (x2 - x1);
            ys.push_back(c.p1.v + t * (c.p2.v - c.p1.v));
        }
        return;
    }
    double dx = x0 - c.center.u;
    double r = c.radius;
    if (std::fabs(dx) >= r)
        return;
    double dy = std::sqrt(std::max(0.0, r * r - dx * dx));
    if (c.kind == Circle) {
        ys.push_back(c.center.v - dy);
        ys.push_back(c.center.v + dy);
        return;
    }
    double s = c.sweep >= 0.0 ? norm_angle(c.start_ang) : norm_angle(c.start_ang + c.sweep);
    double sw = std::fabs(c.sweep);
    double candidates[2] = {c.center.v - dy, c.center.v + dy};
    for (double y : candidates) {
        double ang = norm_angle(std::atan2(y - c.center.v, dx));
        if (!angle_strictly_in_arc_ccw(ang, s, sw))
            continue;
        double eps_ang = 1e-7;
        double d_from_start = norm_angle(ang - s);
        double d_to_end = norm_angle(s + sw - ang);
        if (d_from_start < eps_ang) {
            if (-std::sin(ang) <= 0.0)
                continue;
        } else if (d_to_end < eps_ang) {
            if (std::sin(ang) <= 0.0)
                continue;
        }
        ys.push_back(y);
    }
}

inline bool point_in_loop(const Pt2 &p, const Loop2D &loop) {
    if (p.u < loop.bmin.u - kGeomEpsMm || p.u > loop.bmax.u + kGeomEpsMm ||
        p.v < loop.bmin.v - kGeomEpsMm || p.v > loop.bmax.v + kGeomEpsMm) {
        return false;
    }
    if (loop.curves.size() == 1 && loop.curves[0].kind == Circle) {
        const auto &c = loop.curves[0];
        return std::hypot(p.u - c.center.u, p.v - c.center.v) < c.radius;
    }
    std::vector<double> xs;
    xs.reserve(loop.curves.size() * 2);
    for (const auto &c : loop.curves) {
        curve_horizontal_hits(c, p.v, xs);
    }
    int crossings = 0;
    for (double x : xs) {
        if (x > p.u)
            ++crossings;
    }
    return (crossings % 2) == 1;
}

inline bool point_on_curve(const Pt2 &p, const Curve2D &c, double eps) {
    return point_to_curve_distance(p, c) <= eps;
}

inline bool curves_intersect(const Curve2D &a, const Curve2D &b, double eps) {
    if (a.kind == Line && b.kind == Line) {
        double ux = a.p2.u - a.p1.u, uy = a.p2.v - a.p1.v;
        double vx = b.p2.u - b.p1.u, vy = b.p2.v - b.p1.v;
        double denom = ux * vy - uy * vx;
        if (std::fabs(denom) > 1e-12) {
            double wx = b.p1.u - a.p1.u, wy = b.p1.v - a.p1.v;
            double t = (wx * vy - wy * vx) / denom;
            double s = (wx * uy - wy * ux) / denom;
            if (t >= -eps && t <= 1.0 + eps && s >= -eps && s <= 1.0 + eps) {
                Pt2 hit = {a.p1.u + t * ux, a.p1.v + t * uy};
                if (point_on_curve(hit, a, eps) && point_on_curve(hit, b, eps))
                    return true;
            }
            return false;
        }
        // Collinear/parallel overlap check
        return point_on_curve(a.p1, b, eps) || point_on_curve(a.p2, b, eps) ||
               point_on_curve(b.p1, a, eps) || point_on_curve(b.p2, a, eps);
    }
    if (a.kind != Line && b.kind == Line) {
        return curves_intersect(b, a, eps);
    }
    if (a.kind == Line && b.kind != Line) {
        double dx = a.p2.u - a.p1.u, dy = a.p2.v - a.p1.v;
        double len = std::hypot(dx, dy);
        if (len < 1e-12)
            return point_on_curve(a.p1, b, eps);
        double ux = dx / len, uy = dy / len;
        double fx = a.p1.u - b.center.u, fy = a.p1.v - b.center.v;
        double proj = -(fx * ux + fy * uy);
        Pt2 foot = {a.p1.u + proj * ux, a.p1.v + proj * uy};
        double dist = std::hypot(foot.u - b.center.u, foot.v - b.center.v);
        if (dist > b.radius + eps)
            return false;
        double h2 = b.radius * b.radius - dist * dist;
        double h = h2 > 0.0 ? std::sqrt(h2) : 0.0;
        Pt2 c1 = {foot.u + h * ux, foot.v + h * uy};
        Pt2 c2 = {foot.u - h * ux, foot.v - h * uy};
        return (point_on_curve(c1, a, eps) && point_on_curve(c1, b, eps)) ||
               (point_on_curve(c2, a, eps) && point_on_curve(c2, b, eps));
    }
    // Circle/Arc vs Circle/Arc
    double dx = b.center.u - a.center.u, dy = b.center.v - a.center.v;
    double d = std::hypot(dx, dy);
    if (d < eps) {
        if (std::fabs(a.radius - b.radius) > eps)
            return false;
        if (a.kind == Circle || b.kind == Circle)
            return true;
        return point_on_curve(a.p1, b, eps) || point_on_curve(a.p2, b, eps) ||
               point_on_curve(b.p1, a, eps) || point_on_curve(b.p2, a, eps);
    }
    if (d > a.radius + b.radius + eps || d < std::fabs(a.radius - b.radius) - eps)
        return false;
    double x = (d * d + a.radius * a.radius - b.radius * b.radius) / (2.0 * d);
    double h2 = a.radius * a.radius - x * x;
    double h = h2 > 0.0 ? std::sqrt(h2) : 0.0;
    double ux = dx / d, uy = dy / d;
    Pt2 foot = {a.center.u + x * ux, a.center.v + x * uy};
    Pt2 c1 = {foot.u - h * uy, foot.v + h * ux};
    Pt2 c2 = {foot.u + h * uy, foot.v - h * ux};
    return (point_on_curve(c1, a, eps) && point_on_curve(c1, b, eps)) ||
           (point_on_curve(c2, a, eps) && point_on_curve(c2, b, eps));
}

inline bool find_best_interior_point(const Loop2D &outer, const std::vector<const Loop2D *> &holes,
                                     Pt2 &best_pt, double &best_clearance) {
    best_clearance = -1.0;
    auto test_point = [&](const Pt2 &cand) {
        if (!point_in_loop(cand, outer))
            return;
        for (const Loop2D *h : holes) {
            if (point_in_loop(cand, *h))
                return;
        }
        double cl = point_to_loop_distance(cand, outer);
        for (const Loop2D *h : holes) {
            cl = std::min(cl, point_to_loop_distance(cand, *h));
        }
        if (!std::isfinite(cl) || cl <= kMinClearanceMm)
            return;
        if (cl > best_clearance + 1e-9) {
            best_clearance = cl;
            best_pt = cand;
        } else if (std::fabs(cl - best_clearance) <= 1e-9) {
            auto key = [](const Pt2 &p) {
                return std::make_pair(std::llround(p.u * 1e6), std::llround(p.v * 1e6));
            };
            if (key(cand) < key(best_pt))
                best_pt = cand;
        }
    };

    std::vector<double> ys, xs;
    auto add_loop_coords = [&](const Loop2D &l) {
        ys.push_back(l.bmin.v);
        ys.push_back(l.bmax.v);
        xs.push_back(l.bmin.u);
        xs.push_back(l.bmax.u);
        for (const auto &c : l.curves) {
            if (c.kind != Circle) {
                xs.push_back(c.p1.u);
                ys.push_back(c.p1.v);
                xs.push_back(c.p2.u);
                ys.push_back(c.p2.v);
            } else {
                xs.push_back(c.center.u);
                ys.push_back(c.center.v);
            }
        }
    };
    add_loop_coords(outer);
    for (const Loop2D *h : holes)
        add_loop_coords(*h);

    auto make_scanlines = [](std::vector<double> &vals, double lo, double hi) {
        std::sort(vals.begin(), vals.end());
        std::vector<double> uniq;
        for (double v : vals) {
            if (uniq.empty() || v - uniq.back() > 1e-4)
                uniq.push_back(v);
        }
        std::vector<double> scans;
        for (size_t i = 0; i + 1 < uniq.size(); ++i) {
            scans.push_back(0.5 * (uniq[i] + uniq[i + 1]));
        }
        const int n_uni = 24;
        for (int i = 1; i <= n_uni; ++i) {
            scans.push_back(lo + (hi - lo) * ((double)i / (double)(n_uni + 1)));
        }
        return scans;
    };

    std::vector<double> scan_ys = make_scanlines(ys, outer.bmin.v, outer.bmax.v);
    std::vector<double> scan_xs = make_scanlines(xs, outer.bmin.u, outer.bmax.u);

    std::vector<double> hits;
    for (double y0 : scan_ys) {
        hits.clear();
        for (const auto &c : outer.curves)
            curve_horizontal_hits(c, y0, hits);
        for (const Loop2D *h : holes) {
            for (const auto &c : h->curves)
                curve_horizontal_hits(c, y0, hits);
        }
        std::sort(hits.begin(), hits.end());
        for (size_t i = 0; i + 1 < hits.size(); ++i) {
            if (hits[i + 1] - hits[i] <= 2.0 * kMinClearanceMm)
                continue;
            test_point({0.5 * (hits[i] + hits[i + 1]), y0});
        }
    }
    for (double x0 : scan_xs) {
        hits.clear();
        for (const auto &c : outer.curves)
            curve_vertical_hits(c, x0, hits);
        for (const Loop2D *h : holes) {
            for (const auto &c : h->curves)
                curve_vertical_hits(c, x0, hits);
        }
        std::sort(hits.begin(), hits.end());
        for (size_t i = 0; i + 1 < hits.size(); ++i) {
            if (hits[i + 1] - hits[i] <= 2.0 * kMinClearanceMm)
                continue;
            test_point({x0, 0.5 * (hits[i] + hits[i + 1])});
        }
    }
    return best_clearance > kMinClearanceMm;
}

inline J pt3_from_loc(const double loc[4][4], bool loc_ok, double scale_mm, const Pt2 &p) {
    if (!loc_ok)
        return nullptr;
    double u = p.u / scale_mm;
    double v = p.v / scale_mm;
    return J::array({
        (loc[3][0] + u * loc[0][0] + v * loc[1][0]) * scale_mm,
        (loc[3][1] + u * loc[0][1] + v * loc[1][1]) * scale_mm,
        (loc[3][2] + u * loc[0][2] + v * loc[1][2]) * scale_mm,
    });
}

inline J analyze_section_regions(const J &entities, const J &frame_json, const double loc[4][4],
                                 bool loc_ok, double scale_mm) {
    std::vector<Curve2D> open_curves;
    std::vector<Loop2D> loops;
    bool has_unsupported = false;

    auto read_pt2 = [](const J &arr, Pt2 &out) -> bool {
        if (!arr.is_array() || arr.size() != 2 || !arr[0].is_number() || !arr[1].is_number())
            return false;
        out.u = arr[0].get<double>();
        out.v = arr[1].get<double>();
        return std::isfinite(out.u) && std::isfinite(out.v);
    };

    for (const auto &e : entities) {
        if (!e.is_object() || e.value("is_construction", false) || e.value("is_projection", false))
            continue;
        std::string kind = e.value("kind", "");
        int eid = e.value("id", -1);
        if (kind == "circle") {
            Pt2 c = {};
            if (!read_pt2(e.value("center_2d_mm", J()), c) || !e.contains("radius_mm") ||
                !e["radius_mm"].is_number())
                continue;
            double r = e["radius_mm"].get<double>();
            if (!std::isfinite(r) || r <= kGeomEpsMm)
                continue;
            Curve2D cv;
            cv.kind = Circle;
            cv.entity_id = eid;
            cv.center = c;
            cv.radius = r;
            cv.p1 = {c.u + r, c.v};
            cv.p2 = cv.p1;
            cv.start_ang = 0.0;
            cv.sweep = kTwoPi;
            Loop2D lp;
            lp.curves.push_back(cv);
            lp.entity_ids.push_back(eid);
            lp.signed_area_mm2 = kPi * r * r;
            lp.area_mm2 = lp.signed_area_mm2;
            lp.perimeter_mm = kTwoPi * r;
            lp.bmin = {c.u - r, c.v - r};
            lp.bmax = {c.u + r, c.v + r};
            loops.push_back(std::move(lp));
        } else if (kind == "line") {
            Curve2D cv;
            cv.kind = Line;
            cv.entity_id = eid;
            if (read_pt2(e.value("end1_2d_mm", J()), cv.p1) &&
                read_pt2(e.value("end2_2d_mm", J()), cv.p2) &&
                std::hypot(cv.p2.u - cv.p1.u, cv.p2.v - cv.p1.v) > kGeomEpsMm) {
                open_curves.push_back(cv);
            }
        } else if (kind == "arc") {
            Curve2D cv;
            cv.kind = Arc;
            cv.entity_id = eid;
            if (!read_pt2(e.value("center_2d_mm", J()), cv.center) ||
                !read_pt2(e.value("start_2d_mm", J()), cv.p1) ||
                !read_pt2(e.value("end_2d_mm", J()), cv.p2) || !e.contains("radius_mm") ||
                !e["radius_mm"].is_number() || !e.contains("start_angle_rad") ||
                !e["start_angle_rad"].is_number() || !e.contains("end_angle_rad") ||
                !e["end_angle_rad"].is_number())
                continue;
            cv.radius = e["radius_mm"].get<double>();
            double sa = e["start_angle_rad"].get<double>();
            double ea = e["end_angle_rad"].get<double>();
            double sw = ea - sa;
            while (sw <= 0.0)
                sw += kTwoPi;
            while (sw > kTwoPi)
                sw -= kTwoPi;
            if (!std::isfinite(cv.radius) || cv.radius <= kGeomEpsMm || sw <= 1e-9)
                continue;
            cv.start_ang = norm_angle(sa);
            cv.sweep = sw;
            open_curves.push_back(cv);
        } else if (kind == "ellipse" || kind == "spline" || kind == "b_spline") {
            has_unsupported = true;
        }
    }

    // Weld open curve endpoints and extract closed chains.
    bool has_intersecting = false;
    if (!open_curves.empty()) {
        std::vector<Pt2> verts;
        auto vid_of = [&](const Pt2 &p) -> int {
            for (size_t i = 0; i < verts.size(); ++i) {
                if (pt_near(verts[i], p, kWeldEpsMm))
                    return (int)i;
            }
            verts.push_back(p);
            return (int)verts.size() - 1;
        };
        std::vector<std::pair<int, int>> ends(open_curves.size());
        std::map<int, std::vector<int>> adj;
        for (size_t i = 0; i < open_curves.size(); ++i) {
            int a = vid_of(open_curves[i].p1);
            int b = vid_of(open_curves[i].p2);
            ends[i] = {a, b};
            adj[a].push_back((int)i);
            adj[b].push_back((int)i);
        }
        for (const auto &kv : adj) {
            if (kv.second.size() > 2) {
                has_intersecting = true;
            }
        }
        if (!has_intersecting) {
            std::vector<bool> used(open_curves.size(), false);
            for (size_t start_i = 0; start_i < open_curves.size(); ++start_i) {
                if (used[start_i])
                    continue;
                int start_v = ends[start_i].first;
                int cur_v = start_v;
                int cur_e = (int)start_i;
                Loop2D lp;
                bool closed = false;
                while (cur_e >= 0 && !used[cur_e]) {
                    used[cur_e] = true;
                    Curve2D c = open_curves[cur_e];
                    int next_v = ends[cur_e].second;
                    if (ends[cur_e].first != cur_v) {
                        c = c.reversed();
                        next_v = ends[cur_e].first;
                    }
                    lp.curves.push_back(c);
                    lp.entity_ids.push_back(c.entity_id);
                    cur_v = next_v;
                    if (cur_v == start_v) {
                        closed = true;
                        break;
                    }
                    int nxt = -1;
                    for (int cand_e : adj[cur_v]) {
                        if (!used[cand_e]) {
                            nxt = cand_e;
                            break;
                        }
                    }
                    cur_e = nxt;
                }
                if (!closed || lp.curves.empty())
                    continue;
                double a2 = 0.0, perim = 0.0;
                Pt2 bmin = {std::numeric_limits<double>::infinity(),
                            std::numeric_limits<double>::infinity()};
                Pt2 bmax = {-std::numeric_limits<double>::infinity(),
                            -std::numeric_limits<double>::infinity()};
                for (const auto &c : lp.curves) {
                    a2 += c.twice_signed_area();
                    perim += c.length();
                    curve_bbox(c, bmin, bmax);
                }
                if (std::fabs(a2) <= 2.0 * kGeomEpsMm)
                    continue;
                if (a2 < 0.0) {
                    std::reverse(lp.curves.begin(), lp.curves.end());
                    std::reverse(lp.entity_ids.begin(), lp.entity_ids.end());
                    for (auto &c : lp.curves)
                        c = c.reversed();
                    a2 = -a2;
                }
                lp.signed_area_mm2 = 0.5 * a2;
                lp.area_mm2 = std::fabs(lp.signed_area_mm2);
                lp.perimeter_mm = perim;
                lp.bmin = bmin;
                lp.bmax = bmax;
                loops.push_back(std::move(lp));
            }
        }
    }

    // Check pairwise intersections across distinct loops (and non-adjacent curves within a loop).
    if (!has_intersecting && loops.size() >= 2) {
        for (size_t i = 0; i < loops.size() && !has_intersecting; ++i) {
            for (size_t j = i + 1; j < loops.size() && !has_intersecting; ++j) {
                if (loops[i].bmax.u < loops[j].bmin.u - kGeomEpsMm ||
                    loops[j].bmax.u < loops[i].bmin.u - kGeomEpsMm ||
                    loops[i].bmax.v < loops[j].bmin.v - kGeomEpsMm ||
                    loops[j].bmax.v < loops[i].bmin.v - kGeomEpsMm)
                    continue;
                for (const auto &ca : loops[i].curves) {
                    for (const auto &cb : loops[j].curves) {
                        if (curves_intersect(ca, cb, kGeomEpsMm)) {
                            has_intersecting = true;
                            break;
                        }
                    }
                    if (has_intersecting)
                        break;
                }
            }
        }
    }

    // Build nesting hierarchy for non-intersecting closed loops.
    bool has_nested = false;
    if (!has_intersecting && loops.size() >= 2) {
        for (size_t i = 0; i < loops.size(); ++i) {
            Pt2 probe = loops[i].curves[0].p1;
            int best_parent = -1;
            double best_area = std::numeric_limits<double>::infinity();
            for (size_t p = 0; p < loops.size(); ++p) {
                if (p == i || loops[p].area_mm2 <= loops[i].area_mm2 + kGeomEpsMm)
                    continue;
                if (point_in_loop(probe, loops[p]) && loops[p].area_mm2 < best_area) {
                    best_area = loops[p].area_mm2;
                    best_parent = (int)p;
                }
            }
            loops[i].parent = best_parent;
            if (best_parent >= 0) {
                has_nested = true;
                loops[best_parent].children.push_back((int)i);
            }
        }
        // Compute depths
        for (size_t i = 0; i < loops.size(); ++i) {
            int d = 0;
            int cur = loops[i].parent;
            size_t guard = 0;
            while (cur >= 0 && guard < loops.size()) {
                ++d;
                cur = loops[cur].parent;
                ++guard;
            }
            loops[i].depth = d;
        }
    }

    J anchors = J::array();
    int selected_count = 0;
    int excluded_count = 0;
    if (!has_intersecting && !has_unsupported && loops.size() >= 2) {
        std::vector<J> anchor_list;
        for (size_t i = 0; i < loops.size(); ++i) {
            if ((loops[i].depth % 2) != 0)
                continue;
            std::vector<const Loop2D *> holes;
            double net_area = loops[i].area_mm2;
            J excluded = J::array();
            for (int child_idx : loops[i].children) {
                holes.push_back(&loops[child_idx]);
                net_area -= loops[child_idx].area_mm2;
                std::vector<const Loop2D *> grand_holes;
                for (int gc : loops[child_idx].children)
                    grand_holes.push_back(&loops[gc]);
                Pt2 ep = {};
                double ecl = 0.0;
                if (find_best_interior_point(loops[child_idx], grand_holes, ep, ecl)) {
                    std::vector<int> eids = loops[child_idx].entity_ids;
                    std::sort(eids.begin(), eids.end());
                    excluded.push_back({
                        {"point_2d_mm", J::array({ep.u, ep.v})},
                        {"point_3d_mm", pt3_from_loc(loc, loc_ok, scale_mm, ep)},
                        {"boundary_clearance_mm", ecl},
                        {"loop_entity_ids", eids},
                        {"edge_count", (int)loops[child_idx].curves.size()},
                        {"perimeter_mm", loops[child_idx].perimeter_mm},
                        {"area_mm2", loops[child_idx].area_mm2},
                    });
                    ++excluded_count;
                }
            }
            Pt2 sp = {};
            double scl = 0.0;
            if (!find_best_interior_point(loops[i], holes, sp, scl))
                continue;
            std::vector<int> oids = loops[i].entity_ids;
            std::sort(oids.begin(), oids.end());
            std::sort(excluded.begin(), excluded.end(), [](const J &a, const J &b) {
                auto aa = a.value("area_mm2", 0.0), ab = b.value("area_mm2", 0.0);
                if (std::fabs(aa - ab) > 1e-6)
                    return aa > ab;
                return a["point_2d_mm"][0].get<double>() < b["point_2d_mm"][0].get<double>();
            });
            anchor_list.push_back({
                {"point_2d_mm", J::array({sp.u, sp.v})},
                {"point_3d_mm", pt3_from_loc(loc, loc_ok, scale_mm, sp)},
                {"boundary_clearance_mm", scl},
                {"outer_loop_entity_ids", oids},
                {"outer_edge_count", (int)loops[i].curves.size()},
                {"outer_perimeter_mm", loops[i].perimeter_mm},
                {"area_mm2", net_area},
                {"excluded_regions", excluded},
            });
            ++selected_count;
        }
        std::sort(anchor_list.begin(), anchor_list.end(), [](const J &a, const J &b) {
            double aa = a.value("area_mm2", 0.0), ab = b.value("area_mm2", 0.0);
            if (std::fabs(aa - ab) > 1e-6)
                return aa > ab;
            double ax = a["point_2d_mm"][0].get<double>(), bx = b["point_2d_mm"][0].get<double>();
            if (std::fabs(ax - bx) > 1e-6)
                return ax < bx;
            return a["point_2d_mm"][1].get<double>() < b["point_2d_mm"][1].get<double>();
        });
        for (auto &item : anchor_list)
            anchors.push_back(std::move(item));
    }

    J analysis = {
        {"loop_count", (int)loops.size()},
        {"has_nested_loops", has_nested},
        {"has_intersecting_loops", has_intersecting},
        {"has_unsupported_curves", has_unsupported},
        {"selected_region_count", selected_count},
        {"excluded_region_count", excluded_count},
    };
    if (frame_json.is_object())
        analysis["sketch_frame"] = frame_json;

    return {
        {"region_analysis", std::move(analysis)},
        {"region_anchors", std::move(anchors)},
    };
}

} // namespace section_regions
