// mirror_draft_sweep.cpp - mirror, draft and sweep.
// DEV-004 P3: one domain split out of advanced.cpp; shared symbols live in
// generic_internal.h.
#include "pch.h"
#include "generic_api.h"
#include "generic_internal.h"
#include "inspection_units.h"
#include "assembly_units.h"
#include "solid_bounds.h"
#include "axis_geometry.h"
#include "component_transform.h"
#include "assembly_pose.h"
#include "constraint_names.h"
#include "constraint_placement.h"
#include "constraint_compare.h"
#include "geometry_diagnostics.h"
#include "preview.h"
#include "appearance.h"
#include "flange_profile.h"
#include <ProCurve.h>
#include <iomanip>
#include <sstream>

// Native feature families added for version 0.21. Included after generic helpers.
J component_sources = J::object();
std::map<int, J> component_aliases_in_flight;
ProElement get_path(ProElement root, const J &ids) {
    std::vector<ProElempathItem> items;
    for (auto id : ids) {
        ProElempathItem i = {};
        i.type = PRO_ELEM_PATH_ITEM_TYPE_ID;
        i.path_item.elem_id = (ProElemId)id.get<int>();
        items.push_back(i);
    }
    ProElempath p;
    CK(ProElempathAlloc(&p));
    CK(ProElempathDataSet(p, items.data(), (int)items.size()));
    ProElement e;
    CK(ProElemtreeElementGet(root, p, &e));
    ProElempathFree(&p);
    return e;
}
static bool trajectory_chain_endpoints(const J &traj_spec, const J &traj_refs, V &out_start,
                                       V &out_end) {
    auto dist3 = [](const V &a, const V &b) -> double {
        double dx = a[0] - b[0], dy = a[1] - b[1], dz = a[2] - b[2];
        return std::sqrt(dx * dx + dy * dy + dz * dz);
    };
    auto pick_chain_ends = [&](const std::vector<std::pair<V, V>> &segs) -> bool {
        if (segs.empty())
            return false;
        if (segs.size() == 1) {
            out_start = segs[0].first;
            out_end = segs[0].second;
            return true;
        }
        const auto &first = segs.front();
        const auto &second = segs[1];
        double d0 = std::min(dist3(first.first, second.first), dist3(first.first, second.second));
        double d1 = std::min(dist3(first.second, second.first), dist3(first.second, second.second));
        out_start = (d0 >= d1) ? first.first : first.second;
        const auto &last = segs.back();
        const auto &prev = segs[segs.size() - 2];
        double e0 = std::min(dist3(last.first, prev.first), dist3(last.first, prev.second));
        double e1 = std::min(dist3(last.second, prev.first), dist3(last.second, prev.second));
        out_end = (e0 >= e1) ? last.first : last.second;
        return true;
    };

    // 1. Prefer reading the trajectory sketch's own section entities in authored order.
    if (!traj_spec.is_array()) {
        try {
            ProFeature tf = feature(traj_spec);
            ProSection tsec = nullptr;
            if (ProFeatureSectionCopy(&tf, 0, &tsec) == PRO_TK_NO_ERROR && tsec) {
                ProMatrix tloc = {};
                std::vector<std::pair<V, V>> segs;
                if (ProSectionLocationGet(tsec, tloc) == PRO_TK_NO_ERROR) {
                    V orig = {tloc[3][0], tloc[3][1], tloc[3][2]};
                    V ux = {tloc[0][0], tloc[0][1], tloc[0][2]};
                    V vx = {tloc[1][0], tloc[1][1], tloc[1][2]};
                    auto to_world = [&](double u, double v) -> V {
                        return {orig[0] + u * ux[0] + v * vx[0], orig[1] + u * ux[1] + v * vx[1],
                                orig[2] + u * ux[2] + v * vx[2]};
                    };
                    ProIntlist sids = nullptr;
                    int scount = 0;
                    if (ProSectionEntityIdsGet(tsec, &sids, &scount) == PRO_TK_NO_ERROR && sids) {
                        for (int i = 0; i < scount; ++i) {
                            ProBoolean is_const = PRO_B_FALSE, is_proj = PRO_B_FALSE;
                            if (!ProSectionEntityIsConstruction(tsec, sids[i], &is_const) &&
                                is_const)
                                continue;
                            if (!ProSectionEntityIsProjection(tsec, sids[i], &is_proj) && is_proj)
                                continue;
                            Pro2dEntdef *def = nullptr;
                            if (ProSectionEntityGet(tsec, sids[i], &def) != PRO_TK_NO_ERROR || !def)
                                continue;
                            if (def->type == PRO_2D_COORD_SYS || def->type == PRO_2D_POINT ||
                                def->type == PRO_2D_CENTER_LINE)
                                continue;
                            ProVector p0 = {0, 0, 0}, p1 = {0, 0, 0};
                            if (ProSectionEntityEval(tsec, sids[i], 0.0, p0, nullptr, nullptr) ==
                                    PRO_TK_NO_ERROR &&
                                ProSectionEntityEval(tsec, sids[i], 1.0, p1, nullptr, nullptr) ==
                                    PRO_TK_NO_ERROR) {
                                V w0 = to_world(p0[0], p0[1]);
                                V w1 = to_world(p1[0], p1[1]);
                                if (dist3(w0, w1) > 1e-6)
                                    segs.push_back({w0, w1});
                            }
                        }
                        ProArrayFree((ProArray *)&sids);
                    }
                }
                ProSectionFree(&tsec);
                if (pick_chain_ends(segs))
                    return true;
            }
        } catch (...) {
        }
    }

    // 2. Fallback: evaluate curve geometry refs directly (for 3D curves / curve_from_points).
    if (!traj_refs.is_array() || traj_refs.empty())
        return false;
    std::vector<std::pair<V, V>> segs;
    for (const auto &r : traj_refs) {
        if (!r.is_object() || r.value("kind", "") != "curve" || !r.contains("id") ||
            !r["id"].is_number_integer())
            continue;
        ProCurve crv = nullptr;
        if (ProCurveInit((ProSolid)board, r["id"].get<int>(), &crv) != PRO_TK_NO_ERROR || !crv)
            continue;
        Pro3dPnt pt0 = {0, 0, 0}, pt1 = {0, 0, 0};
        if (ProCurveXyzdataEval(crv, 0.0, pt0, nullptr, nullptr) != PRO_TK_NO_ERROR ||
            ProCurveXyzdataEval(crv, 1.0, pt1, nullptr, nullptr) != PRO_TK_NO_ERROR)
            continue;
        V w0 = {pt0[0], pt0[1], pt0[2]};
        V w1 = {pt1[0], pt1[1], pt1[2]};
        if (dist3(w0, w1) > 1e-6)
            segs.push_back({w0, w1});
    }
    return pick_chain_ends(segs);
}

static J sketch_curve_refs(const J &value) {
    if (value.is_array())
        return value;
    ProFeature f = feature(value);
    J ids = J::array();
    CK(ProFeatureGeomitemVisit(&f, PRO_CURVE, collect_geom_ids, nullptr, &ids));
    J refs = J::array();
    for (auto id : ids)
        refs.push_back({{"kind", "curve"}, {"id", id["id"]}});
    if (refs.empty())
        throw std::runtime_error("Selected sketch has no native trajectory curves");
    return refs;
}
// BUG-116 (0.19.3 feedback): a shared resolve() error named neither the
// parameter nor the value, so a draft with both surfaces[] and neutral_plane
// could only be diagnosed by replacing one reference at a time. Attribute the
// failure to the field that carried the reference.
static ProSelection resolve_field(const J &reference, const char *field) {
    try {
        return resolve(reference);
    } catch (const std::exception &error) {
        J value = reference;
        throw std::runtime_error(std::string("failed_reference field=") + field +
                                 " value=" + value.dump() + " detail=" + error.what());
    }
}
void surface_collection(ProElement element, const J &refs) {
    ProCollection coll;
    CK(ProSrfcollectionAlloc(&coll));
    for (auto item : refs) {
        ProSelection s = resolve(item);
        ProReference r;
        CK(ProSelectionToReference(s, &r));
        ProSrfcollref cr;
        CK(ProSrfcollrefAlloc(PRO_SURFCOLL_REF_SINGLE, r, &cr));
        ProSrfcollinstr instruction;
        CK(ProSrfcollinstrAlloc(PRO_SURFCOLL_SINGLE_SURF, PRO_B_TRUE, &instruction));
        CK(ProSrfcollinstrReferenceAdd(instruction, cr));
        CK(ProSrfcollectionInstructionAdd(coll, instruction));
        ProSelectionFree(&s);
    }
    CK(ProElementCollectionSet(element, coll));
    ProCollectionFree(&coll);
}
static J reflect_entity_v(const J &ent) {
    J e = ent;
    auto flip_pt = [](const J &pt) -> J {
        return J::array({pt.at(0).get<double>(), -pt.at(1).get<double>()});
    };
    const std::string kind = e.value("type", "");
    if (kind == "line" || kind == "centerline") {
        e["start"] = flip_pt(e.at("start"));
        e["end"] = flip_pt(e.at("end"));
    } else if (kind == "circle") {
        e["center"] = flip_pt(e.at("center"));
    } else if (kind == "ellipse" || kind == "polygon") {
        e["center"] = flip_pt(e.at("center"));
        if (e.contains("rotation_deg") && e["rotation_deg"].is_number())
            e["rotation_deg"] = -e["rotation_deg"].get<double>();
    } else if (kind == "rectangle" || kind == "rounded_rectangle") {
        double x0 = e.at("min").at(0).get<double>(), y0 = -e.at("min").at(1).get<double>();
        double x1 = e.at("max").at(0).get<double>(), y1 = -e.at("max").at(1).get<double>();
        e["min"] = J::array({std::min(x0, x1), std::min(y0, y1)});
        e["max"] = J::array({std::max(x0, x1), std::max(y0, y1)});
    } else if (kind == "slot") {
        e["start"] = flip_pt(e.at("start"));
        e["end"] = flip_pt(e.at("end"));
    } else if (kind == "polyline" || kind == "spline") {
        J pts = J::array();
        for (const auto &pt : e.at("points"))
            pts.push_back(flip_pt(pt));
        e["points"] = std::move(pts);
    } else if (kind == "b_spline") {
        J pts = J::array();
        for (const auto &pt : e.at("control_points"))
            pts.push_back(flip_pt(pt));
        e["control_points"] = std::move(pts);
    } else if (kind == "arc") {
        if (e.contains("center") && e["center"].is_array())
            e["center"] = flip_pt(e["center"]);
        if (e.contains("start") && e["start"].is_array())
            e["start"] = flip_pt(e["start"]);
        if (e.contains("end") && e["end"].is_array())
            e["end"] = flip_pt(e["end"]);
        if (e.contains("mid") && e["mid"].is_array())
            e["mid"] = flip_pt(e["mid"]);
        if (e.contains("three_points") && e["three_points"].is_array()) {
            J tp = J::array();
            for (const auto &pt : e["three_points"])
                tp.push_back(flip_pt(pt));
            e["three_points"] = std::move(tp);
        }
        if (e.contains("dir") && e["dir"].is_number_integer())
            e["dir"] = -e["dir"].get<int>();
        else
            e["dir"] = -1;
        for (const auto &pair : std::initializer_list<std::pair<const char *, const char *>>{
                 {"start_angle", "end_angle"}, {"start_deg", "end_deg"}}) {
            if (e.contains(pair.first) && e[pair.first].is_number() && e.contains(pair.second) &&
                e[pair.second].is_number()) {
                double s_deg = -e[pair.first].get<double>();
                double e_deg = -e[pair.second].get<double>();
                e[pair.first] = s_deg;
                e[pair.second] = e_deg;
            }
        }
    }
    return e;
}

