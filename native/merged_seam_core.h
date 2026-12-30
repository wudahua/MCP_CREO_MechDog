// FEAT-271 1.1C. Pure evaluators, millimetres. No model/session state.
#pragma once
#include "surface_quality_core.h"

namespace sq {
struct SectionPlane {
    Vec3 origin, normal;
    double distance(Vec3 p) const {
        return dot(p - origin, normal);
    }
};

// Collect trim crossings. Refuse multiple branches rather than choosing a chord.
inline bool section_crossings(const EdgeEval &edge, const SectionPlane &plane,
                              std::vector<Vec3> &roots) {
    auto add = [&](Vec3 p) {
        for (auto q : roots)
            if (norm(p - q) < 1e-7)
                return;
        roots.push_back(p);
    };
    Vec3 p, t;
    double prev = 0;
    for (int i = 0; i <= 64; ++i) {
        double hi = i / 64., lo = (i - 1) / 64.;
        if (!edge.eval(hi, p, t))
            return false;
        double d = plane.distance(p);
        if (std::abs(d) < 1e-9)
            add(p);
        if (i && prev * d < 0 && std::abs(prev) >= 1e-9 && std::abs(d) >= 1e-9) {
            for (int k = 0; k < 48; ++k) {
                double mid = (hi + lo) / 2;
                if (!edge.eval(mid, p, t))
                    return false;
                if (plane.distance(p) * prev > 0)
                    lo = mid;
                else
                    hi = mid;
            }
            if (std::abs(plane.distance(p)) > 1e-7)
                return false;
            add(p);
        }
        prev = d;
    }
    return true;
}

// Parameterize one open branch by its chord coordinate. Solve the two
// constraints in UV; never accept the projected chord as the section.
inline EdgeEval section_path(FaceEval f, SectionPlane plane, Vec3 a, Vec3 b) {
    EdgeEval path;
    Vec3 axis = b - a;
    path.length = norm(axis);
    if (!normalize(axis))
        return path;
    path.eval = [=](double t, Vec3 &p, Vec3 &tan) {
        Vec3 seed = a + (b - a) * t, du, dv, n;
        double uv[2];
        if (!f.project(seed, uv))
            return false;
        for (int k = 0; k < 24; ++k) {
            if (!f.eval(uv, p, du, dv, n))
                return false;
            double h = plane.distance(p), s = dot(p - seed, axis);
            tan = cross(n, plane.normal);
            if (!normalize(tan) || std::abs(dot(tan, axis)) < 1e-8)
                return false;
            if (dot(tan, axis) < 0)
                tan = tan * (-1);
            if (std::abs(h) < 1e-8 && std::abs(s) < 1e-8)
                return true;
            double u = dot(du, plane.normal), v = dot(dv, plane.normal), x = dot(du, axis),
                   y = dot(dv, axis);
            double det = u * y - v * x;
            if (std::abs(det) < 1e-18)
                return false;
            uv[0] += (s * v - h * y) / det;
            uv[1] += (h * x - s * u) / det;
        }
        return false;
    };
    return path;
}

struct LimitSide {
    bool valid = false, jet_ok = false;
    Vec3 inward, point;
    SurfaceJet jet;
};

// Probe trim membership separately from derivative evaluation. On a shared
// edge each incident face has its own one-sided limit. On an interior cut
// evaluate independent near-limit UV offsets to retain sided derivatives.
inline LimitSide limit_side(const EdgeEval &path, const FaceEval &face, double t, Vec3 p,
                            Vec3 tangent, const SectionPlane *plane, int sign, bool interior) {
    LimitSide out;
    double uv[2];
    Vec3 du, dv, n;
    if (!face.project(p, uv) || !face.eval(uv, out.point, du, dv, n) ||
        norm(out.point - p) > 1e-6 || !normalize(n))
        return out;
    Vec3 across = cross(n, tangent);
    if (!normalize(across))
        return out;
    if (plane && dot(across, plane->normal) * sign < 0)
        across = across * (-1);
    if (plane && dot(across, plane->normal) * sign < 1e-8)
        return out;
    if (interior && t > 0 && t < 1 && face.inside(uv) != 1)
        return out;
    for (double shift : {0., 0.001, 0.005, 0.01}) {
        if (shift > 0 && t != 0 && t != 1)
            break;
        Vec3 q = p, tan = tangent, u = du, v = dv, normal = n;
        double base[2] = {uv[0], uv[1]};
        if (shift > 0 && (!path.eval(t == 0 ? shift : 1 - shift, q, tan) ||
                          !face.project(q, base) || !face.eval(base, q, u, v, normal)))
            continue;
        Vec3 dir = cross(normal, tan);
        if (!normalize(dir))
            continue;
        if (dot(dir, across) < 0)
            dir = dir * (-1);
        for (double factor : {0.0001, 0.001, 0.004, 0.016}) {
            double delta[2];
            if (!uv_step_for(u, v, dir * (path.length * factor), delta))
                return out;
            double plus[] = {base[0] + delta[0], base[1] + delta[1]},
                   minus[] = {base[0] - delta[0], base[1] - delta[1]};
            int pos = face.inside(plus), neg = face.inside(minus);
            if (pos < 0 || neg < 0)
                return out;
            if (interior ? pos != 1 : pos == neg)
                continue;
            if (plane && pos != 1)
                continue;
            Vec3 probe, pu, pv, pn;
            if (!face.eval(pos ? plus : minus, probe, pu, pv, pn))
                return out;
            if (plane && plane->distance(probe) * sign <= 0)
                continue;
            out.inward = pos ? across : across * (-1);
            out.valid = true;
            if (!face.eval_jet)
                return out;
            double limit[2] = {uv[0], uv[1]};
            if (interior) {
                double step[2];
                if (!uv_step_for(du, dv, across * 1e-8, step))
                    return out;
                limit[0] += step[0];
                limit[1] += step[1];
            }
            out.jet_ok = face.eval_jet(limit, out.jet);
            if (out.jet_ok && interior && plane && plane->distance(out.jet.point) * sign <= 0)
                out.jet_ok = false;
            if (out.jet_ok) {
                Vec3 side = cross(cross(out.jet.du, out.jet.dv), tangent);
                if (!normalize(side)) {
                    out.jet_ok = false;
                    return out;
                }
                out.inward = dot(side, out.inward) < 0 ? side * (-1) : side;
            }
            return out;
        }
    }
    return out;
}

struct SectionStation {
    bool position = false;
    Vec3 point;
    LimitSide a, b;
    double angle = 0;
};
inline SectionStation section_station(const EdgeEval &path, const FaceEval &a, const FaceEval &b,
                                      double t, const SectionPlane *plane, bool interior) {
    SectionStation row;
    Vec3 tan;
    if (!path.eval || !(path.length > 0) || !path.eval(t, row.point, tan) || !finite3(row.point) ||
        !normalize(tan) || (plane && std::abs(plane->distance(row.point)) > 1e-7))
        return row;
    row.position = true;
    row.a = limit_side(path, a, t, row.point, tan, plane, 1, interior);
    row.b = limit_side(path, b, t, row.point, tan, plane, -1, interior);
    if (row.a.valid && row.b.valid)
        row.angle = angle_deg(row.a.inward, row.b.inward * (-1));
    return row;
}
} // namespace sq
