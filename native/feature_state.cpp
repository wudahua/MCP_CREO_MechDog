#include "pch.h"
#include "toolkit_raii.h"
#include "generic_api.h"
#include "inspection_units.h"
#include "assembly_units.h"
// Part feature lifecycle: delete / suppress / resume with explicit targets.
//
// Included by native/generic.cpp after the shared helpers. The Python layer
// already resolves the same rules against the saved inspection; everything
// here is re-checked against the live model before Toolkit is called, so a
// stale registry or a forged target cannot reach the feature tree.
#include <filesystem>
#include <map>
#include <set>
#include <string>

static std::string feature_state_label_for(int id) {
    for (auto it = aliases.begin(); it != aliases.end(); ++it) {
        if (!it.value().is_object())
            continue;
        auto value = it.value().find("feature_id");
        if (value != it.value().end() && value.value().is_number_integer() &&
            value.value().get<int>() == id)
            return it.key();
    }
    return std::string();
}

static const char *feature_state_job_id() {
    static std::string value = utf8(std::filesystem::path(generic_job).filename().wstring());
    return value.c_str();
}

static int feature_state_flag(const J &feature, const char *key) {
    if (!feature.contains(key) || !feature[key].is_number_integer())
        return -1;
    return feature[key].get<int>();
}

static bool feature_state_member(const J &feature) {
    return feature_state_flag(feature, "group_status") == PRO_GROUP_MEMBER ||
           feature_state_flag(feature, "pattern_status") == PRO_PATTERN_MEMBER ||
           feature_state_flag(feature, "grppattern_status") == PRO_GRP_PATTERN_MEMBER;
}

static int feature_state_target_id(const J &target) {
    if (target.is_number_integer())
        return target.get<int>();
    if (!target.is_string())
        throw std::runtime_error(
            "feature_state targets must be feature labels or nonnegative feature IDs");
    std::string label = target.get<std::string>();
    if (!label.empty() && label.find_first_not_of("0123456789") == std::string::npos) {
        errno = 0;
        char *end = nullptr;
        long long id = std::strtoll(label.c_str(), &end, 10);
        if (!errno && end && !*end && id >= 0 && id <= 2147483647LL)
            return (int)id;
        throw std::runtime_error("feature_state target ID is not a nonnegative 32-bit integer: " +
                                 label);
    }
    if (feature_tombstones.contains(label))
        throw std::runtime_error("Feature label '" + label +
                                 "' is a tombstone of a deleted feature; deleted labels cannot "
                                 "be reused or referenced");
    if (const J *entry = alias_entry(label))
        return entry->at("feature_id").get<int>();
    throw std::runtime_error("Unknown feature label: " + label +
                             "; inspect the model and use a registered label or a native "
                             "feature ID");
}

static void feature_state_remove_suppression(int id) {
    for (auto it = suppressed_features.begin(); it != suppressed_features.end();) {
        if (it.value().is_object() && it.value().contains("feature_id") &&
            it.value()["feature_id"].is_number_integer() &&
            it.value()["feature_id"].get<int>() == id)
            it = suppressed_features.erase(it);
        else
            ++it;
    }
    recorded_suppressed.erase(id);
}

static void feature_state_forget_aliases(int id) {
    for (auto it = aliases.begin(); it != aliases.end();) {
        if (it.value().is_object() && it.value().contains("feature_id") &&
            it.value()["feature_id"].is_number_integer() &&
            it.value()["feature_id"].get<int>() == id)
            it = aliases.erase(it);
        else
            ++it;
    }
}

static void feature_state_add_tombstone(int id, const J &feature) {
    std::string label = feature_state_label_for(id);
    J entry = {{"feature_id", id},
               {"label", label.empty() ? J(nullptr) : J(label)},
               {"name", feature.value("name", "")},
               {"type_name", feature.value("type_name", "")},
               {"job_id", feature_state_job_id()}};
    feature_tombstones[label.empty() ? "#" + std::to_string(id) : label] = entry;
    feature_state_remove_suppression(id);
    feature_state_forget_aliases(id);
}