static J transform_entity_2d(const J &ent, double a, double b, double c, double d) {
    J e = ent;
    const double det = a * d - b * c;
    auto xform_pt = [&](const J &pt) -> J {
        double x = pt.at(0).get<double>();
        double y = pt.at(1).get<double>();
        return J::array({a * x + b * y, c * x + d * y});
    };
    auto xform_deg = [&](double deg) -> double {
        double rad = deg * (3.14159265358979323846 / 180.0);
        double vx = a * std::cos(rad) + b * std::sin(rad);
        double vy = c * std::cos(rad) + d * std::sin(rad);
        return std::atan2(vy, vx) * (180.0 / 3.14159265358979323846);
    };
    const std::string kind = e.value("type", "");
    if (kind == "line" || kind == "centerline") {
        e["start"] = xform_pt(e.at("start"));
        e["end"] = xform_pt(e.at("end"));
    } else if (kind == "circle") {
        e["center"] = xform_pt(e.at("center"));
    } else if (kind == "ellipse" || kind == "polygon") {
        e["center"] = xform_pt(e.at("center"));
        double rot = e.contains("rotation_deg") && e["rotation_deg"].is_number()
                         ? e["rotation_deg"].get<double>()
                         : 0.0;
        e["rotation_deg"] = xform_deg(rot);
    } else if (kind == "rectangle" || kind == "rounded_rectangle") {
        J p0 = xform_pt(e.at("min"));
        J p1 = xform_pt(e.at("max"));
        double x0 = p0[0].get<double>(), y0 = p0[1].get<double>();
        double x1 = p1[0].get<double>(), y1 = p1[1].get<double>();
        e["min"] = J::array({std::min(x0, x1), std::min(y0, y1)});
        e["max"] = J::array({std::max(x0, x1), std::max(y0, y1)});
    } else if (kind == "slot") {
        e["start"] = xform_pt(e.at("start"));
        e["end"] = xform_pt(e.at("end"));
    } else if (kind == "polyline" || kind == "spline") {
        J pts = J::array();
        for (const auto &pt : e.at("points"))
            pts.push_back(xform_pt(pt));
        e["points"] = std::move(pts);
    } else if (kind == "b_spline") {
        J pts = J::array();
        for (const auto &pt : e.at("control_points"))
            pts.push_back(xform_pt(pt));
        e["control_points"] = std::move(pts);
    } else if (kind == "arc") {
        if (e.contains("center") && e["center"].is_array())
            e["center"] = xform_pt(e["center"]);
        if (e.contains("start") && e["start"].is_array())
            e["start"] = xform_pt(e["start"]);
        if (e.contains("end") && e["end"].is_array())
            e["end"] = xform_pt(e["end"]);
        if (e.contains("mid") && e["mid"].is_array())
            e["mid"] = xform_pt(e["mid"]);
        if (e.contains("three_points") && e["three_points"].is_array()) {
            J tp = J::array();
            for (const auto &pt : e["three_points"])
                tp.push_back(xform_pt(pt));
            e["three_points"] = std::move(tp);
        }
        if (det < 0.0) {
            if (e.contains("dir") && e["dir"].is_number_integer())
                e["dir"] = -e["dir"].get<int>();
            else
                e["dir"] = -1;
        }
        // BUG-317 / FEAT-190: Arc JSON uses start_angle/end_angle (not start_deg/end_deg).
        // Rotate both pairs if present; when det < 0, dir is already negated above so
        // start_angle -> xform_deg(start_angle) and end_angle -> xform_deg(end_angle)
        // preserve the exact reflected arc without flipping to the complementary arc.
        for (const auto &pair : std::initializer_list<std::pair<const char *, const char *>>{
                 {"start_angle", "end_angle"}, {"start_deg", "end_deg"}}) {
            if (e.contains(pair.first) && e[pair.first].is_number() && e.contains(pair.second) &&
                e[pair.second].is_number()) {
                double s_deg = xform_deg(e[pair.first].get<double>());
                double e_deg = xform_deg(e[pair.second].get<double>());
                e[pair.first] = s_deg;
                e[pair.second] = e_deg;
            }
        }
    }
    return e;
}

static std::string unique_mirror_label(const std::string &base, const std::string &suffix) {
    std::string prefix =
        base.substr(0, base.size() + suffix.size() > 28 ? 28 - suffix.size() : base.size());
    std::string cand = prefix + suffix;
    if (!aliases.contains(cand))
        return cand;
    for (int i = 2; i < 1000; ++i) {
        std::string tag = suffix + std::to_string(i);
        std::string p =
            base.substr(0, base.size() + tag.size() > 28 ? 28 - tag.size() : base.size());
        cand = p + tag;
        if (!aliases.contains(cand))
            return cand;
    }
    return base.substr(0, 20) + "_m" + std::to_string(aliases.size());
}

struct MirrorDimRec {
    std::string symbol;
    int type_int = 0;
    double value = 0.0;
};

static ProError collect_mirror_dim_cb(ProDimension *dim, ProError status, ProAppData data) {
    if (status != PRO_TK_NO_ERROR || !dim || !data)
        return PRO_TK_NO_ERROR;
    if (dim->type != PRO_DIMENSION)
        return PRO_TK_NO_ERROR;
    ProBoolean rel_driven = PRO_B_FALSE;
    if (ProDimensionIsReldriven(dim, &rel_driven) == PRO_TK_NO_ERROR && rel_driven == PRO_B_TRUE)
        return PRO_TK_NO_ERROR;
    ProName sym = {};
    double val = 0.0;
    ProDimensiontype dtype = PRODIMTYPE_UNKNOWN;
    if (ProDimensionSymbolGet(dim, sym) != PRO_TK_NO_ERROR)
        return PRO_TK_NO_ERROR;
    if (ProDimensionValueGet(dim, &val) != PRO_TK_NO_ERROR || !std::isfinite(val))
        return PRO_TK_NO_ERROR;
    ProDimensionTypeGet(dim, &dtype);
    static_cast<std::vector<MirrorDimRec> *>(data)->push_back({utf8(sym), (int)dtype, val});
    return PRO_TK_NO_ERROR;
}

static void bind_associative_mirror_pair(int src_fid, int mir_fid,
                                         std::vector<std::string> &new_lines, J &bound_pairs) {
    if (src_fid <= 0 || mir_fid <= 0 || src_fid == mir_fid)
        return;
    ProFeature sf = {}, mf = {};
    if (ProFeatureInit((ProSolid)board, src_fid, &sf) != PRO_TK_NO_ERROR ||
        ProFeatureInit((ProSolid)board, mir_fid, &mf) != PRO_TK_NO_ERROR)
        return;
    std::vector<MirrorDimRec> sdims, mdims;
    ProFeatureDimensionVisit(&sf, collect_mirror_dim_cb, nullptr, &sdims);
    ProFeatureDimensionVisit(&mf, collect_mirror_dim_cb, nullptr, &mdims);
    std::vector<bool> used(sdims.size(), false);
    for (const auto &md : mdims) {
        if (md.symbol.empty() || std::fabs(md.value) < 1e-9)
            continue;
        int match_idx = -1;
        for (size_t i = 0; i < sdims.size(); ++i) {
            if (used[i] || sdims[i].symbol.empty() || sdims[i].symbol == md.symbol)
                continue;
            if (sdims[i].type_int == md.type_int && std::fabs(sdims[i].value - md.value) <= 1e-4) {
                match_idx = (int)i;
                break;
            }
        }
        if (match_idx >= 0) {
            used[match_idx] = true;
            std::string rel_line = md.symbol + " = " + sdims[match_idx].symbol;
            new_lines.push_back(rel_line);
            bound_pairs.push_back({{"source", sdims[match_idx].symbol},
                                   {"mirrored", md.symbol},
                                   {"value", md.value},
                                   {"source_feature_id", src_fid},
                                   {"mirrored_feature_id", mir_fid}});
        }
    }
}

void append_part_relations(const std::vector<std::string> &new_lines,
                           std::vector<std::string> &accepted_lines) {
    accepted_lines.clear();
    if (new_lines.empty())
        return;
    ProModelitem owner = {};
    CK(ProMdlToModelitem(board, &owner));
    ProRelset rel = {};
    ProError e = ProModelitemToRelset(&owner, &rel);
    if (e == PRO_TK_E_NOT_FOUND)
        CK(ProRelsetCreate(&owner, &rel));
    else
        check(e, "GetRelations");

    std::vector<std::wstring> base_lines;
    // ProRelSet.h requires p_line_array to be pre-allocated with ProArrayAlloc
    // and freed with ProWstringproarrayFree (passing nullptr faults inside Creo 10).
    ProWstring *existing = nullptr;
    if (ProArrayAlloc(0, sizeof(ProWstring), 1, (ProArray *)&existing) == PRO_TK_NO_ERROR &&
        existing) {
        ProError ge = ProRelsetRelationsGet(&rel, &existing);
        if (ge == PRO_TK_NO_ERROR && existing) {
            int n_existing = 0;
            if (ProArraySizeGet(existing, &n_existing) == PRO_TK_NO_ERROR) {
                for (int i = 0; i < n_existing; ++i) {
                    if (existing[i])
                        base_lines.emplace_back(existing[i]);
                }
            }
            ProWstringproarrayFree(existing);
        } else if (existing) {
            ProArrayFree((ProArray *)&existing);
        }
    }

    auto try_set_and_regen = [&](const std::vector<std::wstring> &lines) -> ProError {
        std::vector<ProWstring> ptrs;
        ptrs.reserve(lines.size());
        for (const auto &w : lines)
            ptrs.push_back(const_cast<wchar_t *>(w.c_str()));
        ProError se = ProRelsetRelationsSet(&rel, ptrs.data(), (int)ptrs.size());
        if (se != PRO_TK_NO_ERROR)
            return se;
        return ProRelsetRegenerate(&rel);
    };

    // First try all candidate lines in one batch (fast path).
    std::vector<std::wstring> batch = base_lines;
    for (const auto &line : new_lines) {
        std::wstring wline = wide(line);
        if (std::find(batch.begin(), batch.end(), wline) == batch.end())
            batch.push_back(std::move(wline));
    }
    ProError batch_err = try_set_and_regen(batch);
    if (batch_err == PRO_TK_NO_ERROR) {
        accepted_lines = new_lines;
    } else {
        // Fallback: validate each relation line individually so internal/read-only
        // dimensions (e.g. non-drivable extrude/sketch dims) are skipped cleanly.
        log("ASSOC_MIRROR_BATCH_REGEN_ERR=%d fallback=per_line\n", (int)batch_err);
        std::vector<std::wstring> current = base_lines;
        for (const auto &line : new_lines) {
            std::wstring wline = wide(line);
            if (std::find(current.begin(), current.end(), wline) != current.end()) {
                accepted_lines.push_back(line);
                continue;
            }
            current.push_back(wline);
            ProError le = try_set_and_regen(current);
            if (le == PRO_TK_NO_ERROR) {
                accepted_lines.push_back(line);
            } else {
                current.pop_back();
                log("ASSOC_MIRROR_REL_SKIPPED=%s err=%d\n", line.c_str(), (int)le);
            }
        }
        // Restore final accepted relation set.
        if (!current.empty()) {
            CK(try_set_and_regen(current));
        } else {
            ProRelsetRelationsSet(&rel, nullptr, 0);
        }
    }
    J log_lines = J::array();
    for (const auto &s : accepted_lines)
        log_lines.push_back(s);
    log("ASSOC_MIRROR_RELATIONS_ACCEPTED=%s\n", log_lines.dump().c_str());
    CK(ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS));
    mark_sketch_geometry_stale();
}

