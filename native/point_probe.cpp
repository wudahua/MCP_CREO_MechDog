#include "pch.h"
#include "generic_api.h"
#include "inspection_units.h"
#include "assembly_units.h"
// P1-6 / FEAT-129: read-only point-in-solid and ray-material-interval probe.
//
// Uses ProSolidRayIntersectionCompute (ProSolid.h) against the live solid's
// active-body surfaces (filtering out datum planes, quilts and edge duplicates).
// Three non-axis-aligned rays cast from each query point vote on inside_solid
// via odd/even crossing parity after deduplicating coincident hits within
// tolerance; any hit within boundary_tol marks on_boundary=true. When the
// caller also supplies an explicit unit direction, one extra ray along that
// direction reports the signed material intervals [t_start, t_end] in mm.

#include <algorithm>
#include <array>
#include <cmath>
#include <set>
#include <vector>

ProError collect_active_solid_surface_ids(ProSolid target, std::set<int> &out_ids) {
    ProSolidBody *bodies = nullptr;
    const ProError collect_code = ProSolidBodiesCollect(target, &bodies);
    if (collect_code != PRO_TK_NO_ERROR)
        return collect_code;
    int body_count = 0;
    if (ProArraySizeGet((ProArray)bodies, &body_count) != PRO_TK_NO_ERROR) {
        ProArrayFree((ProArray *)&bodies);
        return PRO_TK_GENERAL_ERROR;
    }
    struct Collect {
        std::set<int> *ids;
        ProError code = PRO_TK_NO_ERROR;
    } ctx{&out_ids, PRO_TK_NO_ERROR};
    for (int i = 0; i < body_count; ++i) {
        ProSolidBodyState state = PRO_BODY_STATE_ACTIVE;
        if (ProSolidBodyStateGet(&bodies[i], &state) != PRO_TK_NO_ERROR ||
            state != PRO_BODY_STATE_ACTIVE)
            continue;
        ProError visit = ProSolidBodySurfaceVisit(
            &bodies[i],
            [](ProSurface srf, ProError status, ProAppData data) -> ProError {
                auto *c = (Collect *)data;
                if (status != PRO_TK_NO_ERROR) {
                    if (c->code == PRO_TK_NO_ERROR)
                        c->code = status;
                    return status;
                }
                int id = -1;
                if (ProSurfaceIdGet(srf, &id) == PRO_TK_NO_ERROR)
                    c->ids->insert(id);
                return PRO_TK_NO_ERROR;
            },
            &ctx);
        if (visit != PRO_TK_NO_ERROR && ctx.code == PRO_TK_NO_ERROR)
            ctx.code = visit;
    }
    ProArrayFree((ProArray *)&bodies);
    return ctx.code;
}

struct RayCastHits {
    ProError query_code = PRO_TK_NO_ERROR;
    std::vector<double> signed_t_native;
};

