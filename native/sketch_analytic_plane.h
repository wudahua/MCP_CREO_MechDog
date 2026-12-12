#pragma once
// FEAT-158 (P1-1): reference-free analytic sketch plane builder extracted from
// generic_sketch.cpp to keep translation unit line counts under the native layout gate.

#include "generic_internal.h"
#include <cmath>
#include <string>

static int build_analytic_sketch_plane_surface(const J &p, const std::string &pts_label,
                                               const std::string &plane_label,
                                               V &requested_normal_out) {
    V orig = vec(p.at("origin"));
    V n_vec = {}, u_vec = {}, v_vec = {};
    if (p.contains("u_axis") && p.contains("v_axis")) {
        u_vec = normalized(vec(p.at("u_axis")));
        V raw_v = vec(p.at("v_axis"));
        V v_perp = add(raw_v, scale(u_vec, -dot(raw_v, u_vec)));
        v_vec = normalized(v_perp);
        n_vec = normalized(cross(u_vec, v_vec));
        if (p.value("flip", false))
            n_vec = scale(n_vec, -1.0);
    } else {
        n_vec = normalized(vec(p.at("normal")));
        if (p.value("flip", false))
            n_vec = scale(n_vec, -1.0);
        if (p.contains("u_axis")) {
            V raw_u = vec(p.at("u_axis"));
            u_vec = normalized(add(raw_u, scale(n_vec, -dot(raw_u, n_vec))));
            v_vec = normalized(cross(n_vec, u_vec));
        } else if (p.contains("v_axis")) {
            V raw_v = vec(p.at("v_axis"));
            v_vec = normalized(add(raw_v, scale(n_vec, -dot(raw_v, n_vec))));
            u_vec = normalized(cross(v_vec, n_vec));
        } else {
            V pref = fabs(n_vec[0]) < 0.9 ? V{1, 0, 0} : V{0, 1, 0};
            u_vec = normalized(add(pref, scale(n_vec, -dot(pref, n_vec))));
            v_vec = normalized(cross(n_vec, u_vec));
        }
    }
    requested_normal_out = n_vec;
    int principal_axis = -1;
    if (fabs(n_vec[0]) > 1.0 - 1e-9 && fabs(orig[0]) <= 1e-7)
        principal_axis = 0;
    else if (fabs(n_vec[1]) > 1.0 - 1e-9 && fabs(orig[1]) <= 1e-7)
        principal_axis = 1;
    else if (fabs(n_vec[2]) > 1.0 - 1e-9 && fabs(orig[2]) <= 1e-7)
        principal_axis = 2;
    if (principal_axis >= 0) {
        J reference = {{"kind", "datum_plane"},
                       {"axis", principal_axis == 0   ? "x"
                                : principal_axis == 1 ? "y"
                                                      : "z"},
                       {"offset", 0}};
        ProSelection s = resolve(reference);
        ProModelitem mi;
        CK(ProSelectionModelitemGet(s, &mi));
        ProSelectionFree(&s);
        return mi.id;
    }
    const std::string p0_name = pts_label + "_a";
    const std::string p1_name = pts_label + "_b";
    const std::string p2_name = pts_label + "_c";
    V q1 = add(orig, scale(u_vec, 50.0));
    V q2 = add(orig, scale(v_vec, 50.0));
    J pt_op = {{"op", "datum_points"},
               {"label", pts_label},
               {"reference", {{"kind", "default_csys"}}},
               {"points", J::array({J{{"name", p0_name}, {"position", xyz(orig.data())}},
                                    J{{"name", p1_name}, {"position", xyz(q1.data())}},
                                    J{{"name", p2_name}, {"position", xyz(q2.data())}}})}};
    generic_points(pt_op);
    J pl_op = {{"op", "datum_plane"},
               {"label", plane_label},
               {"reference",
                {{"kind", "through_points"}, {"points", J::array({p0_name, p1_name, p2_name})}}}};
    J details = through_points_plane(pl_op);
    return details["plane_frame"]["surface_id"].get<int>();
}