J generic_mirror(const J &op) {
    J refs = op.value("references", J::array());
    if (refs.empty())
        refs.push_back({{"kind", "part"}});
    bool whole = false;
    int feature_references = 0;
    J kinds = J::array();
    J resolved_refs = J::array();
    std::vector<std::string> replay_extrude_labels;
    auto is_replayable_solid_alias = [&](const std::string &lbl, auto &self_ref) -> bool {
        if (lbl.empty() || !aliases.contains(lbl) || !aliases[lbl].is_object())
            return false;
        const J &entry = aliases[lbl];
        if (entry.contains("extrude_spec") &&
            entry["extrude_spec"].value("mode", "add") != "surface")
            return true;
        if (entry.contains("revolve_spec") &&
            entry["revolve_spec"].value("mode", "add") != "surface")
            return true;
        if (entry.contains("sweep_spec") && entry["sweep_spec"].value("mode", "add") != "surface")
            return true;
        if (entry.contains("axis_pattern_spec") && entry["axis_pattern_spec"].is_object() &&
            entry["axis_pattern_spec"].contains("leader") &&
            entry["axis_pattern_spec"]["leader"].is_string()) {
            return self_ref(entry["axis_pattern_spec"]["leader"].get<std::string>(), self_ref);
        }
        if (entry.contains("linear_pattern_spec") && entry["linear_pattern_spec"].is_object() &&
            entry["linear_pattern_spec"].contains("leader") &&
            entry["linear_pattern_spec"]["leader"].is_string()) {
            return self_ref(entry["linear_pattern_spec"]["leader"].get<std::string>(), self_ref);
        }
        return false;
    };
    for (auto r : refs) {
        std::string kind = r.at("kind");
        if (kind == "part")
            whole = true;
        if (kind == "feature" || kind == "quilt_feature") {
            // Feedback 2026-12-03 S4: PRO_E_MIRROR_REF_ITEMS never accepts a raw
            // PRO_FEATURE (it hangs Creo 10's main thread), so resolve a surface/quilt
            // or curve feature to its owned PRO_QUILT / PRO_CURVE geometry items.
            // FEAT-158 / FEAT-195: for an existing solid extrude, revolve, sweep, or
            // axis_pattern feature (even from an earlier job, across any planar mirror
            // plane), replay the exact 3D-reflected geometry.
            feature_references++;
            std::string feat_label = r.contains("label") && r["label"].is_string()
                                         ? r["label"].get<std::string>()
                                         : std::string();
            ProFeature target = feature(r.contains("label") ? r.at("label") : r.at("id"));
            if (feat_label.empty() && aliases.is_object()) {
                // BUG-342: allow {"kind":"feature","id":N} to find the alias label
                // for exact mirror replay instead of falling back to quilt mirror.
                for (auto it = aliases.begin(); it != aliases.end(); ++it) {
                    const J &entry = it.value();
                    if (!entry.is_object())
                        continue;
                    const int entry_fid =
                        entry.contains("feature_id") && entry["feature_id"].is_number_integer()
                            ? entry["feature_id"].get<int>()
                            : (entry.contains("id") && entry["id"].is_number_integer()
                                   ? entry["id"].get<int>()
                                   : -1);
                    if (entry_fid == (int)target.id) {
                        feat_label = entry.value("label", it.key());
                        break;
                    }
                }
            }
            const bool has_solid_replay_spec =
                is_replayable_solid_alias(feat_label, is_replayable_solid_alias);
            if (has_solid_replay_spec) {
                replay_extrude_labels.push_back(feat_label);
            } else {
                J owned_quilts = J::array();
                ProFeatureGeomitemVisit(&target, PRO_QUILT, collect_geom_ids, nullptr,
                                        &owned_quilts);
                if (!owned_quilts.empty()) {
                    for (const auto &q : owned_quilts)
                        resolved_refs.push_back({{"kind", "quilt"}, {"id", q.at("id")}});
                } else {
                    J owned_curves = J::array();
                    ProFeatureGeomitemVisit(&target, PRO_CURVE, collect_geom_ids, nullptr,
                                            &owned_curves);
                    if (!owned_curves.empty()) {
                        for (const auto &c : owned_curves)
                            resolved_refs.push_back({{"kind", "curve"}, {"id", c.at("id")}});
                    } else {
                        const std::string tail =
                            " Nothing was created or modified: no mirror feature, no geometry copy "
                            "and no revision change";
                        throw std::runtime_error(
                            "mirror could not resolve solid feature '" +
                            r.value("label", std::to_string(target.id)) +
                            "' to a mirrorable quilt, curve, or replayable "
                            "extrude/revolve/sweep/axis_pattern/linear_pattern feature "
                            "(ProMirror.h forbids raw PRO_FEATURE). Mirror the source feature by "
                            "label or mirror the whole part with {kind:'part'}. For a surface_trim "
                            "result label, do not pass its feature label: take kept_quilt_id (or "
                            "result_quilt_id) from the surface_trim receipt and mirror with "
                            "{'kind':'quilt','id':<kept_quilt_id>}." +
                            tail);
                    }
                }
            }
        } else {
            resolved_refs.push_back(r);
        }
        bool known = false;
        for (const auto &seen : kinds)
            if (seen == kind)
                known = true;
        if (!known)
            kinds.push_back(kind);
    }
    if (!replay_extrude_labels.empty()) {
        if (whole || !resolved_refs.empty())
            throw std::runtime_error(
                "Solid extrude mirror replay cannot be mixed with part/quilt/curve mirror "
                "references in one operation; split into separate mirror operations");
        // Read exact 3D mirror plane (P0, M) from Creo so any planar surface or
        // datum plane (principal, offset, angled, or through_points) is supported.
        ProSelection plane_sel = resolve(op["plane"]);
        ProModelitem pmi = {};
        CK(ProSelectionModelitemGet(plane_sel, &pmi));
        ProSelectionFree(&plane_sel);
        ProSurface plane_srf = nullptr;
        CK(ProSurfaceInit((ProSolid)board, pmi.id, &plane_srf));
        ProGeomitemdata *pdata = nullptr;
        CK(ProSurfaceDataGet(plane_srf, &pdata));
        auto pshape = pdata ? pdata->data.p_surface_data : nullptr;
        bool is_planar = pshape && pshape->type == PRO_SRF_PLANE;
        V p0 = {}, m_n = {};
        if (is_planar) {
            p0 = {pshape->srf_shape.plane.origin[0], pshape->srf_shape.plane.origin[1],
                  pshape->srf_shape.plane.origin[2]};
            m_n = normalized({pshape->srf_shape.plane.e3[0], pshape->srf_shape.plane.e3[1],
                              pshape->srf_shape.plane.e3[2]});
        }
        if (pdata)
            ProGeomitemdataFree(&pdata);
        if (!is_planar)
            throw std::runtime_error("Mirror plane must be planar");

        auto reflect_vec = [&](const V &w) -> V { return add(w, scale(m_n, -2.0 * dot(w, m_n))); };
        auto reflect_pt = [&](const V &pt) -> V {
            V d = add(pt, scale(p0, -1.0));
            return add(pt, scale(m_n, -2.0 * dot(d, m_n)));
        };

        const std::string base_label = op.at("label").get<std::string>();
        J created_features = J::array();

        auto mirror_sketch_by_label = [&](const std::string &src_sk_label,
                                          const std::string &ctx_desc) -> std::string {
            if (!aliases.contains(src_sk_label) || !aliases[src_sk_label].is_object() ||
                !aliases[src_sk_label].contains("geometry") ||
                !aliases[src_sk_label].contains("origin") ||
                !aliases[src_sk_label].contains("u_axis") ||
                !aliases[src_sk_label].contains("v_axis") ||
                !aliases[src_sk_label].contains("normal")) {
                throw std::runtime_error("mirror cannot replay " + ctx_desc + ": source sketch '" +
                                         src_sk_label + "' lacks saved frame/geometry metadata");
            }
            const J &sk_meta = aliases.at(src_sk_label);
            V orig = vec(sk_meta.at("origin"));
            V u_ax = normalized(vec(sk_meta.at("u_axis")));
            V v_ax = normalized(vec(sk_meta.at("v_axis")));

            V m_orig = reflect_pt(orig);
            V m_u = normalized(reflect_vec(u_ax));
            // Reflection reverses handedness; negate reflected v_axis and reflect
            // 2D entities across v -> -v so (m_u, m_v, m_n) stays right-handed and
            // m_n = reflect(n_ax) preserves the exact extrude direction.
            V m_v = scale(normalized(reflect_vec(v_ax)), -1.0);
            V m_norm = normalized(cross(m_u, m_v));

            J mir_entities = J::array();
            for (const auto &ent : sk_meta.at("geometry"))
                mir_entities.push_back(reflect_entity_v(ent));

            const std::string mir_sk_label = unique_mirror_label(src_sk_label, "_mir");
            J mir_sk_op = {
                {"op", "sketch"},
                {"label", mir_sk_label},
                {"plane",
                 {{"origin", xyz(m_orig.data())},
                  {"u_axis", xyz(m_u.data())},
                  {"v_axis", xyz(m_v.data())},
                  {"normal", xyz(m_norm.data())}}},
                {"dimensioning", sk_meta.value("last_dimensioning", std::string("auto"))},
                {"entities", std::move(mir_entities)}};
            sketch(mir_sk_op);
            return mir_sk_label;
        };

        auto replay_one = [&](const std::string &src_label, const std::string &target_label,
                              auto &self_ref) -> std::string {
            const J &src_entry = aliases.at(src_label);
            if (src_entry.contains("extrude_spec") || src_entry.contains("revolve_spec")) {
                const bool is_revolve = src_entry.contains("revolve_spec");
                const J &ext_spec = src_entry.at(is_revolve ? "revolve_spec" : "extrude_spec");
                const std::string src_sk_label = ext_spec.at("sketch").get<std::string>();
                const std::string mir_sk_label = mirror_sketch_by_label(
                    src_sk_label, (is_revolve ? "revolve '" : "extrude '") + src_label + "'");

                J mir_ext_op = ext_spec;
                mir_ext_op["label"] = target_label;
                mir_ext_op["sketch"] = mir_sk_label;
                if (is_revolve && mir_ext_op.contains("direction") &&
                    mir_ext_op["direction"].is_string()) {
                    std::string d = mir_ext_op["direction"].get<std::string>();
                    if (d == "positive")
                        mir_ext_op["direction"] = "negative";
                    else if (d == "negative")
                        mir_ext_op["direction"] = "positive";
                }
                if (mir_ext_op.contains("thin") && !mir_ext_op["thin"].is_null() &&
                    mir_ext_op.contains("thin_side") && mir_ext_op["thin_side"].is_string()) {
                    std::string ts = mir_ext_op["thin_side"].get<std::string>();
                    if (ts == "side_one")
                        mir_ext_op["thin_side"] = "side_two";
                    else if (ts == "side_two")
                        mir_ext_op["thin_side"] = "side_one";
                }
                J ext_res = extrude_or_revolve(mir_ext_op, is_revolve);
                created_features.push_back(
                    {{"source_feature", src_label},
                     {"source_op", is_revolve ? "revolve" : "extrude"},
                     {"mirrored_sketch", mir_sk_label},
                     {is_revolve ? "mirrored_revolve" : "mirrored_extrude", target_label},
                     {"feature_id", ext_res.value("feature_id", -1)}});
                return target_label;
            }
            if (src_entry.contains("sweep_spec")) {
                const J &swp_spec = src_entry.at("sweep_spec");
                if (!swp_spec.contains("trajectory") || !swp_spec["trajectory"].is_string()) {
                    throw std::runtime_error(
                        "mirror cannot replay sweep '" + src_label +
                        "': trajectory must be a labeled curve_from_points or sketch feature");
                }
                const std::string src_traj = swp_spec["trajectory"].get<std::string>();
                if (!aliases.contains(src_traj) || !aliases[src_traj].is_object()) {
                    throw std::runtime_error("mirror cannot replay sweep '" + src_label +
                                             "': trajectory '" + src_traj +
                                             "' lacks saved replay metadata");
                }
                std::string mir_traj_label;
                const J &traj_meta = aliases.at(src_traj);
                if (traj_meta.contains("curve_points_spec") &&
                    traj_meta["curve_points_spec"].is_object()) {
                    mir_traj_label = unique_mirror_label(src_traj, "_mir");
                    J mir_pts = J::array();
                    for (const auto &pt : traj_meta["curve_points_spec"].at("points")) {
                        V rp = reflect_pt(vec(pt));
                        mir_pts.push_back(xyz(rp.data()));
                    }
                    J mir_crv_op = {
                        {"op", "curve_from_points"},
                        {"label", mir_traj_label},
                        {"points", std::move(mir_pts)},
                        {"closed", traj_meta["curve_points_spec"].value("closed", false)}};
                    generic_curve_from_points(mir_crv_op);
                } else if (traj_meta.contains("geometry") && traj_meta.contains("origin")) {
                    mir_traj_label =
                        mirror_sketch_by_label(src_traj, "sweep trajectory '" + src_traj + "'");
                } else {
                    throw std::runtime_error("mirror cannot replay sweep '" + src_label +
                                             "': trajectory '" + src_traj +
                                             "' is neither a saved curve_from_points nor sketch");
                }

                J mir_swp = swp_spec;
                mir_swp["label"] = target_label;
                mir_swp["trajectory"] = mir_traj_label;

                V u_ax = {1.0, 0.0, 0.0}, v_ax = {0.0, 1.0, 0.0};
                bool has_frame = false;
                if (swp_spec.contains("profile_frame") && swp_spec["profile_frame"].is_object() &&
                    swp_spec["profile_frame"].contains("u_axis") &&
                    swp_spec["profile_frame"].contains("v_axis")) {
                    u_ax = normalized(vec(swp_spec["profile_frame"]["u_axis"]));
                    v_ax = normalized(vec(swp_spec["profile_frame"]["v_axis"]));
                    has_frame = true;
                } else if (src_entry.contains("sweep_geometry") &&
                           src_entry["sweep_geometry"].is_object() &&
                           src_entry["sweep_geometry"].contains("section_frame") &&
                           src_entry["sweep_geometry"]["section_frame"].is_object() &&
                           src_entry["sweep_geometry"]["section_frame"].contains("u_axis") &&
                           src_entry["sweep_geometry"]["section_frame"].contains("v_axis")) {
                    const J &sf = src_entry["sweep_geometry"]["section_frame"];
                    u_ax = normalized(vec(sf["u_axis"]));
                    v_ax = normalized(vec(sf["v_axis"]));
                    has_frame = true;
                }
                if (has_frame) {
                    V m_u = normalized(reflect_vec(u_ax));
                    V m_v = scale(normalized(reflect_vec(v_ax)), -1.0);
                    mir_swp["profile_frame"] = {{"u_axis", xyz(m_u.data())},
                                                {"v_axis", xyz(m_v.data())}};
                }
                if (swp_spec.contains("profile") && swp_spec["profile"].is_array()) {
                    J mir_prof = J::array();
                    for (const auto &ent : swp_spec["profile"])
                        mir_prof.push_back(reflect_entity_v(ent));
                    mir_swp["profile"] = std::move(mir_prof);
                }
                J swp_res = generic_sweep(mir_swp);
                int fid = aliases.contains(target_label)
                              ? aliases[target_label].value("feature_id", -1)
                              : -1;
                created_features.push_back({{"source_feature", src_label},
                                            {"source_op", "sweep"},
                                            {"mirrored_trajectory", mir_traj_label},
                                            {"mirrored_sweep", target_label},
                                            {"feature_id", fid}});
                return target_label;
            }
            if (src_entry.contains("axis_pattern_spec")) {
                const J &pat_spec = src_entry.at("axis_pattern_spec");
                const std::string src_leader = pat_spec.at("leader").get<std::string>();
                const std::string mir_leader_label = unique_mirror_label(src_leader, "_mir");
                self_ref(src_leader, mir_leader_label, self_ref);

                J mir_pat = pat_spec;
                mir_pat["label"] = target_label;
                mir_pat["leader"] = mir_leader_label;

                // Determine whether the pattern axis maps onto itself under reflection.
                bool flip_angle = true;
                if (src_entry.contains("axis_origin_mm") &&
                    src_entry["axis_origin_mm"].is_array() &&
                    src_entry["axis_origin_mm"].size() == 3 &&
                    src_entry.contains("axis_direction") &&
                    src_entry["axis_direction"].is_array() &&
                    src_entry["axis_direction"].size() == 3) {
                    V ax_o = vec(src_entry["axis_origin_mm"]);
                    V ax_d = normalized(vec(src_entry["axis_direction"]));
                    V ref_o = reflect_pt(ax_o);
                    V ref_d = normalized(reflect_vec(ax_d));
                    double d_dot = dot(ax_d, ref_d);
                    V diff_o = add(ref_o, scale(ax_o, -1.0));
                    V perp = cross(diff_o, ax_d);
                    double perp_len = std::sqrt(dot(perp, perp));
                    if (std::fabs(d_dot) > 0.9999 && perp_len < 1e-3) {
                        // Axis line is invariant under reflection: reuse original axis.
                        // If axis direction itself inverted (d_dot < 0), that cancels the
                        // reflection chirality flip, so angle sign stays unchanged.
                        flip_angle = (d_dot > 0.0);
                    } else {
                        // Create a mirrored datum axis through ref_o and ref_o + 10*ref_d.
                        const std::string pts_lbl = unique_mirror_label(target_label, "_ap");
                        const std::string ax_lbl = unique_mirror_label(target_label, "_ax");
                        V ref_p2 = add(ref_o, scale(ref_d, 10.0));
                        generic_points(
                            {{"op", "datum_points"},
                             {"label", pts_lbl},
                             {"points",
                              J::array(
                                  {{{"name", pts_lbl + "_0"}, {"point", xyz(ref_o.data())}},
                                   {{"name", pts_lbl + "_1"}, {"point", xyz(ref_p2.data())}}})}});
                        ProElement ax_root = node(nullptr, PRO_E_FEATURE_TREE);
                        integer(ax_root, PRO_E_FEATURE_TYPE, PRO_FEAT_DATUM_AXIS);
                        text(ax_root, PRO_E_STD_FEATURE_NAME, wide(ax_lbl).c_str());
                        ProElement ax_cs = node(ax_root, PRO_E_DTMAXIS_CONSTRAINTS);
                        for (const std::string &pt_name : {pts_lbl + "_0", pts_lbl + "_1"}) {
                            ProElement ax_c = node(ax_cs, PRO_E_DTMAXIS_CONSTRAINT);
                            integer(ax_c, PRO_E_DTMAXIS_CONSTR_TYPE, PRO_DTMAXIS_CONSTR_TYPE_THRU);
                            ProSelection ps =
                                resolve({{"kind", "datum_point"}, {"label", pt_name}});
                            ref(ax_c, PRO_E_DTMAXIS_CONSTR_REF, ps);
                            ProSelectionFree(&ps);
                        }
                        ProFeature ax_feat = create(ax_root);
                        ProElementFree(&ax_root);
                        remember({{"op", "datum_axis"}, {"label", ax_lbl}}, ax_feat);
                        mir_pat["axis"] = {{"kind", "datum_axis_feature"}, {"label", ax_lbl}};
                        flip_angle = true;
                    }
                }
                const bool is_full = mir_pat.value("full_circle", false);
                if (!is_full && flip_angle) {
                    if (mir_pat.contains("angle") && mir_pat["angle"].is_number())
                        mir_pat["angle"] = -mir_pat["angle"].get<double>();
                    if (mir_pat.contains("total_angle_deg") &&
                        mir_pat["total_angle_deg"].is_number())
                        mir_pat["total_angle_deg"] = -mir_pat["total_angle_deg"].get<double>();
                }
                generic_axis_pattern(mir_pat);
                int fid = aliases.contains(target_label)
                              ? aliases[target_label].value("feature_id", -1)
                              : -1;
                created_features.push_back({{"source_feature", src_label},
                                            {"source_op", "axis_pattern"},
                                            {"mirrored_leader", mir_leader_label},
                                            {"mirrored_pattern", target_label},
                                            {"feature_id", fid}});
                return target_label;
            }
            if (src_entry.contains("linear_pattern_spec")) {
                const J &pat_spec = src_entry.at("linear_pattern_spec");
                const std::string src_leader = pat_spec.at("leader").get<std::string>();
                const std::string mir_leader_label = unique_mirror_label(src_leader, "_mir");
                self_ref(src_leader, mir_leader_label, self_ref);

                J mir_pat = pat_spec;
                mir_pat["label"] = target_label;
                mir_pat["leader"] = mir_leader_label;
                if (pat_spec.contains("direction") && pat_spec["direction"].is_array() &&
                    pat_spec["direction"].size() == 3) {
                    V d1 = normalized(reflect_vec(vec(pat_spec["direction"])));
                    mir_pat["direction"] = xyz(d1.data());
                }
                if (pat_spec.contains("direction2") && pat_spec["direction2"].is_array() &&
                    pat_spec["direction2"].size() == 3) {
                    V d2 = normalized(reflect_vec(vec(pat_spec["direction2"])));
                    mir_pat["direction2"] = xyz(d2.data());
                }
                generic_linear_pattern(mir_pat);
                int fid = aliases.contains(target_label)
                              ? aliases[target_label].value("feature_id", -1)
                              : -1;
                created_features.push_back({{"source_feature", src_label},
                                            {"source_op", "linear_pattern"},
                                            {"mirrored_leader", mir_leader_label},
                                            {"mirrored_pattern", target_label},
                                            {"feature_id", fid}});
                return target_label;
            }
            throw std::runtime_error("mirror cannot replay feature '" + src_label + "'");
        };

        for (size_t idx = 0; idx < replay_extrude_labels.size(); ++idx) {
            const std::string &src_label = replay_extrude_labels[idx];
            const std::string target_label =
                replay_extrude_labels.size() == 1
                    ? base_label
                    : unique_mirror_label(base_label, "_" + std::to_string(idx + 1));
            replay_one(src_label, target_label, replay_one);
        }
        // FEAT-200: Build a structured expansion_map so callers can reconstruct
        // IR/feature-tree mappings from the expanded equivalent features.
        J expansion_map = J::array();
        for (const auto &entry : created_features) {
            J exp_feats = J::array();
            auto push_feat = [&](const std::string &role, const std::string &lbl) {
                if (lbl.empty())
                    return;
                int fid = aliases.contains(lbl) && aliases[lbl].is_object()
                              ? aliases[lbl].value("feature_id", -1)
                              : -1;
                exp_feats.push_back({{"role", role}, {"label", lbl}, {"feature_id", fid}});
            };
            if (entry.contains("mirrored_sketch") && entry["mirrored_sketch"].is_string())
                push_feat("sketch", entry["mirrored_sketch"].get<std::string>());
            if (entry.contains("mirrored_trajectory") && entry["mirrored_trajectory"].is_string())
                push_feat("trajectory", entry["mirrored_trajectory"].get<std::string>());
            if (entry.contains("mirrored_extrude") && entry["mirrored_extrude"].is_string())
                push_feat("extrude", entry["mirrored_extrude"].get<std::string>());
            if (entry.contains("mirrored_revolve") && entry["mirrored_revolve"].is_string())
                push_feat("revolve", entry["mirrored_revolve"].get<std::string>());
            if (entry.contains("mirrored_sweep") && entry["mirrored_sweep"].is_string())
                push_feat("sweep", entry["mirrored_sweep"].get<std::string>());
            if (entry.contains("mirrored_leader") && entry["mirrored_leader"].is_string())
                push_feat("pattern_leader", entry["mirrored_leader"].get<std::string>());
            if (entry.contains("mirrored_pattern") && entry["mirrored_pattern"].is_string()) {
                const char *pat_role = entry.value("source_op", "") == "linear_pattern"
                                           ? "linear_pattern"
                                           : "axis_pattern";
                push_feat(pat_role, entry["mirrored_pattern"].get<std::string>());
            }
            expansion_map.push_back({{"kind", "mirror_expansion"},
                                     {"mirror_label", base_label},
                                     {"source_feature", entry.value("source_feature", "")},
                                     {"source_op", entry.value("source_op", "")},
                                     {"expanded_features", std::move(exp_feats)}});
        }
        const bool want_associative = op.value("associative", false);
        std::vector<std::string> assoc_relation_lines;
        J assoc_bound_pairs = J::array();
        if (want_associative) {
            for (const auto &entry : created_features) {
                const std::string src_lbl = entry.value("source_feature", "");
                int src_fid = aliases.contains(src_lbl) && aliases[src_lbl].is_object()
                                  ? aliases[src_lbl].value("feature_id", -1)
                                  : -1;
                int mir_fid = entry.value("feature_id", -1);
                bind_associative_mirror_pair(src_fid, mir_fid, assoc_relation_lines,
                                             assoc_bound_pairs);
                // Also bind sketch dimensions if source & mirrored sketches exist
                const std::string mir_sk = entry.value("mirrored_sketch", "");
                std::string src_sk;
                if (!mir_sk.empty() && aliases.contains(src_lbl) && aliases[src_lbl].is_object()) {
                    for (const char *spec_key : {"extrude_spec", "revolve_spec", "source_op"}) {
                        if (aliases[src_lbl].contains(spec_key) &&
                            aliases[src_lbl][spec_key].is_object() &&
                            aliases[src_lbl][spec_key].contains("sketch") &&
                            aliases[src_lbl][spec_key]["sketch"].is_string()) {
                            src_sk = aliases[src_lbl][spec_key]["sketch"].get<std::string>();
                            break;
                        }
                    }
                }
                if (!src_sk.empty()) {
                    int src_sk_fid = aliases.contains(src_sk) && aliases[src_sk].is_object()
                                         ? aliases[src_sk].value("feature_id", -1)
                                         : -1;
                    int mir_sk_fid = aliases.contains(mir_sk) && aliases[mir_sk].is_object()
                                         ? aliases[mir_sk].value("feature_id", -1)
                                         : -1;
                    bind_associative_mirror_pair(src_sk_fid, mir_sk_fid, assoc_relation_lines,
                                                 assoc_bound_pairs);
                }
            }
            if (!assoc_relation_lines.empty()) {
                std::vector<std::string> accepted_lines;
                append_part_relations(assoc_relation_lines, accepted_lines);
                assoc_relation_lines = std::move(accepted_lines);
            }
        }
        J mirror_out = {{"implementation", "solid_extrude_mirror_replay"},
                        {"feature_level_mirror", false},
                        {"mirror_expanded", true},
                        {"associative", want_associative},
                        {"reference_count", (int)refs.size()},
                        {"feature_reference_count", feature_references},
                        {"mirrored_features", std::move(created_features)},
                        {"expansion_map", std::move(expansion_map)},
                        {"mirror_plane_origin_mm", xyz(p0.data())},
                        {"mirror_plane_normal", xyz(m_n.data())},
                        {"reference_kinds", kinds}};
        if (want_associative) {
            mirror_out["bound_relations"] = assoc_relation_lines;
            mirror_out["bound_dimension_pairs"] = std::move(assoc_bound_pairs);
        }
        return mirror_out;
    }
    if (whole && resolved_refs.size() != 1)
        throw std::runtime_error("Whole-part mirror cannot be mixed with geometry selections");
    ProElement root = node(nullptr, PRO_E_FEATURE_TREE);
    integer(root, PRO_E_FEATURE_TYPE, whole ? PRO_FEAT_GEN_MERGE : PRO_FEAT_SRF_MDL);
    integer(root, PRO_E_SRF_TRANS_TYPE,
            whole ? PRO_SURF_TRANS_TYPE_PART_MIRROR : PRO_SURF_TRANS_TYPE_MIRROR);
    text(root, PRO_E_STD_FEATURE_NAME, wide(op["label"]).c_str());
    set_refs(node(root, PRO_E_MIRROR_REF_ITEMS), resolved_refs);
    ProSelection plane = resolve(op["plane"]);
    ref(root, PRO_E_MIRROR_REF_PLANE, plane);
    ProSelectionFree(&plane);
    integer(root, PRO_E_COPY_NO_COPY,
            op.value("keep_original", true) ? PRO_MIRROR_KEEP_ORIGINAL : PRO_MIRROR_HIDE_ORIGINAL);
    ProFeature f = create(root);
    ProElementFree(&root);
    remember(op, f);
    // DEV-077/R02: publish which native path produced this feature. A feature
    // label is a PRO_FEATURE mirror item, not a geometry selection that Python
    // pretends to expand.
    return J{{"implementation", whole ? "part_mirror" : "reference_mirror"},
             {"reference_kinds", kinds},
             {"feature_reference_count", feature_references}};
}
// FEAT-051: read the created draft's own element tree. Only what the tree
// contains is reported; unreadable fields stay null with their raw query
// codes. No global taper conclusion is drawn here: the pull vector is the
// reference geometry's own direction and the flip is read as stored, so a
// multi-surface draft never pretends to have one 内收/外扩 answer.
static J draft_reference_json(ProElement element, ProError code) {
    J entry = {{"type", nullptr}, {"id", nullptr}, {"query_code", (int)code}};
    if (code != PRO_TK_NO_ERROR || !element)
        return entry;
    ProReference reference = nullptr;
    ProError local = ProElementReferenceGet(element, nullptr, &reference);
    entry["query_code"] = (int)local;
    if (local != PRO_TK_NO_ERROR || !reference)
        return entry;
    ProType type = PRO_TYPE_UNUSED;
    int id = 0;
    ProError type_code = ProReferenceTypeGet(reference, &type);
    ProError id_code = ProReferenceIdGet(reference, &id);
    entry["query_code"] = (int)(type_code ? type_code : id_code);
    if (!type_code && !id_code) {
        entry["type"] = (int)type;
        entry["id"] = id;
        entry["query_code"] = (int)PRO_TK_NO_ERROR;
    }
    return entry;
}
static J draft_pull_vector_json(ProElement element, ProError code) {
    J block = {
        {"frame", "model"}, {"vector", nullptr}, {"source", "unknown"}, {"query_code", nullptr}};
    if (code != PRO_TK_NO_ERROR || !element) {
        if (code != PRO_TK_NO_ERROR)
            block["query_code"] = (int)code;
        return block;
    }
    ProReference reference = nullptr;
    ProError local = ProElementReferenceGet(element, nullptr, &reference);
    if (local != PRO_TK_NO_ERROR || !reference) {
        block["query_code"] = (int)local;
        return block;
    }
    ProSelection selection = nullptr;
    local = ProReferenceToSelection(reference, &selection);
    if (local != PRO_TK_NO_ERROR || !selection) {
        block["query_code"] = (int)local;
        return block;
    }
    ProModelitem item = {};
    local = ProSelectionModelitemGet(selection, &item);
    ProSelectionFree(&selection);
    block["query_code"] = (int)local;
    if (local != PRO_TK_NO_ERROR)
        return block;
    if (item.type == PRO_SURFACE) {
        ProSurface surface;
        local = ProSurfaceInit((ProSolid)board, item.id, &surface);
        if (local != PRO_TK_NO_ERROR) {
            block["query_code"] = (int)local;
            return block;
        }
        ProGeomitemdata *data = nullptr;
        local = ProSurfaceDataGet(surface, &data);
        block["query_code"] = (int)local;
        if (local == PRO_TK_NO_ERROR && data && data->data.p_surface_data &&
            data->data.p_surface_data->type == PRO_SRF_PLANE) {
            block["source"] = "plane_normal";
            block["vector"] = xyz(data->data.p_surface_data->srf_shape.plane.e3);
        }
        if (data)
            ProGeomitemdataFree(&data);
        return block;
    }
    if (item.type == PRO_AXIS) {
        AxisGeometry geometry = inspect_axis_geometry((ProGeomitem *)&item);
        block["query_code"] = (int)geometry.data_code;
        if (geometry.known) {
            block["source"] = "axis_direction";
            block["vector"] = xyz(geometry.direction.data());
        }
    }
    return block;
}
// BUG-102: the direction side is a signed Toolkit enum. Both valid values are
// nonzero, so only AGAINST means the reference direction was reversed.
static J draft_geometry_json(ProFeature &f, bool requested_flip) {
    J block = {{"source", "unknown"},
               {"query_code", nullptr},
               {"neutral_plane", nullptr},
               {"pull_direction", nullptr},
               {"flip", nullptr},
               {"angle_deg", nullptr},
               {"pull_vector", nullptr},
               {"applied_pull_vector", nullptr},
               {"requested_flip", requested_flip},
               {"effective_flip", nullptr},
               {"direction_flip_code", nullptr}};
    ProElement tree = nullptr;
    ProError code = ProFeatureElemtreeExtract(&f, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &tree);
    block["query_code"] = (int)code;
    if (code != PRO_TK_NO_ERROR)
        return block;
    block["source"] = "feature_tree";
    ProError path_code = PRO_TK_NO_ERROR;
    ProElement neutral =
        get_optional(tree, {PRO_E_DRAFT_SIDE_1, PRO_E_DRAFT_NEUTRAL_PLANE_1}, &path_code);
    block["neutral_plane"] = draft_reference_json(neutral, path_code);
    ProElement pull =
        get_optional(tree, {PRO_E_DIRECTION_COMPOUND, PRO_E_DIRECTION_REFERENCE}, &path_code);
    block["pull_direction"] = draft_reference_json(pull, path_code);
    block["pull_vector"] = draft_pull_vector_json(pull, path_code);
    ProElement flip =
        get_optional(tree, {PRO_E_DIRECTION_COMPOUND, PRO_E_DIRECTION_FLIP}, &path_code);
    if (path_code == PRO_TK_NO_ERROR && flip) {
        int value = 0;
        if (!ProElementIntegerGet(flip, nullptr, &value)) {
            block["direction_flip_code"] = value;
            if (value == PRO_DIRECTION_FLIP_ALONG || value == PRO_DIRECTION_FLIP_AGAINST) {
                const bool reversed = value == PRO_DIRECTION_FLIP_AGAINST;
                block["flip"] = reversed;
                block["effective_flip"] = reversed;
                const J &reference_vector = block["pull_vector"];
                // A datum axis's line endpoints do not establish Creo's signed pull direction.
                if (reference_vector["source"] == "plane_normal") {
                    const J &vector = reference_vector["vector"];
                    const double sign = reversed ? -1.0 : 1.0;
                    block["applied_pull_vector"] = {sign * vector[0].get<double>(),
                                                    sign * vector[1].get<double>(),
                                                    sign * vector[2].get<double>()};
                }
            }
        }
    }
    ProElement angle = get_optional(tree, {PRO_E_DRAFT_SIDE_1, PRO_E_DRAFT_ANGLE_1}, &path_code);
    if (path_code == PRO_TK_NO_ERROR && angle) {
        double value = 0;
        if (!ProElementDoubleGet(angle, nullptr, &value))
            block["angle_deg"] = value;
    }
    ProFeatureElemtreeFree(&f, tree);
    return block;
}
static J draft_reference_application(ProFeature &f, int requested) {
    ProElement tree = nullptr;
    ProError code = ProFeatureElemtreeExtract(&f, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &tree);
    if (code != PRO_TK_NO_ERROR)
        return reference_application_block(requested, nullptr, "unknown", code);
    J applied = nullptr;
    const char *source = "unknown";
    ProElement appl = get_optional(tree, {PRO_E_STD_SURF_COLLECTION_APPL}, &code);
    if (code == PRO_TK_NO_ERROR && appl) {
        ProCollection collection = nullptr;
        code = ProElementCollectionGet(appl, nullptr, &collection);
        if (code == PRO_TK_NO_ERROR && collection) {
            ProSrfcollinstr *instructions = nullptr;
            code = ProSrfcollectionInstructionsGet(collection, &instructions);
            if (code == PRO_TK_NO_ERROR && instructions) {
                int count = 0;
                ProError size_code = ProArraySizeGet((ProArray)instructions, &count);
                if (size_code == PRO_TK_NO_ERROR && !(count == 0 && requested > 0)) {
                    applied = count;
                    source = "feature_tree";
                } else if (size_code != PRO_TK_NO_ERROR)
                    code = size_code;
                ProSrfcollinstrArrayFree(instructions);
            }
            ProCollectionFree(&collection);
        }
    }
    ProFeatureElemtreeFree(&f, tree);
    return reference_application_block(requested, applied, source, code);
}
J generic_draft(const J &op) {
    ProElement root = node(nullptr, PRO_E_FEATURE_TREE);
    integer(root, PRO_E_FEATURE_TYPE, PRO_FEAT_DRAFT);
    text(root, PRO_E_STD_FEATURE_NAME, wide(op["label"]).c_str());
    integer(root, PRO_E_DRAFT_TWEAK_OR_INTERSEC, PRO_DRAFT_UI_INTERSECT);
    integer(root, PRO_E_DRAFT_EXTEND, PRO_DRAFT_UI_NO_EXTEND);
    integer(root, PRO_E_DRAFT_SPLIT, PRO_DRAFT_UI_SPLIT_NONE);
    integer(root, PRO_E_DRAFT_CONSTANT_OR_VARIABLE, PRO_DRAFT_UI_CONSTANT);
    integer(root, PRO_E_DRAFT_INCLUDE_TANGENT,
            op.value("include_tangent", false) ? PRO_DRAFT_UI_INC_TANG : PRO_DRAFT_UI_NOT_INC_TANG);
    try {
        surface_collection(node(root, PRO_E_STD_SURF_COLLECTION_APPL), op["surfaces"]);
    } catch (const std::exception &error) {
        J surfaces = op["surfaces"];
        throw std::runtime_error(std::string("failed_reference field=surfaces value=") +
                                 surfaces.dump() + " detail=" + error.what());
    }
    ProElement direction = node(root, PRO_E_DIRECTION_COMPOUND);
    // pull_direction is documented as defaulting to the neutral plane; an
    // explicit null keeps that default instead of resolving a null reference.
    const bool explicit_pull = op.contains("pull_direction") && !op["pull_direction"].is_null();
    const J &pull_reference = explicit_pull ? op["pull_direction"] : op["neutral_plane"];
    ProSelection pull =
        resolve_field(pull_reference, explicit_pull ? "pull_direction" : "neutral_plane_for_pull");
    ref(direction, PRO_E_DIRECTION_REFERENCE, pull);
    ProSelectionFree(&pull);
    integer(direction, PRO_E_DIRECTION_FLIP,
            op.value("flip", false) ? PRO_DIRECTION_FLIP_AGAINST : PRO_DIRECTION_FLIP_ALONG);
    ProElement side = node(root, PRO_E_DRAFT_SIDE_1);
    integer(side, PRO_E_DRAFT_NEUTRAL_OBJECT_TYPE_1, PRO_DRAFT_UI_PLANE);
    ProSelection neutral = resolve_field(op["neutral_plane"], "neutral_plane");
    ref(side, PRO_E_DRAFT_NEUTRAL_PLANE_1, neutral);
    ProSelectionFree(&neutral);
    integer(side, PRO_E_DRAFT_DEPENDENT_1, PRO_DRAFT_UI_INDEPENDENT);
    real(side, PRO_E_DRAFT_ANGLE_1, op["angle"]);
    ProFeature f = {};
    try {
        f = create(root);
    } catch (...) {
        // BUG-102: a bare ProFeatureWithoptionsCreate=-1 gives the caller
        // nothing to act on. Publish the request beside the kernel's own
        // element diagnostics and let the caller see which case it is; the
        // original Toolkit error is rethrown unchanged.
        J failure = J::object();
        failure["api"] = "ProFeatureWithoptionsCreate";
        failure["requested_flip"] = op.value("flip", false);
        failure["angle_deg"] = op["angle"];
        failure["surface_count"] = (int)op["surfaces"].size();
        J sample = J::array();
        for (const auto &entry : feature_error_entries)
            sample.push_back(
                {{"element", entry.element}, {"type", entry.type}, {"error", entry.error}});
        failure["element_errors"] = {{"total", feature_error_total},
                                     {"truncated", feature_error_total > (int)sample.size()},
                                     {"sample", sample}};
        failure["classification"] = sample.empty() ? "no_element_evidence" : "kernel_element_error";
        failure["note"] =
            sample.empty()
                ? "The kernel returned no element diagnostics. On a face bounded by rounds or "
                  "chamfers this usually means the requested angle cannot be built there; try a "
                  "smaller angle, remove the adjacent round/chamfer first, or re-read the surface "
                  "ids with creo_inspect_model before retrying."
                : "The kernel rejected the listed element(s); re-read the neutral/pull references "
                  "and the surface ids with creo_inspect_model before retrying.";
        stage_operation_result({{"draft_failure", failure}});
        ProElementFree(&root);
        throw;
    }
    ProElementFree(&root);
    remember(op, f);
    // FEAT-051: report the tree-proven reference application and the actual
    // draft parameters/direction evidence beside the unchanged request.
    J details = J::object();
    details["draft_geometry"] = draft_geometry_json(f, op.value("flip", false));
    details["reference_application"] = draft_reference_application(f, (int)op["surfaces"].size());
    return details;
}
// FEAT-242: order one-by-one chain curve refs starting from the segment that
// touches `pin` and walking the chain connectivity. ProFeatureGeomitemVisit
// returns kernel item order (independent of sketch entities order), which is
// why editing entity order alone never changed Creo's sweep start end.
static J order_curve_refs_from_point(const J &refs, const V &pin) {
    struct Seg {
        J ref;
        V a;
        V b;
        bool ok = false;
    };
    std::vector<Seg> segs;
    auto d3 = [](const V &x, const V &y) {
        const double dx = x[0] - y[0], dy = x[1] - y[1], dz = x[2] - y[2];
        return std::sqrt(dx * dx + dy * dy + dz * dz);
    };
    for (const auto &r : refs) {
        Seg s;
        s.ref = r;
        if (r.is_object() && r.value("kind", "") == "curve" && r.contains("id")) {
            ProCurve crv = nullptr;
            if (ProCurveInit((ProSolid)board, r["id"].get<int>(), &crv) == PRO_TK_NO_ERROR && crv) {
                Pro3dPnt p0 = {0, 0, 0}, p1 = {0, 0, 0};
                if (ProCurveXyzdataEval(crv, 0.0, p0, nullptr, nullptr) == PRO_TK_NO_ERROR &&
                    ProCurveXyzdataEval(crv, 1.0, p1, nullptr, nullptr) == PRO_TK_NO_ERROR) {
                    s.a = {p0[0], p0[1], p0[2]};
                    s.b = {p1[0], p1[1], p1[2]};
                    s.ok = d3(s.a, s.b) > 1e-6;
                }
            }
        }
        segs.push_back(s);
    }
    J ordered = J::array();
    std::vector<bool> used(segs.size(), false);
    V cur = pin;
    for (size_t step = 0; step < segs.size(); step++) {
        int best = -1;
        double best_d = 0.0;
        bool best_from_a = true;
        for (size_t i = 0; i < segs.size(); i++) {
            if (used[i] || !segs[i].ok)
                continue;
            const double da = d3(segs[i].a, cur);
            const double db = d3(segs[i].b, cur);
            const double dd = std::min(da, db);
            if (best < 0 || dd < best_d) {
                best = (int)i;
                best_d = dd;
                best_from_a = (da <= db);
            }
        }
        if (best < 0)
            break;
        used[best] = true;
        ordered.push_back(segs[best].ref);
        cur = best_from_a ? segs[best].b : segs[best].a;
    }
    for (size_t i = 0; i < segs.size(); i++)
        if (!used[i])
            ordered.push_back(segs[i].ref);
    return ordered;
}

