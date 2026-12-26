// ir_source_export.cpp - C3 read-only native op `export_ir_source` (MIT).
// Strictly read-only: NEVER calls ProMdlSave on the source model. History anchor
// sampling runs exclusively on a lazy in-memory ProMdlnameCopy that is cancelled
// and erased by RAII before returning.
#include "pch.h"
#include "generic_internal.h"
#include "ir_source_internal.h"
#include <algorithm>
#include <map>
#include <set>

namespace {

using namespace irsrc;

static ProError collect_feats_cb(ProFeature *f, ProError, ProAppData data) {
    static_cast<std::vector<ProFeature> *>(data)->push_back(*f);
    return PRO_TK_NO_ERROR;
}

static ProError collect_surfs_cb(ProGeomitem *item, ProError, ProAppData data) {
    ProSurface srf = nullptr;
    if (ProGeomitemToSurface(item, &srf) == PRO_TK_NO_ERROR && srf)
        static_cast<std::vector<ProSurface> *>(data)->push_back(srf);
    return PRO_TK_NO_ERROR;
}

static ProError collect_solid_surfs_cb(ProSurface srf, ProError, ProAppData data) {
    static_cast<std::vector<ProSurface> *>(data)->push_back(srf);
    return PRO_TK_NO_ERROR;
}

static ProError collect_contours_cb(ProContour cnt, ProError, ProAppData data) {
    static_cast<std::vector<ProContour> *>(data)->push_back(cnt);
    return PRO_TK_NO_ERROR;
}

static ProError collect_edges_cb(ProEdge edg, ProError, ProAppData data) {
    static_cast<std::vector<ProEdge> *>(data)->push_back(edg);
    return PRO_TK_NO_ERROR;
}

static ProError collect_points_cb(ProGeomitem *item, ProError, ProAppData data) {
    ProPoint pt = nullptr;
    if (ProGeomitemToPoint(item, &pt) == PRO_TK_NO_ERROR && pt)
        static_cast<std::vector<ProPoint> *>(data)->push_back(pt);
    return PRO_TK_NO_ERROR;
}

// Lazy single in-memory copy for Insert Mode history sampling.
// Destructor ALWAYS cancels Insert Mode and erases the temporary copy.
struct HistoryCopyGuard {
    ProMdl src = nullptr;
    ProMdl copy = nullptr;
    bool insert_active = false;
    int active_prev_id = -1;

    explicit HistoryCopyGuard(ProMdl source) : src(source) {
    }

    ~HistoryCopyGuard() {
        release();
    }

    void cancel_insert() {
        if (copy && insert_active) {
            ProInsertmodeWithoptionsCancel((ProSolid)copy, PRO_B_TRUE, PRO_REGEN_NO_FLAGS);
            insert_active = false;
            active_prev_id = -1;
        }
    }

    void release() {
        cancel_insert();
        if (copy) {
            ProMdlErase(copy);
            copy = nullptr;
        }
    }

    bool ensure_copy(int &err_out) {
        if (copy) {
            err_out = 0;
            return true;
        }
        static int seq = 0;
        std::wstring name = L"md_irsrc_mc_" + std::to_wstring(++seq);
        ProError e = ProMdlnameCopy(src, const_cast<wchar_t *>(name.c_str()), &copy);
        err_out = (int)e;
        if (e != PRO_TK_NO_ERROR || !copy) {
            copy = nullptr;
            return false;
        }
        return true;
    }

