#include "pch.h"
#include "generic_api.h"
#include "inspection_units.h"
#include "assembly_units.h"
// Automatic solve diagnostics. Failed experimental conditioning/rigid paths are not exposed.
// DEV-071: reset for every operation; preserve only actual attempted call codes
// when a throw prevents the ordinary sketch result from being returned.
J last_sketch_solver_info = nullptr;
J sketch_solver_receipt(const J &info) {
    J stages = info.value("stages", J::object());
    J out = {{"requested", info.value("requested", J(nullptr))},
             {"used", info.value("used", J(nullptr))},
             {"selection_reason", info.value("selection_reason", J(nullptr))},
             {"stages",
              {{"initial_solve", stages.value("initial_solve", J(nullptr))},
               {"retry_without_inference", stages.value("retry_without_inference", J(nullptr))},
               {"autodimension", stages.value("autodimension", J(nullptr))},
               {"section_regenerate", stages.value("section_regenerate", J(nullptr))}}},
             {"completed", info.value("completed", false)},
             {"recovered", info.value("recovered", false)}};
    if (info.contains("fallback_from"))
        out["fallback_from"] = info["fallback_from"];
    if (info.contains("autodim_error"))
        out["autodim_error"] = info["autodim_error"];
    if (info.contains("rigid_solve"))
        out["rigid_solve"] = info["rigid_solve"];
    return out;
}
static void section_errors(ProWSecerror error, const char *phase) {
    int n = 0;
    ProSecerrorCount(&error, &n);
    log("SECTION_ERRORS phase=%s count=%d\n", phase, n);
    for (int i = 0; i < n; i++) {
        ProMsg msg = {};
        ProSecerrorMsgGet(error, i, msg);
        char utf8[4096] = {};
        WideCharToMultiByte(CP_UTF8, 0, msg, -1, utf8, sizeof(utf8), nullptr, nullptr);
        log("SECTION_ERROR phase=%s message=%s\n", phase, utf8);
        // BUG-097 L2: keep the original section messages for the structured
        // CompleteFeature failure receipt (bounded capture, see geometry.cpp).
        capture_section_error(phase, utf8);
    }
}
J solve_profile(ProSection section, const J &op, const std::function<void()> &on_solved) {
    if (op.contains("solver") || op.contains("normalize"))
        throw std::runtime_error(
            "Experimental sketch solver requests are disabled pending native acceptance");
    std::string mode = op.value("dimensioning", "auto");
    CK(ProSectionIntentManagerModeSet(section, PRO_B_FALSE));
    // FEAT-039/W01: the sketch epsilon is reported for the record. The
    // 2026-11-05 live measurement showed it is NOT the endpoint coincidence
    // tolerance: a 5e-4 mm gap stayed open with the epsilon raised to 2e-3 mm,
    // while an 8.2e-7 mm gap closes in the default path. The epsilon is
    // therefore left at the mode default and the controlled weld stays gated.
    double epsilon = mode == "coordinates" ? 0.000000001 : 0.0001;
    bool weld_requested = op.value("endpoint_policy", "report") == "weld";
    CK(ProSectionEpsilonSet(section, epsilon));
    // BUG-097 L2: this solve is the section-error provenance for a possible
    // CompleteFeature failure later in the same operation; start a fresh
    // bounded capture so a previous operation's messages cannot leak in.
    reset_section_error_capture();
    ProWSecerror error = nullptr;
    CK(ProSecerrorAlloc(&error));
    J info = {{"requested", mode},
              {"used", mode},
              {"final_units", "mm"},
              {"coordinate_scaling", false},
              {"epsilon_mm", epsilon},
              {"weld_requested", weld_requested},
              {"epsilon_source", "mode_default"}};
    if (last_sketch_solver_info.is_object()) {
        info["requested"] = last_sketch_solver_info.value("requested", J(mode));
        info["selection_reason"] = last_sketch_solver_info.value("selection_reason", J(nullptr));
    }
    info["stages"] = J::object();
    info["completed"] = false;
    info["recovered"] = false;
    last_sketch_solver_info = info;
    try {
        const bool pre_solved = pre_solved_with_autodim;
        pre_solved_with_autodim = false;
        ProError initial_solve = PRO_TK_NO_ERROR;
        if (pre_solved) {
            info["stages"]["autodimension"] = 0;
            last_sketch_solver_info = info;
            log("SKETCH_SOLVE=REUSED_RIGID_AUTODIM\n");
        } else
            initial_solve = ProSectionSolve(section, &error);
        ProError solved = initial_solve;
        ProError retry_solve = PRO_TK_NO_ERROR;
        bool retried_without_inference = false;
        info["stages"]["initial_solve"] = solved;
        last_sketch_solver_info = info;
        log("SKETCH_SOLVE=%d mode=%s\n", solved, mode.c_str());
        if (solved)
            section_errors(error, "solve");
        if (!pre_solved && mode == "coordinates" && solved) {
            ProIntlist ids = nullptr;
            int count = 0;
            CK(ProSectionConstraintsIdsGet(section, &ids, &count));
            log("COORDINATE_INFERRED_CONSTRAINTS=%d\n", count);
            for (int i = 0; i < count; i++) {
                ProConstraintType type;
                ProConstraintStatus status;
                int n = 0, *entities = nullptr;
                ProSectionPointType *points = nullptr;
                CK(ProSectionConstraintsGet(section, ids[i], &type, &status, &n, &entities,
                                            &points));
                log("COORDINATE_CONSTRAINT id=%d type=%d status=%d refs=%d\n", ids[i], (int)type,
                    (int)status, n);
                for (int j = 0; j < n; j++)
                    log("COORDINATE_CONSTRAINT_REF id=%d entity=%d sense=%d\n", ids[i], entities[j],
                        points[j]);
                auto is_ref_ent = [&](int eid) -> bool {
                    ProBoolean is_proj = PRO_B_FALSE;
                    if (ProSectionEntityIsProjection(section, eid, &is_proj) == PRO_TK_NO_ERROR &&
                        is_proj == PRO_B_TRUE)
                        return true;
                    Pro2dEntdef *ed = nullptr;
                    bool is_csys = false;
                    if (ProSectionEntityGet(section, eid, &ed) == PRO_TK_NO_ERROR && ed) {
                        is_csys = (ed->type == PRO_2D_COORD_SYS);
                    }
                    return is_csys;
                };
                bool deny =
                    (type == PRO_CONSTRAINT_TANGENT_ENTS || type == PRO_CONSTRAINT_COLLINEAR_LINES);
                if (!deny &&
                    (type == PRO_CONSTRAINT_HORIZONTAL_ENT ||
                     type == PRO_CONSTRAINT_VERTICAL_ENT) &&
                    entities && n == 1 && !is_ref_ent(entities[0])) {
                    deny = true;
                }
                // BUG-295: in coordinates mode, endpoints are already pinned by explicit
                // coordinate dimensions. An inferred SAME_POINT / PNT_ON_ENT between a
                // user entity and a reference/csys entity (e.g. a vertex at (0,0) snapping
                // to the section CSYS) causes "redundant dimensions" (-1) and makes
                // fallback ProSectionAutodim distort large inclined-plane sketches by tens
                // of mm. Deny only user-to-reference coincidence while keeping user-to-user
                // loop closure intact.
                if (!deny &&
                    (type == PRO_CONSTRAINT_SAME_POINT || type == PRO_CONSTRAINT_PNT_ON_ENT) &&
                    entities && n == 2 && is_ref_ent(entities[0]) != is_ref_ent(entities[1])) {
                    deny = true;
                }
                if (entities)
                    ProArrayFree((ProArray *)&entities);
                if (points)
                    ProArrayFree((ProArray *)&points);
                if (deny)
                    CK(ProSectionConstraintDeny(section, ids[i]));
            }
            if (ids)
                ProArrayFree((ProArray *)&ids);
            solved = ProSectionSolve(section, &error);
            retry_solve = solved;
            retried_without_inference = true;
            info["stages"]["retry_without_inference"] = solved;
            last_sketch_solver_info = info;
            log("SKETCH_SOLVE_WITHOUT_INFERENCE=%d\n", solved);
            if (solved)
                section_errors(error, "coordinate_without_inference");
        }
        if (pre_solved)
            log("AutodimensionSketch=ALREADY_APPLIED_BEFORE_SOLVE\n");
        else if (op.contains("disable_autodim") && op["disable_autodim"].is_boolean() &&
                 op["disable_autodim"].get<bool>()) {
            log("AutodimensionSketch=DISABLED_BY_INTENT_SANDBOX\n");
        } else if (mode != "coordinates" || solved) {
            ProError autodim_code = ProSectionAutodim(section, &error);
            info["stages"]["autodimension"] = autodim_code;
            last_sketch_solver_info = info;
            log("AutodimensionSketch=%d\n", autodim_code);
            if (autodim_code)
                section_errors(error, "autodimension");
            if (mode == "coordinates" && autodim_code != PRO_TK_NO_ERROR) {
                // BUG-173: in coordinates mode, AutodimensionSketch is only a
                // rescue after ProSectionSolve already failed. Report the real
                // solve failure and section reference state instead of blaming
                // AutodimensionSketch alone.
                J staged = has_staged_operation_result ? staged_operation_result : J::object();
                staged["solver"] = sketch_solver_receipt(info);
                if (last_sketch_reference_info.is_object())
                    staged["section_references"] = last_sketch_reference_info;
                stage_operation_result(staged);
                std::string detail = "Coordinate sketch ProSectionSolve failed with code " +
                                     std::to_string((int)initial_solve);
                if (retried_without_inference)
                    detail += " (retry_without_inference=" + std::to_string((int)retry_solve) + ")";
                detail += "; rescue ProSectionAutodim also failed with code " +
                          std::to_string((int)autodim_code);
                if (last_sketch_reference_info.is_object()) {
                    const int anchors = last_sketch_reference_info.value("anchor_count", -1);
                    const bool incomplete =
                        last_sketch_reference_info.value("reference_incomplete", false);
                    const int ent_count = last_sketch_reference_info.value("entity_count", -1);
                    const J &pin_avail = last_sketch_reference_info["origin_pin_available"];
                    detail += " [anchors=" + std::to_string(anchors) +
                              ", reference_incomplete=" + (incomplete ? "true" : "false") +
                              ", origin_pin_available=" +
                              (pin_avail.is_boolean() ? (pin_avail.get<bool>() ? "true" : "false")
                                                      : "unknown") +
                              ", entities=" + std::to_string(ent_count) + "]";
                }
                throw std::runtime_error(detail);
            }
            if (autodim_code != PRO_TK_NO_ERROR) {
                // BUG-295: surface solver and reference context when AutodimensionSketch
                // fails in autodim/non-coordinate mode (e.g. inclined analytic planes)
                // instead of a bare code -1.
                J staged = has_staged_operation_result ? staged_operation_result : J::object();
                staged["solver"] = sketch_solver_receipt(info);
                if (last_sketch_reference_info.is_object())
                    staged["section_references"] = last_sketch_reference_info;
                stage_operation_result(staged);
                std::string detail = "AutodimensionSketch failed with code " +
                                     std::to_string((int)autodim_code) + " (mode=" + mode +
                                     ", initial_solve=" + std::to_string((int)initial_solve) +
                                     "); switch to dimensioning='coordinates' or 'auto' so the "
                                     "solver can lock authored coordinates rigidly without "
                                     "autodimensioning";
                throw std::runtime_error(detail);
            }
        } else
            log("AutodimensionSketch=SKIPPED_COMPLETE_COORDINATE_DIMENSIONS\n");
        if (on_solved)
            on_solved();
        ProError regenerated = ProSectionRegenerate(section, &error);
        info["stages"]["section_regenerate"] = regenerated;
        last_sketch_solver_info = info;
        log("SectionRegenerate=%d mode=%s\n", regenerated, mode.c_str());
        if (regenerated)
            section_errors(error, "regenerate");
        check(regenerated, "RegenerateSolvedSketch");
        info["completed"] = true;
        info["recovered"] = info["stages"]["initial_solve"].get<int>() != PRO_TK_NO_ERROR;
        last_sketch_solver_info = info;
    } catch (...) {
        ProSecerrorFree(&error);
        throw;
    }
    CK(ProSecerrorFree(&error));
    return info;
}

