#pragma once
// FEAT-224: topological solid lump / shell connectivity helpers shared by
// generic_inspection.cpp (inspection() and count_solid_lumps_quick()).

#include <algorithm>
#include <cmath>
#include <map>
#include <utility>
#include <vector>

struct BodyConnectivitySummary {
    int total_connected_lumps = 0;
    int total_connected_shells = 0;
    bool disconnected_lump_detected = false;
};

static inline BodyConnectivitySummary analyze_body_connectivity(const J &gsurfaces, const J &gedges,
                                                                J &bodies) {
    BodyConnectivitySummary summary;
    if (gsurfaces.empty())
        return summary;
    std::map<int, int> surf_to_idx;
    std::vector<int> surf_body;
    surf_body.reserve(gsurfaces.size());
    for (size_t si = 0; si < gsurfaces.size(); ++si) {
        const int sid = gsurfaces[si].value("id", -1);
        const int bid = gsurfaces[si].value("body_id", -1);
        if (sid >= 0)
            surf_to_idx[sid] = (int)si;
        surf_body.push_back(bid);
    }
    std::vector<int> parent(gsurfaces.size());
    for (size_t i = 0; i < parent.size(); ++i)
        parent[i] = (int)i;
    auto dsu_find = [&](int x) {
        while (parent[x] != x) {
            parent[x] = parent[parent[x]];
            x = parent[x];
        }
        return x;
    };
    auto dsu_unite = [&](int a, int b) {
        int ra = dsu_find(a), rb = dsu_find(b);
        if (ra != rb)
            parent[ra] = rb;
    };
    for (const auto &edge_item : gedges) {
        if (!edge_item.contains("adjacent_surfaces") || !edge_item["adjacent_surfaces"].is_array())
            continue;
        const auto &adj = edge_item["adjacent_surfaces"];
        if (adj.size() < 2)
            continue;
        auto it0 = surf_to_idx.find(adj[0].get<int>());
        auto it1 = surf_to_idx.find(adj[1].get<int>());
        if (it0 != surf_to_idx.end() && it1 != surf_to_idx.end() &&
            surf_body[it0->second] == surf_body[it1->second]) {
            dsu_unite(it0->second, it1->second);
        }
    }
    struct CompBox {
        double lo[3] = {1e30, 1e30, 1e30};
        double hi[3] = {-1e30, -1e30, -1e30};
        bool valid = false;
        void add_pt(const J &pt) {
            if (!pt.is_array() || pt.size() < 3)
                return;
            for (int k = 0; k < 3; ++k) {
                const double v = pt[k].get<double>();
                if (!std::isfinite(v))
                    return;
                if (v < lo[k])
                    lo[k] = v;
                if (v > hi[k])
                    hi[k] = v;
            }
            valid = true;
        }
    };
    std::map<int, CompBox> comp_boxes;
    for (const auto &edge_item : gedges) {
        if (!edge_item.contains("adjacent_surfaces") || !edge_item["adjacent_surfaces"].is_array())
            continue;
        for (const auto &sid_j : edge_item["adjacent_surfaces"]) {
            auto it = surf_to_idx.find(sid_j.get<int>());
            if (it == surf_to_idx.end())
                continue;
            CompBox &box = comp_boxes[dsu_find(it->second)];
            if (edge_item.contains("start_mm"))
                box.add_pt(edge_item["start_mm"]);
            if (edge_item.contains("end_mm"))
                box.add_pt(edge_item["end_mm"]);
            if (edge_item.contains("endpoints_mm") && edge_item["endpoints_mm"].is_array() &&
                edge_item["endpoints_mm"].size() >= 2) {
                box.add_pt(edge_item["endpoints_mm"][0]);
                box.add_pt(edge_item["endpoints_mm"][1]);
            }
            if (edge_item.contains("midpoint_mm"))
                box.add_pt(edge_item["midpoint_mm"]);
        }
    }
    std::map<int, std::vector<int>> body_comps;
    for (size_t si = 0; si < gsurfaces.size(); ++si) {
        int root = dsu_find((int)si);
        auto &vec = body_comps[surf_body[si]];
        if (std::find(vec.begin(), vec.end(), root) == vec.end())
            vec.push_back(root);
    }
    for (auto &b : bodies) {
        if (!b.value("material", false))
            continue;
        const int bid = b.value("id", -1);
        const auto &comps = body_comps[bid];
        const int shell_count = (int)comps.size();
        int outer_lumps = 0;
        for (size_t i = 0; i < comps.size(); ++i) {
            bool strictly_nested = false;
            auto it_i = comp_boxes.find(comps[i]);
            if (it_i != comp_boxes.end() && it_i->second.valid) {
                const CompBox &bi = it_i->second;
                for (size_t j = 0; j < comps.size(); ++j) {
                    if (i == j)
                        continue;
                    auto it_j = comp_boxes.find(comps[j]);
                    if (it_j == comp_boxes.end() || !it_j->second.valid)
                        continue;
                    const CompBox &bj = it_j->second;
                    if (bj.lo[0] < bi.lo[0] - 1e-3 && bj.hi[0] > bi.hi[0] + 1e-3 &&
                        bj.lo[1] < bi.lo[1] - 1e-3 && bj.hi[1] > bi.hi[1] + 1e-3 &&
                        bj.lo[2] < bi.lo[2] - 1e-3 && bj.hi[2] > bi.hi[2] + 1e-3) {
                        strictly_nested = true;
                        break;
                    }
                }
            }
            if (!strictly_nested)
                outer_lumps++;
        }
        if (outer_lumps == 0 && shell_count > 0)
            outer_lumps = 1;
        b["connected_shells"] = shell_count;
        b["connected_lumps"] = outer_lumps;
        summary.total_connected_shells += shell_count;
        summary.total_connected_lumps += outer_lumps;
        if (outer_lumps > 1)
            summary.disconnected_lump_detected = true;
    }
    return summary;
}

