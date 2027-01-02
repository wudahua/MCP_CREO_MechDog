// generic_round.cpp - DEV-004 P3: one domain of the generic job.
// The split of generic.cpp; shared symbols live in generic_internal.h.
#include "pch.h"
#include "toolkit_raii.h"
#include "generic_api.h"
#include "shell_selectors.h"
#include "generic_internal.h"
#include "round_preview.h"
#include "round_per_edge.h"
#include "round_g1.h"
#include <map>

static ProError count_tree_elements(ProElement tree, int target_id, int *count) {
    struct CountState {
        int id;
        int total;
    } state = {target_id, 0};
    ProError code = ProElemtreeElementVisit(
        tree, nullptr, nullptr,
        [](ProElement, ProElement elem, ProElempath, ProAppData data) -> ProError {
            auto *counter = (CountState *)data;
            ProElemId id = (ProElemId)0;
            if (!ProElementIdGet(elem, &id) && (int)id == counter->id)
                counter->total++;
            return PRO_TK_NO_ERROR;
        },
        &state);
    *count = state.total;
    return code;
}
J reference_application_block(int requested, const J &applied, const char *source, ProError code) {
    return {{"requested_set_count", requested},
            {"applied_set_count", applied},
            {"source", source},
            {"query_code", (int)code}};
}
// A zero count against a nonempty request is treated as unproven instead of
// claiming "applied 0": a silently failing visitor must read as unknown.
J round_reference_application(ProFeature &f, int requested) {
    ProElement tree = nullptr;
    ProError code = ProFeatureElemtreeExtract(&f, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &tree);
    if (code)
        return reference_application_block(requested, nullptr, "unknown", code);
    int applied = 0;
    code = count_tree_elements(tree, PRO_E_RNDCH_SET, &applied);
    ProFeatureElemtreeFree(&f, tree);
    if (code || (applied == 0 && requested > 0))
        return reference_application_block(requested, nullptr, "unknown", code);
    return reference_application_block(requested, applied, "feature_tree", code);
}
// BUG-161: one complete circular hole can supply two 180-degree edges with
// different ids. Each id resolves on its own, so neither the selector match nor
// BUG-155's id/type check can see that both name one circle; the feature then
// fails with a bare regeneration status and no ProFeatureErrorlist detail.
static void reject_duplicate_round_circles(const J &op, bool chamfer) {
    round_preview::reject_duplicate_round_circles(op, chamfer);
}
// FEAT-177: an expanded edge wrapper keeps the source set's reference_surface.
static J expanded_edge_set(const J &source_set, int edge_id) {
    J expanded = J{{"edge", J{{"kind", "edge"}, {"id", edge_id}}}};
    if (source_set.contains("reference_surface"))
        expanded["reference_surface"] = source_set.at("reference_surface");
    return expanded;
}
void delete_feature_quiet(int feat_id) {
    if (feat_id <= 0)
        return;
    log("BUG220_TRACE delete start id=%d\n", feat_id);
    mechdog::raii::ProArrayHandle<int> list;
    mechdog::raii::ProArrayHandle<ProFeatureDeleteOptions> options;
    if (list.allocate(1) == PRO_TK_NO_ERROR) {
        list[0] = feat_id;
        if (options.allocate(1) == PRO_TK_NO_ERROR) {
            options[0] = PRO_FEAT_DELETE_NO_OPTS;
            ProError deleted = ProFeatureWithoptionsDelete((ProSolid)board, list.get(),
                                                           options.get(), PRO_REGEN_NO_FLAGS);
            log("BUG220_TRACE delete code=%d id=%d\n", (int)deleted, feat_id);
        }
    }
    ProError regenerated = ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS);
    log("BUG220_TRACE regen code=%d\n", (int)regenerated);
}

bool feature_is_healthy_active(ProFeature *f) {
    if (!f || f->id <= 0)
        return false;
    ProFeatStatus st = PRO_FEAT_INVALID;
    ProBoolean inc = PRO_B_FALSE;
    if (ProFeatureStatusGet(f, &st) != PRO_TK_NO_ERROR || st != PRO_FEAT_ACTIVE)
        return false;
    if (ProFeatureIsIncomplete(f, &inc) != PRO_TK_NO_ERROR || inc == PRO_B_TRUE)
        return false;
    return true;
}

// FEAT-079 / BUG-231: when a multi-reference round/chamfer fails, isolate which
// individual reference(s) cannot regenerate while emitting substage heartbeats
// and reusing pre-resolved concrete ids (no repeated full-model inspections).
template <typename TreeBuilder>
static J probe_round_references(const J &refs, const J &orig_refs, TreeBuilder &&build_tree) {
    const size_t total = refs.size();
    const size_t limit = std::min<size_t>(total, 20);
    J failed_indices = J::array();
    int first_failed = -1;
    ProModelitem mi = {};
    if (ProMdlToModelitem(board, &mi) != PRO_TK_NO_ERROR)
        return {{"probed_count", 0},
                {"total_references", (int)total},
                {"failed_indices", failed_indices}};
    for (size_t i = 0; i < limit; ++i) {
        generic_substage("round_probe_" + std::to_string(i + 1) + "_of_" + std::to_string(limit));
        bool ok = false;
        ProElement probe_root = nullptr;
        ProFeature probe_feat = {};
        try {
            probe_root = build_tree("probe_rnd_" + std::to_string(i), J::array({refs[i]}));
            mechdog::raii::ProSelectionHandle sel;
            mechdog::raii::ProArrayHandle<ProFeatureCreateOptions> opts;
            if (ProSelectionAlloc(nullptr, &mi, sel.out()) == PRO_TK_NO_ERROR &&
                opts.allocate(1) == PRO_TK_NO_ERROR) {
                opts[0] = PRO_FEAT_CR_NO_OPTS;
                ProErrorlist es = {};
                ProError err = ProFeatureWithoptionsCreate(sel.get(), probe_root, opts.get(),
                                                           PRO_REGEN_NO_FLAGS, &probe_feat, &es);
                if (err == PRO_TK_NO_ERROR && probe_feat.id > 0) {
                    ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS);
                    ok = feature_is_healthy_active(&probe_feat);
                }
            }
        } catch (...) {
            ok = false;
        }
        if (probe_root)
            ProElementFree(&probe_root);
        if (probe_feat.id > 0)
            delete_feature_quiet(probe_feat.id);
        if (!ok) {
            failed_indices.push_back((int)i);
            if (first_failed < 0)
                first_failed = (int)i;
        }
    }
    J report = {{"probed_count", (int)limit},
                {"total_references", (int)total},
                {"truncated", total > limit},
                {"failed_indices", failed_indices}};
    if (first_failed >= 0) {
        report["failed_reference_index"] = first_failed;
        report["failed_reference"] = orig_refs[(size_t)first_failed];
    }
    return report;
}