bool resolve_sketch_constraint_type(const std::string &ctype_name, size_t n_refs,
                                    ProConstraintType &out_ct) {
    if (ctype_name == "coincident" || ctype_name == "concentric") {
        out_ct = PRO_CONSTRAINT_SAME_POINT;
        return true;
    }
    if (ctype_name == "horizontal") {
        out_ct = (n_refs == 2) ? PRO_CONSTRAINT_SAME_Y_COORD : PRO_CONSTRAINT_HORIZONTAL_ENT;
        return true;
    }
    if (ctype_name == "vertical") {
        out_ct = (n_refs == 2) ? PRO_CONSTRAINT_SAME_X_COORD : PRO_CONSTRAINT_VERTICAL_ENT;
        return true;
    }
    if (ctype_name == "point_on") {
        out_ct = PRO_CONSTRAINT_PNT_ON_ENT;
        return true;
    }
    if (ctype_name == "tangent") {
        out_ct = PRO_CONSTRAINT_TANGENT_ENTS;
        return true;
    }
    if (ctype_name == "perpendicular") {
        out_ct = PRO_CONSTRAINT_ORTHOG_ENTS;
        return true;
    }
    if (ctype_name == "equal_radius") {
        out_ct = PRO_CONSTRAINT_EQUAL_RADII;
        return true;
    }
    if (ctype_name == "parallel") {
        out_ct = PRO_CONSTRAINT_PARALLEL_ENTS;
        return true;
    }
    if (ctype_name == "equal_length") {
        out_ct = PRO_CONSTRAINT_EQUAL_SEGMENTS;
        return true;
    }
    if (ctype_name == "collinear") {
        out_ct = PRO_CONSTRAINT_COLLINEAR_LINES;
        return true;
    }
    if (ctype_name == "midpoint") {
        out_ct = PRO_CONSTRAINT_MIDDLE_POINT;
        return true;
    }
    if (ctype_name == "symmetric") {
        out_ct = PRO_CONSTRAINT_SYMMETRY;
        return true;
    }
    return false;
}