J generic_sweep(const J &op) {
    std::string mode = op.value("mode", "add");
    ProElement root = node(nullptr, PRO_E_FEATURE_TREE);
    integer(root, PRO_E_FEATURE_TYPE,
            mode == "surface" ? PRO_FEAT_DATUM_SURF
            : mode == "cut"   ? PRO_FEAT_CUT
                              : PRO_FEAT_PROTRUSION);
    integer(root, PRO_E_FEATURE_FORM, PRO_SWEEP);
    integer(root, PRO_E_SWEEP_TYPE, PRO_SWEEP_TYPE_MULTI_TRAJ);
    text(root, PRO_E_STD_FEATURE_NAME, wide(op["label"]).c_str());
    integer(root, PRO_E_EXT_SURF_CUT_SOLID_TYPE,
            mode == "surface" ? PRO_SWEEP_FEAT_TYPE_SURFACE : PRO_SWEEP_FEAT_TYPE_SOLID);
    integer(root, PRO_E_REMOVE_MATERIAL,
            mode == "cut" ? PRO_SWEEP_MATERIAL_REMOVE : PRO_SWEEP_MATERIAL_ADD);
    integer(root, PRO_E_FEAT_FORM_IS_THIN,
            op.contains("thin") ? PRO_SWEEP_FEAT_FORM_THIN : PRO_SWEEP_FEAT_FORM_NO_THIN);
    if (op.contains("thin")) {
        real(root, PRO_E_THICKNESS, op["thin"]);
        integer(root, PRO_E_STD_MATRLSIDE, PRO_SWEEP_MATERIAL_BOTH_SIDES);
    } else if (mode == "cut")
        integer(root, PRO_E_STD_MATRLSIDE, PRO_SWEEP_MATERIAL_SIDE_ONE);
    ProElement frame = node(root, PRO_E_SWEEP_FRAME_COMP),
               trajectory = node(node(frame, PRO_E_FRM_OPT_TRAJ), PRO_E_OPT_TRAJ);
    integer(trajectory, PRO_E_STD_SEC_METHOD, PRO_SEC_SELECT);
    const J traj_curve_refs = sketch_curve_refs(op["trajectory"]);
    V traj_start_pt = {0, 0, 0}, traj_end_pt = {0, 0, 0};
    const bool has_traj_ends =
        trajectory_chain_endpoints(op["trajectory"], traj_curve_refs, traj_start_pt, traj_end_pt);
    std::string effective_traj_start = op.value("trajectory_start", std::string());
    if (effective_traj_start.empty() && op.value("flip_trajectory", false))
        effective_traj_start = "end";
    V pinned_start_pt = {0, 0, 0};
    J curve_refs_ordered = traj_curve_refs;
    if (!effective_traj_start.empty()) {
        if (effective_traj_start != "start" && effective_traj_start != "end")
            throw std::runtime_error("sweep trajectory_start must be 'start' or 'end'");
        if (!has_traj_ends)
            throw std::runtime_error(
                "sweep trajectory_start requires an identifiable trajectory chain with endpoints");
        pinned_start_pt = effective_traj_start == "end" ? traj_end_pt : traj_start_pt;
        for (double &c : pinned_start_pt)
            if (std::fabs(c) < 1e-12)
                c = 0.0;
        curve_refs_ordered = order_curve_refs_from_point(traj_curve_refs, pinned_start_pt);
    }
    ProElement traj_select =
        node(node(trajectory, PRO_E_STD_SEC_SELECT), PRO_E_STD_CURVE_COLLECTION_APPL);
    curve_collection(traj_select, curve_refs_ordered);
    ProElement setup = node(frame, PRO_E_FRAME_SETUP);
    const bool has_pivot = op.contains("pivot_direction") && !op["pivot_direction"].is_null();
    const bool has_const_normal =
        op.contains("constant_normal_direction") && !op["constant_normal_direction"].is_null();
    if (has_pivot && has_const_normal)
        throw std::runtime_error(
            "Provide either pivot_direction or constant_normal_direction for sweep, not both");
    if (has_pivot) {
        ProSelection pivot_sel = resolve(op["pivot_direction"]);
        integer(setup, PRO_E_FRM_NORMAL, PRO_FRAME_PIVOT_DIR);
        ProElement pivot_dir = node(node(setup, PRO_E_FRM_PIVOT_DIR), PRO_E_DIRECTION_COMPOUND);
        ref(pivot_dir, PRO_E_DIRECTION_REFERENCE, pivot_sel);
        ProSelectionFree(&pivot_sel);
        integer(pivot_dir, PRO_E_DIRECTION_FLIP, PRO_DIRECTION_FLIP_ALONG);
        integer(setup, PRO_E_FRM_ORIENT, PRO_FRAME_CONSTANT);
    } else if (has_const_normal) {
        // FEAT-190: Constant Normal Direction (PRO_FRAME_CONST_Z_DIR) keeps the
        // sweep section plane normal parallel to the reference direction (e.g.
        // section stays parallel to FRONT/XY along a 3D helix).
        ProSelection cn_sel = resolve(op["constant_normal_direction"]);
        integer(setup, PRO_E_FRM_NORMAL, PRO_FRAME_CONST_Z_DIR);
        ProElement cn_dir = node(node(setup, PRO_E_FRM_CONST_Z), PRO_E_DIRECTION_COMPOUND);
        ref(cn_dir, PRO_E_DIRECTION_REFERENCE, cn_sel);
        ProSelectionFree(&cn_sel);
        integer(cn_dir, PRO_E_DIRECTION_FLIP, PRO_DIRECTION_FLIP_ALONG);
        integer(setup, PRO_E_FRM_ORIENT, PRO_FRAME_MIN);
        integer(setup, PRO_E_FRM_USER_X, PRO_FRAME_DEFAULT_START_X);
    } else {
        integer(setup, PRO_E_FRM_NORMAL, PRO_FRAME_NORM_ORIGIN);
        integer(setup, PRO_E_FRM_ORIENT, PRO_FRAME_MIN);
        integer(setup, PRO_E_FRM_USER_X, PRO_FRAME_DEFAULT_START_X);
    }
    ProElement profile = node(root, PRO_E_SWEEP_PROF_COMP);
    integer(profile, PRO_E_SWP_SEC_TYPE, PRO_SWEEP_CONST_SECTION);
    integer(node(profile, PRO_E_SWEEP_SECTION), PRO_E_STD_SEC_METHOD, PRO_SEC_SKETCH);
    if (mode == "surface")
        integer(node(root, PRO_E_SWP_ATTR), PRO_E_END_SRF_ATTR,
                op.value("capped", false) ? PRO_SWEEP_END_SRF_CAPPED : PRO_SWEEP_END_SRF_OPEN);
    else
        body_options(root, op);
    ProFeature f = create(root, PRO_FEAT_CR_INCOMPLETE_FEAT);
    ProElementFree(&root);
    CK(ProFeatureElemtreeExtract(&f, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &root));
    // Creo initializes thin material side while creating an incomplete sweep.
    // Reapply the requested symmetric side when completing its profile.
    if (op.contains("thin")) {
        ProElement side = get(root, {PRO_E_STD_MATRLSIDE});
        int current = 0;
        CK(ProElementIntegerGet(side, nullptr, &current));
        log("SWEEP_THIN_INITIAL_SIDE=%d\n", current);
        CK(ProElementIntegerSet(side, PRO_SWEEP_MATERIAL_BOTH_SIDES));
        CK(ProElementDoubleSet(get(root, {PRO_E_THICKNESS}), op["thin"]));
    }
    J path = J::array({PRO_E_SWEEP_PROF_COMP, PRO_E_SWEEP_SECTION, PRO_E_SKETCHER});
    ProElement sk = get_path(root, path);
    ProSection section;
    CK(ProElementSpecialvalueGet(sk, nullptr, (ProAppData *)&section));
    auto compute_trajectory_reversed = [&](const V &orig) -> J {
        if (!has_traj_ends)
            return nullptr;
        auto dist3 = [](const V &a, const V &b) -> double {
            double dx = a[0] - b[0], dy = a[1] - b[1], dz = a[2] - b[2];
            return std::sqrt(dx * dx + dy * dy + dz * dz);
        };
        const double d_start = dist3(orig, traj_start_pt);
        const double d_end = dist3(orig, traj_end_pt);
        if (d_end <= 0.1 && d_end + 1e-3 < d_start)
            return true;
        if (d_start <= 0.1 && d_start <= d_end + 1e-3)
            return false;
        return nullptr;
    };
    J effective_op = op;
    J profile_frame_alignment = nullptr;
    if (op.contains("profile_frame") && op["profile_frame"].is_object() &&
        op["profile_frame"].contains("u_axis") && op["profile_frame"].contains("v_axis")) {
        ProMatrix init_loc;
        if (ProSectionLocationGet(section, init_loc) == PRO_TK_NO_ERROR) {
            V sloc_orig = {init_loc[3][0], init_loc[3][1], init_loc[3][2]};
            V sloc_u = normalized({init_loc[0][0], init_loc[0][1], init_loc[0][2]});
            V sloc_v = normalized({init_loc[1][0], init_loc[1][1], init_loc[1][2]});
            V sloc_n = normalized({init_loc[2][0], init_loc[2][1], init_loc[2][2]});
            V des_u = normalized(vec(op["profile_frame"]["u_axis"]));
            V des_v = normalized(vec(op["profile_frame"]["v_axis"]));
            double a = dot(des_u, sloc_u);
            double b = dot(des_v, sloc_u);
            double c = dot(des_u, sloc_v);
            double d = dot(des_v, sloc_v);
            double det = a * d - b * c;
            if (std::fabs(det) > 0.95 && op.contains("profile") && op["profile"].is_array()) {
                J xformed = J::array();
                for (const auto &ent : op["profile"])
                    xformed.push_back(transform_entity_2d(ent, a, b, c, d));
                effective_op["profile"] = std::move(xformed);
                profile_frame_alignment = {
                    {"applied", true},
                    {"requested_u_axis", xyz(des_u.data())},
                    {"requested_v_axis", xyz(des_v.data())},
                    {"creo_u_axis", xyz(sloc_u.data())},
                    {"creo_v_axis", xyz(sloc_v.data())},
                    {"det", det},
                };
            } else {
                // BUG-337: Never silently ignore an explicit profile_frame that does not lie in
                // Creo's runtime section plane (e.g. when Creo starts sweeping from the opposite
                // end of the trajectory chain). Stage the actual section_frame and fail fast so
                // the caller cannot receive a 90-deg rotated solid marked succeeded.
                J traj_rev = compute_trajectory_reversed(sloc_orig);
                profile_frame_alignment = {
                    {"applied", false},
                    {"reason", "requested_frame_not_in_section_plane"},
                    {"requested_u_axis", xyz(des_u.data())},
                    {"requested_v_axis", xyz(des_v.data())},
                    {"creo_origin_mm", xyz(sloc_orig.data())},
                    {"creo_u_axis", xyz(sloc_u.data())},
                    {"creo_v_axis", xyz(sloc_v.data())},
                    {"creo_normal", xyz(sloc_n.data())},
                    {"trajectory_reversed", traj_rev},
                    {"det", det},
                    {"hint",
                     "The requested profile_frame does not lie in Creo's runtime section plane "
                     "(note: Creo may start sweeping from the opposite end of a trajectory sketch "
                     "chain). Re-specify profile_frame using u_axis/v_axis lying in the actual "
                     "section_frame plane (orthogonal to creo_normal) and adjust 2D profile "
                     "dimensions accordingly, or omit profile_frame to use Creo's default frame. "
                     "For a fixed section plane normal across a 3D path, use "
                     "constant_normal_direction."},
                };
                J fail_geom = {
                    {"frame_mode", has_const_normal ? "constant_normal_dir"
                                   : has_pivot      ? "pivot_dir"
                                                    : "normal_to_trajectory"},
                    {"section_frame",
                     {{"origin", xyz(sloc_orig.data())},
                      {"origin_mm", xyz(sloc_orig.data())},
                      {"u_axis", xyz(sloc_u.data())},
                      {"v_axis", xyz(sloc_v.data())},
                      {"normal", xyz(sloc_n.data())}}},
                    {"profile_frame_alignment", profile_frame_alignment},
                    {"trajectory_reversed", traj_rev},
                };
                if (has_traj_ends) {
                    fail_geom["trajectory_start_point_mm"] = xyz(traj_start_pt.data());
                    fail_geom["trajectory_end_point_mm"] = xyz(traj_end_pt.data());
                }
                stage_operation_result({{"sweep_geometry", fail_geom}});
                ProFeatureElemtreeFree(&f, root);
                std::string rev_note =
                    (traj_rev.is_boolean() && traj_rev.get<bool>())
                        ? " (trajectory_reversed=true: Creo started sweeping from the opposite end "
                          "of the trajectory sketch chain)"
                        : "";
                std::string pin_note;
                if (!effective_traj_start.empty()) {
                    pin_note = "; requested trajectory_start='" + effective_traj_start +
                               "' did not pin Creo's sweep origin to the requested end "
                               "(omit trajectory_start and align profile_frame to the actual "
                               "section_frame below)";
                }
                throw std::runtime_error(
                    "Sweep profile_frame alignment failed "
                    "(reason=requested_frame_not_in_section_plane, det=" +
                    std::to_string(det) + ")" + rev_note + pin_note +
                    ". Actual Creo section_frame: origin=" + xyz(sloc_orig.data()).dump() +
                    ", normal=" + xyz(sloc_n.data()).dump() + ", u_axis=" +
                    xyz(sloc_u.data()).dump() + ", v_axis=" + xyz(sloc_v.data()).dump() +
                    ". Re-specify profile_frame with u_axis/v_axis orthogonal to normal (or omit "
                    "profile_frame to use Creo's default frame).");
            }
        }
    }
    J extra;
    try {
        extra = populate_profile(section, effective_op);
    } catch (ProError code) {
        ProFeatureElemtreeFree(&f, root);
        const std::string traj = op.contains("trajectory") ? op["trajectory"].dump() : "unknown";
        const size_t prof_count =
            op.contains("profile") && op["profile"].is_array() ? op["profile"].size() : 0;
        throw std::runtime_error(
            "Sweep section solve failed on trajectory " + traj + " (profile entities=" +
            std::to_string(prof_count) + ", toolkit_code=" + std::to_string((int)code) +
            "). Verify the trajectory sketch is a continuous, non-self-intersecting chain "
            "without reversed >180 deg arcs (check arc_direction_resolved and dir=-1 vs dir=1).");
    } catch (const std::exception &exc) {
        ProFeatureElemtreeFree(&f, root);
        const std::string traj = op.contains("trajectory") ? op["trajectory"].dump() : "unknown";
        const size_t prof_count =
            op.contains("profile") && op["profile"].is_array() ? op["profile"].size() : 0;
        throw std::runtime_error(
            "Sweep section solve failed on trajectory " + traj + " (profile entities=" +
            std::to_string(prof_count) + ", cause=" + std::string(exc.what()) +
            "). Verify the trajectory sketch is a continuous, non-self-intersecting chain "
            "without reversed >180 deg arcs (check arc_direction_resolved and dir=-1 vs dir=1).");
    }
    CK(ProElementSpecialvalueSet(sk, (ProAppData)section));
    redefine(&f, root);
    CK(ProFeatureElemtreeFree(&f, root));

    // BUG-329: When sweep(mode="add", new_body=false) is the first solid feature
    // on a template part, Creo may leave the template's initial empty body behind
    // (PRO_BODY_STATE_NO_CONTR_FEAT / PRO_BODY_STATE_NO_GEOMETRY). Clean up such
    // orphan empty bodies while always preserving at least one material body.
    J cleaned_orphan_body_ids = J::array();
    if (op.value("mode", "add") == "add" && !op.value("new_body", false)) {
        ProSolidBody *bodies = nullptr;
        if (ProSolidBodiesCollect((ProSolid)board, &bodies) == PRO_TK_NO_ERROR && bodies) {
            int body_count = 0;
            if (ProArraySizeGet(bodies, &body_count) == PRO_TK_NO_ERROR && body_count > 1) {
                std::vector<ProSolidBody> material_bodies;
                std::vector<ProSolidBody> empty_bodies;
                for (int bi = 0; bi < body_count; ++bi) {
                    ProBoolean is_const = PRO_B_FALSE;
                    if (ProSolidBodyIsConstruction(&bodies[bi], &is_const) == PRO_TK_NO_ERROR &&
                        is_const == PRO_B_TRUE) {
                        continue;
                    }
                    ProSolidBodyState bstate = PRO_BODY_STATE_ACTIVE;
                    if (ProSolidBodyStateGet(&bodies[bi], &bstate) == PRO_TK_NO_ERROR) {
                        if (bstate == PRO_BODY_STATE_NO_CONTR_FEAT ||
                            bstate == PRO_BODY_STATE_NO_GEOMETRY)
                            empty_bodies.push_back(bodies[bi]);
                        else
                            material_bodies.push_back(bodies[bi]);
                    }
                }
                if (!empty_bodies.empty() && !material_bodies.empty()) {
                    ProSolidBody def_body = {};
                    bool has_def =
                        (ProSolidDefaultBodyGet((ProSolid)board, &def_body) == PRO_TK_NO_ERROR);
                    for (const auto &eb : empty_bodies) {
                        if (has_def && def_body.id == eb.id) {
                            ProSolidDefaultBodySet(&material_bodies[0]);
                            def_body = material_bodies[0];
                            break;
                        }
                    }
                    for (auto &eb : empty_bodies) {
                        if (ProSolidBodyDelete(&eb) == PRO_TK_NO_ERROR) {
                            cleaned_orphan_body_ids.push_back((int)eb.id);
                        }
                    }
                    if (!cleaned_orphan_body_ids.empty()) {
                        log("SWEEP_CLEANED_ORPHAN_BODIES=%s\n",
                            cleaned_orphan_body_ids.dump().c_str());
                        ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS);
                    }
                }
            }
            ProArrayFree((ProArray *)&bodies);
        }
    }

    // Feedback 2026-12-03 S5: report the actual Creo sweep section frame and
    // verify the solved section vertices against the requested profile when no
    // explicit dimensions/constraints override coordinates.
    J sweep_geometry = J::object();
    sweep_geometry["frame_mode"] = has_const_normal ? "constant_normal_dir"
                                   : has_pivot      ? "pivot_dir"
                                                    : "normal_to_trajectory";
    if (!profile_frame_alignment.is_null())
        sweep_geometry["profile_frame_alignment"] = profile_frame_alignment;
    ProElement post_tree = nullptr;
    ProSection solved_sec = nullptr;
    bool free_solved_sec = false;
    if (ProFeatureSectionCopy(&f, 0, &solved_sec) == PRO_TK_NO_ERROR && solved_sec) {
        free_solved_sec = true;
    } else if (ProFeatureElemtreeExtract(&f, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &post_tree) ==
                   PRO_TK_NO_ERROR &&
               post_tree) {
        try {
            ProElement post_sk = get_path(post_tree, path);
            if (ProElementSpecialvalueGet(post_sk, nullptr, (ProAppData *)&solved_sec) !=
                PRO_TK_NO_ERROR)
                solved_sec = nullptr;
        } catch (...) {
            solved_sec = nullptr;
        }
    }
    if (solved_sec) {
        ProMatrix sloc;
        if (ProSectionLocationGet(solved_sec, sloc) == PRO_TK_NO_ERROR) {
            V sf_orig = {sloc[3][0], sloc[3][1], sloc[3][2]};
            V sf_u = {sloc[0][0], sloc[0][1], sloc[0][2]};
            V sf_v = {sloc[1][0], sloc[1][1], sloc[1][2]};
            V sf_n = {sloc[2][0], sloc[2][1], sloc[2][2]};
            sweep_geometry["section_frame"] = {
                {"u_axis", J::array({sf_u[0], sf_u[1], sf_u[2]})},
                {"v_axis", J::array({sf_v[0], sf_v[1], sf_v[2]})},
                {"normal", J::array({sf_n[0], sf_n[1], sf_n[2]})},
                {"origin", J::array({sf_orig[0], sf_orig[1], sf_orig[2]})},
                {"origin_mm", J::array({sf_orig[0], sf_orig[1], sf_orig[2]})},
                {"u_world", J::array({sf_u[0], sf_u[1], sf_u[2]})},
                {"v_world", J::array({sf_v[0], sf_v[1], sf_v[2]})},
                {"normal_world", J::array({sf_n[0], sf_n[1], sf_n[2]})}};
            sweep_geometry["trajectory_reversed"] = compute_trajectory_reversed(sf_orig);
            if (has_traj_ends) {
                sweep_geometry["trajectory_start_point_mm"] = xyz(traj_start_pt.data());
                sweep_geometry["trajectory_end_point_mm"] = xyz(traj_end_pt.data());
            }

            // FEAT-196: Explicit profile-2D -> 3D world mapping and sample world vertices
            const bool pf_applied = profile_frame_alignment.is_object() &&
                                    profile_frame_alignment.value("applied", false);
            V eff_u = pf_applied ? normalized(vec(profile_frame_alignment["requested_u_axis"]))
                                 : normalized(sf_u);
            V eff_v = pf_applied ? normalized(vec(profile_frame_alignment["requested_v_axis"]))
                                 : normalized(sf_v);
            J sample_world = J::array();
            if (op.contains("profile") && op["profile"].is_array()) {
                auto push_sample = [&](double u_val, double v_val) {
                    if (sample_world.size() >= 3)
                        return;
                    V pw = {sf_orig[0] + u_val * eff_u[0] + v_val * eff_v[0],
                            sf_orig[1] + u_val * eff_u[1] + v_val * eff_v[1],
                            sf_orig[2] + u_val * eff_u[2] + v_val * eff_v[2]};
                    sample_world.push_back({{"profile_uv_mm", J::array({u_val, v_val})},
                                            {"world_xyz_mm", J::array({pw[0], pw[1], pw[2]})}});
                };
                for (const auto &ent : op["profile"]) {
                    if (sample_world.size() >= 3)
                        break;
                    if (!ent.is_object() || ent.value("construction", false))
                        continue;
                    std::string etype = ent.value("type", "");
                    if (etype == "line" && ent.contains("start") && ent.contains("end")) {
                        push_sample(ent["start"][0].get<double>(), ent["start"][1].get<double>());
                        push_sample(ent["end"][0].get<double>(), ent["end"][1].get<double>());
                    } else if (etype == "arc") {
                        if (ent.contains("start") && ent["start"].is_array() &&
                            ent["start"].size() >= 2)
                            push_sample(ent["start"][0].get<double>(),
                                        ent["start"][1].get<double>());
                        if (ent.contains("end") && ent["end"].is_array() && ent["end"].size() >= 2)
                            push_sample(ent["end"][0].get<double>(), ent["end"][1].get<double>());
                        else if (ent.contains("three_points") && ent["three_points"].is_array() &&
                                 !ent["three_points"].empty()) {
                            const auto &tp = ent["three_points"];
                            push_sample(tp[0][0].get<double>(), tp[0][1].get<double>());
                            if (tp.size() >= 3)
                                push_sample(tp[2][0].get<double>(), tp[2][1].get<double>());
                        }
                    } else if (etype == "circle" && ent.contains("center")) {
                        push_sample(ent["center"][0].get<double>(), ent["center"][1].get<double>());
                    } else if ((etype == "rectangle" || etype == "rounded_rectangle") &&
                               ent.contains("min") && ent.contains("max")) {
                        push_sample(ent["min"][0].get<double>(), ent["min"][1].get<double>());
                        push_sample(ent["max"][0].get<double>(), ent["max"][1].get<double>());
                    } else if (etype == "polyline" && ent.contains("points") &&
                               !ent["points"].empty()) {
                        push_sample(ent["points"][0][0].get<double>(),
                                    ent["points"][0][1].get<double>());
                    } else if ((etype == "spline" || etype == "b_spline") &&
                               ent.contains("points") && ent["points"].is_array() &&
                               !ent["points"].empty()) {
                        const auto &sp = ent["points"];
                        push_sample(sp[0][0].get<double>(), sp[0][1].get<double>());
                        if (sp.size() > 1)
                            push_sample(sp.back()[0].get<double>(), sp.back()[1].get<double>());
                    } else if (etype == "b_spline" && ent.contains("control_points") &&
                               ent["control_points"].is_array() && !ent["control_points"].empty()) {
                        const auto &cp = ent["control_points"];
                        push_sample(cp[0][0].get<double>(), cp[0][1].get<double>());
                        if (cp.size() > 1)
                            push_sample(cp.back()[0].get<double>(), cp.back()[1].get<double>());
                    }
                }
            }
            sweep_geometry["profile_point_to_world_mapping"] = {
                {"formula", "P_world = origin_mm + u * effective_u_world + v * effective_v_world"},
                {"origin_mm", J::array({sf_orig[0], sf_orig[1], sf_orig[2]})},
                {"effective_u_world", J::array({eff_u[0], eff_u[1], eff_u[2]})},
                {"effective_v_world", J::array({eff_v[0], eff_v[1], eff_v[2]})},
                {"profile_frame_applied", pf_applied},
                {"frame_rotation_along_path",
                 has_const_normal
                     ? "none_parallel_translation (PRO_FRAME_CONST_Z_DIR + PRO_FRAME_MIN keeps "
                       "section normal constant without rotating around normal)"
                 : has_pivot
                     ? "pivot_around_axis (PRO_FRAME_PIVOT_DIR + PRO_FRAME_CONSTANT)"
                     : "frenet_normal_to_trajectory (PRO_FRAME_NORM_ORIGIN + PRO_FRAME_MIN)"},
                {"sample_points_world_mm", std::move(sample_world)}};
        }
        std::vector<std::array<double, 2>> solved_pts;
        ProIntlist sids = nullptr;
        int scount = 0;
        if (ProSectionEntityIdsGet(solved_sec, &sids, &scount) == PRO_TK_NO_ERROR && sids) {
            for (int i = 0; i < scount; i++) {
                ProBoolean is_const = PRO_B_FALSE, is_proj = PRO_B_FALSE;
                if (!ProSectionEntityIsConstruction(solved_sec, sids[i], &is_const) && is_const)
                    continue;
                if (!ProSectionEntityIsProjection(solved_sec, sids[i], &is_proj) && is_proj)
                    continue;
                Pro2dEntdef *def = nullptr;
                if (ProSectionEntityGet(solved_sec, sids[i], &def) != PRO_TK_NO_ERROR || !def)
                    continue;
                if (def->type == PRO_2D_COORD_SYS || def->type == PRO_2D_POINT ||
                    def->type == PRO_2D_CENTER_LINE)
                    continue;
                ProVector p0 = {0, 0, 0}, p1 = {0, 0, 0};
                if (ProSectionEntityEval(solved_sec, sids[i], 0.0, p0, nullptr, nullptr) ==
                    PRO_TK_NO_ERROR)
                    solved_pts.push_back({p0[0], p0[1]});
                if (ProSectionEntityEval(solved_sec, sids[i], 1.0, p1, nullptr, nullptr) ==
                    PRO_TK_NO_ERROR)
                    solved_pts.push_back({p1[0], p1[1]});
            }
            ProArrayFree((ProArray *)&sids);
        }
        if (free_solved_sec)
            ProSectionFree(&solved_sec);
        if (post_tree) {
            ProFeatureElemtreeFree(&f, post_tree);
            post_tree = nullptr;
        }

        const bool has_explicit_solve = (op.contains("dimensions") && !op["dimensions"].empty()) ||
                                        (op.contains("constraints") && !op["constraints"].empty());
        std::vector<std::array<double, 2>> req_pts;
        if (effective_op.contains("profile") && effective_op["profile"].is_array()) {
            for (const auto &ent : effective_op["profile"]) {
                if (!ent.is_object() || ent.value("construction", false))
                    continue;
                std::string etype = ent.value("type", "");
                if (etype == "line") {
                    req_pts.push_back(
                        {ent["start"][0].get<double>(), ent["start"][1].get<double>()});
                    req_pts.push_back({ent["end"][0].get<double>(), ent["end"][1].get<double>()});
                } else if (etype == "rectangle" || etype == "rounded_rectangle") {
                    double x0 = ent["min"][0].get<double>(), y0 = ent["min"][1].get<double>();
                    double x1 = ent["max"][0].get<double>(), y1 = ent["max"][1].get<double>();
                    if (etype == "rectangle") {
                        req_pts.push_back({x0, y0});
                        req_pts.push_back({x1, y0});
                        req_pts.push_back({x1, y1});
                        req_pts.push_back({x0, y1});
                    }
                } else if (etype == "polyline") {
                    for (const auto &pt : ent["points"])
                        req_pts.push_back({pt[0].get<double>(), pt[1].get<double>()});
                }
            }
        }
        if (!req_pts.empty() && !solved_pts.empty()) {
            double r_min_u = HUGE_VAL, r_min_v = HUGE_VAL, r_max_u = -HUGE_VAL, r_max_v = -HUGE_VAL;
            double max_dev = 0.0;
            for (const auto &rp : req_pts) {
                r_min_u = std::min(r_min_u, rp[0]);
                r_min_v = std::min(r_min_v, rp[1]);
                r_max_u = std::max(r_max_u, rp[0]);
                r_max_v = std::max(r_max_v, rp[1]);
                double best = HUGE_VAL;
                for (const auto &sp : solved_pts)
                    best = std::min(best, hypot(rp[0] - sp[0], rp[1] - sp[1]));
                max_dev = std::max(max_dev, best);
            }
            double span = std::max(r_max_u - r_min_u, r_max_v - r_min_v);
            double tol = std::max(0.5, 0.02 * span);
            sweep_geometry["max_vertex_deviation_mm"] = max_dev;
            sweep_geometry["deviation_tolerance_mm"] = tol;
            sweep_geometry["post_check_passed"] = has_explicit_solve || max_dev <= tol;
            log("SWEEP_POST_CHECK max_vertex_deviation_mm=%.6f tol_mm=%.6f explicit_solve=%d\n",
                max_dev, tol, has_explicit_solve ? 1 : 0);
            if (!has_explicit_solve && max_dev > tol) {
                throw std::runtime_error(
                    "SWEEP_PROFILE_DEVIATION: Solved sweep section deviated from requested profile "
                    "vertices by " +
                    std::to_string(max_dev) + " mm (tolerance " + std::to_string(tol) +
                    " mm). Creo's unconstrained sketcher can flip vertices in sweep sections; add "
                    "explicit dimensions/constraints or inspect sweep_geometry.section_frame.");
            }
        }
    }

    if (!effective_traj_start.empty()) {
        sweep_geometry["trajectory_start_pin_mode"] = effective_traj_start;
        sweep_geometry["trajectory_start_ordering"] = "chain_connectivity_from_requested_start";
        sweep_geometry["requested_trajectory_start_mm"] = xyz(pinned_start_pt.data());
        double mismatch = -1.0;
        if (sweep_geometry.contains("section_frame") &&
            sweep_geometry["section_frame"].is_object() &&
            sweep_geometry["section_frame"].contains("origin_mm")) {
            const J &o = sweep_geometry["section_frame"]["origin_mm"];
            if (o.is_array() && o.size() == 3) {
                const double dx = o[0].get<double>() - pinned_start_pt[0];
                const double dy = o[1].get<double>() - pinned_start_pt[1];
                const double dz = o[2].get<double>() - pinned_start_pt[2];
                mismatch = std::sqrt(dx * dx + dy * dy + dz * dz);
            }
        }
        sweep_geometry["trajectory_start_pin_mismatch_mm"] = mismatch;
        const bool start_ok = mismatch >= 0.0 && mismatch <= 1.0;
        sweep_geometry["trajectory_start_verified"] = start_ok;
        if (!start_ok) {
            // Never silently sweep from the opposite end: fail fast with the
            // exact measured section frame so one edit can adapt the profile.
            J geom_copy = sweep_geometry;
            stage_operation_result(
                {{"sweep_geometry", geom_copy}, {"trajectory_start_verified", false}});
            const J sf = sweep_geometry.value("section_frame", J::object());
            throw std::runtime_error(
                "SWEEP_TRAJECTORY_START_NOT_ACHIEVED: requested trajectory_start='" +
                effective_traj_start + "' point " + xyz(pinned_start_pt.data()).dump() +
                " but Creo fixed the sketch trajectory chain start at " +
                (sf.value("origin_mm", J::array()).dump()) +
                " (mismatch_mm=" + std::to_string(mismatch) +
                "). Creo kernel fixes the chain "
                "start for this trajectory regardless of ProCollection order/direction. "
                "Omit trajectory_start and use the measured section_frame (origin=" +
                sf.value("origin_mm", J::array()).dump() +
                ", normal=" + sf.value("normal", J::array()).dump() +
                ") to place your profile, or reverse "
                "the trajectory geometry/choose the other logical end.");
        }
        extra["trajectory_start_verified"] = true;
        extra["trajectory_start_mismatch_mm"] = mismatch;
    }

    extra["section_path"] = path;
    extra["sweep_geometry"] = sweep_geometry;
    extra["sweep_spec"] = op;
    remember(op, f, extra);
    J ret = J{{"sweep_geometry", sweep_geometry}};
    if (op.contains("helical_sweep") && op["helical_sweep"].is_object())
        ret["helical_sweep"] = op["helical_sweep"];
    if (!cleaned_orphan_body_ids.empty()) {
        ret["cleaned_orphan_body_count"] = (int)cleaned_orphan_body_ids.size();
        ret["cleaned_orphan_body_ids"] = cleaned_orphan_body_ids;
    }
    return ret;
}