struct QuickLumpState {
    int current_body_id = -1;
    std::map<int, int> surf_to_idx;
    std::vector<int> surf_body;
    std::vector<std::pair<int, int>> adj_pairs;
    struct Box {
        double lo[3] = {1e30, 1e30, 1e30};
        double hi[3] = {-1e30, -1e30, -1e30};
        bool valid = false;
        void add(const Pro3dPnt p) {
            for (int k = 0; k < 3; ++k) {
                if (!std::isfinite(p[k]))
                    return;
                if (p[k] < lo[k])
                    lo[k] = p[k];
                if (p[k] > hi[k])
                    hi[k] = p[k];
            }
            valid = true;
        }
    };
    std::map<int, Box> surf_box;
};

static inline ProError quick_lump_edge_cb(ProEdge edge, ProError status, ProAppData data) {
    if (status)
        return PRO_TK_NO_ERROR;
    auto *st = (QuickLumpState *)data;
    ProEdge ea = nullptr, eb = nullptr;
    ProSurface sa = nullptr, sb = nullptr;
    if (ProEdgeNeighborsGet(edge, &ea, &eb, &sa, &sb) == PRO_TK_NO_ERROR) {
        int id_a = -1, id_b = -1;
        if (sa)
            ProSurfaceIdGet(sa, &id_a);
        if (sb)
            ProSurfaceIdGet(sb, &id_b);
        if (id_a >= 0 && id_b >= 0 && id_a != id_b)
            st->adj_pairs.push_back({id_a, id_b});
        Pro3dPnt pm;
        if (ProEdgeXyzdataEval(edge, 0.5, pm, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR) {
            if (id_a >= 0)
                st->surf_box[id_a].add(pm);
            if (id_b >= 0)
                st->surf_box[id_b].add(pm);
        }
    }
    return PRO_TK_NO_ERROR;
}

struct QuickContourCtx {
    QuickLumpState *st;
    ProSurface surf;
};

static inline ProError quick_lump_contour_cb(ProContour contour, ProError status, ProAppData data) {
    if (status)
        return PRO_TK_NO_ERROR;
    auto *ctx = (QuickContourCtx *)data;
    return ProContourEdgeVisit(ctx->surf, contour, quick_lump_edge_cb, nullptr, ctx->st);
}

static inline ProError quick_lump_surf_cb(ProSurface surf, ProError status, ProAppData data) {
    if (status)
        return PRO_TK_NO_ERROR;
    auto *st = (QuickLumpState *)data;
    int sid = -1;
    if (ProSurfaceIdGet(surf, &sid) != PRO_TK_NO_ERROR || sid < 0)
        return PRO_TK_NO_ERROR;
    if (st->surf_to_idx.find(sid) == st->surf_to_idx.end()) {
        int idx = (int)st->surf_body.size();
        st->surf_to_idx[sid] = idx;
        st->surf_body.push_back(st->current_body_id);
    }
    QuickContourCtx ctx{st, surf};
    ProSurfaceContourVisit(surf, quick_lump_contour_cb, nullptr, &ctx);
    return PRO_TK_NO_ERROR;
}

static inline int count_solid_lumps_from_board(ProMdl mdl, bool *disconnected_out) {
    if (disconnected_out)
        *disconnected_out = false;
    ProSolidBody *list = nullptr;
    int n = 0;
    if (ProSolidBodiesCollect((ProSolid)mdl, &list) != PRO_TK_NO_ERROR || !list)
        return -1;
    QuickLumpState st;
    try {
        if (ProArraySizeGet((ProArray)list, &n) != PRO_TK_NO_ERROR) {
            ProArrayFree((ProArray *)&list);
            return -1;
        }
        for (int i = 0; i < n; ++i) {
            ProSolidBodyState state;
            if (ProSolidBodyStateGet(&list[i], &state) != PRO_TK_NO_ERROR ||
                state != PRO_BODY_STATE_ACTIVE)
                continue;
            st.current_body_id = list[i].id;
            ProSolidBodySurfaceVisit(&list[i], quick_lump_surf_cb, &st);
        }
    } catch (...) {
        ProArrayFree((ProArray *)&list);
        return -1;
    }
    ProArrayFree((ProArray *)&list);
    if (st.surf_body.empty())
        return 0;
    std::vector<int> parent(st.surf_body.size());
    for (size_t i = 0; i < parent.size(); ++i)
        parent[i] = (int)i;
    auto dsu_find = [&](int x) {
        while (parent[x] != x) {
            parent[x] = parent[parent[x]];
            x = parent[x];
        }
        return x;
    };
    for (const auto &p : st.adj_pairs) {
        auto it0 = st.surf_to_idx.find(p.first);
        auto it1 = st.surf_to_idx.find(p.second);
        if (it0 != st.surf_to_idx.end() && it1 != st.surf_to_idx.end() &&
            st.surf_body[it0->second] == st.surf_body[it1->second]) {
            int ra = dsu_find(it0->second), rb = dsu_find(it1->second);
            if (ra != rb)
                parent[ra] = rb;
        }
    }
    std::map<int, QuickLumpState::Box> comp_box;
    for (const auto &kv : st.surf_to_idx) {
        int root = dsu_find(kv.second);
        auto it = st.surf_box.find(kv.first);
        if (it != st.surf_box.end() && it->second.valid) {
            auto &cb = comp_box[root];
            for (int k = 0; k < 3; ++k) {
                if (it->second.lo[k] < cb.lo[k])
                    cb.lo[k] = it->second.lo[k];
                if (it->second.hi[k] > cb.hi[k])
                    cb.hi[k] = it->second.hi[k];
            }
            cb.valid = true;
        }
    }
    std::map<int, std::vector<int>> body_comps;
    for (size_t si = 0; si < st.surf_body.size(); ++si) {
        int root = dsu_find((int)si);
        auto &vec = body_comps[st.surf_body[si]];
        if (std::find(vec.begin(), vec.end(), root) == vec.end())
            vec.push_back(root);
    }
    int total_lumps = 0;
    for (const auto &kv : body_comps) {
        const auto &comps = kv.second;
        int outer_lumps = 0;
        for (size_t i = 0; i < comps.size(); ++i) {
            bool nested = false;
            auto it_i = comp_box.find(comps[i]);
            if (it_i != comp_box.end() && it_i->second.valid) {
                const auto &bi = it_i->second;
                for (size_t j = 0; j < comps.size(); ++j) {
                    if (i == j)
                        continue;
                    auto it_j = comp_box.find(comps[j]);
                    if (it_j == comp_box.end() || !it_j->second.valid)
                        continue;
                    const auto &bj = it_j->second;
                    if (bj.lo[0] < bi.lo[0] - 1e-3 && bj.hi[0] > bi.hi[0] + 1e-3 &&
                        bj.lo[1] < bi.lo[1] - 1e-3 && bj.hi[1] > bi.hi[1] + 1e-3 &&
                        bj.lo[2] < bi.lo[2] - 1e-3 && bj.hi[2] > bi.hi[2] + 1e-3) {
                        nested = true;
                        break;
                    }
                }
            }
            if (!nested)
                outer_lumps++;
        }
        if (outer_lumps == 0 && !comps.empty())
            outer_lumps = 1;
        total_lumps += outer_lumps;
        if (outer_lumps > 1 && disconnected_out)
            *disconnected_out = true;
    }
    return total_lumps;
}