// With four equal tangent corner radii, Creo infers overall width/height.
// Holding those fixed makes a radius increase consume a microscopic straight
// edge. Prefer its actual length and the perpendicular span as the two
// auxiliary dimensions. Never count these as imported driving dimensions.
static J tangent_spans(const J &op, const J &constraints) {
    std::map<std::string, std::set<std::string>> contacts;
    std::set<std::string> equal;
    for (const auto &c : constraints) {
        const auto &refs = c.at("refs");
        if (refs.size() != 2)
            continue;
        const std::string a = refs[0].at("entity"), b = refs[1].at("entity");
        if (c.at("type") == "tangent") {
            contacts[a].insert(b);
            contacts[b].insert(a);
        } else if (c.at("type") == "equal_radius") {
            equal.insert(a);
            equal.insert(b);
        }
    }
    J spans = J::array();
    std::set<std::string> arcs;
    for (const auto &e : op.at("entities")) {
        if (e.value("construction", false) || e.at("type") == "circle")
            continue;
        const std::string name = e.at("name");
        if (contacts[name].size() != 2)
            return J::array();
        if (e.at("type") == "arc") {
            arcs.insert(name);
        } else if (e.at("type") == "line") {
            const auto &a = e.at("start"), &b = e.at("end");
            double dx = std::fabs(a[0].get<double>() - b[0].get<double>());
            double dy = std::fabs(a[1].get<double>() - b[1].get<double>());
            if (std::min(dx, dy) > 1e-8)
                return J::array();
            spans.push_back({{"entity", name}, {"position", a}, {"length_mm", std::hypot(dx, dy)}});
        } else
            return J::array();
    }
    if (spans.size() != 4 || arcs.size() != 4 || arcs != equal)
        return J::array();
    std::stable_sort(spans.begin(), spans.end(),
                     [](const J &a, const J &b) { return a.at("length_mm") < b.at("length_mm"); });
    if (spans[1].at("length_mm") > 0.005 || spans[2].at("length_mm") <= 0.005)
        return J::array();
    return J::array({spans[0], spans[2]});
}