static RayCastHits cast_solid_ray(ProMdl target, const double origin_native[3],
                                  const double unit_dir[3], const std::set<int> &solid_surfaces,
                                  double aperture_native, double merge_tol_native) {
    RayCastHits out;
    ProRay ray = {};
    for (int k = 0; k < 3; ++k) {
        ray.start_point[k] = origin_native[k];
        ray.dir_vector[k] = unit_dir[k];
    }
    ProSelection *sel_arr = nullptr;
    int count = 0;
    out.query_code =
        ProSolidRayIntersectionCompute(target, aperture_native, &ray, &sel_arr, &count);
    // ProSolid.h: ProSolidRayIntersectionCompute allocates p_sel_arr and reuses it
    // on subsequent calls — caller must NOT free sel_arr or its elements.
    if (out.query_code != PRO_TK_NO_ERROR) {
        if (out.query_code == PRO_TK_E_NOT_FOUND)
            out.query_code = PRO_TK_NO_ERROR;
        return out;
    }
    std::vector<double> raw_t;
    raw_t.reserve(count);
    for (int i = 0; i < count; ++i) {
        ProModelitem item = {};
        if (ProSelectionModelitemGet(sel_arr[i], &item) != PRO_TK_NO_ERROR)
            continue;
        if (item.type != PRO_SURFACE)
            continue;
        if (solid_surfaces.find(item.id) == solid_surfaces.end())
            continue;
        ProPoint3d hit = {};
        if (ProSelectionPoint3dGet(sel_arr[i], hit) != PRO_TK_NO_ERROR)
            continue;
        double t = (hit[0] - origin_native[0]) * unit_dir[0] +
                   (hit[1] - origin_native[1]) * unit_dir[1] +
                   (hit[2] - origin_native[2]) * unit_dir[2];
        if (std::isfinite(t))
            raw_t.push_back(t);
    }
    std::sort(raw_t.begin(), raw_t.end());
    for (double t : raw_t) {
        if (out.signed_t_native.empty() ||
            std::fabs(t - out.signed_t_native.back()) > merge_tol_native)
            out.signed_t_native.push_back(t);
    }
    return out;
}

struct AssemblyProbeLeaf {
    ProMdl part_mdl = nullptr;
    ProMatrix from_asm = {};
    std::string model_name;
    std::vector<int> comp_path;
    std::set<int> solid_surfaces;
};

struct AssemblyProbeCollector {
    ProSolid root = nullptr;
    ProIdTable path_ids = {};
    int depth = 0;
    std::vector<AssemblyProbeLeaf> leaves;
};

static ProError collect_assembly_probe_leaves(ProFeature *feature, ProError status,
                                              ProAppData data) {
    auto *ctx = (AssemblyProbeCollector *)data;
    if (status != PRO_TK_NO_ERROR)
        return status;
    ProFeattype ftype = PRO_FEAT_FIRST_FEAT;
    if (ProFeatureTypeGet(feature, &ftype) != PRO_TK_NO_ERROR || ftype != PRO_FEAT_COMPONENT)
        return PRO_TK_NO_ERROR;
    ProFeatStatus fstate = PRO_FEAT_ACTIVE;
    if (ProFeatureStatusGet(feature, &fstate) != PRO_TK_NO_ERROR || fstate != PRO_FEAT_ACTIVE)
        return PRO_TK_NO_ERROR;
    if (ctx->depth >= PRO_MAX_ASSEM_LEVEL)
        return PRO_TK_NO_ERROR;

    ProMdl comp_mdl = nullptr;
    ProMdlType comp_type = PRO_MDL_UNUSED;
    if (ProAsmcompMdlGet((ProAsmcomp *)feature, &comp_mdl) != PRO_TK_NO_ERROR || !comp_mdl ||
        ProMdlTypeGet(comp_mdl, &comp_type) != PRO_TK_NO_ERROR)
        return PRO_TK_NO_ERROR;

    ctx->path_ids[ctx->depth++] = feature->id;
    if (comp_type == PRO_MDL_ASSEMBLY) {
        ProSolidFeatVisit((ProSolid)comp_mdl, collect_assembly_probe_leaves, nullptr, ctx);
    } else if (comp_type == PRO_MDL_PART) {
        ProAsmcomppath cpath = {};
        ProMatrix from_asm = {};
        if (ProAsmcomppathInit(ctx->root, ctx->path_ids, ctx->depth, &cpath) == PRO_TK_NO_ERROR &&
            ProAsmcomppathTrfGet(&cpath, PRO_B_FALSE, from_asm) == PRO_TK_NO_ERROR) {
            AssemblyProbeLeaf leaf;
            leaf.part_mdl = comp_mdl;
            std::memcpy(leaf.from_asm, from_asm, sizeof(ProMatrix));
            ProMdlName wname = {};
            if (ProMdlMdlnameGet(comp_mdl, wname) == PRO_TK_NO_ERROR)
                leaf.model_name = utf8(wname);
            leaf.comp_path.assign(ctx->path_ids, ctx->path_ids + ctx->depth);
            collect_active_solid_surface_ids((ProSolid)comp_mdl, leaf.solid_surfaces);
            if (!leaf.solid_surfaces.empty())
                ctx->leaves.push_back(std::move(leaf));
        }
    }
    --ctx->depth;
    return PRO_TK_NO_ERROR;
}