static void feature_state_record_suppression(int id, const J &feature) {
    std::string label = feature_state_label_for(id);
    J entry = {{"feature_id", id},
               {"label", label.empty() ? J(nullptr) : J(label)},
               {"name", feature.value("name", "")},
               {"type_name", feature.value("type_name", "")},
               {"job_id", feature_state_job_id()}};
    feature_state_remove_suppression(id);
    suppressed_features[label.empty() ? "#" + std::to_string(id) : label] = entry;
    recorded_suppressed.insert(id);
}

static J feature_state_snapshot(const J *feature) {
    if (!feature)
        return {{"present", false},      {"status", nullptr}, {"suppressed", nullptr},
                {"incomplete", nullptr}, {"name", nullptr},   {"type_name", nullptr}};
    int status = feature->value("status", PRO_FEAT_INVALID);
    return {{"present", true},
            {"status", status},
            {"suppressed", status == PRO_FEAT_SUPPRESSED},
            {"incomplete", feature->value("incomplete", false)},
            {"name", feature->value("name", "")},
            {"type_name", feature->value("type_name", "")}};
}

static void feature_state_collect_children(int id, const std::map<int, J> &by_id,
                                           std::set<int> &seen) {
    auto found = by_id.find(id);
    if (found == by_id.end() || !found->second.contains("child_ids"))
        return;
    for (const auto &child : found->second["child_ids"]) {
        if (!child.is_number_integer())
            continue;
        int child_id = child.get<int>();
        if (!seen.insert(child_id).second)
            continue;
        feature_state_collect_children(child_id, by_id, seen);
    }
}