J run_sketch_intent_sandbox(ProSection section, int csid, const J &op,
                            const std::map<std::string, int> &entities,
                            const std::map<std::string, ProSecdimType> &dt,
                            const std::function<void(const J &, double *)> &project,
                            const DeviationPolicy &deviation_policy, J &dims,
                            J &deviation_targets) {
    const double rollback_tol_mm =
        (op.contains("intent_rollback_tol_mm") && op["intent_rollback_tol_mm"].is_number())
            ? op["intent_rollback_tol_mm"].get<double>()
            : 0.001;
    const bool disable_autodim = op.contains("disable_autodim") &&
                                 op["disable_autodim"].is_boolean() &&
                                 op["disable_autodim"].get<bool>();
    auto resolve_entity_id = [&](const std::string &ename) -> int {
        return ename == "@origin" ? csid : entities.at(ename);
    };

    CK(ProSectionEpsilonSet(section, 0.000000001));
    deviation_targets = section_target_snapshot(section, entities);
    // Capture initial 2D anchor point per entity for atomic rollback coordinate restore.
    auto read_entity_anchor = [&](int eid, double &ox, double &oy) -> bool {
        if (eid == csid) {
            ox = 0.0;
            oy = 0.0;
            return true;
        }
        Pro2dEntdef *def = nullptr;
        if (ProSectionEntityGet(section, eid, &def) != PRO_TK_NO_ERROR || !def)
            return false;
        if (def->type == PRO_2D_LINE || def->type == PRO_2D_CENTER_LINE) {
            auto *l = (Pro2dLinedef *)def;
            ox = 0.5 * (l->end1[0] + l->end2[0]);
            oy = 0.5 * (l->end1[1] + l->end2[1]);
            return true;
        }
        if (def->type == PRO_2D_CIRCLE) {
            auto *c = (Pro2dCircledef *)def;
            ox = c->center[0];
            oy = c->center[1];
            return true;
        }
        if (def->type == PRO_2D_ARC) {
            auto *a = (Pro2dArcdef *)def;
            ox = a->center[0];
            oy = a->center[1];
            return true;
        }
        if (def->type == PRO_2D_POINT) {
            auto *pt = (Pro2dPointdef *)def;
            ox = pt->pnt[0];
            oy = pt->pnt[1];
            return true;
        }
        return false;
    };
    std::map<int, std::array<double, 2>> initial_anchors;
    for (const auto &kv : entities) {
        double ax = 0.0, ay = 0.0;
        if (read_entity_anchor(kv.second, ax, ay))
            initial_anchors[kv.second] = {ax, ay};
    }
    auto restore_entities_to_baseline = [&]() {
        ProSectionIntentManagerModeSet(section, PRO_B_FALSE);
        for (const auto &kv : initial_anchors) {
            double cx = 0.0, cy = 0.0;
            if (!read_entity_anchor(kv.first, cx, cy))
                continue;
            double dx = kv.second[0] - cx;
            double dy = kv.second[1] - cy;
            if (std::hypot(dx, dy) > 1e-9) {
                ProVector tv = {dx, dy, 0.0};
                ProSectionEntityTranslate(section, kv.first, tv);
            }
        }
        ProSectionIntentManagerModeSet(section, PRO_B_TRUE);
    };
    DeviationPolicy probe_policy = deviation_policy;
    probe_policy.tolerance = rollback_tol_mm;
    probe_policy.enforce = false;
    auto measure_disp_mm = [&]() -> double {
        J st = geometry_deviation_stage(section, deviation_targets, probe_policy);
        if (st.is_object() && st.contains("max_deviation_mm") && st["max_deviation_mm"].is_number())
            return st["max_deviation_mm"].get<double>();
        return 0.0;
    };
    auto probe_solve_ok = [&]() -> bool {
        ProWSecerror serr = nullptr;
        if (ProSecerrorAlloc(&serr) != PRO_TK_NO_ERROR)
            return false;
        ProError sc = ProSectionSolve(section, &serr);
        ProSecerrorFree(&serr);
        return sc == PRO_TK_NO_ERROR;
    };

    int constraints_retained = 0;
    int constraints_rolled_back = 0;
    int dimensions_retained = 0;
    int dimensions_rolled_back = 0;
    int auxiliary_added = 0;
    J rollback_events = J::array();

    // Intent Manager rounds newly inferred dimensions to default_dec_places
    // on entry. At the usual two decimals this collapses real 0.002 mm edges.
    // Keep the session change inside the single-channel sketch transaction.
    struct Precision {
        ProName option;
        ProPath previous = {};
        bool changed = false;
        explicit Precision(const wchar_t *name) {
            wcscpy_s(option, name);
            CK(ProConfigoptionGet(option, previous));
            if (_wtoi(previous) < 8) {
                ProPath target = L"8";
                CK(ProConfigoptSet(option, target));
                changed = true;
            }
        }
        void restore() {
            if (changed) {
                CK(ProConfigoptSet(option, previous));
                changed = false;
            }
        }
        ~Precision() {
            if (changed)
                log("RestoreIntentPrecision=%d\n", ProConfigoptSet(option, previous));
        }
    };
    Precision linear(L"default_dec_places");
    Precision angular(L"default_ang_dec_places");
    CK(ProSectionIntentManagerModeSet(section, PRO_B_TRUE));
    // RFC-004 P0-3: pin virtual_sharp construction points (PRO_2D_POINT) to both parent
    // lines with PRO_CONSTRAINT_PNT_ON_ENT (1 point + 2 constraints -> auxiliary_added += 3).
    // Any failure or drift > rollback_tol_mm deletes both constraints and the dangling point.
    struct ActiveVirtualSharp {
        int eid = -1;
        std::vector<int> cids;
    };
    std::map<std::string, ActiveVirtualSharp> active_virtual_sharps;
    std::set<std::string> deleted_virtual_sharps;
    std::set<std::string> used_virtual_sharps;
    auto delete_virtual_sharp = [&](const std::string &vs_name, ActiveVirtualSharp &vs,
                                    const char *reason, double disp_mm) {
        for (int cid_del : vs.cids)
            ProSectionConstraintDelete(section, cid_del);
        ProSectionEntityDelete(section, vs.eid);
        restore_entities_to_baseline();
        deleted_virtual_sharps.insert(vs_name);
        if (rollback_events.size() < 32) {
            J ev = {{"kind", "virtual_sharp"}, {"entity", vs_name}, {"reason", reason}};
            if (disp_mm >= 0.0)
                ev["max_displacement_mm"] = disp_mm;
            rollback_events.push_back(std::move(ev));
        }
    };
    for (const auto &ent_spec : op.value("entities", J::array())) {
        if (!ent_spec.is_object() || ent_spec.value("type", "") != "point" ||
            !ent_spec.contains("virtual_sharp_parents") ||
            !ent_spec["virtual_sharp_parents"].is_array() ||
            ent_spec["virtual_sharp_parents"].size() != 2)
            continue;
        const std::string vs_name = ent_spec.value("name", "");
        if (vs_name.empty() || !entities.count(vs_name))
            continue;
        const std::string p1_name = ent_spec["virtual_sharp_parents"][0].get<std::string>();
        const std::string p2_name = ent_spec["virtual_sharp_parents"][1].get<std::string>();
        ActiveVirtualSharp vs;
        vs.eid = entities.at(vs_name);
        if (!entities.count(p1_name) || !entities.count(p2_name)) {
            delete_virtual_sharp(vs_name, vs, "missing_parent_entity", -1.0);
            continue;
        }
        bool ok = true;
        double bad_disp = -1.0;
        const char *fail_reason = "create_failed";
        for (const std::string &pname : {p1_name, p2_name}) {
            ProSelection vrefs[2] = {selected(section, vs.eid, PRO_ENT_WHOLE),
                                     selected(section, entities.at(pname), PRO_ENT_WHOLE)};
            int cid_vs = -1;
            ProError err_vs =
                ProSectionConstraintCreate(section, vrefs, 2, PRO_CONSTRAINT_PNT_ON_ENT, &cid_vs);
            ProSelectionFree(&vrefs[0]);
            ProSelectionFree(&vrefs[1]);
            if (err_vs == PRO_TK_NO_ERROR) {
                vs.cids.push_back(cid_vs);
            } else if (err_vs != PRO_TK_E_FOUND) {
                ok = false;
                fail_reason = "pnt_on_ent_create_failed";
                break;
            }
            const double disp_mm = measure_disp_mm();
            if (disp_mm > rollback_tol_mm) {
                ok = false;
                bad_disp = disp_mm;
                fail_reason = "displacement_exceeded";
                break;
            }
        }
        if (!ok) {
            delete_virtual_sharp(vs_name, vs, fail_reason, bad_disp);
            continue;
        }
        active_virtual_sharps[vs_name] = vs;
        auxiliary_added += 3;
    }
    const J raw_cs = op.value("constraints", J::array());
    for (size_t ci = 0; ci < raw_cs.size(); ++ci) {
        const auto &c = raw_cs[ci];
        const std::string ctype_name = c.value("type", "");
        ProConstraintType ctype_enum = PRO_CONSTRAINT_TYPE_UNKNOWN;
        if (!resolve_sketch_constraint_type(ctype_name, c["refs"].size(), ctype_enum)) {
            constraints_rolled_back++;
            if (rollback_events.size() < 32)
                rollback_events.push_back({{"kind", "constraint"},
                                           {"index", (int)ci},
                                           {"type", ctype_name},
                                           {"reason", "unsupported_native_constraint_type"}});
            continue;
        }
        std::vector<ProSelection> refs;
        std::vector<std::string> vs_refs_this;
        bool ref_ok = true;
        try {
            for (const auto &r : c["refs"]) {
                const std::string ename = r["entity"].get<std::string>();
                if (deleted_virtual_sharps.count(ename)) {
                    ref_ok = false;
                    break;
                }
                if (active_virtual_sharps.count(ename))
                    vs_refs_this.push_back(ename);
                int eid = resolve_entity_id(ename);
                refs.push_back(selected(section, eid, point_type(r.value("point", "whole"))));
            }
        } catch (...) {
            ref_ok = false;
        }
        if (!ref_ok || refs.empty()) {
            for (auto s : refs)
                ProSelectionFree(&s);
            constraints_rolled_back++;
            if (rollback_events.size() < 32)
                rollback_events.push_back({{"kind", "constraint"},
                                           {"index", (int)ci},
                                           {"type", ctype_name},
                                           {"reason", "ref_selection_failed"}});
            continue;
        }
        // BUG-420: two-point H/V refers to the selected endpoints, not to
        // the line midpoint or the arc centre. Map the authored UV direction
        // through the actual section transform for both constraint forms.
        if (ctype_name == "horizontal" || ctype_name == "vertical") {
            double origin[2], axis[2];
            project(J::array({0., 0.}), origin);
            project(ctype_name == "horizontal" ? J::array({1., 0.}) : J::array({0., 1.}), axis);
            const bool horizontal = std::fabs(axis[1] - origin[1]) < 1e-9;
            const bool vertical = std::fabs(axis[0] - origin[0]) < 1e-9;
            if (!horizontal && !vertical) {
                for (auto selection : refs)
                    ProSelectionFree(&selection);
                constraints_rolled_back++;
                if (rollback_events.size() < 32)
                    rollback_events.push_back({{"kind", "constraint"},
                                               {"index", (int)ci},
                                               {"type", ctype_name},
                                               {"reason", "oblique_frame"}});
                continue;
            }
            if (refs.size() == 1)
                ctype_enum =
                    horizontal ? PRO_CONSTRAINT_HORIZONTAL_ENT : PRO_CONSTRAINT_VERTICAL_ENT;
            else
                ctype_enum = horizontal ? PRO_CONSTRAINT_SAME_Y_COORD : PRO_CONSTRAINT_SAME_X_COORD;
        }
        int cid = -1;
        ProError err =
            ProSectionConstraintCreate(section, refs.data(), (int)refs.size(), ctype_enum, &cid);
        for (auto s : refs)
            ProSelectionFree(&s);
        if (err == PRO_TK_E_FOUND) {
            constraints_retained++;
            used_virtual_sharps.insert(vs_refs_this.begin(), vs_refs_this.end());
            continue;
        }
        if (err != PRO_TK_NO_ERROR) {
            constraints_rolled_back++;
            if (rollback_events.size() < 32)
                rollback_events.push_back({{"kind", "constraint"},
                                           {"index", (int)ci},
                                           {"type", ctype_name},
                                           {"reason", "create_failed"},
                                           {"code", (int)err}});
            continue;
        }
        double disp_mm = measure_disp_mm();
        if (disp_mm > rollback_tol_mm) {
            ProSectionConstraintDelete(section, cid);
            restore_entities_to_baseline();
            constraints_rolled_back++;
            if (rollback_events.size() < 32)
                rollback_events.push_back({{"kind", "constraint"},
                                           {"index", (int)ci},
                                           {"type", ctype_name},
                                           {"reason", "displacement_exceeded"},
                                           {"max_displacement_mm", disp_mm}});
        } else {
            constraints_retained++;
            used_virtual_sharps.insert(vs_refs_this.begin(), vs_refs_this.end());
        }
    }

    const J raw_ds = op.value("dimensions", J::array());
    for (size_t di = 0; di < raw_ds.size(); ++di) {
        const auto &d = raw_ds[di];
        const std::string dname = d.value("name", "d_" + std::to_string(di + 1));
        const std::string dtype_name = d.value("type", "");
        if (!dt.count(dtype_name)) {
            dimensions_rolled_back++;
            if (rollback_events.size() < 32)
                rollback_events.push_back({{"kind", "dimension"},
                                           {"name", dname},
                                           {"type", dtype_name},
                                           {"reason", "unsupported_native_dimension_type"}});
            continue;
        }
        std::vector<int> dids;
        std::vector<ProSectionPointType> senses;
        std::vector<std::string> vs_refs_this;
        bool ref_ok = true;
        try {
            for (const auto &r : d["refs"]) {
                const std::string ename = r["entity"].get<std::string>();
                if (deleted_virtual_sharps.count(ename)) {
                    ref_ok = false;
                    break;
                }
                if (active_virtual_sharps.count(ename))
                    vs_refs_this.push_back(ename);
                int eid = resolve_entity_id(ename);
                dids.push_back(eid);
                senses.push_back(logical_point(eid, point_type(r.value("point", "whole"))));
            }
        } catch (...) {
            ref_ok = false;
        }
        if (!ref_ok || dids.empty()) {
            dimensions_rolled_back++;
            if (rollback_events.size() < 32)
                rollback_events.push_back({{"kind", "dimension"},
                                           {"name", dname},
                                           {"type", dtype_name},
                                           {"reason", "ref_selection_failed"}});
            continue;
        }
        ProSecdimType secdim_type = dt.at(dtype_name);
        // Align horizontal/vertical distance dim to Creo's internal section axes if rotated.
        if ((dtype_name == "horizontal" || dtype_name == "vertical") && dids.size() == 2) {
            double x0 = 0.0, y0 = 0.0, x1 = 0.0, y1 = 0.0;
            if (read_entity_anchor(dids[0], x0, y0) && read_entity_anchor(dids[1], x1, y1)) {
                const double target_val = d["value"].get<double>();
                const double dx_abs = std::fabs(x1 - x0);
                const double dy_abs = std::fabs(y1 - y0);
                if (std::fabs(dx_abs - target_val) <= 1e-3 && std::fabs(dy_abs - target_val) > 1e-3)
                    secdim_type = PRO_TK_DIM_PNT_PNT_HORIZ;
                else if (std::fabs(dy_abs - target_val) <= 1e-3 &&
                         std::fabs(dx_abs - target_val) > 1e-3)
                    secdim_type = PRO_TK_DIM_PNT_PNT_VERT;
            }
        }
        double place[2];
        project(d["position"], place);
        int did = -1;
        ProError cerr = ProSecdimCreate(section, dids.data(), senses.data(), (int)dids.size(),
                                        secdim_type, place, &did);
        if (cerr != PRO_TK_NO_ERROR) {
            dimensions_rolled_back++;
            if (rollback_events.size() < 32)
                rollback_events.push_back({{"kind", "dimension"},
                                           {"name", dname},
                                           {"type", dtype_name},
                                           {"reason", "create_failed"},
                                           {"code", (int)cerr}});
            continue;
        }
        ProError verr = ProSecdimValueSet(section, did, d["value"].get<double>());
        if (verr != PRO_TK_NO_ERROR) {
            ProSecdimDelete(section, did);
            restore_entities_to_baseline();
            dimensions_rolled_back++;
            if (rollback_events.size() < 32)
                rollback_events.push_back({{"kind", "dimension"},
                                           {"name", dname},
                                           {"type", dtype_name},
                                           {"reason", "value_set_failed"},
                                           {"code", (int)verr}});
            continue;
        }
        double disp_mm = measure_disp_mm();
        if (disp_mm > rollback_tol_mm) {
            ProSecdimDelete(section, did);
            restore_entities_to_baseline();
            dimensions_rolled_back++;
            if (rollback_events.size() < 32)
                rollback_events.push_back({{"kind", "dimension"},
                                           {"name", dname},
                                           {"type", dtype_name},
                                           {"reason", "displacement_exceeded"},
                                           {"max_displacement_mm", disp_mm}});
        } else {
            dimensions_retained++;
            dims[dname] = did;
            used_virtual_sharps.insert(vs_refs_this.begin(), vs_refs_this.end());
        }
    }
    // Remove dangling virtual_sharp construction points whose referencing constraints/dimensions
    // were all rolled back.
    for (auto &kv : active_virtual_sharps) {
        if (used_virtual_sharps.count(kv.first))
            continue;
        delete_virtual_sharp(kv.first, kv.second, "virtual_sharp_cleanup", -1.0);
        auxiliary_added = std::max(0, auxiliary_added - 3);
    }
    J auxiliary = J::array();
    if (raw_ds.size() == 1 && raw_ds[0].at("type") == "radius" && dimensions_retained == 1) {
        for (const auto &span : tangent_spans(op, raw_cs)) {
            int eid = resolve_entity_id(span.at("entity").get<std::string>());
            ProSectionPointType whole = PRO_ENT_WHOLE;
            double place[2];
            project(span.at("position"), place);
            int did = -1;
            if (ProSecdimCreate(section, &eid, &whole, 1, PRO_TK_DIM_LINE, place, &did))
                continue;
            if (ProSecdimValueSet(section, did, span.at("length_mm").get<double>()) ||
                measure_disp_mm() > rollback_tol_mm) {
                CK(ProSecdimDelete(section, did));
                restore_entities_to_baseline();
                continue;
            }
            auxiliary.push_back(span);
            auxiliary_added++;
        }
    }
    CK(ProSectionIntentManagerModeSet(section, PRO_B_FALSE));

    angular.restore();
    linear.restore();
    const bool fully_defined = probe_solve_ok();
    if (!fully_defined && disable_autodim) {
        ProWSecerror rerr = nullptr;
        if (ProSecerrorAlloc(&rerr) == PRO_TK_NO_ERROR) {
            ProError rcode = ProSectionSolveRigid(section, &rerr);
            if (rcode != PRO_TK_NO_ERROR) {
                ProSectionEpsilonSet(section, 0.0001);
                rcode = ProSectionSolveRigid(section, &rerr);
            }
            ProSecerrorFree(&rerr);
            if (rcode == PRO_TK_NO_ERROR)
                pre_solved_with_autodim = true;
        }
    } else if (fully_defined && disable_autodim) {
        pre_solved_with_autodim = true;
    }

    return {
        {"sandbox_enabled", true},
        {"rollback_tol_mm", rollback_tol_mm},
        {"fully_defined", fully_defined},
        {"constraints_exported", (int)raw_cs.size()},
        {"constraints_retained", constraints_retained},
        {"constraints_rolled_back", constraints_rolled_back},
        {"dimensions_exported", (int)raw_ds.size()},
        {"dimensions_retained", dimensions_retained},
        {"dimensions_rolled_back", dimensions_rolled_back},
        {"auxiliary_added", auxiliary_added},
        {"auxiliary_spans", auxiliary},
        {"rollback_events", rollback_events},
    };
}