    bool activate_after(int prev_feat_id, int &err_out) {
        if (!ensure_copy(err_out))
            return false;
        if (insert_active && active_prev_id == prev_feat_id) {
            err_out = 0;
            return true;
        }
        cancel_insert();
        ProFeature prev_f = {};
        ProError ie = ProModelitemInit(copy, prev_feat_id, PRO_FEATURE, &prev_f);
        if (ie != PRO_TK_NO_ERROR) {
            err_out = (int)ie;
            return false;
        }
        ProError ae = ProFeatureInsertmodeWithoptionsActivate(&prev_f, PRO_REGEN_NO_FLAGS);
        err_out = (int)ae;
        if (ae != PRO_TK_NO_ERROR)
            return false;
        insert_active = true;
        active_prev_id = prev_feat_id;
        return true;
    }
};

struct RoundSetData {
    std::vector<double> radii_or_legs_mm;
    int chamfer_scheme = -1;
    int shape_option = -1;
    int ref_type = -1;
    bool is_full_round = false;
    int surface1_id = -1;
    int surface2_id = -1;
    int replace_surface_id = -1;
    int ref_edge1_id = -1;
    int ref_edge2_id = -1;
    std::vector<int> edge_ids;
    std::vector<int> instr_types;
    ProCollection collection = nullptr;
};

static J sample_elem_ref_history_first(ProElement root, const std::vector<ProElemId> &path,
                                       HistoryCopyGuard &hguard, bool include_history,
                                       int prev_active_feat_id, double scale_mm) {
    ProElement el = nullptr;
    if (elem_path(root, path, &el) != PRO_TK_NO_ERROR || !el)
        return nullptr;
    ProReference ref = nullptr;
    if (ProElementReferenceGet(el, nullptr, &ref) != PRO_TK_NO_ERROR || !ref)
        return nullptr;
    int rid = -1;
    ProType rtype = PRO_TYPE_UNUSED;
    ProReferenceIdGet(ref, &rid);
    ProReferenceTypeGet(ref, &rtype);
    ProReferenceFree(ref);
    if ((rtype == PRO_SURFACE || rtype == PRO_DATUM_PLANE) && rid > 0 && include_history &&
        prev_active_feat_id > 0) {
        int herr = 0;
        if (hguard.activate_after(prev_active_feat_id, herr)) {
            ProSurface hsrf = nullptr;
            if (ProSurfaceInit((ProSolid)hguard.copy, rid, &hsrf) == PRO_TK_NO_ERROR && hsrf) {
                J sj = sample_surface(hsrf, rid, scale_mm);
                sj["item_id"] = rid;
                sj["item_type"] = (int)rtype;
                sj["anchor_source"] = "history_sample";
                hguard.cancel_insert();
                return sj;
            }
            hguard.cancel_insert();
        }
    }
    J final_ref = sample_element_reference(root, path, scale_mm);
    if (final_ref.is_object())
        final_ref["anchor_source"] = "final";
    return final_ref;
}

static std::vector<RoundSetData> extract_rndch_sets(ProFeature *f, double scale_mm) {
    std::vector<RoundSetData> out;
    ProElement root = nullptr;
    if (ProFeatureElemtreeExtract(f, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &root) != PRO_TK_NO_ERROR ||
        !root)
        return out;
    auto read_ref_id = [](ProElement parent, ProElemId id) -> int {
        ProElement re = nullptr;
        if (elem_child(parent, id, &re) != PRO_TK_NO_ERROR || !re)
            return -1;
        ProReference r = nullptr;
        int rid = -1;
        if (ProElementReferenceGet(re, nullptr, &r) == PRO_TK_NO_ERROR && r) {
            ProReferenceIdGet(r, &rid);
            ProReferenceFree(r);
        }
        return rid;
    };
    ProElement sets = nullptr;
    if (elem_child(root, PRO_E_RNDCH_SETS, &sets) == PRO_TK_NO_ERROR && sets) {
        ProElement *set_elems = nullptr;
        ProArrayAlloc(0, sizeof(ProElement), 1, (ProArray *)&set_elems);
        if (ProElementArrayGet(sets, nullptr, &set_elems) == PRO_TK_NO_ERROR && set_elems) {
            int n_sets = 0;
            ProArraySizeGet((ProArray)set_elems, &n_sets);
            for (int i = 0; i < n_sets; ++i) {
                ProElement set_el = set_elems[i];
                if (!set_el)
                    continue;
                RoundSetData sd;
                elem_int(set_el, {PRO_E_RNDCH_DIMENSIONAL_SCHEMA}, sd.chamfer_scheme);
                elem_int(set_el, {PRO_E_RNDCH_SHAPE_OPTIONS}, sd.shape_option);
                sd.is_full_round = (sd.shape_option == PRO_ROUND_TYPE_FULL);

                // Extract radii / leg values (leg1 and optional leg2 for chamfers)
                ProElement radii = nullptr;
                if (elem_child(set_el, PRO_E_RNDCH_RADII, &radii) == PRO_TK_NO_ERROR && radii) {
                    ProElement *rad_elems = nullptr;
                    ProArrayAlloc(0, sizeof(ProElement), 1, (ProArray *)&rad_elems);
                    if (ProElementArrayGet(radii, nullptr, &rad_elems) == PRO_TK_NO_ERROR &&
                        rad_elems) {
                        int nr = 0;
                        ProArraySizeGet((ProArray)rad_elems, &nr);
                        for (int r = 0; r < nr; ++r) {
                            double v1 = 0.0, v2 = 0.0;
                            if (rad_elems[r] &&
                                elem_double(rad_elems[r], {PRO_E_RNDCH_LEG1, PRO_E_RNDCH_LEG_VALUE},
                                            v1))
                                sd.radii_or_legs_mm.push_back(v1 * scale_mm);
                            if (rad_elems[r] &&
                                elem_double(rad_elems[r], {PRO_E_RNDCH_LEG2, PRO_E_RNDCH_LEG_VALUE},
                                            v2))
                                sd.radii_or_legs_mm.push_back(v2 * scale_mm);
                        }
                        ProArrayFree((ProArray *)&rad_elems);
                    }
                }

                // Extract edge collection (keep one ProCollection per Set!)
                ProElement refs_el = nullptr;
                if (elem_child(set_el, PRO_E_RNDCH_REFERENCES, &refs_el) == PRO_TK_NO_ERROR &&
                    refs_el) {
                    elem_int(refs_el, {PRO_E_RNDCH_REFERENCE_TYPE}, sd.ref_type);
                    sd.surface1_id = read_ref_id(refs_el, PRO_E_RNDCH_REFERENCE_SURFACE1);
                    sd.surface2_id = read_ref_id(refs_el, PRO_E_RNDCH_REFERENCE_SURFACE2);
                    sd.replace_surface_id = read_ref_id(refs_el, PRO_E_RNDCH_REPLACE_SURFACE);
                    sd.ref_edge1_id = read_ref_id(refs_el, PRO_E_RNDCH_REFERENCE_EDGE1);
                    sd.ref_edge2_id = read_ref_id(refs_el, PRO_E_RNDCH_REFERENCE_EDGE2);
                    ProElement coll_el = nullptr;
                    if (elem_child(refs_el, PRO_E_STD_CURVE_COLLECTION_APPL, &coll_el) ==
                            PRO_TK_NO_ERROR &&
                        coll_el) {
                        ProCollection coll = nullptr;
                        if (ProElementCollectionGet(coll_el, nullptr, &coll) == PRO_TK_NO_ERROR &&
                            coll) {
                            ProCrvcollinstr *instrs = nullptr;
                            if (ProCrvcollectionInstructionsGet(coll, &instrs) == PRO_TK_NO_ERROR &&
                                instrs) {
                                int n_ins = 0;
                                ProArraySizeGet((ProArray)instrs, &n_ins);
                                for (int k = 0; k < n_ins; ++k) {
                                    ProCrvcollinstrType itype = PRO_CURVCOLL_EMPTY_INSTR;
                                    ProCrvcollinstrTypeGet(instrs[k], &itype);
                                    sd.instr_types.push_back((int)itype);
                                    ProReference *r_arr = nullptr;
                                    if (ProCrvcollinstrReferencesGet(instrs[k], &r_arr) ==
                                            PRO_TK_NO_ERROR &&
                                        r_arr) {
                                        int n_refs = 0;
                                        ProArraySizeGet((ProArray)r_arr, &n_refs);
                                        for (int m = 0; m < n_refs; ++m) {
                                            int rid = -1;
                                            if (ProReferenceIdGet(r_arr[m], &rid) ==
                                                PRO_TK_NO_ERROR)
                                                sd.edge_ids.push_back(rid);
                                        }
                                        ProReferencearrayFree(r_arr);
                                    }
                                }
                                ProCrvcollinstrArrayFree(instrs);
                            }
                            sd.collection = coll;
                        }
                    }
                    if (!sd.is_full_round && sd.ref_edge1_id > 0)
                        sd.edge_ids.push_back(sd.ref_edge1_id);
                }
                // Deduplicate edge_ids preserving order
                std::vector<int> uniq;
                std::set<int> seen;
                for (int eid : sd.edge_ids)
                    if (seen.insert(eid).second)
                        uniq.push_back(eid);
                sd.edge_ids = std::move(uniq);
                out.push_back(std::move(sd));
            }
            ProArrayFree((ProArray *)&set_elems);
        }
    }
    ProFeatureElemtreeFree(f, root);
    return out;
}

static void free_rndch_sets(std::vector<RoundSetData> &sets) {
    for (auto &sd : sets) {
        if (sd.collection) {
            ProCollectionFree(&sd.collection);
            sd.collection = nullptr;
        }
    }
}

static J feature_surface_extent_along_normal(ProFeature *f, const Vec3 &origin_mm, const Vec3 &zdir,
                                             double scale_mm) {
    std::vector<ProSurface> surfs;
    if (ProFeatureGeomitemVisit(f, PRO_SURFACE, collect_surfs_cb, nullptr, &surfs) !=
            PRO_TK_NO_ERROR ||
        surfs.empty())
        return nullptr;
    double dmin = 1e30, dmax = -1e30;
    int pts = 0;
    for (ProSurface s : surfs) {
        std::vector<ProContour> cnts;
        ProSurfaceContourVisit(s, collect_contours_cb, nullptr, &cnts);
        for (ProContour c : cnts) {
            std::vector<ProEdge> edges;
            ProContourEdgeVisit(s, c, collect_edges_cb, nullptr, &edges);
            for (ProEdge e : edges) {
                for (double t : {0.0, 0.5, 1.0}) {
                    ProVector p = {};
                    if (ProEdgeXyzdataEval(e, t, p, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR) {
                        Vec3 pm = {p[0] * scale_mm, p[1] * scale_mm, p[2] * scale_mm};
                        double proj = v_dot(v_sub(pm, origin_mm), zdir);
                        dmin = std::min(dmin, proj);
                        dmax = std::max(dmax, proj);
                        ++pts;
                    }
                }
            }
        }
    }
    if (pts == 0)
        return nullptr;
    return {{"min_mm", dmin}, {"max_mm", dmax}, {"sample_count", pts}};
}

static bool feature_bbox_centroid(ProFeature *f, double scale_mm, Vec3 &out_centroid, Vec3 &out_min,
                                  Vec3 &out_max, Vec3 *out_vertex_centroid = nullptr,
                                  int *out_vertex_count = nullptr) {
    std::vector<ProSurface> surfs;
    if (ProFeatureGeomitemVisit(f, PRO_SURFACE, collect_surfs_cb, nullptr, &surfs) !=
            PRO_TK_NO_ERROR ||
        surfs.empty())
        return false;
    Vec3 bmin = {1e30, 1e30, 1e30}, bmax = {-1e30, -1e30, -1e30};
    std::set<std::tuple<long long, long long, long long>> seen_verts;
    double sx = 0.0, sy = 0.0, sz = 0.0;
    int vcount = 0;
    bool any = false;
    for (ProSurface s : surfs) {
        std::vector<ProContour> cnts;
        ProSurfaceContourVisit(s, collect_contours_cb, nullptr, &cnts);
        for (ProContour c : cnts) {
            std::vector<ProEdge> edges;
            ProContourEdgeVisit(s, c, collect_edges_cb, nullptr, &edges);
            for (ProEdge e : edges) {
                for (double t : {0.0, 0.5, 1.0}) {
                    ProVector p = {};
                    if (ProEdgeXyzdataEval(e, t, p, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR) {
                        any = true;
                        double x = p[0] * scale_mm;
                        double y = p[1] * scale_mm;
                        double z = p[2] * scale_mm;
                        bmin[0] = std::min(bmin[0], x);
                        bmax[0] = std::max(bmax[0], x);
                        bmin[1] = std::min(bmin[1], y);
                        bmax[1] = std::max(bmax[1], y);
                        bmin[2] = std::min(bmin[2], z);
                        bmax[2] = std::max(bmax[2], z);
                        if (t != 0.5) {
                            auto key = std::make_tuple(std::llround(x * 1e4), std::llround(y * 1e4),
                                                       std::llround(z * 1e4));
                            if (seen_verts.insert(key).second) {
                                sx += x;
                                sy += y;
                                sz += z;
                                ++vcount;
                            }
                        }
                    }
                }
            }
        }
    }
    if (!any)
        return false;
    out_min = bmin;
    out_max = bmax;
    out_centroid = {0.5 * (bmin[0] + bmax[0]), 0.5 * (bmin[1] + bmax[1]),
                    0.5 * (bmin[2] + bmax[2])};
    if (vcount > 0 && out_vertex_centroid != nullptr) {
        *out_vertex_centroid = {sx / vcount, sy / vcount, sz / vcount};
    }
    if (out_vertex_count != nullptr) {
        *out_vertex_count = vcount;
    }
    return true;
}

static int count_solid_vertices(ProSolid solid) {
    std::vector<ProSurface> surfs;
    if (ProSolidSurfaceVisit(solid, collect_solid_surfs_cb, nullptr, &surfs) != PRO_TK_NO_ERROR)
        return -1;
    std::set<std::tuple<long long, long long, long long>> verts;
    for (ProSurface s : surfs) {
        std::vector<ProContour> cnts;
        ProSurfaceContourVisit(s, collect_contours_cb, nullptr, &cnts);
        for (ProContour c : cnts) {
            std::vector<ProEdge> edges;
            ProContourEdgeVisit(s, c, collect_edges_cb, nullptr, &edges);
            for (ProEdge e : edges) {
                for (double t : {0.0, 1.0}) {
                    ProVector p = {};
                    if (ProEdgeXyzdataEval(e, t, p, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR) {
                        verts.insert({std::llround(p[0] * 1e5), std::llround(p[1] * 1e5),
                                      std::llround(p[2] * 1e5)});
                    }
                }
            }
        }
    }
    return (int)verts.size();
}

static J extract_pattern_info(ProFeature *leader, double scale_mm, HistoryCopyGuard &hguard) {
    ProPattern pat = {};
    if (ProFeaturePatternGet(leader, PRO_FEAT_PATTERN, &pat) != PRO_TK_NO_ERROR)
        return nullptr;
    J pj = J::object();
    pj["leader_feat_id"] = leader->id;

    ProFeature head = {};
    if (ProPatternHeaderGet(&pat, &head) == PRO_TK_NO_ERROR) {
        pj["head_feat_id"] = head.id;
        pj["head_feat_name"] = feat_name_utf8(&head);

        int *hpids = nullptr;
        int nhp = 0;
        if (ProFeatureParentsGet(&head, &hpids, &nhp) == PRO_TK_NO_ERROR && hpids) {
            J hparents = J::array();
            bool axis_found = false;
            for (int i = 0; i < nhp; ++i) {
                int pid = hpids[i];
                hparents.push_back(pid);
                if (axis_found)
                    continue;
                ProFeature pf = {};
                if (ProFeatureInit((ProSolid)head.owner, pid, &pf) != PRO_TK_NO_ERROR)
                    continue;
                ProFeattype pt = PRO_FEAT_FIRST_FEAT;
                if (ProFeatureTypeGet(&pf, &pt) == PRO_TK_NO_ERROR && pt == PRO_FEAT_DATUM_AXIS) {
                    J ax_info = feature_axes(&pf);
                    for (const auto &ax_entry : ax_info.value("datum_axes", J::array())) {
                        if (ax_entry.is_object() && ax_entry.value("geometry_known", false) &&
                            ax_entry.contains("origin") && ax_entry["origin"].is_array() &&
                            ax_entry["origin"].size() == 3 && ax_entry.contains("direction") &&
                            ax_entry["direction"].is_array() &&
                            ax_entry["direction"].size() == 3) {
                            pj["head_axis_ref"] = {
                                {"feat_id", pid},
                                {"feat_name", feat_name_utf8(&pf)},
                                {"origin_mm", ax_entry["origin"]},
                                {"direction", ax_entry["direction"]},
                            };
                            axis_found = true;
                            break;
                        }
                    }
                }
            }
            pj["head_parent_feat_ids"] = hparents;
            ProArrayFree((ProArray *)&hpids);
        }

        ProElement hroot = nullptr;
        bool from_pat_api = false;
        if (ProFeatureElemtreeExtract(&head, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &hroot) !=
                PRO_TK_NO_ERROR ||
            !hroot) {
            hroot = nullptr;
            // ProPatternElemtreeCreate can mark dimension/direction pattern heads as
            // unregenerated (status=6) in Creo 10, so always run it on the temporary
            // read-only copy instead of the source model.
            int copy_err = 0;
            hguard.cancel_insert();
            if (hguard.ensure_copy(copy_err)) {
                ProFeature copy_leader = {};
                if (ProModelitemInit(hguard.copy, leader->id, PRO_FEATURE, &copy_leader) ==
                        PRO_TK_NO_ERROR &&
                    ProPatternElemtreeCreate(&copy_leader, PRO_FEAT_PATTERN, &hroot) ==
                        PRO_TK_NO_ERROR &&
                    hroot) {
                    from_pat_api = true;
                }
            }
        }
        if (hroot) {
            int gtype = -1;
            if (elem_int(hroot, {PRO_E_GENPAT_TYPE}, gtype)) {
                pj["genpat_type_int"] = gtype;
                pj["pattern_type"] = pattern_type_name(gtype);
            }
            int regen_method = -1;
            if (elem_int(hroot, {PRO_E_GENPAT_REGEN_METHOD}, regen_method))
                pj["regen_method"] = regen_method;

            // Direction / dimension counts
            int n1 = -1, n2 = -1;
            if (elem_int(hroot, {PRO_E_GENPAT_DIM, PRO_E_GENPAT_DIM_FIRST_DIR_NUM_INST}, n1))
                pj["count_dir1"] = n1;
            if (elem_int(hroot, {PRO_E_GENPAT_DIM, PRO_E_GENPAT_DIM_SECOND_DIR_NUM_INST}, n2))
                pj["count_dir2"] = n2;

            // Direction pattern elements
            int d1_opt = -1, d1_flip = -1;
            double d1_inc = 0.0;
            if (elem_int(hroot, {PRO_E_GENPAT_DIR, PRO_E_DIR_PAT_DIR1_OPT}, d1_opt))
                pj["dir1_opt"] = d1_opt;
            if (elem_int(hroot, {PRO_E_GENPAT_DIR, PRO_E_DIR_PAT_DIR1_FLIP}, d1_flip))
                pj["dir1_flip"] = d1_flip;
            if (elem_double(hroot, {PRO_E_GENPAT_DIR, PRO_E_GENPAT_DIR1_INC}, d1_inc))
                pj["spacing_dir1_mm"] = d1_inc * scale_mm;
            J d1_ref =
                sample_element_reference(hroot,
                                         {PRO_E_GENPAT_DIR, PRO_E_GENPAT_DIR1,
                                          PRO_E_DIRECTION_COMPOUND, PRO_E_DIRECTION_REFERENCE},
                                         scale_mm);
            if (!d1_ref.is_null())
                pj["dir1_ref"] = d1_ref;

            int d2_opt = -1, d2_flip = -1;
            double d2_inc = 0.0;
            if (elem_int(hroot, {PRO_E_GENPAT_DIR, PRO_E_DIR_PAT_DIR2_OPT}, d2_opt))
                pj["dir2_opt"] = d2_opt;
            if (elem_int(hroot, {PRO_E_GENPAT_DIR, PRO_E_DIR_PAT_DIR2_FLIP}, d2_flip))
                pj["dir2_flip"] = d2_flip;
            if (elem_double(hroot, {PRO_E_GENPAT_DIR, PRO_E_GENPAT_DIR2_INC}, d2_inc))
                pj["spacing_dir2_mm"] = d2_inc * scale_mm;
            J d2_ref =
                sample_element_reference(hroot,
                                         {PRO_E_GENPAT_DIR, PRO_E_GENPAT_DIR2,
                                          PRO_E_DIRECTION_COMPOUND, PRO_E_DIRECTION_REFERENCE},
                                         scale_mm);
            if (!d2_ref.is_null())
                pj["dir2_ref"] = d2_ref;

            // Axis pattern elements
            double a1_inc = 0.0, a_whole = 0.0;
            int a1_flip = -1;
            if (elem_double(hroot, {PRO_E_GENPAT_AXIS, PRO_E_GENPAT_AXIS1_INC}, a1_inc))
                pj["angle_increment_deg"] = a1_inc;
            if (elem_double(hroot, {PRO_E_GENPAT_AXIS, PRO_E_GENPAT_AXIS_ANG_WHOLE}, a_whole))
                pj["angular_extent_deg"] = a_whole;
            if (elem_int(hroot, {PRO_E_GENPAT_AXIS, PRO_E_AXIS_PAT_DIR1_FLIP}, a1_flip))
                pj["axis_dir1_flip"] = a1_flip;
            J ax_ref = sample_element_reference(hroot, {PRO_E_GENPAT_AXIS, PRO_E_GENPAT_AXIS_REF},
                                                scale_mm);
            if (!ax_ref.is_null())
                pj["axis_ref"] = ax_ref;

            // Dimension pattern fallback increment
            double dim1_val = 0.0;
            if (elem_double(hroot,
                            {PRO_E_GENPAT_DIM, PRO_E_GENPAT_DIM_FIRST_DIR,
                             PRO_E_GENPAT_DIM_DIR_COMPOUND, PRO_E_GENPAT_DIR_VAR_VALUE},
                            dim1_val))
                pj["dim1_increment"] = dim1_val;

            if (from_pat_api)
                ProElementFree(&hroot);
            else
                ProFeatureElemtreeFree(&head, hroot);
        }
    }

    // Enumerate pattern members and their geometry centroids
    ProFeature *members = nullptr;
    if (ProPatternMembersGet(&pat, &members) == PRO_TK_NO_ERROR && members) {
        int nm = 0;
        ProArraySizeGet((ProArray)members, &nm);
        J mids = J::array();
        J mcents = J::array();
        for (int i = 0; i < nm; ++i) {
            mids.push_back(members[i].id);
            Vec3 c = {}, bmin = {}, bmax = {}, vcent = {};
            int vcount = 0;
            if (feature_bbox_centroid(&members[i], scale_mm, c, bmin, bmax, &vcent, &vcount)) {
                J entry = {{"feat_id", members[i].id},
                           {"centroid_mm", vec3_json(c)},
                           {"bbox_min_mm", vec3_json(bmin)},
                           {"bbox_max_mm", vec3_json(bmax)}};
                if (vcount > 0) {
                    entry["vertex_centroid_mm"] = vec3_json(vcent);
                    entry["vertex_count"] = vcount;
                }
                mcents.push_back(std::move(entry));
            }
        }
        pj["member_feat_ids"] = mids;
        pj["member_count"] = nm;
        pj["member_centroids"] = mcents;
        ProArrayFree((ProArray *)&members);
    }
    return pj;
}

static J find_alias_hint_for_feature(int feat_id) {
    for (auto it = aliases.begin(); it != aliases.end(); ++it) {
        if (!it.value().is_object())
            continue;
        if (it.value().contains("id") && it.value()["id"].is_number_integer() &&
            it.value()["id"].get<int>() == feat_id) {
            J hint = {{"label", it.key()}};
            for (const char *k :
                 {"op", "axis_pattern_spec", "linear_pattern_spec", "extrude_spec", "revolve_spec",
                  "plane", "origin", "u_axis", "v_axis", "normal"}) {
                if (it.value().contains(k))
                    hint[k] = it.value().at(k);
            }
            return hint;
        }
    }
    return nullptr;
}

} // namespace

J generic_export_ir_source(const J &op) {
    const bool include_history = op.value("include_history_anchors", true);
    const bool include_constraints = op.value("include_constraints", true);
    const bool include_suppressed = op.value("include_suppressed", true);

    auto length_units = inspect_length_units(board);
    auto ls = length_scale_to_mm(board, length_units);
    const double scale_mm = (ls.known && ls.scale > 0.0) ? ls.scale : 1.0;

    if (assembly_model())
        return irsrc::ir_source_export_assembly(scale_mm, include_suppressed);

    // 1. Model-level baseline (volume, area, cg, inertia, tight bbox, topology, quilts)
    J mp = mass_properties_json(J::object());
    J insp = inspection(false);
    J face_types = J::object();
    for (const auto &s : insp.value("surfaces", J::array())) {
        std::string st = s.value("surface_type", s.value("type_name", "other"));
        face_types[st] = face_types.value(st, 0) + 1;
    }
    J body_counts = insp.value("body_counts", J::object());
    int solid_bodies = body_counts.is_object() ? body_counts.value("with_material", 0) : 0;
    int vert_count = count_solid_vertices((ProSolid)board);
    J bbox_mm = nullptr;
    if (insp.contains("bounding_box_mm") && insp["bounding_box_mm"].is_object()) {
        const auto &bb = insp["bounding_box_mm"];
        bbox_mm = {
            {"min_mm", bb.value("min", J(nullptr))},
            {"max_mm", bb.value("max", J(nullptr))},
            {"basis", bb.value("basis", std::string("tessellated_solid_union"))},
        };
    }

    // Native pure-surface quilt baseline aggregation (Stage 2: avoids caller-supplied
    // source_inspection patches).
    J quilts_out = J::array();
    double quilt_area_sum = 0.0;
    int quilt_area_count = 0;
    int total_quilt_faces = 0;
    bool q_has_bb = false;
    double q_bmin[3] = {1e30, 1e30, 1e30};
    double q_bmax[3] = {-1e30, -1e30, -1e30};
    bool q_all_open = true;
    bool q_any_closed = false;
    bool q_all_closed_known = true;
    if (insp.contains("quilts") && insp["quilts"].is_array()) {
        for (const auto &q : insp["quilts"]) {
            if (!q.is_object())
                continue;
            J q_rec = {
                {"quilt_id", q.value("quilt_id", q.value("id", J(nullptr)))},
                {"name", q.value("name", J(nullptr))},
                {"face_count", q.value("face_count", J(nullptr))},
                {"closed", q.value("closed", J(nullptr))},
                {"area_mm2", q.value("area_mm2", J(nullptr))},
                {"bbox_mm", q.value("bbox_mm", J(nullptr))},
            };
            if (q.contains("face_count") && q["face_count"].is_number_integer())
                total_quilt_faces += q["face_count"].get<int>();
            if (q.contains("area_mm2") && q["area_mm2"].is_number()) {
                double qa = q["area_mm2"].get<double>();
                if (std::isfinite(qa) && qa > 0.0) {
                    quilt_area_sum += qa;
                    ++quilt_area_count;
                }
            }
            if (q.contains("closed") && q["closed"].is_boolean()) {
                bool is_cl = q["closed"].get<bool>();
                if (is_cl) {
                    q_any_closed = true;
                    q_all_open = false;
                }
            } else {
                q_all_closed_known = false;
                q_all_open = false;
            }
            if (q.contains("bbox_mm") && q["bbox_mm"].is_array() && q["bbox_mm"].size() == 2 &&
                q["bbox_mm"][0].is_array() && q["bbox_mm"][0].size() == 3 &&
                q["bbox_mm"][1].is_array() && q["bbox_mm"][1].size() == 3) {
                bool ok = true;
                double lo[3] = {}, hi[3] = {};
                for (int k = 0; k < 3; ++k) {
                    if (!q["bbox_mm"][0][k].is_number() || !q["bbox_mm"][1][k].is_number()) {
                        ok = false;
                        break;
                    }
                    lo[k] = q["bbox_mm"][0][k].get<double>();
                    hi[k] = q["bbox_mm"][1][k].get<double>();
                    if (!std::isfinite(lo[k]) || !std::isfinite(hi[k])) {
                        ok = false;
                        break;
                    }
                }
                if (ok) {
                    for (int k = 0; k < 3; ++k) {
                        q_bmin[k] = std::min(q_bmin[k], std::min(lo[k], hi[k]));
                        q_bmax[k] = std::max(q_bmax[k], std::max(lo[k], hi[k]));
                    }
                    q_has_bb = true;
                }
            }
            quilts_out.push_back(std::move(q_rec));
        }
    }

    J area_out = mp.value("surface_area_mm2", J(nullptr));
    std::string area_source;
    if ((!area_out.is_number() || area_out.get<double>() <= 0.0) && quilt_area_count > 0 &&
        quilt_area_sum > 0.0) {
        area_out = quilt_area_sum;
        area_source = "creo_quilts";
    }
    if (bbox_mm.is_null() && q_has_bb) {
        bbox_mm = {
            {"min_mm", J::array({q_bmin[0], q_bmin[1], q_bmin[2]})},
            {"max_mm", J::array({q_bmax[0], q_bmax[1], q_bmax[2]})},
            {"basis", "creo_quilt_bbox"},
        };
    }

    J baseline = {
        {"volume_mm3", mp.value("volume_mm3", J(nullptr))},
        {"surface_area_mm2", area_out},
        {"center_of_volume_mm", mp.value("center_of_volume_mm", J(nullptr))},
        {"inertia", mp.value("inertia", J(nullptr))},
        {"bbox_mm", bbox_mm},
        {"topology",
         {{"solid_bodies", solid_bodies},
          {"faces", (int)insp.value("surfaces", J::array()).size()},
          {"edges", (int)insp.value("edges", J::array()).size()},
          {"vertices", vert_count >= 0 ? J(vert_count) : J(nullptr)},
          {"quilts", (int)quilts_out.size()},
          {"quilt_faces", total_quilt_faces},
          {"face_types", face_types}}},
    };
    if (!area_source.empty())
        baseline["surface_area_source"] = area_source;
    if (!quilts_out.empty()) {
        baseline["quilts"] = quilts_out;
        baseline["quilt_summary"] = {
            {"quilt_count", (int)quilts_out.size()},
            {"total_face_count", total_quilt_faces},
            {"area_mm2", quilt_area_count > 0 ? J(quilt_area_sum) : J(nullptr)},
            {"all_open", q_all_closed_known ? J(q_all_open) : J(nullptr)},
            {"any_closed", q_any_closed},
        };
    }

    // 2. Walk feature tree in exact regeneration order
    std::vector<ProFeature> feats;
    ProSolidFeatVisit((ProSolid)board, collect_feats_cb, nullptr, &feats);

    HistoryCopyGuard hguard(board);
    J features_out = J::array();
    int prev_active_feat_id = -1;

    // Track standalone sketches by feature id so later features can link to them.
    std::map<int, J> standalone_sections;

    for (ProFeature &f : feats) {
        ProFeattype ftype = PRO_FEAT_FIRST_FEAT;
        ProFeatStatus fstatus = PRO_FEAT_ACTIVE;
        ProFeatureTypeGet(&f, &ftype);
        ProFeatureStatusGet(&f, &fstatus);
        const bool suppressed =
            (fstatus == PRO_FEAT_SUPPRESSED || fstatus == PRO_FEAT_FAMTAB_SUPPRESSED);
        if (suppressed && !include_suppressed)
            continue;

        J fj = {
            {"feat_id", f.id},
            {"feat_name", feat_name_utf8(&f)},
            {"feat_type_int", (int)ftype},
            {"feat_type_name", feat_type_name(ftype)},
            {"status_int", (int)fstatus},
            {"suppressed", suppressed},
        };

        // Parents
        int *parents = nullptr;
        int n_parents = 0;
        if (ProFeatureParentsGet(&f, &parents, &n_parents) == PRO_TK_NO_ERROR && parents) {
            J pids = J::array();
            for (int i = 0; i < n_parents; ++i)
                pids.push_back(parents[i]);
            fj["parent_feat_ids"] = pids;
            ProArrayFree((ProArray *)&parents);
        }

        // Pattern status
        ProPatternStatus pstat = PRO_PATTERN_NONE;
        if (ProFeaturePatternStatusGet(&f, &pstat) == PRO_TK_NO_ERROR) {
            fj["pattern_status_int"] = (int)pstat;
            fj["is_pattern_leader"] = (pstat == PRO_PATTERN_LEADER);
            fj["is_pattern_member"] = (pstat == PRO_PATTERN_MEMBER);
            if (pstat == PRO_PATTERN_LEADER || pstat == PRO_PATTERN_MEMBER) {
                ProPattern pat = {};
                if (ProFeaturePatternGet(&f, PRO_FEAT_PATTERN, &pat) == PRO_TK_NO_ERROR) {
                    ProFeature head = {};
                    if (ProPatternHeaderGet(&pat, &head) == PRO_TK_NO_ERROR)
                        fj["pattern_head_id"] = head.id;
                    ProFeature ldr = {};
                    if (ProPatternLeaderGet(&pat, &ldr) == PRO_TK_NO_ERROR)
                        fj["pattern_leader_id"] = ldr.id;
                }
            }
        }

        J ahint = find_alias_hint_for_feature(f.id);
        if (!ahint.is_null())
            fj["alias_hint"] = ahint;

        if (suppressed) {
            features_out.push_back(std::move(fj));
            continue;
        }

        // Pattern leader metadata
        if (fj.value("is_pattern_leader", false)) {
            J pinfo = extract_pattern_info(&f, scale_mm, hguard);
            if (!pinfo.is_null())
                fj["pattern"] = pinfo;
        }

        // Datum plane geometry
        if (ftype == PRO_FEAT_DATUM) {
            std::vector<ProSurface> surfs;
            ProFeatureGeomitemVisit(&f, PRO_SURFACE, collect_surfs_cb, nullptr, &surfs);
            if (!surfs.empty()) {
                int sid = -1;
                ProSurfaceIdGet(surfs[0], &sid);
                fj["datum_plane"] = sample_surface(surfs[0], sid, scale_mm);
            }
        } else if (ftype == PRO_FEAT_DATUM_AXIS) {
            fj["datum_axes"] = feature_axes(&f);
        } else if (ftype == PRO_FEAT_DATUM_POINT) {
            std::vector<ProPoint> pts;
            ProFeatureGeomitemVisit(&f, PRO_POINT, collect_points_cb, nullptr, &pts);
            J pcoords = J::array();
            for (ProPoint pt : pts) {
                ProVector v = {};
                if (ProPointCoordGet(pt, v) == PRO_TK_NO_ERROR)
                    pcoords.push_back(
                        J::array({v[0] * scale_mm, v[1] * scale_mm, v[2] * scale_mm}));
            }
            fj["datum_points_mm"] = pcoords;
        }

        // Section extraction (strictly check copy_err == PRO_TK_NO_ERROR and reset stale handle!)
        ProSection sec = nullptr;
        ProError sec_err = ProFeatureSectionCopy(&f, 0, &sec);
        if (sec_err == PRO_TK_NO_ERROR && sec != nullptr) {
            J sec_json = dump_section(sec, scale_mm, include_constraints);
            fj["section"] = sec_json;
            fj["section_source"] = "ProFeatureSectionCopy";
            if (ftype == PRO_FEAT_CURVE)
                standalone_sections[f.id] = sec_json;
            ProSectionFree(&sec);
        } else {
            sec = nullptr;
        }

        // Element tree extraction (ALWAYS free via ProFeatureElemtreeFree!)
        ProElement root = nullptr;
        if (ProFeatureElemtreeExtract(&f, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &root) ==
                PRO_TK_NO_ERROR &&
            root) {
            int feat_form = -1, ext_surf_cut = -1, remove_mat = -1, std_dir = -1;
            elem_int(root, {PRO_E_FEATURE_FORM}, feat_form);
            elem_int(root, {PRO_E_EXT_SURF_CUT_SOLID_TYPE}, ext_surf_cut);
            elem_int(root, {PRO_E_REMOVE_MATERIAL}, remove_mat);
            elem_int(root, {PRO_E_STD_DIRECTION}, std_dir);
            fj["elemtree_feature_form"] = feat_form;
            fj["ext_surf_cut_solid_type"] = ext_surf_cut;
            fj["remove_material"] = remove_mat;
            fj["std_direction"] = std_dir;

            // Direct PRO_E_SEC_USE_SKETCH reference link (Stage 1B)
            {
                ProElement use_sk = nullptr;
                if (elem_path(root, {PRO_E_STD_SECTION, PRO_E_SEC_USE_SKETCH}, &use_sk) ==
                        PRO_TK_NO_ERROR &&
                    use_sk) {
                    ProReference sk_ref = nullptr;
                    if (ProElementReferenceGet(use_sk, nullptr, &sk_ref) == PRO_TK_NO_ERROR &&
                        sk_ref) {
                        int sk_fid = -1;
                        if (ProReferenceIdGet(sk_ref, &sk_fid) == PRO_TK_NO_ERROR && sk_fid > 0) {
                            fj["referenced_sketch_feat_id"] = sk_fid;
                            fj["used_sketch_source"] = "PRO_E_SEC_USE_SKETCH";
                        }
                        ProReferenceFree(sk_ref);
                    }
                }
            }

            // Section fallback via elemtree if ProFeatureSectionCopy didn't return one
            if (!fj.contains("section")) {
                ProElement sk = nullptr;
                if (elem_path(root, {PRO_E_STD_SECTION, PRO_E_SKETCHER}, &sk) == PRO_TK_NO_ERROR &&
                    sk) {
                    ProSection tmp = nullptr;
                    if (ProElementSpecialvalueGet(sk, nullptr, (ProAppData *)&tmp) ==
                            PRO_TK_NO_ERROR &&
                        tmp) {
                        J sec_json = dump_section(tmp, scale_mm, include_constraints);
                        fj["section"] = sec_json;
                        fj["section_source"] = "elemtree_PRO_E_SKETCHER";
                        if (ftype == PRO_FEAT_CURVE)
                            standalone_sections[f.id] = sec_json;
                    }
                }
            }

            // Extrude parameters
            int d_from_type = -1, d_to_type = -1;
            double d_from_val = 0.0, d_to_val = 0.0;
            bool has_ext_from = elem_int(
                root, {PRO_E_STD_EXT_DEPTH, PRO_E_EXT_DEPTH_FROM, PRO_E_EXT_DEPTH_FROM_TYPE},
                d_from_type);
            bool has_ext_to =
                elem_int(root, {PRO_E_STD_EXT_DEPTH, PRO_E_EXT_DEPTH_TO, PRO_E_EXT_DEPTH_TO_TYPE},
                         d_to_type);
            if (has_ext_from || has_ext_to) {
                bool has_fval = elem_double(
                    root, {PRO_E_STD_EXT_DEPTH, PRO_E_EXT_DEPTH_FROM, PRO_E_EXT_DEPTH_FROM_VALUE},
                    d_from_val);
                bool has_tval = elem_double(
                    root, {PRO_E_STD_EXT_DEPTH, PRO_E_EXT_DEPTH_TO, PRO_E_EXT_DEPTH_TO_VALUE},
                    d_to_val);
                double draft_ang = 0.0;
                bool has_draft =
                    elem_double(root, {PRO_E_EXT_COMP_DRFT_ANG, PRO_E_EXT_DRFT_ANG_VAL}, draft_ang);
                J ext = {
                    {"depth_from_type", has_ext_from ? J(d_from_type) : J(nullptr)},
                    {"depth_from_value_mm", has_fval ? J(d_from_val * scale_mm) : J(nullptr)},
                    {"depth_to_type", has_ext_to ? J(d_to_type) : J(nullptr)},
                    {"depth_to_value_mm", has_tval ? J(d_to_val * scale_mm) : J(nullptr)},
                    {"is_surface", ext_surf_cut == PRO_EXT_FEAT_TYPE_SURFACE},
                    {"is_cut", ftype == PRO_FEAT_CUT || remove_mat == PRO_EXT_MATERIAL_REMOVE},
                };
                if (has_draft && std::fabs(draft_ang) > 1e-9)
                    ext["draft_angle_deg"] = draft_ang;
                J to_ref = sample_elem_ref_history_first(
                    root, {PRO_E_STD_EXT_DEPTH, PRO_E_EXT_DEPTH_TO, PRO_E_EXT_DEPTH_TO_REF}, hguard,
                    include_history, prev_active_feat_id, scale_mm);
                if (!to_ref.is_null())
                    ext["depth_to_ref"] = to_ref;
                J from_ref = sample_elem_ref_history_first(
                    root, {PRO_E_STD_EXT_DEPTH, PRO_E_EXT_DEPTH_FROM, PRO_E_EXT_DEPTH_FROM_REF},
                    hguard, include_history, prev_active_feat_id, scale_mm);
                if (!from_ref.is_null())
                    ext["depth_from_ref"] = from_ref;
                if (fj.contains("section") && fj["section"].contains("frame")) {
                    const auto &fr = fj["section"]["frame"];
                    Vec3 orig = {fr["origin_mm"][0].get<double>(), fr["origin_mm"][1].get<double>(),
                                 fr["origin_mm"][2].get<double>()};
                    Vec3 zdir = {fr["zdir"][0].get<double>(), fr["zdir"][1].get<double>(),
                                 fr["zdir"][2].get<double>()};
                    J extent = feature_surface_extent_along_normal(&f, orig, zdir, scale_mm);
                    if (!extent.is_null()) {
                        ext["world_extent_along_zdir_mm"] = extent;
                        ext["extent_source"] = "final";
                    } else if (include_history) {
                        int herr = 0;
                        if (hguard.activate_after(f.id, herr)) {
                            ProFeature hf = {};
                            if (ProModelitemInit(hguard.copy, f.id, PRO_FEATURE, &hf) ==
                                PRO_TK_NO_ERROR) {
                                J hext =
                                    feature_surface_extent_along_normal(&hf, orig, zdir, scale_mm);
                                if (!hext.is_null()) {
                                    ext["world_extent_along_zdir_mm"] = hext;
                                    ext["extent_source"] = "history_after_self";
                                }
                            }
                            hguard.cancel_insert();
                        }
                    }
                }
                fj["extrude"] = ext;
            }

            // Revolve parameters
            int a_from_type = -1, a_to_type = -1, rev_axis_opt = -1;
            double a_from_val = 0.0, a_to_val = 0.0;
            bool has_rev_from =
                elem_int(root, {PRO_E_REV_ANGLE, PRO_E_REV_ANGLE_FROM, PRO_E_REV_ANGLE_FROM_TYPE},
                         a_from_type);
            bool has_rev_to = elem_int(
                root, {PRO_E_REV_ANGLE, PRO_E_REV_ANGLE_TO, PRO_E_REV_ANGLE_TO_TYPE}, a_to_type);
            if (has_rev_from || has_rev_to) {
                bool has_fval = elem_double(
                    root, {PRO_E_REV_ANGLE, PRO_E_REV_ANGLE_FROM, PRO_E_REV_ANGLE_FROM_VAL},
                    a_from_val);
                bool has_tval = elem_double(
                    root, {PRO_E_REV_ANGLE, PRO_E_REV_ANGLE_TO, PRO_E_REV_ANGLE_TO_VAL}, a_to_val);
                elem_int(root, {PRO_E_REVOLVE_AXIS_OPT}, rev_axis_opt);
                J rev = {
                    {"angle_from_type", has_rev_from ? J(a_from_type) : J(nullptr)},
                    {"angle_from_val_deg", has_fval ? J(a_from_val) : J(nullptr)},
                    {"angle_to_type", has_rev_to ? J(a_to_type) : J(nullptr)},
                    {"angle_to_val_deg", has_tval ? J(a_to_val) : J(nullptr)},
                    {"revolve_axis_opt", rev_axis_opt},
                    {"is_surface", ext_surf_cut == PRO_EXT_FEAT_TYPE_SURFACE},
                    {"is_cut", ftype == PRO_FEAT_CUT || remove_mat == PRO_EXT_MATERIAL_REMOVE},
                    {"revolve_axis_ref",
                     sample_element_reference(root, {PRO_E_REVOLVE_AXIS}, scale_mm)},
                    {"feature_axes", feature_axes(&f)},
                };
                fj["revolve"] = rev;
            }

            // Hole parameters
            if (ftype == PRO_FEAT_HOLE) {
                double diam = 0.0, depth = 0.0, cbore_d = 0.0, cbore_dep = 0.0;
                double csink_d = 0.0, csink_ang = 0.0;
                int h_type = -1, h_depth_type = -1, h_str_depth_type = -1, h_flip = -1;
                int add_cbore = PRO_HLE_NO_CBORE, add_csink = PRO_HLE_NO_CSINK;
                int add_thread = PRO_HLE_NO_THREAD;
                elem_int(root, {PRO_E_HLE_COM, PRO_E_HLE_TYPE_NEW}, h_type);
                bool has_diam = elem_double(root, {PRO_E_HLE_COM, PRO_E_HLE_HOLEDIAM}, diam);
                if (!has_diam || diam <= 0.0)
                    has_diam = elem_double(root, {PRO_E_HLE_COM, PRO_E_DIAMETER}, diam);
                elem_int(root, {PRO_E_HLE_COM, PRO_E_HLE_DEPTH}, h_depth_type);
                elem_int(root,
                         {PRO_E_HLE_COM, PRO_E_HOLE_STD_DEPTH, PRO_E_HOLE_DEPTH_TO,
                          PRO_E_HOLE_DEPTH_TO_TYPE},
                         h_str_depth_type);
                bool has_depth = elem_double(root, {PRO_E_HLE_COM, PRO_E_HLE_DRILLDEPTH}, depth);
                if (!has_depth || depth <= 0.0)
                    has_depth = elem_double(root,
                                            {PRO_E_HLE_COM, PRO_E_HOLE_STD_DEPTH,
                                             PRO_E_HOLE_DEPTH_TO, PRO_E_EXT_DEPTH_TO_VALUE},
                                            depth);
                elem_int(root, {PRO_E_HLE_COM, PRO_E_HLE_CRDIR_FLIP}, h_flip);
                elem_int(root, {PRO_E_HLE_COM, PRO_E_HLE_ADD_CBORE}, add_cbore);
                elem_int(root, {PRO_E_HLE_COM, PRO_E_HLE_ADD_CSINK}, add_csink);
                elem_int(root, {PRO_E_HLE_COM, PRO_E_HLE_ADD_THREAD}, add_thread);
                const bool is_through = (h_depth_type == PRO_HLE_STD_THRU_ALL_DEPTH ||
                                         h_depth_type == PRO_HLE_STD_THRU_NEXT_DEPTH ||
                                         h_str_depth_type == PRO_HLE_STRGHT_THRU_ALL_DEPTH ||
                                         h_str_depth_type == PRO_HLE_STRGHT_THRU_NEXT_DEPTH);

                // Inspect the hole's own cylindrical surface for exact axis, origin & fallback
                // radius
                J cyl_json = nullptr;
                ProSurface cyl_srf = nullptr;
                std::vector<ProSurface> hsurfs;
                ProFeatureGeomitemVisit(&f, PRO_SURFACE, collect_surfs_cb, nullptr, &hsurfs);
                for (ProSurface hs : hsurfs) {
                    int sid = -1;
                    ProSurfaceIdGet(hs, &sid);
                    J sj = sample_surface(hs, sid, scale_mm);
                    if (sj.value("surface_type", "") == "CYLINDER") {
                        cyl_json = sj;
                        cyl_srf = hs;
                        break;
                    }
                }
                double diam_mm = (has_diam && diam > 0.0) ? (diam * scale_mm) : 0.0;
                if (diam_mm <= 0.0 && cyl_json.is_object() && cyl_json.contains("radius_mm") &&
                    cyl_json["radius_mm"].is_number()) {
                    diam_mm = 2.0 * cyl_json["radius_mm"].get<double>();
                }
                double depth_mm = (has_depth && depth > 0.0) ? (depth * scale_mm) : 0.0;
                if (!is_through && depth_mm <= 0.0 && cyl_srf != nullptr && cyl_json.is_object() &&
                    cyl_json.contains("origin_mm") && cyl_json.contains("axis")) {
                    Vec3 co = {cyl_json["origin_mm"][0].get<double>(),
                               cyl_json["origin_mm"][1].get<double>(),
                               cyl_json["origin_mm"][2].get<double>()};
                    Vec3 ca = {cyl_json["axis"][0].get<double>(), cyl_json["axis"][1].get<double>(),
                               cyl_json["axis"][2].get<double>()};
                    J ext_h = feature_surface_extent_along_normal(&f, co, ca, scale_mm);
                    if (ext_h.is_object() && ext_h.contains("min_mm") && ext_h.contains("max_mm"))
                        depth_mm = ext_h["max_mm"].get<double>() - ext_h["min_mm"].get<double>();
                }

                J hobj = {
                    {"hole_type_int", h_type},
                    {"diameter_mm", diam_mm},
                    {"depth_type_int", h_depth_type},
                    {"straight_depth_type_int", h_str_depth_type},
                    {"through", is_through},
                    {"depth_mm", depth_mm},
                    {"flip", h_flip},
                    {"has_counterbore", add_cbore == PRO_HLE_ADD_CBORE},
                    {"has_countersink", add_csink == PRO_HLE_ADD_CSINK},
                    {"has_thread", add_thread == PRO_HLE_ADD_THREAD},
                    {"primary_face",
                     sample_element_reference(root, {PRO_E_HLE_PLACEMENT, PRO_E_HLE_PRIM_REF},
                                              scale_mm)},
                };
                if (!cyl_json.is_null())
                    hobj["cylinder_surface"] = cyl_json;
                if (add_cbore == PRO_HLE_ADD_CBORE) {
                    if (elem_double(root, {PRO_E_HLE_COM, PRO_E_HLE_CBOREDIAM}, cbore_d))
                        hobj["cbore_diameter_mm"] = cbore_d * scale_mm;
                    if (elem_double(root, {PRO_E_HLE_COM, PRO_E_HLE_CBOREDEPTH}, cbore_dep))
                        hobj["cbore_depth_mm"] = cbore_dep * scale_mm;
                }
                if (add_csink == PRO_HLE_ADD_CSINK) {
                    if (elem_double(root, {PRO_E_HLE_COM, PRO_E_HLE_CSINKDIAM}, csink_d))
                        hobj["csink_diameter_mm"] = csink_d * scale_mm;
                    if (elem_double(root, {PRO_E_HLE_COM, PRO_E_HLE_CSINKANGLE}, csink_ang))
                        hobj["csink_angle_deg"] = csink_ang;
                }
                fj["hole"] = hobj;
            }

            // Shell parameters (history sample removed faces before shell)
            if (ftype == PRO_FEAT_SHELL) {
                double thick = 0.0;
                int sflip = 0;
                elem_double(root, {PRO_E_SHELL_THICK}, thick);
                elem_int(root, {PRO_E_SHELL_FLIP}, sflip);
                std::vector<int> rm_srf_ids;
                ProElement srf_el = nullptr;
                if (elem_child(root, PRO_E_SHELL_SRF, &srf_el) == PRO_TK_NO_ERROR && srf_el) {
                    ProReference *refs = nullptr;
                    if (ProElementReferencesGet(srf_el, nullptr, &refs) == PRO_TK_NO_ERROR &&
                        refs) {
                        int nr = 0;
                        ProArraySizeGet((ProArray)refs, &nr);
                        for (int i = 0; i < nr; ++i) {
                            int rid = -1;
                            if (ProReferenceIdGet(refs[i], &rid) == PRO_TK_NO_ERROR)
                                rm_srf_ids.push_back(rid);
                        }
                        ProReferencearrayFree(refs);
                    }
                }
                J rm_faces = J::array();
                bool any_degraded = false;
                if (!rm_srf_ids.empty()) {
                    bool hist_attempted = false;
                    bool hist_ok = false;
                    int herr = 0;
                    if (include_history && prev_active_feat_id > 0) {
                        hist_attempted = true;
                        hist_ok = hguard.activate_after(prev_active_feat_id, herr);
                    }
                    for (int sid : rm_srf_ids) {
                        bool sampled = false;
                        if (hist_ok) {
                            ProSurface hsrf = nullptr;
                            if (ProSurfaceInit((ProSolid)hguard.copy, sid, &hsrf) ==
                                    PRO_TK_NO_ERROR &&
                                hsrf) {
                                J sj = sample_surface(hsrf, sid, scale_mm);
                                sj["anchor_source"] = "history_sample";
                                rm_faces.push_back(sj);
                                sampled = true;
                            }
                        }
                        if (!sampled) {
                            ProSurface srf = nullptr;
                            if (ProSurfaceInit((ProSolid)board, sid, &srf) == PRO_TK_NO_ERROR &&
                                srf) {
                                J sj = sample_surface(srf, sid, scale_mm);
                                sj["anchor_source"] = hist_attempted ? "final_fallback" : "final";
                                rm_faces.push_back(sj);
                            } else {
                                any_degraded = true;
                                rm_faces.push_back(
                                    {{"surface_id", sid},
                                     {"anchor_degraded", true},
                                     {"anchor_unresolved", true},
                                     {"degraded_reason",
                                      hist_attempted
                                          ? (hist_ok ? "history_and_final_surface_init_failed"
                                                     : "insert_mode_failed_" + std::to_string(herr))
                                          : "consumed_no_history"}});
                            }
                        }
                    }
                    hguard.cancel_insert();
                }
                fj["shell"] = {
                    {"thickness_mm", thick * scale_mm},
                    {"flip", sflip},
                    {"outward", sflip == 1},
                    {"removed_surface_ids", rm_srf_ids},
                    {"remove_faces", rm_faces},
                    {"anchor_degraded", any_degraded},
                };
            }

            // Draft parameters (never silently dropped; C4 emits GAP + extensions.creo)
            if (ftype == PRO_FEAT_DRAFT) {
                double d_ang1 = 0.0, d_ang2 = 0.0;
                bool has_a1 = elem_double(root, {PRO_E_DRAFT_SIDE_1, PRO_E_DRAFT_ANGLE_1}, d_ang1);
                bool has_a2 = elem_double(root, {PRO_E_DRAFT_SIDE_2, PRO_E_DRAFT_ANGLE_2}, d_ang2);
                fj["draft"] = {
                    {"angle_1_deg", has_a1 ? J(d_ang1) : J(nullptr)},
                    {"angle_2_deg", has_a2 ? J(d_ang2) : J(nullptr)},
                    {"neutral_plane_1",
                     sample_element_reference(
                         root, {PRO_E_DRAFT_SIDE_1, PRO_E_DRAFT_NEUTRAL_PLANE_1}, scale_mm)},
                };
            }

            // Mirror feature export (Stage 2 native extraction)
            {
                int srf_trans_type = -1;
                elem_int(root, {PRO_E_SRF_TRANS_TYPE}, srf_trans_type);
                if (ftype == PRO_FEAT_GEN_MERGE ||
                    srf_trans_type == PRO_SURF_TRANS_TYPE_PART_MIRROR ||
                    srf_trans_type == PRO_SURF_TRANS_TYPE_MIRROR) {
                    J mplane = sample_elem_ref_history_first(root, {PRO_E_MIRROR_REF_PLANE}, hguard,
                                                             include_history, prev_active_feat_id,
                                                             scale_mm);
                    if ((ftype == PRO_FEAT_GEN_MERGE ||
                         srf_trans_type == PRO_SURF_TRANS_TYPE_PART_MIRROR) &&
                        !mplane.is_null()) {
                        fj["mirror"] = {
                            {"scope", "part"},
                            {"srf_trans_type", srf_trans_type},
                            {"plane", mplane},
                            {"bodies", J::array({0})},
                        };
                    }
                }
            }

            ProFeatureElemtreeFree(&f, root);
        }

        // Round & Chamfer multi-set anchor extraction (Stage 1B history-first + full_round)
        if (ftype == PRO_FEAT_ROUND || ftype == PRO_FEAT_CHAMFER) {
            std::vector<RoundSetData> sets = extract_rndch_sets(&f, scale_mm);
            J sets_json = J::array();
            bool any_degraded = false;
            int herr = 0;
            bool hist_ok = false;
            if (include_history && prev_active_feat_id > 0)
                hist_ok = hguard.activate_after(prev_active_feat_id, herr);
            for (size_t si = 0; si < sets.size(); ++si) {
                const auto &sd = sets[si];
                if (sd.is_full_round) {
                    int s1_id = sd.surface1_id;
                    int s2_id = sd.surface2_id;
                    int rep_id = sd.replace_surface_id;
                    if ((s1_id <= 0 || s2_id <= 0 || rep_id <= 0) && sd.ref_edge1_id > 0 &&
                        sd.ref_edge2_id > 0) {
                        ProMdl target_mdl = hist_ok ? hguard.copy : board;
                        auto edge_adj_surfs = [&](int eid) -> std::vector<int> {
                            std::vector<int> sids;
                            ProModelitem mi = {};
                            if (ProModelitemInit(target_mdl, eid, PRO_EDGE, &mi) != PRO_TK_NO_ERROR)
                                return sids;
                            ProEdge edg = nullptr;
                            if (ProGeomitemToEdge(&mi, &edg) != PRO_TK_NO_ERROR || !edg)
                                return sids;
                            ProEdge e1 = nullptr, e2 = nullptr;
                            ProSurface f1 = nullptr, f2 = nullptr;
                            if (ProEdgeNeighborsGet(edg, &e1, &e2, &f1, &f2) == PRO_TK_NO_ERROR) {
                                for (ProSurface fs : {f1, f2}) {
                                    if (!fs)
                                        continue;
                                    int sid = -1;
                                    if (ProSurfaceIdGet(fs, &sid) == PRO_TK_NO_ERROR && sid > 0)
                                        sids.push_back(sid);
                                }
                            }
                            return sids;
                        };
                        std::vector<int> adj1 = edge_adj_surfs(sd.ref_edge1_id);
                        std::vector<int> adj2 = edge_adj_surfs(sd.ref_edge2_id);
                        int shared = -1;
                        for (int a : adj1) {
                            for (int b : adj2) {
                                if (a == b) {
                                    shared = a;
                                    break;
                                }
                            }
                            if (shared > 0)
                                break;
                        }
                        if (shared > 0) {
                            int side1 = -1, side2 = -1;
                            for (int a : adj1)
                                if (a != shared)
                                    side1 = a;
                            for (int b : adj2)
                                if (b != shared)
                                    side2 = b;
                            if (side1 > 0 && side2 > 0) {
                                s1_id = side1;
                                s2_id = side2;
                                rep_id = shared;
                            }
                        }
                    }
                    J surfs_out = J::array();
                    std::string anchor_source = "none";
                    bool set_degraded = false;
                    int ordered_ids[3] = {s1_id, s2_id, rep_id};
                    for (int sid : ordered_ids) {
                        if (sid <= 0) {
                            set_degraded = true;
                            continue;
                        }
                        bool sampled = false;
                        if (hist_ok) {
                            ProSurface hsrf = nullptr;
                            if (ProSurfaceInit((ProSolid)hguard.copy, sid, &hsrf) ==
                                    PRO_TK_NO_ERROR &&
                                hsrf) {
                                J sj = sample_surface(hsrf, sid, scale_mm);
                                sj["anchor_source"] = "history_sample";
                                surfs_out.push_back(sj);
                                anchor_source = "history_sample";
                                sampled = true;
                            }
                        }
                        if (!sampled) {
                            ProSurface fsrf = nullptr;
                            if (ProSurfaceInit((ProSolid)board, sid, &fsrf) == PRO_TK_NO_ERROR &&
                                fsrf) {
                                J sj = sample_surface(fsrf, sid, scale_mm);
                                sj["anchor_source"] = hist_ok ? "final_fallback" : "final";
                                surfs_out.push_back(sj);
                                if (anchor_source == "none")
                                    anchor_source = hist_ok ? "final_fallback" : "final";
                                sampled = true;
                            }
                        }
                        if (!sampled)
                            set_degraded = true;
                    }
                    if (surfs_out.size() != 3)
                        set_degraded = true;
                    if (set_degraded)
                        any_degraded = true;
                    sets_json.push_back({
                        {"set_index", (int)si},
                        {"is_full_round", true},
                        {"shape_option_int", sd.shape_option},
                        {"ref_type_int", sd.ref_type},
                        {"radii_or_legs_mm", sd.radii_or_legs_mm},
                        {"chamfer_scheme_int", sd.chamfer_scheme},
                        {"instr_types", sd.instr_types},
                        {"surface_ids", J::array({s1_id, s2_id, rep_id})},
                        {"surfaces", surfs_out},
                        {"anchor_source", anchor_source},
                        {"anchor_degraded", set_degraded},
                        {"anchor_unresolved", set_degraded},
                    });
                    continue;
                }

                J edges_out = J::array();
                bool set_degraded = false;
                std::string anchor_source = "none";
                std::set<int> sampled_ids;

                // History-first sampling on pre-round copy so edges are unconsumed and unshortened
                if (hist_ok) {
                    for (int eid : sd.edge_ids) {
                        ProModelitem mi = {};
                        if (ProModelitemInit(hguard.copy, eid, PRO_EDGE, &mi) == PRO_TK_NO_ERROR) {
                            ProEdge edg = nullptr;
                            if (ProGeomitemToEdge(&mi, &edg) == PRO_TK_NO_ERROR && edg) {
                                J ej = sample_edge(edg, eid, scale_mm);
                                ej["anchor_source"] = "history_sample";
                                edges_out.push_back(ej);
                                sampled_ids.insert(eid);
                                anchor_source = "history_sample";
                            }
                        }
                    }
                    if (sd.collection != nullptr) {
                        ProSelection *sel_list = nullptr;
                        int n_sel = 0;
                        if (ProCrvcollectionRegenerate(sd.collection, &sel_list, &n_sel) ==
                                PRO_TK_NO_ERROR &&
                            sel_list) {
                            for (int k = 0; k < n_sel; ++k) {
                                ProModelitem mi = {};
                                if (ProSelectionModelitemGet(sel_list[k], &mi) == PRO_TK_NO_ERROR &&
                                    mi.type == PRO_EDGE &&
                                    sampled_ids.find(mi.id) == sampled_ids.end()) {
                                    bool sampled = false;
                                    ProModelitem hmi = {};
                                    if (ProModelitemInit(hguard.copy, mi.id, PRO_EDGE, &hmi) ==
                                        PRO_TK_NO_ERROR) {
                                        ProEdge hedg = nullptr;
                                        if (ProGeomitemToEdge(&hmi, &hedg) == PRO_TK_NO_ERROR &&
                                            hedg) {
                                            J ej = sample_edge(hedg, mi.id, scale_mm);
                                            ej["anchor_source"] = "history_sample";
                                            edges_out.push_back(ej);
                                            sampled_ids.insert(mi.id);
                                            anchor_source = "history_sample";
                                            sampled = true;
                                        }
                                    }
                                    if (!sampled) {
                                        ProEdge edg = nullptr;
                                        if (ProGeomitemToEdge(&mi, &edg) == PRO_TK_NO_ERROR &&
                                            edg) {
                                            J ej = sample_edge(edg, mi.id, scale_mm);
                                            ej["anchor_source"] = "final_fallback";
                                            edges_out.push_back(ej);
                                            sampled_ids.insert(mi.id);
                                            if (anchor_source == "none")
                                                anchor_source = "final_fallback";
                                        }
                                    }
                                }
                            }
                            ProSelectionarrayFree(sel_list);
                        }
                    }
                }

                // Fallback to final model ONLY for edges not yet sampled from history
                for (int eid : sd.edge_ids) {
                    if (sampled_ids.find(eid) != sampled_ids.end())
                        continue;
                    ProModelitem mi = {};
                    if (ProModelitemInit(board, eid, PRO_EDGE, &mi) == PRO_TK_NO_ERROR) {
                        ProEdge edg = nullptr;
                        if (ProGeomitemToEdge(&mi, &edg) == PRO_TK_NO_ERROR && edg) {
                            J ej = sample_edge(edg, eid, scale_mm);
                            ej["anchor_source"] = hist_ok ? "final_fallback" : "final";
                            edges_out.push_back(ej);
                            sampled_ids.insert(eid);
                            if (anchor_source == "none")
                                anchor_source = hist_ok ? "final_fallback" : "final";
                        }
                    }
                }
                if (edges_out.empty()) {
                    set_degraded = true;
                    any_degraded = true;
                }
                sets_json.push_back({
                    {"set_index", (int)si},
                    {"radii_or_legs_mm", sd.radii_or_legs_mm},
                    {"chamfer_scheme_int", sd.chamfer_scheme},
                    {"instr_types", sd.instr_types},
                    {"direct_edge_ids", sd.edge_ids},
                    {"anchor_source", anchor_source},
                    {"anchor_degraded", set_degraded},
                    {"anchor_unresolved", set_degraded},
                    {"edges", edges_out},
                });
            }
            free_rndch_sets(sets);
            hguard.cancel_insert();
            fj[ftype == PRO_FEAT_ROUND ? "round" : "chamfer"] = {
                {"sets", sets_json},
                {"anchor_degraded", any_degraded},
            };
        }

        features_out.push_back(std::move(fj));
        prev_active_feat_id = f.id;
    }

    hguard.release();

    // Link standalone sketch section if a feature lacks its own section
    for (auto &fj : features_out) {
        if (!fj.contains("section") && (fj.contains("extrude") || fj.contains("revolve") ||
                                        fj.value("feat_type_name", "") == "PRO_FEAT_RIB")) {
            if (fj.contains("referenced_sketch_feat_id") &&
                fj["referenced_sketch_feat_id"].is_number_integer()) {
                auto it = standalone_sections.find(fj["referenced_sketch_feat_id"].get<int>());
                if (it != standalone_sections.end()) {
                    fj["section"] = it->second;
                    continue;
                }
            }
            if (fj.contains("parent_feat_ids")) {
                for (const auto &pid : fj["parent_feat_ids"]) {
                    auto it = standalone_sections.find(pid.get<int>());
                    if (it != standalone_sections.end()) {
                        if (!fj.contains("referenced_sketch_feat_id"))
                            fj["referenced_sketch_feat_id"] = it->first;
                        fj["section"] = it->second;
                        break;
                    }
                }
            }
        }
    }

    int release_numeric = 0;
    ProError rel_code = ProEngineerReleaseNumericversionGet(&release_numeric);

    // Optional sheetmetal thickness parameter (for FEAT-231 reverse export)
    J smt_thickness = nullptr;
    {
        ProModelitem mdl_item = {};
        if (ProMdlToModelitem(board, &mdl_item) == PRO_TK_NO_ERROR) {
            ProParameter smt_param = {};
            ProName pname = {};
            wcscpy_s(pname, L"SMT_THICKNESS");
            if (ProParameterInit(&mdl_item, pname, &smt_param) == PRO_TK_NO_ERROR) {
                ProParamvalue pval = {};
                if (ProParameterValueWithUnitsGet(&smt_param, &pval, nullptr) == PRO_TK_NO_ERROR &&
                    pval.type == PRO_PARAM_DOUBLE && std::isfinite(pval.value.d_val) &&
                    pval.value.d_val > 0.0) {
                    smt_thickness = pval.value.d_val * scale_mm;
                }
            }
        }
    }

    J payload = {
        {"exporter", "creo_mechdog.export_ir_source"},
        {"exporter_version", "1.3.0"},
        {"source_model_name", utf8(model_name)},
        {"length_unit", preview_utf8(std::wstring(length_units.length.name))},
        {"scale_to_mm", scale_mm},
        {"creo_release_numeric", rel_code == PRO_TK_NO_ERROR ? J(release_numeric) : J(nullptr)},
        {"sheetmetal_thickness_mm", smt_thickness},
        {"read_only_export", true},
        {"saved_source_model", false},
        {"baseline", baseline},
        {"features", features_out},
    };
    return {{"ir_source", payload}};
}