J generic_round(const J &op, bool chamfer) {
    // BUG-231: pre-resolve all geometry_selector references ONCE against a
    // single cached inspection(false) snapshot so an N-reference round does not
    // run 6*N full-model inspections across duplicate-circle check, tree build,
    // edge diagnostics, and failure probing.
    auto ref_uses_selector = [](const J &r) {
        return r.is_object() &&
               (r.value("kind", "") == "geometry_selector" || r.value("kind", "") == "edge_filter");
    };
    bool has_selector = false;
    for (const auto &refs : op.at("references")) {
        if (refs.contains("edge") && ref_uses_selector(refs.at("edge")))
            has_selector = true;
        if (refs.contains("edges") && refs.at("edges").is_array()) {
            // BUG-267: edge-pair full round carries two unwrapped edge refs.
            for (const auto &er : refs.at("edges"))
                if (ref_uses_selector(er))
                    has_selector = true;
        }
        if (refs.contains("surfaces") && refs.at("surfaces").is_array()) {
            for (const auto &sr : refs.at("surfaces"))
                if (ref_uses_selector(sr))
                    has_selector = true;
        }
    }
    const std::string on_ref_fail = op.value("on_reference_failure", std::string("fail_all"));
    if (on_ref_fail != "fail_all" && on_ref_fail != "skip_failed")
        throw std::runtime_error("round/chamfer on_reference_failure must be 'fail_all' or "
                                 "'skip_failed' (got '" +
                                 on_ref_fail + "')");
    const bool skip_failed = on_ref_fail == "skip_failed";
    int skipped_empty_filters = 0;
    J selector_failed_refs = J::array();
    J g1_report;
    J resolved_refs = J::array();
    J edge_filter_receipts = J::array();
    {
        ScopedSelectorInspectionCache sel_cache;
        if (has_selector)
            sel_cache.prime();
        const MillimeterScale filter_scale =
            length_scale_to_mm((ProMdl)board, inspect_length_units(board));
        const double filter_mm_scale = filter_scale.known ? filter_scale.scale : 1.0;
        auto resolve_to_concrete = [](const J &r, const char *fallback_kind) -> J {
            if (!r.is_object() || r.value("kind", "") != "geometry_selector")
                return r;
            ProSelection s = resolve(r);
            ProModelitem mi = {};
            ProError code = ProSelectionModelitemGet(s, &mi);
            ProSelectionFree(&s);
            if (code == PRO_TK_NO_ERROR) {
                if (mi.type == PRO_EDGE)
                    return {{"kind", "edge"}, {"id", mi.id}};
                if (mi.type == PRO_SURFACE)
                    return {{"kind", "surface"}, {"id", mi.id}};
            }
            return {{"kind", fallback_kind}, {"id", mi.id}};
        };
        auto record_selector_failure = [&](size_t ref_idx, const J &ref_obj,
                                           const std::string &err) {
            selector_failed_refs.push_back({{"index", (int)ref_idx},
                                            {"edge_id", nullptr},
                                            {"reference", ref_obj},
                                            {"status", "failed"},
                                            {"reason", "reference_resolution_failed"},
                                            {"error", err}});
        };
        size_t ref_input_index = 0;
        for (const auto &refs : op.at("references")) {
            const size_t cur_ref_index = ref_input_index++;
            if (refs.contains("edge") && refs.at("edge").is_object() &&
                refs.at("edge").value("kind", "") == "edge_filter") {
                const J &state = sel_cache.owned;
                J filter_diag;
                // BUG-263: stage the matched-edge diagnostics even when the filter
                // refuses (zero matches or a count mismatch), so the receipt the
                // caller receives carries the per-edge evidence instead of losing it.
                std::vector<int> matched_ids;
                try {
                    matched_ids = expand_edge_filter_ids(refs.at("edge"), state, filter_mm_scale,
                                                         filter_diag);
                } catch (const std::exception &ex) {
                    if (filter_diag.is_object())
                        edge_filter_receipts.push_back(filter_diag);
                    if (skip_failed) {
                        if (filter_diag.is_object() &&
                            filter_diag.value("matched_count", -1) == 0) {
                            skipped_empty_filters++;
                        } else {
                            record_selector_failure(cur_ref_index, refs, ex.what());
                        }
                        continue;
                    }
                    stage_operation_result({{"edge_filter_matches", edge_filter_receipts}});
                    throw;
                }
                edge_filter_receipts.push_back(filter_diag);
                for (int eid : matched_ids)
                    resolved_refs.push_back(expanded_edge_set(refs, eid));
                continue;
            }
            J item = refs;
            bool ref_resolution_failed = false;
            std::string ref_resolution_err;
            try {
                if (item.contains("edge")) {
                    const J &edge_spec = item.at("edge");
                    const bool expand_all_arcs =
                        edge_spec.is_object() &&
                        edge_spec.value("kind", "") == "geometry_selector" &&
                        edge_spec.value("circle_policy", "") == "all_arcs";
                    J concrete_edge = resolve_to_concrete(edge_spec, "edge");
                    if (expand_all_arcs && has_staged_operation_result &&
                        staged_operation_result.is_object() &&
                        staged_operation_result.contains("geometry_selector_resolution") &&
                        staged_operation_result.at("geometry_selector_resolution").is_object()) {
                        const J &diag = staged_operation_result.at("geometry_selector_resolution");
                        if (diag.contains("matched_ids") && diag.at("matched_ids").is_array() &&
                            diag.at("matched_ids").size() > 1) {
                            for (const auto &mid : diag.at("matched_ids"))
                                if (mid.is_number_integer())
                                    resolved_refs.push_back(
                                        expanded_edge_set(refs, mid.get<int>()));
                            continue;
                        }
                    }
                    item["edge"] = std::move(concrete_edge);
                }
                if (item.contains("edges") && item.at("edges").is_array()) {
                    J resolved_edges = J::array();
                    bool used_edge_filter = false;
                    for (const auto &er : item.at("edges")) {
                        if (er.is_object() && er.value("kind", "") == "edge_filter") {
                            used_edge_filter = true;
                            const J &state = sel_cache.owned;
                            J filter_diag;
                            std::vector<int> matched_ids;
                            try {
                                matched_ids =
                                    expand_edge_filter_ids(er, state, filter_mm_scale, filter_diag);
                            } catch (const std::exception &) {
                                if (filter_diag.is_object())
                                    edge_filter_receipts.push_back(filter_diag);
                                if (!skip_failed)
                                    stage_operation_result(
                                        {{"edge_filter_matches", edge_filter_receipts}});
                                throw;
                            }
                            edge_filter_receipts.push_back(filter_diag);
                            for (int eid : matched_ids)
                                resolved_edges.push_back({{"kind", "edge"}, {"id", eid}});
                        } else {
                            resolved_edges.push_back(resolve_to_concrete(er, "edge"));
                        }
                    }
                    const bool is_full_round =
                        !chamfer &&
                        op.value("surface_type", std::string("circular")) == "full_round";
                    if (is_full_round && used_edge_filter && resolved_edges.size() > 2 &&
                        (resolved_edges.size() % 2 == 0)) {
                        // FEAT-222: auto-pair 2*k filtered edges into k opposing twin pairs when
                        // each pair uniquely shares a planar end face (e.g. symmetric open-end
                        // arms).
                        const J &state = sel_cache.owned;
                        std::set<int> planar_sids;
                        if (state.contains("surfaces") && state["surfaces"].is_array()) {
                            for (const auto &s : state["surfaces"]) {
                                if (!s.is_object() || !s.contains("id"))
                                    continue;
                                bool is_plane = false;
                                if (s.contains("type_name") && s["type_name"].is_string()) {
                                    const std::string st = s["type_name"].get<std::string>();
                                    is_plane = (st == "plane" || st == "PRO_SRF_PLANE");
                                } else if (s.contains("type") && s["type"].is_string()) {
                                    const std::string st = s["type"].get<std::string>();
                                    is_plane = (st == "plane" || st == "PRO_SRF_PLANE");
                                } else if (s.contains("type") && s["type"].is_number_integer()) {
                                    is_plane = (s["type"].get<int>() == PRO_SRF_PLANE);
                                }
                                if (is_plane)
                                    planar_sids.insert(s["id"].get<int>());
                            }
                        }
                        std::map<int, std::vector<int>> edge_planes;
                        std::map<int, V> edge_midpoints;
                        if (state.contains("edges") && state["edges"].is_array()) {
                            for (const auto &e : state["edges"]) {
                                if (!e.is_object() || !e.contains("id"))
                                    continue;
                                int eid = e["id"].get<int>();
                                if (e.contains("midpoint_mm") && e["midpoint_mm"].is_array() &&
                                    e["midpoint_mm"].size() == 3) {
                                    edge_midpoints[eid] = {e["midpoint_mm"][0].get<double>(),
                                                           e["midpoint_mm"][1].get<double>(),
                                                           e["midpoint_mm"][2].get<double>()};
                                } else if (e.contains("start") && e["start"].is_array() &&
                                           e["start"].size() == 3 && e.contains("end") &&
                                           e["end"].is_array() && e["end"].size() == 3) {
                                    edge_midpoints[eid] = {
                                        0.5 * (e["start"][0].get<double>() +
                                               e["end"][0].get<double>()),
                                        0.5 * (e["start"][1].get<double>() +
                                               e["end"][1].get<double>()),
                                        0.5 * (e["start"][2].get<double>() +
                                               e["end"][2].get<double>()),
                                    };
                                }
                                if (e.contains("adjacent_surfaces") &&
                                    e["adjacent_surfaces"].is_array()) {
                                    for (const auto &as : e["adjacent_surfaces"]) {
                                        int sid = as.is_number_integer()
                                                      ? as.get<int>()
                                                      : (as.is_object() && as.contains("id")
                                                             ? as["id"].get<int>()
                                                             : -1);
                                        if (sid >= 0 && planar_sids.count(sid))
                                            edge_planes[eid].push_back(sid);
                                    }
                                }
                            }
                        }
                        auto mid_dist = [&](int a, int b) -> double {
                            auto ia = edge_midpoints.find(a), ib = edge_midpoints.find(b);
                            if (ia == edge_midpoints.end() || ib == edge_midpoints.end())
                                return 1e30;
                            double dx = ia->second[0] - ib->second[0];
                            double dy = ia->second[1] - ib->second[1];
                            double dz = ia->second[2] - ib->second[2];
                            return std::sqrt(dx * dx + dy * dy + dz * dz);
                        };
                        std::vector<int> unmatched;
                        for (const auto &re : resolved_edges)
                            if (re.is_object() && re.contains("id") && re["id"].is_number_integer())
                                unmatched.push_back(re["id"].get<int>());
                        std::vector<std::pair<int, int>> pairs;
                        bool progress = true;
                        while (progress && unmatched.size() >= 2) {
                            progress = false;
                            std::map<int, std::vector<int>> plane_to_edges;
                            for (int eid : unmatched)
                                for (int sid : edge_planes[eid])
                                    plane_to_edges[sid].push_back(eid);
                            int best_a = -1, best_b = -1;
                            double best_d = 1e30;
                            for (const auto &kv : plane_to_edges) {
                                if (kv.second.size() == 2) {
                                    int a = kv.second[0], b = kv.second[1];
                                    double d = mid_dist(a, b);
                                    if (best_a < 0 || d < best_d) {
                                        best_a = a;
                                        best_b = b;
                                        best_d = d;
                                    }
                                }
                            }
                            if (best_a >= 0) {
                                pairs.push_back({best_a, best_b});
                                unmatched.erase(std::remove_if(unmatched.begin(), unmatched.end(),
                                                               [&](int x) {
                                                                   return x == best_a ||
                                                                          x == best_b;
                                                               }),
                                                unmatched.end());
                                progress = true;
                            }
                        }
                        if (unmatched.empty() && pairs.size() * 2 == resolved_edges.size()) {
                            for (const auto &pr : pairs) {
                                J set_item = item;
                                set_item["edges"] =
                                    J::array({{{"kind", "edge"}, {"id", pr.first}},
                                              {{"kind", "edge"}, {"id", pr.second}}});
                                resolved_refs.push_back(std::move(set_item));
                            }
                            continue;
                        }
                        throw std::runtime_error(
                            "round surface_type='full_round' edge_filter matched " +
                            std::to_string(resolved_edges.size()) +
                            " edges that could not be uniquely paired on shared planar end faces; "
                            "narrow the edge_filter to 2 edges per set or pass separate sets in "
                            "references[]");
                    }
                    item["edges"] = resolved_edges;
                }
                if (item.contains("surfaces") && item.at("surfaces").is_array() &&
                    (item.at("surfaces").size() == 2 || item.at("surfaces").size() == 3)) {
                    J resolved_surfaces = J::array();
                    for (const auto &sr : item.at("surfaces"))
                        resolved_surfaces.push_back(resolve_to_concrete(sr, "surface"));
                    item["surfaces"] = resolved_surfaces;
                }
            } catch (const std::exception &ex) {
                if (!skip_failed)
                    throw;
                ref_resolution_failed = true;
                ref_resolution_err = ex.what();
            }
            if (ref_resolution_failed) {
                record_selector_failure(cur_ref_index, refs, ref_resolution_err);
                continue;
            }
            resolved_refs.push_back(std::move(item));
        }
        if (!chamfer && op.value("prefilter_g1", false) && !resolved_refs.empty()) {
            g1_report = prefilter_round_g1(resolved_refs, op.value("propagate", "") == "chain",
                                           filter_mm_scale);
            if (resolved_refs.empty() && !skipped_empty_filters)
                return {{"g1_prefilter", g1_report}, {"executed_reference_count", 0}};
        }
        sel_cache.clear();
    }
    if (!edge_filter_receipts.empty())
        stage_operation_result({{"edge_filter_matches", edge_filter_receipts}});
    J resolved_op = op;
    resolved_op["references"] = resolved_refs;
    // FEAT-142: read-only preview mode (dry_run=true).
    if (op.value("dry_run", false)) {
        J preview = build_round_dry_run_preview(op, resolved_refs, edge_filter_receipts, chamfer);
        if (!g1_report.empty())
            preview["g1_prefilter"] = g1_report;
        if (!selector_failed_refs.empty())
            preview["selector_failed_references"] = selector_failed_refs;
        return preview;
    }
    // BUG-267: a full round is a single set (edge pair or surface triplet); the
    // radius is implicit and reference_mode does not apply. Refuse malformed
    // or multi-set requests before any feature tree is built.
    const std::string surface_type =
        !chamfer ? op.value("surface_type", std::string("circular")) : std::string("circular");
    const bool full_round = surface_type == "full_round";
    if (full_round) {
        if (resolved_refs.empty()) {
            throw std::runtime_error(
                "round surface_type='full_round' requires at least one reference set; use "
                "{'edges':[edge1,edge2]} (or an edge_filter resolving to 2 or 2*k twin edges) or "
                "{'surfaces':[s1,s2,replace_surface]}");
        }
        for (size_t si = 0; si < resolved_refs.size(); ++si) {
            const J &set = resolved_refs[si];
            const bool has_edges =
                set.contains("edges") && set.at("edges").is_array() && set.at("edges").size() == 2;
            const bool has_three_surfaces = set.contains("surfaces") &&
                                            set.at("surfaces").is_array() &&
                                            set.at("surfaces").size() == 3;
            if (!has_edges && !has_three_surfaces) {
                throw std::runtime_error(
                    "round surface_type='full_round' set[" + std::to_string(si) +
                    "] requires either 2 edges ({'edges':[edge1,edge2]}) or 3 surfaces "
                    "({'surfaces':[surface1,surface2,replace_surface]}); got " +
                    std::to_string(set.contains("edges") && set.at("edges").is_array()
                                       ? set.at("edges").size()
                                       : 0) +
                    " edges");
            }
            if (has_edges) {
                int first_id = -1, second_id = -1;
                const J &e0 = set.at("edges")[0], &e1 = set.at("edges")[1];
                if (e0.is_object() && e0.value("kind", "") == "edge" && e0.contains("id") &&
                    e0["id"].is_number_integer())
                    first_id = e0["id"].get<int>();
                if (e1.is_object() && e1.value("kind", "") == "edge" && e1.contains("id") &&
                    e1["id"].is_number_integer())
                    second_id = e1["id"].get<int>();
                if (first_id >= 0 && first_id == second_id) {
                    throw std::runtime_error(
                        "round surface_type='full_round' edge pair names the same edge twice (id " +
                        std::to_string(first_id) + "); name the two opposite edges");
                }
            }
        }
    }
    const int requested_ref_count = (int)resolved_refs.size();
    const bool auto_dedup = op.value("deduplicate_same_circle", true);
    const J dedup_receipt =
        round_preview::deduplicate_same_circle_references(resolved_refs, chamfer, auto_dedup);
    resolved_op["references"] = resolved_refs;
    const bool angle_chamfer = chamfer && op.contains("angle_deg");
    const bool two_distance_chamfer = chamfer && op.contains("distance_1");
    const bool curvature_continuous = !chamfer && op.value("curvature_continuous", false);
    const bool propagate_chain = op.contains("propagate") && op.at("propagate").is_string() &&
                                 op.at("propagate").get<std::string>() == "chain";
    if (resolved_refs.empty() && skip_failed && !selector_failed_refs.empty() &&
        skipped_empty_filters == 0) {
        J diag = {{"reference_mode", op.value("reference_mode", std::string("single_feature"))},
                  {"on_reference_failure", on_ref_fail},
                  {"per_edge", selector_failed_refs},
                  {"failed_references", selector_failed_refs}};
        stage_operation_result({{"round_failure", diag}});
        throw std::runtime_error("round/chamfer references all failed resolution (" +
                                 std::to_string(selector_failed_refs.size()) + "/" +
                                 std::to_string(selector_failed_refs.size()) +
                                 "); see operations[...].round_failure.failed_references");
    }
    if (resolved_refs.empty() && skip_failed && skipped_empty_filters > 0 &&
        !op.value("dry_run", false)) {
        J skipped = round_preview::build_empty_filter_skip_result(edge_filter_receipts,
                                                                  skipped_empty_filters);
        stage_operation_result({{"round_degradation", skipped}});
        if (!g1_report.empty())
            skipped["g1_prefilter"] = g1_report;
        return skipped;
    }
    const std::string reference_mode = op.value("reference_mode", std::string("single_feature"));
    const bool multi_ref = resolved_refs.size() > 1;
    const MillimeterScale rnd_scale =
        length_scale_to_mm((ProMdl)board, inspect_length_units(board));
    const double mm_scale = rnd_scale.known ? rnd_scale.scale : 1.0;
    const bool variable_round = !chamfer && !full_round && op.contains("variable_radii") &&
                                op["variable_radii"].is_array() && op["variable_radii"].size() >= 2;
    const bool has_conic_rho =
        !chamfer && !full_round && op.contains("conic_rho") && op["conic_rho"].is_number();
    const double conic_rho = has_conic_rho ? op["conic_rho"].get<double>() : 0.0;
    // FEAT-040 / FEAT-300: pre-create datum points along every resolved edge for
    // ratio-based variable_radii entries so multi-edge symmetric variable rounds
    // bind each set's PRO_E_STD_POINT_COLLECTION_APPL to points lying on its own edge.
    std::vector<int> vr_explicit_point_ids;
    std::map<int, std::vector<int>> vr_point_ids_by_edge;
    if (variable_round && !op.value("dry_run", false)) {
        const auto &vr_list = op.at("variable_radii");
        vr_explicit_point_ids.assign(vr_list.size(), -1);
        bool has_ratio = false;
        for (size_t vi = 0; vi < vr_list.size(); ++vi) {
            const auto &entry = vr_list[vi];
            if (entry.contains("point") && entry["point"].is_object()) {
                ProSelection ps = resolve(entry.at("point"));
                ProModelitem pmi = {};
                CK(ProSelectionModelitemGet(ps, &pmi));
                ProSelectionFree(&ps);
                vr_explicit_point_ids[vi] = pmi.id;
            } else if (entry.contains("ratio") && entry["ratio"].is_number()) {
                has_ratio = true;
            }
        }
        if (has_ratio) {
            std::vector<int> unique_edge_ids;
            for (const auto &rset : resolved_refs) {
                if (rset.contains("edge") && rset["edge"].is_object() &&
                    rset["edge"].contains("id") && rset["edge"]["id"].is_number_integer()) {
                    int eid = rset["edge"]["id"].get<int>();
                    if (eid > 0 && std::find(unique_edge_ids.begin(), unique_edge_ids.end(), eid) ==
                                       unique_edge_ids.end()) {
                        unique_edge_ids.push_back(eid);
                    }
                }
            }
            if (unique_edge_ids.empty())
                throw std::runtime_error("variable_radii ratio requires a resolved edge reference");
            const std::string lbl_prefix = op.at("label").get<std::string>().substr(0, 14);
            J ratio_points = J::array();
            std::vector<std::pair<int, size_t>> ratio_slots;
            for (size_t ei = 0; ei < unique_edge_ids.size(); ++ei) {
                const int eid = unique_edge_ids[ei];
                ProEdge vr_edge = nullptr;
                CK(ProEdgeInit((ProSolid)board, eid, &vr_edge));
                vr_point_ids_by_edge[eid] = vr_explicit_point_ids;
                for (size_t vi = 0; vi < vr_list.size(); ++vi) {
                    const auto &entry = vr_list[vi];
                    if (entry.contains("ratio") && entry["ratio"].is_number()) {
                        double t = entry["ratio"].get<double>();
                        ProVector xyz_pt = {0.0, 0.0, 0.0};
                        CK(ProEdgeXyzdataEval(vr_edge, t, xyz_pt, nullptr, nullptr, nullptr));
                        std::string pname =
                            lbl_prefix + "_e" + std::to_string(ei) + "_v" + std::to_string(vi);
                        ratio_points.push_back(
                            {{"name", pname},
                             {"position", J::array({xyz_pt[0] * mm_scale, xyz_pt[1] * mm_scale,
                                                    xyz_pt[2] * mm_scale})}});
                        ratio_slots.emplace_back(eid, vi);
                    }
                }
            }
            if (!ratio_points.empty()) {
                std::string pts_lbl = op.at("label").get<std::string>().substr(0, 22) + "_vrpts";
                generic_points(
                    {{"op", "datum_points"}, {"label", pts_lbl}, {"points", ratio_points}});
                int pfid =
                    aliases.contains(pts_lbl) ? aliases[pts_lbl].value("feature_id", -1) : -1;
                if (pfid > 0) {
                    ProFeature pfeat = {};
                    CK(ProFeatureInit((ProSolid)board, pfid, &pfeat));
                    J pids = J::array();
                    CK(ProFeatureGeomitemVisit(&pfeat, PRO_POINT, collect_geom_ids, nullptr,
                                               &pids));
                    for (size_t k = 0; k < ratio_slots.size() && k < pids.size(); ++k) {
                        const auto &slot = ratio_slots[k];
                        vr_point_ids_by_edge[slot.first][slot.second] = pids[k]["id"].get<int>();
                    }
                }
            }
        }
    }

    auto build_round_tree = [&](const std::string &feat_name, const J &refs_array) -> ProElement {
        ProElement root = node(nullptr, PRO_E_FEATURE_TREE);
        integer(root, PRO_E_FEATURE_TYPE, chamfer ? PRO_FEAT_CHAMFER : PRO_FEAT_ROUND);
        text(root, PRO_E_STD_FEATURE_NAME, wide(feat_name).c_str());
        ProElement sets = node(root, PRO_E_RNDCH_SETS);
        for (const auto &refs : refs_array) {
            ProElement set = node(sets, PRO_E_RNDCH_SET);
            if (chamfer) {
                int dimensional_schema = PRO_CHM_D_X_D;
                if (angle_chamfer)
                    dimensional_schema = PRO_CHM_ANG_X_D;
                else if (two_distance_chamfer)
                    dimensional_schema = PRO_CHM_D1_X_D2;
                integer(set, PRO_E_RNDCH_DIMENSIONAL_SCHEMA, dimensional_schema);
                integer(set, PRO_E_RNDCH_CHAMFER_SHAPE, PRO_CHM_TANGENT_LEGS);
            } else if (full_round) {
                // BUG-267: ProRound.h still requires the conic/spine compounds for a full round.
                integer(set, PRO_E_RNDCH_SHAPE_OPTIONS, PRO_ROUND_TYPE_FULL);
                integer(node(set, PRO_E_RNDCH_COMPOUND_CONIC), PRO_E_RNDCH_CONIC_TYPE,
                        PRO_ROUND_CONIC_DISABLE);
                integer(node(set, PRO_E_RNDCH_COMPOUND_SPINE), PRO_E_RNDCH_BALL_SPINE,
                        PRO_ROUND_ROLLING_BALL);
            } else if (variable_round) {
                integer(set, PRO_E_RNDCH_SHAPE_OPTIONS, PRO_ROUND_TYPE_VARIABLE);
                ProElement conic = node(set, PRO_E_RNDCH_COMPOUND_CONIC);
                if (has_conic_rho) {
                    integer(conic, PRO_E_RNDCH_CONIC_TYPE, PRO_ROUND_CONIC_ENABLE);
                    real(conic, PRO_E_RNDCH_CONIC_VALUE, conic_rho);
                    integer(conic, PRO_E_RNDCH_CONIC_DEP_OPT, PRO_ROUND_CONIC_INDEPENDENT);
                } else {
                    integer(conic, PRO_E_RNDCH_CONIC_TYPE,
                            curvature_continuous ? PRO_ROUND_CURV_CONTINUOUS
                                                 : PRO_ROUND_CONIC_DISABLE);
                }
                integer(node(set, PRO_E_RNDCH_COMPOUND_SPINE), PRO_E_RNDCH_BALL_SPINE,
                        PRO_ROUND_ROLLING_BALL);
            } else {
                integer(set, PRO_E_RNDCH_SHAPE_OPTIONS, PRO_ROUND_TYPE_CONSTANT);
                ProElement conic = node(set, PRO_E_RNDCH_COMPOUND_CONIC);
                if (has_conic_rho) {
                    integer(conic, PRO_E_RNDCH_CONIC_TYPE, PRO_ROUND_CONIC_ENABLE);
                    real(conic, PRO_E_RNDCH_CONIC_VALUE, conic_rho);
                    integer(conic, PRO_E_RNDCH_CONIC_DEP_OPT, PRO_ROUND_CONIC_INDEPENDENT);
                } else {
                    integer(conic, PRO_E_RNDCH_CONIC_TYPE,
                            curvature_continuous ? PRO_ROUND_CURV_CONTINUOUS
                                                 : PRO_ROUND_CONIC_DISABLE);
                }
                integer(node(set, PRO_E_RNDCH_COMPOUND_SPINE), PRO_E_RNDCH_BALL_SPINE,
                        PRO_ROUND_ROLLING_BALL);
            }
            ProElement r = node(set, PRO_E_RNDCH_REFERENCES);
            if (full_round) {
                if (refs.contains("edges")) {
                    integer(r, PRO_E_RNDCH_REFERENCE_TYPE, PRO_ROUND_REF_EDGE_EDGE);
                    ProSelection a = resolve(refs["edges"][0]), b = resolve(refs["edges"][1]);
                    ref(r, PRO_E_RNDCH_REFERENCE_EDGE1, a);
                    ref(r, PRO_E_RNDCH_REFERENCE_EDGE2, b);
                    ProSelectionFree(&a);
                    ProSelectionFree(&b);
                } else {
                    integer(r, PRO_E_RNDCH_REFERENCE_TYPE, PRO_ROUND_REF_SURF_SURF);
                    ProSelection a = resolve(refs["surfaces"][0]), b = resolve(refs["surfaces"][1]),
                                 c = resolve(refs["surfaces"][2]);
                    ref(r, PRO_E_RNDCH_REFERENCE_SURFACE1, a);
                    ref(r, PRO_E_RNDCH_REFERENCE_SURFACE2, b);
                    ref(r, PRO_E_RNDCH_REPLACE_SURFACE, c);
                    ProSelectionFree(&a);
                    ProSelectionFree(&b);
                    ProSelectionFree(&c);
                }
            } else if (refs.contains("surfaces")) {
                integer(r, PRO_E_RNDCH_REFERENCE_TYPE, PRO_ROUND_REF_SURF_SURF);
                ProSelection a = resolve(refs["surfaces"][0]), b = resolve(refs["surfaces"][1]);
                ref(r, PRO_E_RNDCH_REFERENCE_SURFACE1, a);
                ref(r, PRO_E_RNDCH_REFERENCE_SURFACE2, b);
                ProSelectionFree(&a);
                ProSelectionFree(&b);
            } else {
                integer(r, PRO_E_RNDCH_REFERENCE_TYPE, PRO_ROUND_REF_EDGE);
                curve_collection_with_propagation(node(r, PRO_E_STD_CURVE_COLLECTION_APPL),
                                                  J::array({refs.at("edge")}), propagate_chain);
            }
            if (!full_round && (angle_chamfer || two_distance_chamfer)) {
                // FEAT-177: a d1_d2 set may carry its own reference_surface; the
                // operation-level value stays the fallback for sets without one.
                const J *face_spec;
                if (two_distance_chamfer && refs.contains("reference_surface"))
                    face_spec = &refs.at("reference_surface");
                else if (angle_chamfer && refs.contains("angle_reference"))
                    face_spec = &refs.at("angle_reference");
                else
                    face_spec = &op.at(angle_chamfer ? "angle_reference" : "reference_surface");
                // FEAT-180: a plane form is disambiguated against the set edge's
                // adjacent faces so a coplanar face split into several patches
                // resolves per edge instead of refusing with "N candidates".
                ProSelection face = resolve_chamfer_reference_surface(*face_spec, refs);
                ref(r, PRO_E_RNDCH_REFERENCE_SURFACE, face);
                ProSelectionFree(&face);
            }
            if (!full_round) {
                ProElement radii_arr = node(set, PRO_E_RNDCH_RADII);
                if (variable_round) {
                    const auto &vr_list = op.at("variable_radii");
                    int cur_eid = -1;
                    if (refs.contains("edge") && refs["edge"].is_object() &&
                        refs["edge"].contains("id") && refs["edge"]["id"].is_number_integer()) {
                        cur_eid = refs["edge"]["id"].get<int>();
                    }
                    auto it_edge_pts = vr_point_ids_by_edge.find(cur_eid);
                    const std::vector<int> &vr_point_ids =
                        (it_edge_pts != vr_point_ids_by_edge.end()) ? it_edge_pts->second
                                                                    : vr_explicit_point_ids;
                    for (size_t vi = 0; vi < vr_list.size(); ++vi) {
                        ProElement radius = node(radii_arr, PRO_E_RNDCH_RADIUS);
                        if (vi < vr_point_ids.size() && vr_point_ids[vi] > 0) {
                            ProModelitem pmi = {};
                            mechdog::raii::ProSelectionHandle psel;
                            CK(ProModelitemInit(board, vr_point_ids[vi], PRO_POINT, &pmi));
                            CK(ProSelectionAlloc(nullptr, &pmi, psel.out()));
                            ref(radius, PRO_E_STD_POINT_COLLECTION_APPL, psel.get());
                        }
                        ProElement leg = node(radius, PRO_E_RNDCH_LEG1);
                        integer(leg, PRO_E_RNDCH_LEG_TYPE, PRO_ROUND_RADIUS_TYPE_VALUE);
                        real(leg, PRO_E_RNDCH_LEG_VALUE, vr_list[vi].at("radius").get<double>());
                    }
                } else {
                    ProElement radius = node(radii_arr, PRO_E_RNDCH_RADIUS),
                               leg = node(radius, PRO_E_RNDCH_LEG1);
                    integer(leg, PRO_E_RNDCH_LEG_TYPE, PRO_ROUND_RADIUS_TYPE_VALUE);
                    if (two_distance_chamfer)
                        real(leg, PRO_E_RNDCH_LEG_VALUE, op.at("distance_1"));
                    else
                        real(leg, PRO_E_RNDCH_LEG_VALUE, op.at("size"));
                    if (angle_chamfer || two_distance_chamfer) {
                        ProElement second_leg = node(radius, PRO_E_RNDCH_LEG2);
                        integer(second_leg, PRO_E_RNDCH_LEG_TYPE, PRO_ROUND_RADIUS_TYPE_VALUE);
                        real(second_leg, PRO_E_RNDCH_LEG_VALUE,
                             op.at(angle_chamfer ? "angle_deg" : "distance_2"));
                    }
                }
            }
        }
        integer(root, PRO_E_RNDCH_ATTACH_TYPE, PRO_ROUND_ATTACHED);
        ProElement trans_arr = node(root, PRO_E_RNDCH_TRANSITIONS);
        if (op.contains("transitions") && op["transitions"].is_array()) {
            for (const auto &tr : op["transitions"]) {
                std::string ttype = tr.value("type", "blend");
                int tval = PRO_ROUND_TRANS_BLEND;
                if (ttype == "intersect")
                    tval = PRO_ROUND_TRANS_INTERSECT;
                else if (ttype == "stop")
                    tval = PRO_ROUND_TRANS_STOP;
                else if (ttype == "continue")
                    tval = PRO_ROUND_TRANS_CONTINUE;
                else if (ttype == "sphere_corner")
                    tval = PRO_ROUND_TRANS_SPHERE_CORNER;
                else if (ttype == "patch")
                    tval = PRO_ROUND_TRANS_PATCH;
                else if (ttype == "rball")
                    tval = PRO_ROUND_TRANS_RBALL;
                ProElement tr_el = node(trans_arr, PRO_E_RNDCH_TRANSITION);
                integer(tr_el, PRO_E_RNDCH_TRANS_TYPE, tval);
                integer(tr_el, PRO_E_RNDCH_TRANS_CAP,
                        tr.value("cap", false) ? PRO_ROUND_CAPPING_SURF_ENABLE
                                               : PRO_ROUND_CAPPING_SURF_DISABLE);
            }
        }
        return root;
    };
    if (reference_mode == "sequential" && multi_ref) {
        const std::string base_label = op.at("label").get<std::string>();
        const double seq_req_size = op.contains("size") && op["size"].is_number()
                                        ? op["size"].get<double>()
                                        : (op.contains("distance_1") && op["distance_1"].is_number()
                                               ? op["distance_1"].get<double>()
                                               : 0.0);
        // BUG-268 / BUG-280 (P1-5): detect all 2*size twin pairs before sequential rounds consume
        // edges.
        const auto pre_deg_pairs =
            !chamfer ? find_all_degenerate_full_round_pairs(resolved_refs, seq_req_size, mm_scale)
                     : std::vector<DegenerateRoundPair>{};
        const bool pre_degenerate_full_round = !pre_deg_pairs.empty();
        const DegenerateRoundPair pre_degenerate =
            pre_degenerate_full_round ? pre_deg_pairs.front() : DegenerateRoundPair{};
        J seq_ids = J::array();
        J per_ref = J::array();
        J per_edge = J::array();
        J failed_per_ref = J::array();
        ProFeature first_feat = {};
        int total_created_surfaces = 0;
        double total_created_area_mm2 = 0.0;
        for (size_t i = 0; i < resolved_refs.size(); ++i) {
            generic_substage("round_sequential_" + std::to_string(i + 1) + "_of_" +
                             std::to_string(resolved_refs.size()));
            const std::string feat_name =
                i == 0 ? base_label : base_label + "_" + std::to_string(i + 1);
            ProElement seq_root = build_round_tree(feat_name, J::array({resolved_refs[i]}));
            ProFeature sf = {};
            bool sf_ok = false;
            std::string sf_err;
            try {
                sf = create(seq_root);
                sf_ok = true;
            } catch (const std::exception &ex) {
                sf_err = ex.what();
            } catch (ProError code) {
                sf_err =
                    "ProFeatureWithoptionsCreate failed with code " + std::to_string((int)code);
            }
            ProElementFree(&seq_root);
            bool sf_healthy = sf_ok && feature_is_healthy_active(&sf);
            if (!sf_healthy && sf_ok) {
                ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS);
                sf_healthy = feature_is_healthy_active(&sf);
            }
            if (!sf_healthy) {
                J diag = {{"reference_mode", "sequential"},
                          {"on_reference_failure", on_ref_fail},
                          {"failed_reference_index", (int)i},
                          {"failed_reference", resolved_refs[i]},
                          {"per_reference_results", per_ref}};
                if (sf.id > 0) {
                    ProFeatStatus st = PRO_FEAT_INVALID;
                    if (ProFeatureStatusGet(&sf, &st) == PRO_TK_NO_ERROR) {
                        diag["feature_status"] = (int)st;
                        diag["feature_status_name"] = round_feat_status_name(st);
                    }
                    delete_feature_quiet(sf.id);
                }
                J edge_diags = diagnose_round_edges(J::array({resolved_refs[i]}), mm_scale);
                if (!edge_diags.empty())
                    diag["edge_diagnostics"] = std::move(edge_diags);
                // BUG-268: report pre-loop 2*size full-round conflict before probing.
                std::string degenerate_guidance;
                if (pre_degenerate_full_round) {
                    degenerate_guidance = degenerate_full_round_guidance(
                        seq_req_size, pre_degenerate, pre_deg_pairs.size());
                    diag["failure_class"] = "degenerate_full_round";
                    diag["guidance"] = degenerate_guidance;
                    diag["degenerate_full_round"] =
                        degenerate_full_round_json(pre_deg_pairs, seq_req_size);
                }
                std::string base =
                    sf_err.empty() ? "round sequential reference failed regeneration" : sf_err;
                std::string msg = base + " at sequential reference_index=" + std::to_string(i) +
                                  " of " + std::to_string(resolved_refs.size());
                if (pre_degenerate_full_round)
                    msg += ", failure_class=degenerate_full_round; " + degenerate_guidance;
                if (skip_failed) {
                    // FEAT-130 / BUG-279 (P1-2): record the failure with per-edge status
                    // and classified reason and continue with the next reference.
                    int eid = -1;
                    edge_ref_id(resolved_refs[i], eid);
                    const std::string skip_reason = classify_skipped_edge_reason(
                        eid, seq_req_size,
                        diag.contains("edge_diagnostics") ? diag["edge_diagnostics"] : J::array(),
                        pre_deg_pairs);
                    J failure = {{"index", (int)i},
                                 {"edge_id", eid >= 0 ? J(eid) : J(nullptr)},
                                 {"reference", resolved_refs[i]},
                                 {"status", "failed"},
                                 {"reason", skip_reason},
                                 {"error", msg}};
                    if (diag.contains("feature_status_name"))
                        failure["feature_status_name"] = diag["feature_status_name"];
                    if (diag.contains("edge_diagnostics"))
                        failure["edge_diagnostics"] = diag["edge_diagnostics"];
                    failed_per_ref.push_back(std::move(failure));
                    per_edge.push_back({{"index", (int)i},
                                        {"edge_id", eid >= 0 ? J(eid) : J(nullptr)},
                                        {"status", "failed"},
                                        {"reason", skip_reason},
                                        {"error", base}});
                    continue;
                }
                // BUG-264: probe every not-yet-attempted reference (the failed one
                // included) so the refusal names each edge that fails individually and
                // proves the remaining ones succeed without them. Sequential features
                // are per-edge, so per_ref entries already succeeded individually.
                if (!pre_degenerate_full_round) {
                    try {
                        J rest = J::array();
                        for (size_t k = i; k < resolved_refs.size(); ++k)
                            rest.push_back(resolved_refs[k]);
                        J probe = probe_round_references(rest, rest, build_round_tree);
                        diag["reference_probe"] = probe;
                        std::vector<int> removable = {(int)i};
                        if (probe.contains("failed_indices") &&
                            probe.at("failed_indices").is_array()) {
                            for (const auto &fi : probe.at("failed_indices")) {
                                const int abs_idx = fi.get<int>() + (int)i;
                                if (abs_idx != (int)i)
                                    removable.push_back(abs_idx);
                            }
                        }
                        auto int_list = [](const J &arr) {
                            std::string s;
                            for (const auto &v : arr) {
                                if (!s.empty())
                                    s += ",";
                                s += std::to_string(v.get<int>());
                            }
                            return s.empty() ? std::string("(none)") : s;
                        };
                        if (removable.size() > 1) {
                            diag["removable_reference_indices"] = J(removable);
                            J removable_ids = J::array();
                            for (int idx : removable) {
                                const J &rr = resolved_refs[(size_t)idx];
                                if (rr.contains("edge") && rr.at("edge").is_object() &&
                                    rr.at("edge").contains("id"))
                                    removable_ids.push_back(rr.at("edge").at("id"));
                            }
                            msg += "; individual probes: " +
                                   std::to_string(resolved_refs.size() - removable.size()) +
                                   " of " + std::to_string(resolved_refs.size()) +
                                   " references succeed; failing edge ids " +
                                   int_list(removable_ids) + " (indices " + int_list(J(removable)) +
                                   ") — remove those references, or rerun with "
                                   "on_reference_failure='skip_failed' to keep the surviving edges";
                        } else {
                            msg +=
                                "; individual probes confirm this is the only failing reference — "
                                "rerun with on_reference_failure='skip_failed' to keep the other " +
                                std::to_string(resolved_refs.size() - 1) + " edges";
                        }
                    } catch (...) {
                    }
                }
                stage_operation_result({{"round_failure", diag},
                                        {"failed_reference_index", (int)i},
                                        {"failed_reference", resolved_refs[i]}});
                throw std::runtime_error(msg);
            }
            if (seq_ids.empty())
                first_feat = sf;
            seq_ids.push_back(sf.id);
            // BUG-333: verify solid mass properties and created surfaces stay valid after each
            // sequential round so degenerate/self-overlapping fillets are caught immediately.
            ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS);
            J metrics = collect_created_surface_metrics(sf, mm_scale, false);
            ProMassProperty post_mp = {};
            const ProError post_mp_code = ProSolidMassPropertyWithDensityGet(
                (ProSolid)board, nullptr, PRO_MP_DENS_USE_ALWAYS, 1.0, &post_mp);
            const int eval_failed = metrics.value("created_surface_eval_failed_count", 0);
            if (post_mp_code != PRO_TK_NO_ERROR || !std::isfinite(post_mp.volume) ||
                post_mp.volume <= 0.0 || eval_failed > 0) {
                delete_feature_quiet(sf.id);
                J deg_diag = {{"reference_mode", "sequential"},
                              {"failed_reference_index", (int)i},
                              {"failure_class", "degenerate_round_geometry"},
                              {"mass_property_code", (int)post_mp_code},
                              {"created_surface_eval_failed_count", eval_failed},
                              {"guidance",
                               "Round created degenerate/self-overlapping solid geometry "
                               "(mass property or surface evaluation failed); reduce the radius "
                               "below opposing valley or adjacent surface width."}};
                stage_operation_result({{"round_failure", deg_diag}});
                throw std::runtime_error(
                    "round produced degenerate/self-overlapping geometry at sequential "
                    "reference_index=" +
                    std::to_string(i) +
                    " (mass_property_code=" + std::to_string((int)post_mp_code) +
                    ", surface_eval_failed=" + std::to_string(eval_failed) +
                    "); reduce the round radius");
            }
            total_created_surfaces += metrics.value("created_surface_count", 0);
            if (metrics.contains("created_surface_area_mm2") &&
                metrics["created_surface_area_mm2"].is_number())
                total_created_area_mm2 += metrics["created_surface_area_mm2"].get<double>();
            int succ_eid = -1;
            edge_ref_id(resolved_refs[i], succ_eid);
            per_ref.push_back(
                {{"index", (int)i},
                 {"edge_id", succ_eid >= 0 ? J(succ_eid) : J(nullptr)},
                 {"feature_id", sf.id},
                 {"feature_name", feat_name},
                 {"status", "succeeded"},
                 {"created_surface_count", metrics.value("created_surface_count", 0)}});
            per_edge.push_back({{"index", (int)i},
                                {"edge_id", succ_eid >= 0 ? J(succ_eid) : J(nullptr)},
                                {"status", "succeeded"},
                                {"feature_id", sf.id}});
        }
        if (skip_failed && !failed_per_ref.empty() && seq_ids.empty()) {
            // FEAT-130: nothing survived the skip_failed pass — fail the op with the
            // full per-reference evidence instead of silently returning an empty set.
            J diag = {{"reference_mode", "sequential"},
                      {"on_reference_failure", on_ref_fail},
                      {"per_edge", per_edge},
                      {"failed_references", failed_per_ref},
                      {"per_reference_results", per_ref}};
            stage_operation_result({{"round_failure", diag}});
            throw std::runtime_error(
                "round sequential references all failed (" + std::to_string(failed_per_ref.size()) +
                "/" + std::to_string(resolved_refs.size()) +
                "); see operations[...].round_failure.failed_references for per-edge evidence");
        }
        remember(op, first_feat, {{"sequential_feature_ids", seq_ids}});
        const int dedup_dropped = round_preview::append_dedup_per_edge(dedup_receipt, per_edge);
        J details = {{"reference_mode", "sequential"},
                     {"sequential_feature_ids", seq_ids},
                     {"per_edge", per_edge},
                     {"per_reference_results", per_ref},
                     {"requested_reference_count", requested_ref_count},
                     {"executed_reference_count", (int)resolved_refs.size()},
                     {"created_surface_count", total_created_surfaces},
                     {"created_surface_area_mm2", total_created_area_mm2}};
        if (dedup_dropped > 0)
            details["deduplicated_reference_count"] = dedup_dropped;
        if (op.contains("size") && !op["size"].is_null())
            details["size"] = op.at("size");
        if (two_distance_chamfer) {
            details["distance_1"] = op.at("distance_1");
            details["distance_2"] = op.at("distance_2");
        }
        if (angle_chamfer)
            details["angle_deg"] = op.at("angle_deg");
        if (skip_failed && !selector_failed_refs.empty()) {
            for (const auto &sf_entry : selector_failed_refs) {
                failed_per_ref.push_back(sf_entry);
                per_edge.push_back(sf_entry);
            }
        }
        if (skip_failed && !failed_per_ref.empty()) {
            J deg = {
                {"reference_mode", "sequential"},
                {"on_reference_failure", "skip_failed"},
                {"applied_feature_count", (int)seq_ids.size()},
                {"created_reference_count", (int)seq_ids.size()},
                {"skipped_reference_count", (int)failed_per_ref.size()},
                {"degradation_reason", "some_references_failed_in_sequential_skip_failed_mode"},
                {"per_edge", per_edge},
                {"failed_references", failed_per_ref}};
            if (pre_degenerate_full_round)
                deg["degenerate_full_round_pairs"] = degenerate_pairs_json(pre_deg_pairs);
            details.update(deg);
            details["degraded"] = true;
            stage_operation_result({{"round_degradation", std::move(deg)}});
        }
        if (curvature_continuous)
            details["curvature_continuous"] = true;
        if (!dedup_receipt.empty())
            details["deduplicated_same_circle_refs"] = dedup_receipt;
        if (!g1_report.empty())
            details["g1_prefilter"] = g1_report;
        return details;
    }
    ProElement root = build_round_tree(op.at("label").get<std::string>(), resolved_refs);
    ProFeature f = {};
    bool created_ok = false;
    std::string create_err;
    try {
        f = create(root);
        created_ok = true;
    } catch (const std::exception &ex) {
        create_err = ex.what();
    } catch (ProError code) {
        create_err = "ProFeatureWithoptionsCreate failed with code " + std::to_string((int)code);
    }
    ProElementFree(&root);
    bool healthy = created_ok && feature_is_healthy_active(&f);
    if (!healthy && created_ok) {
        ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS);
        healthy = feature_is_healthy_active(&f);
    }
    if (!healthy && skip_failed && multi_ref) {
        // FEAT-130: the combined single-feature set failed with on_reference_failure=
        // 'skip_failed' — salvage by rebuilding the set edge-by-edge and keeping every
        // reference that regenerates on its own.
        if (f.id > 0)
            delete_feature_quiet(f.id);
        f = {};
        const std::string base_label = op.at("label").get<std::string>();
        const double salv_req_size =
            op.contains("size") && op["size"].is_number() ? op["size"].get<double>() : 0.0;
        const auto salv_deg_pairs =
            !chamfer ? find_all_degenerate_full_round_pairs(resolved_refs, salv_req_size, mm_scale)
                     : std::vector<DegenerateRoundPair>{};
        J salvage_ids = J::array();
        J salvage_per_edge = J::array();
        J salvage_failed = J::array();
        ProFeature salvage_first = {};
        int salvage_surfaces = 0;
        double salvage_area = 0.0;
        for (size_t i = 0; i < resolved_refs.size(); ++i) {
            generic_substage("round_salvage_" + std::to_string(i + 1) + "_of_" +
                             std::to_string(resolved_refs.size()));
            const std::string feat_name =
                i == 0 ? base_label : base_label + "_" + std::to_string(i + 1);
            ProElement s_root = build_round_tree(feat_name, J::array({resolved_refs[i]}));
            ProFeature rf = {};
            bool rf_ok = false;
            std::string rf_err;
            try {
                rf = create(s_root);
                rf_ok = true;
            } catch (const std::exception &ex) {
                rf_err = ex.what();
            } catch (ProError code) {
                rf_err =
                    "ProFeatureWithoptionsCreate failed with code " + std::to_string((int)code);
            }
            ProElementFree(&s_root);
            bool rf_healthy = rf_ok && feature_is_healthy_active(&rf);
            if (!rf_healthy && rf_ok) {
                ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS);
                rf_healthy = feature_is_healthy_active(&rf);
            }
            int eid = -1;
            edge_ref_id(resolved_refs[i], eid);
            if (rf_healthy) {
                if (salvage_ids.empty())
                    salvage_first = rf;
                salvage_ids.push_back(rf.id);
                J metrics = collect_created_surface_metrics(rf, mm_scale, false);
                salvage_surfaces += metrics.value("created_surface_count", 0);
                if (metrics.contains("created_surface_area_mm2") &&
                    metrics["created_surface_area_mm2"].is_number())
                    salvage_area += metrics["created_surface_area_mm2"].get<double>();
                salvage_per_edge.push_back({{"index", (int)i},
                                            {"edge_id", eid >= 0 ? J(eid) : J(nullptr)},
                                            {"status", "succeeded"},
                                            {"feature_id", rf.id}});
            } else {
                if (rf.id > 0)
                    delete_feature_quiet(rf.id);
                J ed = J::array();
                try {
                    ed = diagnose_round_edges(J::array({resolved_refs[i]}), mm_scale);
                } catch (...) {
                }
                const std::string skip_reason =
                    classify_skipped_edge_reason(eid, salv_req_size, ed, salv_deg_pairs);
                const std::string err_text =
                    rf_err.empty() ? "round reference failed regeneration" : rf_err;
                J failure = {{"index", (int)i},
                             {"edge_id", eid >= 0 ? J(eid) : J(nullptr)},
                             {"reference", resolved_refs[i]},
                             {"status", "failed"},
                             {"reason", skip_reason},
                             {"error", err_text}};
                if (!ed.empty())
                    failure["edge_diagnostics"] = std::move(ed);
                salvage_failed.push_back(std::move(failure));
                salvage_per_edge.push_back({{"index", (int)i},
                                            {"edge_id", eid >= 0 ? J(eid) : J(nullptr)},
                                            {"status", "failed"},
                                            {"reason", skip_reason},
                                            {"error", err_text}});
            }
        }
        if (!salvage_ids.empty()) {
            if (!selector_failed_refs.empty()) {
                for (const auto &sf_entry : selector_failed_refs) {
                    salvage_failed.push_back(sf_entry);
                    salvage_per_edge.push_back(sf_entry);
                }
            }
            remember(op, salvage_first, {{"sequential_feature_ids", salvage_ids}});
            const std::string deg_reason =
                create_err.empty() ? "single_feature_regeneration_failed_salvaged_per_edge"
                                   : ("single_feature_failed: " + create_err);
            J deg = {{"reference_mode", "single_feature"},
                     {"on_reference_failure", "skip_failed"},
                     {"degraded_to_per_edge", true},
                     {"applied_feature_count", (int)salvage_ids.size()},
                     {"created_reference_count", (int)salvage_ids.size()},
                     {"skipped_reference_count", (int)salvage_failed.size()},
                     {"degradation_reason", deg_reason},
                     {"per_edge", salvage_per_edge},
                     {"failed_references", salvage_failed}};
            J details = deg;
            details["size"] = op.contains("size") ? op.at("size") : J(nullptr);
            details["degraded"] = true;
            details["sequential_feature_ids"] = salvage_ids;
            details["created_surface_count"] = salvage_surfaces;
            details["created_surface_area_mm2"] = salvage_area;
            if (curvature_continuous)
                details["curvature_continuous"] = true;
            stage_operation_result({{"round_degradation", std::move(deg)}});
            if (!g1_report.empty())
                details["g1_prefilter"] = g1_report;
            return details;
        }
        // Nothing survived: fall through to the full failure classification below with
        // the original combined-feature error context.
    }
    if (!healthy) {
        J diag = J::object();
        if (f.id > 0) {
            ProFeatStatus st = PRO_FEAT_INVALID;
            ProBoolean inc = PRO_B_FALSE;
            if (ProFeatureStatusGet(&f, &st) == PRO_TK_NO_ERROR) {
                diag["feature_status"] = (int)st;
                diag["feature_status_name"] = round_feat_status_name(st);
            }
            if (ProFeatureIsIncomplete(&f, &inc) == PRO_TK_NO_ERROR)
                diag["feature_incomplete"] = (inc == PRO_B_TRUE);
            delete_feature_quiet(f.id);
        }
        J edge_diags = diagnose_round_edges(resolved_refs, mm_scale);
        if (!edge_diags.empty()) {
            diag["edge_diagnostics"] = edge_diags;
            double req_size = 0.0;
            if (op.contains("size") && op["size"].is_number())
                req_size = op["size"].get<double>();
            else if (op.contains("distance_1") && op["distance_1"].is_number())
                req_size = op["distance_1"].get<double>();
            std::string failure_class = "kernel_rejected";
            std::string guidance;
            J adj_surf_ids = J::array();
            for (const auto &ed : edge_diags) {
                if (ed.contains("adjacent_surfaces") && ed["adjacent_surfaces"].is_array()) {
                    for (const auto &sf : ed["adjacent_surfaces"])
                        if (sf.is_object() && sf.contains("id") && sf["id"].is_number_integer())
                            adj_surf_ids.push_back(sf["id"].get<int>());
                }
                if (ed.contains("dihedral_angle_deg") && ed["dihedral_angle_deg"].is_number()) {
                    double dih = ed["dihedral_angle_deg"].get<double>();
                    if (dih < 1.0 || dih > 179.0) {
                        failure_class = "tangent_intersection";
                        guidance =
                            "Adjacent faces meet tangentially (dihedral_deg ~ 0 or 180), so a "
                            "constant-radius solid round is geometrically not applicable here; "
                            "use surface_trim + surface_round + solidify, a sweep, or bake the "
                            "blend into the driving sketch.";
                        break;
                    }
                }
                double min_adj = -1.0;
                for (const char *vk : {"start_vertex", "end_vertex"}) {
                    if (ed.contains(vk) && ed[vk].is_object() &&
                        ed[vk].contains("min_adjacent_edge_mm") &&
                        ed[vk]["min_adjacent_edge_mm"].is_number()) {
                        double v = ed[vk]["min_adjacent_edge_mm"].get<double>();
                        if (min_adj < 0.0 || v < min_adj)
                            min_adj = v;
                    }
                }
                if (req_size > 0.0 && min_adj > 0.0 && req_size >= min_adj) {
                    failure_class = "radius_too_large";
                    const double max_est =
                        round_preview::conservative_max_feasible_size_mm(min_adj);
                    diag["limiting_geometry_mm"] = min_adj;
                    diag["max_feasible_size_mm"] = max_est;
                    char buf[320];
                    std::snprintf(
                        buf, sizeof(buf),
                        "Requested size (%.4g mm) meets or exceeds min_adjacent_edge_mm (%.4g mm); "
                        "try max_feasible_size_mm<=%.4g mm or split high-risk edges into separate "
                        "ops.",
                        req_size, min_adj, max_est);
                    guidance = buf;
                }
                // BUG-271: check adjacent surface effective width for closed circular edges.
                double surf_limit = -1.0;
                double surf_max_est = -1.0;
                round_preview::classify_surface_width_oversize(
                    ed, req_size, failure_class, guidance, &surf_limit, &surf_max_est);
                if (surf_limit > 0.0 && surf_max_est > 0.0) {
                    diag["limiting_geometry_mm"] = surf_limit;
                    diag["max_feasible_size_mm"] = surf_max_est;
                }
            }
            round_preview::append_adjacent_fillet_guidance(edge_diags, failure_class, guidance,
                                                           chamfer, propagate_chain);
            if (!chamfer && !full_round) {
                const J open_chains =
                    find_open_tangent_chain_warnings(resolved_refs, inspection(), mm_scale);
                if (!open_chains.empty()) {
                    diag["open_tangent_chain_detected"] = true;
                    diag["open_tangent_chains"] = open_chains;
                    std::vector<int> missing_all;
                    for (const auto &w : open_chains) {
                        if (w.contains("missing_tangent_neighbor_ids") &&
                            w["missing_tangent_neighbor_ids"].is_array()) {
                            for (const auto &mid : w["missing_tangent_neighbor_ids"]) {
                                if (mid.is_number_integer())
                                    missing_all.push_back(mid.get<int>());
                            }
                        }
                    }
                    std::sort(missing_all.begin(), missing_all.end());
                    missing_all.erase(std::unique(missing_all.begin(), missing_all.end()),
                                      missing_all.end());
                    diag["missing_tangent_neighbor_ids"] = J(missing_all);
                    if (failure_class == "kernel_rejected" || failure_class == "radius_too_large") {
                        const std::string chain_hint =
                            propagate_chain
                                ? "round.propagate='chain' was active, yet G1-tangent neighbor "
                                  "edge(s) " +
                                      J(missing_all).dump() +
                                      " remained unselected; pass the explicit neighbor edge IDs "
                                      "with deduplicate_same_circle=false or use "
                                      "edge_filter.propagate_tangent_chain=true, or check whether "
                                      "the requested radius exceeds adjacent surface/torus limits."
                                : "Selected edge(s) stop at a G1-tangent seam/split with "
                                  "unselected tangent neighbor edge(s) " +
                                      J(missing_all).dump() +
                                      "; set edge_filter.propagate_tangent_chain=true, "
                                      "round.propagate='chain', "
                                      "or include the missing tangent neighbor edge(s) (with "
                                      "deduplicate_same_circle=false when supplying both halves "
                                      "of a seam-split circle).";
                        guidance = guidance.empty() ? chain_hint : (guidance + " " + chain_hint);
                    }
                }
            }
            diag["failure_class"] = failure_class;
            if (!guidance.empty())
                diag["guidance"] = guidance;
            if (!adj_surf_ids.empty())
                diag["adjacent_surface_ids"] = adj_surf_ids;
        }
        // BUG-268: override the generic classification when the requested size
        // consumes the full width between two selected edges. That is a
        // geometric full round; telling the caller to shrink the radius or
        // switch reference_mode sends them in circles.
        double degenerate_size = 0.0;
        if (op.contains("size") && op["size"].is_number())
            degenerate_size = op["size"].get<double>();
        else if (op.contains("distance_1") && op["distance_1"].is_number())
            degenerate_size = op["distance_1"].get<double>();
        const auto deg_pairs =
            !chamfer
                ? find_all_degenerate_full_round_pairs(resolved_refs, degenerate_size, mm_scale)
                : std::vector<DegenerateRoundPair>{};
        const bool degenerate_full_round = !deg_pairs.empty();
        if (degenerate_full_round) {
            const std::string degenerate_guidance = degenerate_full_round_guidance(
                degenerate_size, deg_pairs.front(), deg_pairs.size());
            diag["failure_class"] = "degenerate_full_round";
            diag["guidance"] = degenerate_guidance;
            diag["degenerate_full_round"] = degenerate_full_round_json(deg_pairs, degenerate_size);
        }
        if (multi_ref) {
            J probe = probe_round_references(resolved_refs, op.at("references"), build_round_tree);
            diag.update(probe);
            J staged = {{"round_failure", diag}};
            std::string suffix;
            if (probe.contains("failed_reference_index")) {
                staged["failed_reference_index"] = probe["failed_reference_index"];
                staged["failed_reference"] = probe["failed_reference"];
                suffix = "; isolated failed_reference_index=" +
                         std::to_string(probe["failed_reference_index"].get<int>()) +
                         ", failed_indices=" + probe["failed_indices"].dump();
            } else if (degenerate_full_round) {
                suffix = "; all " + std::to_string(probe["probed_count"].get<int>()) +
                         " references succeeded individually";
            } else {
                suffix = "; all " + std::to_string(probe["probed_count"].get<int>()) +
                         " references succeeded individually (interaction conflict between sets" +
                         (chamfer ? ")" : "; retry with reference_mode='sequential')");
            }
            if (degenerate_full_round && diag.contains("guidance") && diag["guidance"].is_string())
                suffix += "; " + diag["guidance"].get<std::string>();
            stage_operation_result(staged);
            std::string base =
                create_err.empty()
                    ? std::string(chamfer ? "chamfer" : "round") +
                          " feature failed regeneration across multiple reference sets"
                    : create_err;
            throw std::runtime_error(base + suffix);
        }
        // BUG-279 (P1-2): surface_type='full_round' uses {edges:[e1,e2]} or
        // {surfaces:[s1,s2,s3]}, which diagnose_round_edges() skips. Populate
        // full_round_diagnostics so full_round failures report measured edge
        // distance, shared band surface(s), and actionable guidance.
        if (full_round && !resolved_refs.empty()) {
            J fr_diag = diagnose_full_round_reference(resolved_refs[0], mm_scale);
            if (!fr_diag.empty()) {
                diag["full_round_diagnostics"] = fr_diag;
                diag["failure_class"] = "full_round_regeneration_failed";
                if (fr_diag.contains("edge_diagnostics"))
                    diag["edge_diagnostics"] = fr_diag["edge_diagnostics"];
            }
        }
        // BUG-271: single-reference failure records failed_reference_index=0 & native_error_code.
        stage_operation_result(
            round_preview::build_single_ref_staged_failure(diag, resolved_refs, create_err));
        std::string base = create_err.empty() ? std::string(chamfer ? "chamfer" : "round") +
                                                    " feature failed regeneration"
                                              : create_err;
        if (full_round && diag.contains("full_round_diagnostics")) {
            base += format_full_round_error_suffix(diag["full_round_diagnostics"]);
        } else if (diag.contains("edge_diagnostics") && !diag["edge_diagnostics"].empty()) {
            const J &e0 = diag["edge_diagnostics"][0];
            base += " (failed_reference_index=0, edge " + std::to_string(e0.value("edge_id", -1)) +
                    ", length_mm=" + std::to_string(e0.value("length_mm", 0.0));
            if (e0.contains("dihedral_angle_deg"))
                base += ", dihedral_deg=" + std::to_string(e0["dihedral_angle_deg"].get<double>());
            if (diag.contains("failure_class") && diag["failure_class"].is_string())
                base += ", failure_class=" + diag["failure_class"].get<std::string>();
            base += "; see operations[" + std::to_string(operation_position) +
                    "].round_failure.edge_diagnostics in native_result.json)";
            if (diag.contains("guidance") && diag["guidance"].is_string())
                base += " " + diag["guidance"].get<std::string>();
        }
        throw std::runtime_error(base);
    }
    remember(op, f);
    J details = J::object();
    // Feedback 2026-12-03 Item 5: explicitly record whether the edges were solved
    // together as one continuous set (with automatic corner transitions) or as a
    // single discrete edge.
    details["solving_mode"] = multi_ref ? "single_set_chain" : "single_edge";
    details["reference_count"] = (int)resolved_refs.size();
    // BUG-279 (P1-2): always emit per_edge receipt for edge-based rounds so
    // callers have a uniform per-edge contract across clean and skip_failed paths.
    if (!chamfer && !full_round) {
        J clean_per_edge = J::array();
        for (size_t i = 0; i < resolved_refs.size(); ++i) {
            int eid = -1;
            edge_ref_id(resolved_refs[i], eid);
            clean_per_edge.push_back({{"index", (int)i},
                                      {"edge_id", eid >= 0 ? J(eid) : J(nullptr)},
                                      {"status", "succeeded"},
                                      {"feature_id", f.id}});
        }
        details["per_edge"] = std::move(clean_per_edge);
    }
    if (two_distance_chamfer) {
        details["chamfer_type"] = "d1_d2";
        details["distance_1"] = op.at("distance_1");
        details["distance_2"] = op.at("distance_2");
    } else {
        // BUG-267: a full round has no radius element; the optional size is an
        // echo only (and may be absent from plan operations).
        if (op.contains("size") && op["size"].is_number())
            details["size"] = op["size"];
        if (full_round) {
            details["surface_type"] = "full_round";
            details["round_kind"] = "full";
        }
        if (angle_chamfer) {
            details["chamfer_type"] = "distance_angle";
            details["angle_deg"] = op.at("angle_deg");
        } else if (chamfer) {
            details["chamfer_type"] = "equal_distance";
        }
    }
    if (chamfer && op.contains("propagate"))
        details["propagate"] = op["propagate"];
    if (!chamfer && has_conic_rho) {
        details["conic_rho"] = conic_rho;
        ProElement tree = nullptr;
        if (ProFeatureElemtreeExtract(&f, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &tree) ==
            PRO_TK_NO_ERROR) {
            struct ConicRead {
                bool has_type = false;
                int type_val = 0;
                bool has_val = false;
                double conic_val = 0.0;
            } cread;
            ProElemtreeElementVisit(
                tree, nullptr, nullptr,
                [](ProElement, ProElement elem, ProElempath, ProAppData data) -> ProError {
                    auto *c = (ConicRead *)data;
                    ProElemId id = (ProElemId)0;
                    if (ProElementIdGet(elem, &id) != PRO_TK_NO_ERROR)
                        return PRO_TK_NO_ERROR;
                    if ((int)id == PRO_E_RNDCH_CONIC_TYPE && !c->has_type) {
                        if (ProElementIntegerGet(elem, nullptr, &c->type_val) == PRO_TK_NO_ERROR)
                            c->has_type = true;
                    } else if ((int)id == PRO_E_RNDCH_CONIC_VALUE && !c->has_val) {
                        if (ProElementDoubleGet(elem, nullptr, &c->conic_val) == PRO_TK_NO_ERROR)
                            c->has_val = true;
                    }
                    return PRO_TK_NO_ERROR;
                },
                &cread);
            ProFeatureElemtreeFree(&f, tree);
            if (cread.has_type)
                details["native_conic_type"] = cread.type_val;
            if (cread.has_val)
                details["native_conic_value"] = cread.conic_val;
        }
    }
    if (!chamfer && curvature_continuous) {
        details["curvature_continuous"] = true;
        details["g2_verification"] = measure_g2_round_verification(f, mm_scale);
    }
    // BUG-281 (P1-3): regenerate solid before evaluating newly created round/chamfer
    // surface areas so PRO_FEAT_CR_DO_NOT_DISPLAY or full-thickness rounds never report 0.0.
    ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS);
    J created_metrics = collect_created_surface_metrics(f, mm_scale, chamfer);
    // BUG-333: catch degenerate/self-overlapping solid rounds immediately before returning success.
    if (!chamfer) {
        ProMassProperty post_mp = {};
        const ProError post_mp_code = ProSolidMassPropertyWithDensityGet(
            (ProSolid)board, nullptr, PRO_MP_DENS_USE_ALWAYS, 1.0, &post_mp);
        const int eval_failed = created_metrics.value("created_surface_eval_failed_count", 0);
        if (post_mp_code != PRO_TK_NO_ERROR || !std::isfinite(post_mp.volume) ||
            post_mp.volume <= 0.0 || eval_failed > 0) {
            delete_feature_quiet(f.id);
            J deg_diag = {{"failure_class", "degenerate_round_geometry"},
                          {"mass_property_code", (int)post_mp_code},
                          {"created_surface_eval_failed_count", eval_failed},
                          {"guidance",
                           "Round created degenerate/self-overlapping solid geometry (mass "
                           "property or surface evaluation failed); reduce the radius below "
                           "opposing valley distance or adjacent surface width."}};
            stage_operation_result({{"round_failure", deg_diag}});
            throw std::runtime_error(
                "round produced degenerate/self-overlapping geometry (mass_property_code=" +
                std::to_string((int)post_mp_code) + ", surface_eval_failed=" +
                std::to_string(eval_failed) + "); reduce the round radius");
        }
    }
    details.update(created_metrics);
    details["reference_application"] = round_reference_application(f, (int)resolved_refs.size());
    if (skip_failed && !selector_failed_refs.empty()) {
        J pe = details.contains("per_edge") && details["per_edge"].is_array() ? details["per_edge"]
                                                                              : J::array();
        for (const auto &sf_entry : selector_failed_refs)
            pe.push_back(sf_entry);
        J deg = {{"reference_mode", "single_feature"},
                 {"on_reference_failure", "skip_failed"},
                 {"applied_feature_count", 1},
                 {"created_reference_count", (int)resolved_refs.size()},
                 {"skipped_reference_count", (int)selector_failed_refs.size()},
                 {"degradation_reason",
                  "some_references_failed_selector_resolution_in_skip_failed_mode"},
                 {"per_edge", pe},
                 {"failed_references", selector_failed_refs}};
        details.update(deg);
        details["degraded"] = true;
        stage_operation_result({{"round_degradation", std::move(deg)}});
    }
    if (!dedup_receipt.empty())
        details["deduplicated_same_circle_refs"] = dedup_receipt;
    if (!g1_report.empty())
        details["g1_prefilter"] = g1_report;
    return details;
}