J generic_feature_state(const J &op) {
    std::string action = op.at("action").get<std::string>();
    if (action != "delete" && action != "suppress" && action != "resume")
        throw std::runtime_error("feature_state action must be delete, suppress or resume");
    J state = inspection(false);
    std::string model_type = state.value("model_type", "part");
    if (model_type != "part" && model_type != "sheetmetal")
        throw std::runtime_error(
            "feature_state supports managed part/sheetmetal models only; assembly components "
            "are changed with remove_component");

    std::map<int, J> by_id;
    for (const auto &feature : state["features"])
        by_id[feature["id"].get<int>()] = feature;

    std::vector<int> ids;
    std::vector<std::string> labels;
    std::set<int> target_set;
    J requested = J::array();
    for (const auto &target : op.at("targets")) {
        int id = feature_state_target_id(target);
        if (!target_set.insert(id).second)
            throw std::runtime_error("feature_state targets must be distinct");
        auto found = by_id.find(id);
        if (found == by_id.end())
            throw std::runtime_error("Feature " + std::to_string(id) +
                                     " is absent from the live model feature tree");
        const J &feature = found->second;
        if (feature.value("system_required", false))
            throw std::runtime_error(
                "Feature " + std::to_string(id) +
                " is a system-required object (default coordinate system or template datum)");
        if (feature_state_member(feature))
            throw std::runtime_error("Feature " + std::to_string(id) +
                                     " is a group/pattern member; target its group or pattern "
                                     "header instead of an individual member");
        if (feature.value("incomplete", false))
            throw std::runtime_error("Feature " + std::to_string(id) +
                                     " is incomplete and cannot be changed");
        int status = feature.value("status", PRO_FEAT_INVALID);
        if (action == "resume" && status != PRO_FEAT_SUPPRESSED)
            throw std::runtime_error("Feature " + std::to_string(id) +
                                     " is not suppressed; resume only applies to suppressed "
                                     "features");
        if (action == "suppress" && status == PRO_FEAT_SUPPRESSED)
            throw std::runtime_error("Feature " + std::to_string(id) + " is already suppressed");
        ids.push_back(id);
        labels.push_back(feature_state_label_for(id));
        requested.push_back(target);
    }

    const bool include_dependencies = op.value("include_dependencies", true);
    J auto_included = J::array();
    auto build_suggested_targets = [&](const std::vector<int> &extra_ids) -> J {
        J suggested = op.at("targets");
        for (int extra : extra_ids)
            suggested.push_back(extra);
        return suggested;
    };

    // Dependency coverage: every affected descendant must be an explicit
    // target unless include_dependencies is true (the default since feedback
    // 2026-12-03 S8; pass false for the explicit two-step behaviour, BUG-178).
    // Grouped members cannot be listed individually, so they follow their header
    // instead of being required as separate targets.
    std::set<int> missing;
    if (action == "delete" || action == "suppress") {
        for (int id : ids) {
            std::set<int> descendants;
            feature_state_collect_children(id, by_id, descendants);
            for (int child : descendants) {
                auto found = by_id.find(child);
                if (found == by_id.end() || feature_state_member(found->second))
                    continue;
                if (!target_set.count(child))
                    missing.insert(child);
            }
        }
    } else {
        for (int id : ids) {
            const J &feature = by_id.at(id);
            if (!feature.contains("parent_ids"))
                continue;
            for (const auto &parent : feature["parent_ids"]) {
                if (!parent.is_number_integer())
                    continue;
                int parent_id = parent.get<int>();
                auto found = by_id.find(parent_id);
                if (found == by_id.end())
                    continue;
                if (found->second.value("status", PRO_FEAT_INVALID) != PRO_FEAT_SUPPRESSED)
                    continue;
                if (!target_set.count(parent_id))
                    missing.insert(parent_id);
            }
        }
    }
    if (!missing.empty()) {
        J listed = J::array();
        std::vector<int> missing_vec(missing.begin(), missing.end());
        for (int id : missing_vec) {
            const J &feature = by_id.at(id);
            if (include_dependencies && feature.value("system_required", false))
                throw std::runtime_error(
                    "feature_state include_dependencies=true cannot include system-required "
                    "feature " +
                    std::to_string(id));
            listed.push_back(
                {{"feature_id", id},
                 {"label", feature_state_label_for(id).empty() ? J(nullptr)
                                                               : J(feature_state_label_for(id))},
                 {"name", feature.value("name", "")},
                 {"type_name", feature.value("type_name", "")},
                 {"status", feature.value("status", PRO_FEAT_INVALID)}});
        }
        if (include_dependencies) {
            for (int id : missing_vec) {
                target_set.insert(id);
                ids.push_back(id);
                labels.push_back(feature_state_label_for(id));
                requested.push_back(id);
            }
            for (const auto &entry : listed)
                auto_included.push_back(entry);
        } else {
            J suggested = build_suggested_targets(missing_vec);
            stage_operation_result({{"suggested_targets", suggested}});
            log("FEATURE_STATE_MISSING_DEPENDENCIES=%s\n", listed.dump().c_str());
            throw std::runtime_error(
                "feature_state targets do not cover every affected dependency; list these feature "
                "IDs explicitly (no automatic cascade): " +
                listed.dump() +
                ". Append the feature_id values above to targets, copy suggested_targets directly "
                "as targets, or pass include_dependencies=true to apply in one call; auto-created "
                "support datums carry no label, so their ids only appear here; suggested_targets=" +
                suggested.dump());
        }
    }

    // FEAT-114: collect candidate non-system companion datum planes referenced by
    // the features being deleted, so after deletion we can safely remove any
    // helper datum plane whose remaining downstream children become empty.
    const bool clean_orphan_datums = op.value("clean_orphan_datums", true);
    std::set<int> candidate_orphan_datums;
    if (action == "delete" && clean_orphan_datums) {
        for (int id : ids) {
            auto found = by_id.find(id);
            if (found == by_id.end() || !found->second.contains("parent_ids"))
                continue;
            for (const auto &parent : found->second["parent_ids"]) {
                if (!parent.is_number_integer())
                    continue;
                int pid = parent.get<int>();
                if (target_set.count(pid))
                    continue;
                auto pfound = by_id.find(pid);
                if (pfound == by_id.end())
                    continue;
                if (pfound->second.value("system_required", false))
                    continue;
                if (pfound->second.value("type", -1) == PRO_FEAT_DATUM ||
                    pfound->second.value("type_name", std::string()) == "datum_plane")
                    candidate_orphan_datums.insert(pid);
            }
        }
    }

    J before = J::array();
    for (int id : ids)
        before.push_back(feature_state_snapshot(&by_id.at(id)));

    ProError code;
    mechdog::raii::ProArrayHandle<int> list;
    CK(list.allocate((int)ids.size()));
    for (size_t i = 0; i < ids.size(); i++)
        list[(int)i] = ids[i];
    if (action == "delete") {
        mechdog::raii::ProArrayHandle<ProFeatureDeleteOptions> options;
        CK(options.allocate(1));
        options[0] = PRO_FEAT_DELETE_NO_OPTS;
        code = ProFeatureWithoptionsDelete((ProSolid)board, list.get(), options.get(),
                                           PRO_REGEN_NO_FLAGS);
    } else if (action == "suppress") {
        mechdog::raii::ProArrayHandle<ProFeatureDeleteOptions> options;
        CK(options.allocate(1));
        options[0] = PRO_FEAT_DELETE_NO_OPTS;
        code = ProFeatureWithoptionsSuppress((ProSolid)board, list.get(), options.get(),
                                             PRO_REGEN_NO_FLAGS);
    } else {
        mechdog::raii::ProArrayHandle<ProFeatureResumeOptions> options;
        CK(options.allocate(1));
        options[0] = PRO_FEAT_RESUME_NO_OPTS;
        code = ProFeatureWithoptionsResume((ProSolid)board, list.get(), options.get(),
                                           PRO_REGEN_NO_FLAGS);
    }
    check(code, action == "delete"     ? "FeatureStateDelete"
                : action == "suppress" ? "FeatureStateSuppress"
                                       : "FeatureStateResume");
    CK(ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS));

    // BUG-324: Clean up orphan empty bodies (PRO_BODY_WITHOUT_MATERIAL) left
    // behind after deleting features, while always preserving at least one body.
    const bool clean_orphan_bodies = op.value("clean_orphan_bodies", true);
    J cleaned_orphan_body_ids = J::array();
    if (action == "delete" && clean_orphan_bodies) {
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
                        log("FEATURE_STATE_CLEANED_ORPHAN_BODIES=%s\n",
                            cleaned_orphan_body_ids.dump().c_str());
                        ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS);
                    }
                }
            }
            ProArrayFree((ProArray *)&bodies);
        }
    }

    J after_state = inspection(false);
    std::map<int, J> after_by_id;
    for (const auto &feature : after_state["features"])
        after_by_id[feature["id"].get<int>()] = feature;

    // FEAT-114: delete companion datum planes that now have zero remaining children
    // (preserving every system datum and every datum still referenced by another feature).
    J cleaned_orphan_datum_ids = J::array();
    std::set<int> cleaned_orphan_datum_set;
    if (action == "delete" && clean_orphan_datums && !candidate_orphan_datums.empty()) {
        std::vector<int> orphan_datums;
        for (int pid : candidate_orphan_datums) {
            auto found = after_by_id.find(pid);
            if (found == after_by_id.end())
                continue;
            if (found->second.value("system_required", false))
                continue;
            if (found->second.value("type", -1) != PRO_FEAT_DATUM &&
                found->second.value("type_name", std::string()) != "datum_plane")
                continue;
            const auto &children = found->second.value("child_ids", J::array());
            if (children.is_array() && children.empty())
                orphan_datums.push_back(pid);
        }
        if (!orphan_datums.empty()) {
            mechdog::raii::ProArrayHandle<int> dlist;
            mechdog::raii::ProArrayHandle<ProFeatureDeleteOptions> dopts;
            if (dlist.allocate((int)orphan_datums.size()) == PRO_TK_NO_ERROR &&
                dopts.allocate(1) == PRO_TK_NO_ERROR) {
                for (size_t di = 0; di < orphan_datums.size(); ++di)
                    dlist[(int)di] = orphan_datums[di];
                dopts[0] = PRO_FEAT_DELETE_NO_OPTS;
                if (ProFeatureWithoptionsDelete((ProSolid)board, dlist.get(), dopts.get(),
                                                PRO_REGEN_NO_FLAGS) == PRO_TK_NO_ERROR) {
                    ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS);
                    for (int pid : orphan_datums) {
                        cleaned_orphan_datum_ids.push_back(pid);
                        cleaned_orphan_datum_set.insert(pid);
                        feature_state_remove_suppression(pid);
                        feature_state_forget_aliases(pid);
                    }
                    log("FEATURE_STATE_CLEANED_ORPHAN_DATUMS=%s\n",
                        cleaned_orphan_datum_ids.dump().c_str());
                    after_state = inspection(false);
                    after_by_id.clear();
                    for (const auto &feature : after_state["features"])
                        after_by_id[feature["id"].get<int>()] = feature;
                }
            }
        }
    }

    // No automatic cascade: Creo suppresses/deletes companions of the listed
    // features (e.g. their datum planes) on its own, so the actually affected
    // set is compared with the explicit targets before anything is recorded.
    // Every id the operation touched beyond the targets must have been listed
    // by the caller (or already sit in the recorded intentional suppression
    // set); otherwise the plan fails with the affected list instead of
    // silently widening the recorded state.
    if (action == "delete" || action == "suppress") {
        std::vector<int> affected;
        if (action == "suppress") {
            for (const auto &entry : after_by_id)
                if (entry.second.value("status", PRO_FEAT_INVALID) == PRO_FEAT_SUPPRESSED &&
                    !target_set.count(entry.first) && !recorded_suppressed.count(entry.first))
                    affected.push_back(entry.first);
        } else {
            for (const auto &entry : by_id)
                if (!after_by_id.count(entry.first) && !target_set.count(entry.first) &&
                    !cleaned_orphan_datum_set.count(entry.first))
                    affected.push_back(entry.first);
        }
        if (!affected.empty()) {
            J listed = J::array();
            for (int id : affected) {
                const J &feature = action == "delete"
                                       ? by_id.at(id)
                                       : (by_id.count(id) ? by_id.at(id) : after_by_id.at(id));
                if (include_dependencies && feature.value("system_required", false))
                    throw std::runtime_error(
                        "feature_state include_dependencies=true cannot include system-required "
                        "feature " +
                        std::to_string(id));
                listed.push_back({{"feature_id", id},
                                  {"label", feature_state_label_for(id).empty()
                                                ? J(nullptr)
                                                : J(feature_state_label_for(id))},
                                  {"name", feature.value("name", "")},
                                  {"type_name", feature.value("type_name", "")},
                                  {"status", feature.value("status", PRO_FEAT_INVALID)}});
            }
            if (include_dependencies) {
                for (int id : affected) {
                    target_set.insert(id);
                    ids.push_back(id);
                    labels.push_back(feature_state_label_for(id));
                    requested.push_back(id);
                    before.push_back(feature_state_snapshot(&by_id.at(id)));
                }
                for (const auto &entry : listed)
                    auto_included.push_back(entry);
            } else {
                J suggested = build_suggested_targets(affected);
                stage_operation_result({{"suggested_targets", suggested}});
                log("FEATURE_STATE_UNLISTED_AFFECTED=%s\n", listed.dump().c_str());
                throw std::runtime_error(
                    "feature_state targets do not cover every affected dependency; Creo also " +
                    std::string(action == "delete" ? "deleted" : "suppressed") +
                    " these features; list them explicitly (no automatic cascade): " +
                    listed.dump() +
                    ". Append the feature_id values above to targets, copy suggested_targets "
                    "directly as targets, or pass include_dependencies=true to apply in one call; "
                    "suggested_targets=" +
                    suggested.dump());
            }
        }
    }

    const bool purge_label = op.value("purge_label", false);
    J purged_labels = J::array();
    J details = J::array();
    for (size_t i = 0; i < ids.size(); i++) {
        int id = ids[i];
        auto found = after_by_id.find(id);
        const J *feature = found == after_by_id.end() ? nullptr : &found->second;
        J after = feature_state_snapshot(feature);
        if (action == "delete") {
            if (feature)
                throw std::runtime_error("Feature " + std::to_string(id) +
                                         " is still present after delete");
            if (purge_label) {
                feature_state_remove_suppression(id);
                feature_state_forget_aliases(id);
                if (!labels[i].empty()) {
                    feature_tombstones.erase(labels[i]);
                    purged_labels.push_back(labels[i]);
                }
                feature_tombstones.erase("#" + std::to_string(id));
            } else {
                feature_state_add_tombstone(id, by_id.at(id));
            }
        } else if (action == "suppress") {
            if (!feature || feature->value("status", PRO_FEAT_INVALID) != PRO_FEAT_SUPPRESSED)
                throw std::runtime_error("Feature " + std::to_string(id) +
                                         " is not suppressed after the operation");
            feature_state_record_suppression(id, *feature);
        } else {
            if (!feature || feature->value("status", PRO_FEAT_INVALID) != PRO_FEAT_ACTIVE)
                throw std::runtime_error("Feature " + std::to_string(id) +
                                         " is not active after resume");
            feature_state_remove_suppression(id);
        }
        details.push_back({{"target", requested[i]},
                           {"feature_id", id},
                           {"label", labels[i].empty() ? J(nullptr) : J(labels[i])},
                           {"before", before[i]},
                           {"after", after},
                           {"effect", action == "delete"     ? "deleted"
                                      : action == "suppress" ? "suppressed"
                                                             : "resumed"}});
    }

    feature_state_touched = true;
    if (action == "delete") {
        J deleted = feature_state_effects.contains("deleted_ids")
                        ? feature_state_effects["deleted_ids"]
                        : J::array();
        for (int id : ids)
            deleted.push_back(id);
        feature_state_effects["deleted_ids"] = deleted;
    } else {
        J expectations = feature_state_effects.contains("status_expectations")
                             ? feature_state_effects["status_expectations"]
                             : J::object();
        for (int id : ids)
            expectations[std::to_string(id)] =
                action == "suppress" ? PRO_FEAT_SUPPRESSED : PRO_FEAT_ACTIVE;
        feature_state_effects["status_expectations"] = expectations;
    }

    log("FEATURE_STATE=%s targets=%s\n", action.c_str(), details.dump().c_str());
    J out = {{"feature_state",
              {{"action", action},
               {"applied", (int)ids.size()},
               {"explicit_targets", requested},
               {"include_dependencies", include_dependencies},
               {"purge_label", purge_label},
               {"clean_orphan_bodies", clean_orphan_bodies},
               {"cleaned_orphan_body_count", (int)cleaned_orphan_body_ids.size()},
               {"clean_orphan_datums", clean_orphan_datums},
               {"cleaned_orphan_datum_count", (int)cleaned_orphan_datum_ids.size()},
               {"tombstone_count", (int)feature_tombstones.size()},
               {"suppressed_count", (int)suppressed_features.size()}}},
             {"targets", details},
             {"feature_tombstones", feature_tombstones},
             {"suppressed_features", suppressed_features}};
    if (!cleaned_orphan_body_ids.empty())
        out["cleaned_orphan_body_ids"] = cleaned_orphan_body_ids;
    if (!cleaned_orphan_datum_ids.empty())
        out["cleaned_orphan_datum_ids"] = cleaned_orphan_datum_ids;
    if (!purged_labels.empty())
        out["purged_labels"] = purged_labels;
    if (!auto_included.empty())
        out["auto_included_dependencies"] = auto_included;
    return out;
}