static void xform_point_row(const ProMatrix m, const double in_p[3], double out_p[3]) {
    out_p[0] = in_p[0] * m[0][0] + in_p[1] * m[1][0] + in_p[2] * m[2][0] + m[3][0];
    out_p[1] = in_p[0] * m[0][1] + in_p[1] * m[1][1] + in_p[2] * m[2][1] + m[3][1];
    out_p[2] = in_p[0] * m[0][2] + in_p[1] * m[1][2] + in_p[2] * m[2][2] + m[3][2];
}

static double xform_dir_row_unit(const ProMatrix m, const double in_d[3], double out_d[3]) {
    double vx = in_d[0] * m[0][0] + in_d[1] * m[1][0] + in_d[2] * m[2][0];
    double vy = in_d[0] * m[0][1] + in_d[1] * m[1][1] + in_d[2] * m[2][1];
    double vz = in_d[0] * m[0][2] + in_d[1] * m[1][2] + in_d[2] * m[2][2];
    double len = std::sqrt(vx * vx + vy * vy + vz * vz);
    if (std::isfinite(len) && len > 1e-12) {
        out_d[0] = vx / len;
        out_d[1] = vy / len;
        out_d[2] = vz / len;
        return len;
    }
    out_d[0] = in_d[0];
    out_d[1] = in_d[1];
    out_d[2] = in_d[2];
    return 1.0;
}

