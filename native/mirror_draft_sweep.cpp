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
        if (e.contains("start_deg") && e["start_deg"].is_number() && e.contains("end_deg") &&
            e["end_deg"].is_number()) {
            double s_deg = -e["end_deg"].get<double>();
            double e_deg = -e["start_deg"].get<double>();
            e["start_deg"] = s_deg;
            e["end_deg"] = e_deg;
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

J generic_mirror(const J &op) {
    J refs = op.value("references", J::array());
    if (refs.empty())
        refs.push_back({{"kind", "part"}});
    bool whole = false;
    int feature_references = 0;
    J kinds = J::array();
    J resolved_refs = J::array();
    std::vector<std::string> replay_extrude_labels;
    for (auto r : refs) {
        std::string kind = r.at("kind");
        if (kind == "part")
            whole = true;
        if (kind == "feature" || kind == "quilt_feature") {
            // Feedback 2026-12-03 S4: PRO_E_MIRROR_REF_ITEMS never accepts a raw
            // PRO_FEATURE (it hangs Creo 10's main thread), so resolve a surface/quilt
            // or curve feature to its owned PRO_QUILT / PRO_CURVE geometry items.
            // FEAT-158 (P2-3): for an existing solid extrude feature (even from an
            // earlier job, on any plane, across any planar mirror plane), replay
            // the exact 3D-reflected sketch + extrude using the analytic sketch plane.
            feature_references++;
            std::string feat_label = r.contains("label") && r["label"].is_string()
                                         ? r["label"].get<std::string>()
                                         : std::string();
            ProFeature target = feature(r.contains("label") ? r.at("label") : r.at("id"));
            J owned_quilts = J::array();
            ProFeatureGeomitemVisit(&target, PRO_QUILT, collect_geom_ids, nullptr, &owned_quilts);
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
                } else if (!feat_label.empty() && aliases.contains(feat_label) &&
                           aliases[feat_label].is_object() &&
                           aliases[feat_label].contains("extrude_spec")) {
                    replay_extrude_labels.push_back(feat_label);
                } else {
                    const std::string tail =
                        " Nothing was created or modified: no mirror feature, no geometry copy and "
                        "no revision change";
                    throw std::runtime_error(
                        "mirror could not resolve solid feature '" +
                        r.value("label", std::to_string(target.id)) +
                        "' to a mirrorable quilt, curve, or replayable extrude feature "
                        "(ProMirror.h forbids raw PRO_FEATURE). For an extrude created in an "
                        "older version without extrude_spec, recreate it or mirror the whole part "
                        "with {kind:'part'}." +
                        tail);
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
        for (size_t idx = 0; idx < replay_extrude_labels.size(); ++idx) {
            const std::string &src_label = replay_extrude_labels[idx];
            const J &ext_spec = aliases.at(src_label).at("extrude_spec");
            const std::string src_sk_label = ext_spec.at("sketch").get<std::string>();
            if (!aliases.contains(src_sk_label) || !aliases[src_sk_label].is_object() ||
                !aliases[src_sk_label].contains("geometry") ||
                !aliases[src_sk_label].contains("origin") ||
                !aliases[src_sk_label].contains("u_axis") ||
                !aliases[src_sk_label].contains("v_axis") ||
                !aliases[src_sk_label].contains("normal")) {
                throw std::runtime_error("mirror cannot replay extrude '" + src_label +
                                         "': source sketch '" + src_sk_label +
                                         "' lacks saved frame/geometry metadata");
            }
            const J &sk_meta = aliases.at(src_sk_label);
            V orig = vec(sk_meta.at("origin"));
            V u_ax = normalized(vec(sk_meta.at("u_axis")));
            V v_ax = normalized(vec(sk_meta.at("v_axis")));
            V n_ax = normalized(vec(sk_meta.at("normal")));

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
            const std::string target_label =
                replay_extrude_labels.size() == 1
                    ? base_label
                    : unique_mirror_label(base_label, "_" + std::to_string(idx + 1));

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

            J mir_ext_op = ext_spec;
            mir_ext_op["label"] = target_label;
            mir_ext_op["sketch"] = mir_sk_label;
            if (mir_ext_op.contains("thin") && !mir_ext_op["thin"].is_null() &&
                mir_ext_op.contains("thin_side") && mir_ext_op["thin_side"].is_string()) {
                std::string ts = mir_ext_op["thin_side"].get<std::string>();
                if (ts == "side_one")
                    mir_ext_op["thin_side"] = "side_two";
                else if (ts == "side_two")
                    mir_ext_op["thin_side"] = "side_one";
            }
            J ext_res = extrude_or_revolve(mir_ext_op, false);
            created_features.push_back({{"source_feature", src_label},
                                        {"mirrored_sketch", mir_sk_label},
                                        {"mirrored_extrude", target_label},
                                        {"feature_id", ext_res.value("feature_id", -1)}});
        }
        return J{{"implementation", "solid_extrude_mirror_replay"},
                 {"feature_level_mirror", false},
                 {"mirror_expanded", true},
                 {"reference_count", (int)refs.size()},
                 {"feature_reference_count", feature_references},
                 {"mirrored_features", std::move(created_features)},
                 {"mirror_plane_origin_mm", xyz(p0.data())},
                 {"mirror_plane_normal", xyz(m_n.data())},
                 {"reference_kinds", kinds}};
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
    curve_collection(node(node(trajectory, PRO_E_STD_SEC_SELECT), PRO_E_STD_CURVE_COLLECTION_APPL),
                     sketch_curve_refs(op["trajectory"]));
    ProElement setup = node(frame, PRO_E_FRAME_SETUP);
    integer(setup, PRO_E_FRM_NORMAL, PRO_FRAME_NORM_ORIGIN);
    integer(setup, PRO_E_FRM_ORIENT, PRO_FRAME_MIN);
    integer(setup, PRO_E_FRM_USER_X, PRO_FRAME_DEFAULT_START_X);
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
    J extra;
    try {
        extra = populate_profile(section, op);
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

    // Feedback 2026-12-03 S5: report the actual Creo sweep section frame and
    // verify the solved section vertices against the requested profile when no
    // explicit dimensions/constraints override coordinates.
    J sweep_geometry = J::object();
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
            sweep_geometry["section_frame"] = {
                {"u_axis", J::array({sloc[0][0], sloc[0][1], sloc[0][2]})},
                {"v_axis", J::array({sloc[1][0], sloc[1][1], sloc[1][2]})},
                {"normal", J::array({sloc[2][0], sloc[2][1], sloc[2][2]})},
                {"origin", J::array({sloc[3][0], sloc[3][1], sloc[3][2]})}};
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
        if (op.contains("profile") && op["profile"].is_array()) {
            for (const auto &ent : op["profile"]) {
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

    extra["section_path"] = path;
    extra["sweep_geometry"] = sweep_geometry;
    remember(op, f, extra);
    return J{{"sweep_geometry", sweep_geometry}};
}