J generic_probe_points(const J &op) {
    const InspectionLengthUnits units = inspect_length_units(board);
    const MillimeterScale scale = length_scale_to_mm(board, units);
    const bool has_points =
        op.contains("points") && op["points"].is_array() && !op["points"].empty();
    bool has_dir = false;
    double user_dir[3] = {0.0, 0.0, 0.0};
    if (op.contains("direction") && op["direction"].is_array() && op["direction"].size() == 3) {
        double dx = op["direction"][0].get<double>();
        double dy = op["direction"][1].get<double>();
        double dz = op["direction"][2].get<double>();
        double len = std::sqrt(dx * dx + dy * dy + dz * dz);
        if (std::isfinite(len) && len > 1e-12) {
            user_dir[0] = dx / len;
            user_dir[1] = dy / len;
            user_dir[2] = dz / len;
            has_dir = true;
        }
    }

    J response = {
        {"status", "unavailable"},
        {"reason", nullptr},
        {"query_code", 0},
        {"units", units.code == PRO_TK_NO_ERROR ? J(utf8(units.length.name)) : J(nullptr)},
        {"scale_to_mm", scale.known ? J(scale.scale) : J(nullptr)},
        {"direction", has_dir ? J::array({user_dir[0], user_dir[1], user_dir[2]}) : J(nullptr)},
        {"inside_solid_method", "three_non_axis_ray_majority_vote"},
        {"interval_basis",
         has_dir ? J("signed_offset_along_unit_direction_from_point_mm") : J(nullptr)},
        {"active_solid_surface_count", 0},
        {"results", J::array()},
    };

    if (!has_points) {
        response["reason"] = "invalid_points";
        response["query_code"] = (int)PRO_TK_BAD_INPUTS;
        return response;
    }
    if (!scale.known) {
        response["reason"] = "unit_scale_unknown";
        response["query_code"] =
            (int)(scale.unit_query_code != PRO_TK_NO_ERROR ? scale.unit_query_code
                                                           : scale.conversion_query_code);
        return response;
    }

    ProMdlType board_type = PRO_MDL_UNUSED;
    ProMdlTypeGet(board, &board_type);
    const bool is_assembly = (board_type == PRO_MDL_ASSEMBLY);

    // Three irrational-ratio unit vectors minimize grazing hits on principal planes/edges.
    static const std::array<std::array<double, 3>, 3> vote_dirs = {{
        {0.7310552645526453, 0.5170390814141414, 0.4452291109911099},
        {0.3191538243211462, 0.8414709848078965, -0.4362705152035401},
        {-0.6123724356957945, 0.2738612787525831, 0.7416198487095663},
    }};
    // Normalize exact unit length at runtime to avoid any rounding drift.
    std::array<std::array<double, 3>, 3> dirs = vote_dirs;
    for (auto &d : dirs) {
        double n = std::sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
        d[0] /= n;
        d[1] /= n;
        d[2] /= n;
    }

    // ProSolid.h: aperture_radius is in pixels (<= 0 uses Creo's default).
    const double aperture_pixels = 0.0;
    const double merge_tol_native = 1e-3 / scale.scale;
    const double boundary_tol_native = 1e-3 / scale.scale;

    if (is_assembly) {
        // FEAT-221: read-only assembly world-coordinate point probe across all active leaf
        // part occurrences, transforming each point/ray into component local coordinates.
        AssemblyProbeCollector collector;
        collector.root = (ProSolid)board;
        ProSolidFeatVisit((ProSolid)board, collect_assembly_probe_leaves, nullptr, &collector);
        int total_surfaces = 0;
        for (const auto &leaf : collector.leaves)
            total_surfaces += (int)leaf.solid_surfaces.size();
        response["model_type"] = "assembly";
        response["probed_component_count"] = (int)collector.leaves.size();
        response["active_solid_surface_count"] = total_surfaces;

        J results = J::array();
        int point_index = 0;
        for (const auto &pt : op["points"]) {
            double p_mm[3] = {pt[0].get<double>(), pt[1].get<double>(), pt[2].get<double>()};
            double p_asm[3] = {p_mm[0] / scale.scale, p_mm[1] / scale.scale, p_mm[2] / scale.scale};

            bool any_inside = false;
            bool any_boundary = false;
            int total_valid_rays = 0;
            J hit_components = J::array();
            std::vector<std::pair<double, double>> merged_intervals;

            for (const auto &leaf : collector.leaves) {
                double p_comp[3] = {};
                xform_point_row(leaf.from_asm, p_asm, p_comp);

                int inside_votes = 0;
                int outside_votes = 0;
                bool comp_boundary = false;
                int valid_rays = 0;
                for (const auto &d : dirs) {
                    double d_comp[3] = {};
                    double dir_scale = xform_dir_row_unit(leaf.from_asm, d.data(), d_comp);
                    double c_merge_tol = merge_tol_native * dir_scale;
                    double c_bound_tol = boundary_tol_native * dir_scale;
                    RayCastHits hits =
                        cast_solid_ray(leaf.part_mdl, p_comp, d_comp, leaf.solid_surfaces,
                                       aperture_pixels, c_merge_tol);
                    if (hits.query_code != PRO_TK_NO_ERROR)
                        continue;
                    ++valid_rays;
                    int pos_count = 0;
                    bool bhit = false;
                    for (double t : hits.signed_t_native) {
                        if (std::fabs(t) <= c_bound_tol) {
                            bhit = true;
                            break;
                        }
                        if (t > 0.0)
                            ++pos_count;
                    }
                    if (bhit)
                        comp_boundary = true;
                    else if ((pos_count % 2) == 1)
                        ++inside_votes;
                    else
                        ++outside_votes;
                }
                total_valid_rays += valid_rays;
                const bool comp_inside =
                    valid_rays > 0 && (comp_boundary || inside_votes > outside_votes);
                if (comp_inside) {
                    any_inside = true;
                    if (comp_boundary)
                        any_boundary = true;
                    hit_components.push_back({
                        {"model_name", leaf.model_name},
                        {"component_path", leaf.comp_path},
                        {"on_boundary", comp_boundary},
                    });
                }

                if (has_dir) {
                    double d_comp[3] = {};
                    double dir_scale = xform_dir_row_unit(leaf.from_asm, user_dir, d_comp);
                    double c_merge_tol = merge_tol_native * dir_scale;
                    RayCastHits dh =
                        cast_solid_ray(leaf.part_mdl, p_comp, d_comp, leaf.solid_surfaces,
                                       aperture_pixels, c_merge_tol);
                    for (size_t k = 0; k + 1 < dh.signed_t_native.size(); k += 2) {
                        double t0_mm = (dh.signed_t_native[k] / dir_scale) * scale.scale;
                        double t1_mm = (dh.signed_t_native[k + 1] / dir_scale) * scale.scale;
                        if (t1_mm > t0_mm)
                            merged_intervals.push_back({t0_mm, t1_mm});
                    }
                }
            }

            const bool has_verdict = collector.leaves.empty() || total_valid_rays > 0;
            J entry = {
                {"index", point_index},
                {"point_mm", J::array({p_mm[0], p_mm[1], p_mm[2]})},
                {"inside_solid", has_verdict ? J(any_inside) : J(nullptr)},
                {"on_boundary", has_verdict ? J(any_boundary) : J(nullptr)},
                {"hit_components", hit_components},
            };
            if (has_dir) {
                entry["interval_origin_mm"] = J::array({p_mm[0], p_mm[1], p_mm[2]});
                std::sort(merged_intervals.begin(), merged_intervals.end());
                std::vector<std::pair<double, double>> coalesced;
                for (const auto &iv : merged_intervals) {
                    if (coalesced.empty() || iv.first > coalesced.back().second + 1e-3)
                        coalesced.push_back(iv);
                    else if (iv.second > coalesced.back().second)
                        coalesced.back().second = iv.second;
                }
                J intervals = J::array();
                J world_intervals = J::array();
                for (const auto &iv : coalesced) {
                    const double t0_mm = iv.first;
                    const double t1_mm = iv.second;
                    intervals.push_back(J::array({t0_mm, t1_mm}));
                    world_intervals.push_back({
                        {"start_mm",
                         J::array({p_mm[0] + t0_mm * user_dir[0], p_mm[1] + t0_mm * user_dir[1],
                                   p_mm[2] + t0_mm * user_dir[2]})},
                        {"end_mm",
                         J::array({p_mm[0] + t1_mm * user_dir[0], p_mm[1] + t1_mm * user_dir[1],
                                   p_mm[2] + t1_mm * user_dir[2]})},
                        {"offset_mm", J::array({t0_mm, t1_mm})},
                        {"length_mm", t1_mm - t0_mm},
                    });
                }
                entry["material_intervals_mm"] = intervals;
                entry["material_intervals_world_mm"] = world_intervals;
            }
            results.push_back(std::move(entry));
            ++point_index;
        }
        response["status"] = "measured";
        response["results"] = std::move(results);
        return response;
    }

    std::set<int> solid_surfaces;
    const ProError surf_code = collect_active_solid_surface_ids((ProSolid)board, solid_surfaces);
    response["active_solid_surface_count"] = (int)solid_surfaces.size();
    if (surf_code != PRO_TK_NO_ERROR && solid_surfaces.empty()) {
        response["reason"] = "solid_surfaces_unavailable";
        response["query_code"] = (int)surf_code;
        return response;
    }

    J results = J::array();
    int point_index = 0;
    for (const auto &pt : op["points"]) {
        double p_mm[3] = {pt[0].get<double>(), pt[1].get<double>(), pt[2].get<double>()};
        double p_native[3] = {p_mm[0] / scale.scale, p_mm[1] / scale.scale, p_mm[2] / scale.scale};

        int inside_votes = 0;
        int outside_votes = 0;
        bool on_boundary = false;
        int valid_rays = 0;
        ProError first_ray_err = PRO_TK_NO_ERROR;

        if (solid_surfaces.empty()) {
            outside_votes = 3;
            valid_rays = 3;
        } else {
            for (const auto &d : dirs) {
                RayCastHits hits = cast_solid_ray(board, p_native, d.data(), solid_surfaces,
                                                  aperture_pixels, merge_tol_native);
                if (hits.query_code != PRO_TK_NO_ERROR) {
                    if (first_ray_err == PRO_TK_NO_ERROR)
                        first_ray_err = hits.query_code;
                    continue;
                }
                ++valid_rays;
                int pos_count = 0;
                bool boundary_hit = false;
                for (double t : hits.signed_t_native) {
                    if (std::fabs(t) <= boundary_tol_native) {
                        boundary_hit = true;
                        break;
                    }
                    if (t > 0.0)
                        ++pos_count;
                }
                if (boundary_hit) {
                    on_boundary = true;
                } else if ((pos_count % 2) == 1) {
                    ++inside_votes;
                } else {
                    ++outside_votes;
                }
            }
        }

        J entry = {
            {"index", point_index},
            {"point_mm", J::array({p_mm[0], p_mm[1], p_mm[2]})},
            {"inside_solid",
             valid_rays > 0 ? J(on_boundary || inside_votes > outside_votes) : J(nullptr)},
            {"on_boundary", valid_rays > 0 ? J(on_boundary) : J(nullptr)},
            {"votes",
             {{"inside", inside_votes}, {"outside", outside_votes}, {"valid_rays", valid_rays}}},
        };
        if (first_ray_err != PRO_TK_NO_ERROR)
            entry["ray_query_code"] = (int)first_ray_err;

        if (has_dir) {
            entry["interval_origin_mm"] = J::array({p_mm[0], p_mm[1], p_mm[2]});
            if (solid_surfaces.empty()) {
                entry["material_intervals_mm"] = J::array();
                entry["material_intervals_world_mm"] = J::array();
                entry["ray_hits_mm"] = J::array();
            } else {
                RayCastHits dh = cast_solid_ray(board, p_native, user_dir, solid_surfaces,
                                                aperture_pixels, merge_tol_native);
                J hits_mm = J::array();
                for (double t : dh.signed_t_native)
                    hits_mm.push_back(t * scale.scale);
                entry["ray_hits_mm"] = hits_mm;
                J intervals = J::array();
                J world_intervals = J::array();
                for (size_t k = 0; k + 1 < dh.signed_t_native.size(); k += 2) {
                    const double t0_mm = dh.signed_t_native[k] * scale.scale;
                    const double t1_mm = dh.signed_t_native[k + 1] * scale.scale;
                    intervals.push_back(J::array({t0_mm, t1_mm}));
                    world_intervals.push_back({
                        {"start_mm",
                         J::array({p_mm[0] + t0_mm * user_dir[0], p_mm[1] + t0_mm * user_dir[1],
                                   p_mm[2] + t0_mm * user_dir[2]})},
                        {"end_mm",
                         J::array({p_mm[0] + t1_mm * user_dir[0], p_mm[1] + t1_mm * user_dir[1],
                                   p_mm[2] + t1_mm * user_dir[2]})},
                        {"offset_mm", J::array({t0_mm, t1_mm})},
                        {"length_mm", t1_mm - t0_mm},
                    });
                }
                entry["material_intervals_mm"] = intervals;
                entry["material_intervals_world_mm"] = world_intervals;
                if (dh.query_code != PRO_TK_NO_ERROR)
                    entry["direction_query_code"] = (int)dh.query_code;
            }
        }
        results.push_back(std::move(entry));
        ++point_index;
    }

    response["status"] = "measured";
    response["results"] = std::move(results);
    return response;
}
