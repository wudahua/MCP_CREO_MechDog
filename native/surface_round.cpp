#include "pch.h"
#include "generic_api.h"
#include "inspection_units.h"
#include "assembly_units.h"
#include "surface_measure.h"
#include "quilt_query.h"
#include "surface_round_math.h"
// surface_round.cpp — DEV-074/H08: constant round on the edge shared by two
// member faces of one quilt; FEAT-271 Task 3.3: Fail-Closed guard and controlled
// probe branch for Quilt Chordal / Conic / G2 options.
//
// Contract: docs/development/G5-NATIVE-CONTRACT.md §2.11 (the measured H08
// route), §4.4.2 (surface_round fields). Public constant round keeps the exact
// H08 tree and admission; it does not invent a second round tree.
//
// Task 3.3 offline red line: public surface_round stays Fail-Closed on Chordal,
// Conic and G2 until Creo 10 Quilt hardware probes prove geometry, parameter
// readback and seam curvature via creo_inspect_surface_quality. The native probe
// branch runs ONLY when op["surface_round_probe"] carries the exact token
// kSurfaceRoundProbeToken plus a whitelisted probe envelope; raw worker JSON
// without that envelope is refused before touching the model.
//
// This file is an independent native translation unit (listed in NATIVE_TUS)
// and defines generic_surface_round.

#include <ProContour.h>
#include <ProEdge.h>
#include <ProElement.h>
#include <ProFeature.h>
#include <ProImportfeat.h>
#include <ProIntfData.h>
#include <ProRound.h>
#include <ProSurface.h>
#include <ProSurfacedata.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <optional>
#include <set>
#include <string>
#include <vector>

namespace {

using namespace mechdog::surface_round_math;

constexpr const char *kSurfaceRoundProbeToken = "feat271-task33-surface-round-probe-v1";
constexpr const char *kSurfaceRoundProbeKey = "surface_round_probe";
const double kStationParams[3] = {0.25, 0.5, 0.75};

// Member face ids of the target quilt. The membership test below is what
// refuses a solid face or another quilt's face; a face id that the quilt does
// not own is never handed to the round tree.
struct SurfaceRoundMembers {
    std::vector<int> ids;
    bool visit_ok = true;
    ProError query_code = PRO_TK_NO_ERROR;
};

ProError surface_round_member_cb(ProSurface surface, ProError status, ProAppData data) {
    auto *members = (SurfaceRoundMembers *)data;
    if (status) {
        members->visit_ok = false;
        members->query_code = status;
        return PRO_TK_NO_ERROR;
    }
    int id = -1;
    if (!ProSurfaceIdGet(surface, &id))
        members->ids.push_back(id);
    return PRO_TK_NO_ERROR;
}

SurfaceRoundMembers surface_round_members(ProQuilt quilt) {
    SurfaceRoundMembers members;
    ProError code = ProQuiltSurfaceVisit(quilt, surface_round_member_cb, nullptr, &members);
    if (code) {
        members.visit_ok = false;
        members.query_code = code;
    }
    return members;
}

// §4.4.2 face count projection: a visit failure or an empty quilt is null with
// its own status, never a fabricated zero.
J surface_round_face_count_status(const SurfaceRoundMembers &members,
                                  const InspectionLengthUnits &units,
                                  const MillimeterScale &scale) {
    MeasurementOutcome outcome;
    outcome.available =
        members.visit_ok && members.query_code == PRO_TK_NO_ERROR && !members.ids.empty();
    outcome.query_code = members.query_code;
    outcome.reason = !members.visit_ok || members.query_code ? "quilt_surface_visit_failed"
                     : members.ids.empty()                   ? "quilt_has_no_surfaces"
                                                             : nullptr;
    outcome.value = (double)members.ids.size();
    return measurement_status_json(outcome, units, scale);
}

void surface_round_ids(const J &faces, int ids[2]) {
    for (int index = 0; index < 2; index++) {
        const J &face = faces[index];
        if (!face.is_object() || face.value("kind", std::string()) != "surface")
            throw std::runtime_error(
                "surface_round faces must be two {kind:\"surface\",id:N} members of one quilt");
        const J &raw_id = face.at("id");
        if (!raw_id.is_number_integer() || raw_id < 0 || raw_id > 2147483647)
            throw std::runtime_error("surface_round face id must be a nonnegative 32-bit integer");
        ids[index] = raw_id.get<int>();
    }
    if (ids[0] == ids[1])
        throw std::runtime_error("surface_round needs two different member faces");
}

// One set, constant radius, two-face surface reference. Variable radius, full
// round, edge chains and transitions have no element here on purpose.
ProFeature surface_round_create(const J &op, const J &faces, double radius_mm) {
    ProElement root = node(nullptr, PRO_E_FEATURE_TREE);
    integer(root, PRO_E_FEATURE_TYPE, PRO_FEAT_ROUND);
    text(root, PRO_E_STD_FEATURE_NAME, wide(op.at("label")).c_str());
    ProElement set = node(node(root, PRO_E_RNDCH_SETS), PRO_E_RNDCH_SET);
    integer(set, PRO_E_RNDCH_SHAPE_OPTIONS, PRO_ROUND_TYPE_CONSTANT);
    integer(node(set, PRO_E_RNDCH_COMPOUND_CONIC), PRO_E_RNDCH_CONIC_TYPE, PRO_ROUND_CONIC_DISABLE);
    integer(node(set, PRO_E_RNDCH_COMPOUND_SPINE), PRO_E_RNDCH_BALL_SPINE, PRO_ROUND_ROLLING_BALL);
    ProElement references = node(set, PRO_E_RNDCH_REFERENCES);
    integer(references, PRO_E_RNDCH_REFERENCE_TYPE, PRO_ROUND_REF_SURF_SURF);
    ProSelection first = resolve(faces[0]), second = resolve(faces[1]);
    ref(references, PRO_E_RNDCH_REFERENCE_SURFACE1, first);
    ref(references, PRO_E_RNDCH_REFERENCE_SURFACE2, second);
    ProSelectionFree(&first);
    ProSelectionFree(&second);
    ProElement leg = node(node(node(set, PRO_E_RNDCH_RADII), PRO_E_RNDCH_RADIUS), PRO_E_RNDCH_LEG1);
    integer(leg, PRO_E_RNDCH_LEG_TYPE, PRO_ROUND_RADIUS_TYPE_VALUE);
    real(leg, PRO_E_RNDCH_LEG_VALUE, radius_mm);
    integer(root, PRO_E_RNDCH_ATTACH_TYPE, PRO_ROUND_ATTACHED);
    node(root, PRO_E_RNDCH_TRANSITIONS);
    ProFeature feature = create(root);
    CK(ProElementFree(&root));
    return feature;
}

// ---------------------------------------------------------------------------
// Native Fail-Closed validation of public advanced fields (defense in depth).
// Mirrors Python surface_round_probe.py codes so raw job payloads bypassing the
// Python schema still fail closed with the same structured code prefixes.
// ---------------------------------------------------------------------------

double native_finite_number(const J &value, const std::string &code, const std::string &name) {
    if (!value.is_number() || value.is_boolean() || !std::isfinite(value.get<double>()))
        throw std::runtime_error(code + ": " + name + " must be a finite number");
    return value.get<double>();
}

double native_chordal_length(const J &value) {
    const double number =
        native_finite_number(value, "SURFACE_ROUND_CHORDAL_LENGTH_INVALID", "chordal_length_mm");
    if (!(number > 0.0 && number <= kChordalLengthMaxMm))
        throw std::runtime_error(
            "SURFACE_ROUND_CHORDAL_LENGTH_RANGE: chordal_length_mm must be in (0, " +
            std::to_string((int)kChordalLengthMaxMm) + "] mm, got " + std::to_string(number));
    return number;
}

double native_conic_rho(const J &value) {
    const double number =
        native_finite_number(value, "SURFACE_ROUND_CONIC_RHO_INVALID", "conic_rho");
    if (!(number >= kConicRhoMin && number <= kConicRhoMax))
        throw std::runtime_error("SURFACE_ROUND_CONIC_RHO_RANGE: conic_rho must be in [0.05, 0.95] "
                                 "(ProRound.h PRO_E_RNDCH_CONIC_VALUE), got " +
                                 std::to_string(number));
    return number;
}

bool has_nonnull(const J &obj, const char *key) {
    return obj.contains(key) && !obj.at(key).is_null();
}

bool native_flag(const J &obj, const char *key) {
    if (!has_nonnull(obj, key))
        return false;
    if (!obj.at(key).is_boolean())
        throw std::runtime_error(std::string("SURFACE_ROUND_OPTION_TYPE: ") + key +
                                 " must be a boolean");
    return obj.at(key).get<bool>();
}

struct SurfaceRoundProbeSpec {
    std::string mode;
    double chordal_length_mm = 0.0;
    double conic_rho = 0.0;
    std::optional<double> leg1_mm;
    std::optional<double> leg2_mm;
    std::string leg_value_mode = "chord";
    std::string conic_dep_opt = "independent";
    bool include_conic_dep_opt = false;
    bool include_rolling_ball = true;
    std::string attach_type = "attached";
    bool create_seam_copies = false;
};

std::optional<SurfaceRoundProbeSpec> parse_public_advanced_fields_native(const J &op) {
    static const char *const keys[] = {"round_type", "chordal",       "chordal_length_mm",
                                       "conic",      "conic_rho",     "curvature_continuous",
                                       "g2",         "chordal_length"};
    bool any = false;
    for (const char *key : keys) {
        if (has_nonnull(op, key))
            any = true;
    }
    if (!any)
        return std::nullopt;

    const bool f_chordal = native_flag(op, "chordal");
    const bool f_conic = native_flag(op, "conic");
    const bool f_g2a = native_flag(op, "curvature_continuous");
    const bool f_g2b = native_flag(op, "g2");
    std::string round_type;
    if (has_nonnull(op, "round_type")) {
        if (!op.at("round_type").is_string())
            throw std::runtime_error(
                "SURFACE_ROUND_ROUND_TYPE_INVALID: round_type must be a string");
        round_type = op.at("round_type").get<std::string>();
        if (round_type != "constant" && round_type != "chordal" && round_type != "conic" &&
            round_type != "g2")
            throw std::runtime_error("SURFACE_ROUND_ROUND_TYPE_INVALID: unknown round_type " +
                                     round_type);
    }
    bool has_chord_len = has_nonnull(op, "chordal_length_mm");
    double chord_len_mm = 0.0;
    if (has_chord_len)
        chord_len_mm = native_chordal_length(op.at("chordal_length_mm"));
    if (has_nonnull(op, "chordal_length"))
        throw std::runtime_error(
            "SURFACE_ROUND_OPTION_TYPE: unknown chordal_length alias; canonical field is "
            "chordal_length_mm");
    bool has_rho = has_nonnull(op, "conic_rho");
    double rho_val = 0.0;
    if (has_rho)
        rho_val = native_conic_rho(op.at("conic_rho"));

    std::set<std::string> modes;
    if (round_type == "chordal" || round_type == "conic" || round_type == "g2")
        modes.insert(round_type);
    if (f_chordal || has_chord_len)
        modes.insert("chordal");
    if (f_conic || has_rho)
        modes.insert("conic");
    if (f_g2a || f_g2b)
        modes.insert("g2");
    if (modes.count("chordal") && has_nonnull(op, "chordal") && !op.at("chordal").get<bool>())
        throw std::runtime_error(
            "SURFACE_ROUND_COMBINATION_CONFLICT: chordal=False contradicts chordal request");
    if (modes.count("conic") && has_nonnull(op, "conic") && !op.at("conic").get<bool>())
        throw std::runtime_error(
            "SURFACE_ROUND_COMBINATION_CONFLICT: conic=False contradicts conic request");
    if (modes.size() > 1)
        throw std::runtime_error(
            "SURFACE_ROUND_COMBINATION_CONFLICT: cannot combine chordal, conic and g2 modes");
    if (modes.empty())
        return std::nullopt;
    const std::string mode = *modes.begin();
    if (mode == "chordal") {
        if (!has_chord_len)
            throw std::runtime_error(
                "SURFACE_ROUND_CHORDAL_LENGTH_REQUIRED: Chordal round requires chordal_length_mm");
        SurfaceRoundProbeSpec spec;
        spec.mode = "chordal";
        spec.chordal_length_mm = chord_len_mm;
        spec.leg_value_mode = "chord";
        spec.include_rolling_ball = true;
        spec.attach_type = "attached";
        spec.create_seam_copies = false;
        return spec;
    }
    if (mode == "conic") {
        if (!has_rho)
            throw std::runtime_error(
                "SURFACE_ROUND_CONIC_RHO_REQUIRED: Conic round requires conic_rho");
        SurfaceRoundProbeSpec spec;
        spec.mode = "conic";
        spec.conic_rho = rho_val;
        spec.conic_dep_opt = "independent";
        spec.include_rolling_ball = true;
        spec.attach_type = "attached";
        spec.create_seam_copies = false;
        return spec;
    }
    throw std::runtime_error(
        "SURFACE_ROUND_G2_UNVERIFIED: Quilt surface_round G2 is Fail-Closed on native without the "
        "controlled probe envelope");
}

// ---------------------------------------------------------------------------
// Probe envelope parsing (strict token, allowlist, types, SDK ranges).
// ---------------------------------------------------------------------------

bool strict_json_bool(const J &obj, const char *key, bool fallback) {
    if (!has_nonnull(obj, key))
        return fallback;
    if (!obj.at(key).is_boolean())
        throw std::runtime_error(std::string("SURFACE_ROUND_PROBE_FIELD_TYPE: ") + key +
                                 " must be a boolean");
    return obj.at(key).get<bool>();
}

std::optional<double> strict_leg_mm(const J &obj, const char *key) {
    if (!has_nonnull(obj, key))
        return std::nullopt;
    const double v = native_finite_number(obj.at(key), "SURFACE_ROUND_PROBE_LEG_INVALID", key);
    if (!(v > 0.0 && v <= kLegMaxMm))
        throw std::runtime_error(std::string("SURFACE_ROUND_PROBE_LEG_RANGE: ") + key +
                                 " must be in (0, 10000] mm");
    return v;
}

SurfaceRoundProbeSpec parse_surface_round_probe_spec(const J &env) {
    if (!env.is_object())
        throw std::runtime_error(
            "SURFACE_ROUND_PROBE_FORMAT: surface_round_probe must be an object");
    static const std::set<std::string> allowed = {"token",
                                                  "mode",
                                                  "chordal_length_mm",
                                                  "conic_rho",
                                                  "leg1_mm",
                                                  "leg2_mm",
                                                  "leg_value_mode",
                                                  "conic_dep_opt",
                                                  "include_conic_dep_opt",
                                                  "include_rolling_ball",
                                                  "attach_type",
                                                  "create_seam_copies"};
    std::vector<std::string> unknown;
    for (auto it = env.begin(); it != env.end(); ++it) {
        if (!allowed.count(it.key()))
            unknown.push_back(it.key());
    }
    if (!unknown.empty()) {
        std::string joined;
        for (const auto &name : unknown)
            joined += (joined.empty() ? "" : ",") + name;
        throw std::runtime_error("SURFACE_ROUND_PROBE_UNKNOWN_FIELD: " + joined);
    }
    if (!env.contains("token") || !env.at("token").is_string() ||
        env.at("token").get<std::string>() != kSurfaceRoundProbeToken)
        throw std::runtime_error(
            "SURFACE_ROUND_PROBE_TOKEN_INVALID: surface_round_probe.token does not match the "
            "controlled FEAT-271 Task 3.3 probe token; public surface_round is Fail-Closed");

    SurfaceRoundProbeSpec spec;
    if (!env.contains("mode") || !env.at("mode").is_string())
        throw std::runtime_error("SURFACE_ROUND_PROBE_MODE_INVALID: mode string is required");
    spec.mode = env.at("mode").get<std::string>();
    if (spec.mode != "chordal" && spec.mode != "conic" && spec.mode != "g2" &&
        spec.mode != "constant_control")
        throw std::runtime_error(
            "SURFACE_ROUND_PROBE_MODE_INVALID: mode must be chordal/conic/g2/constant_control");

    std::vector<std::string> forbidden;
    if (spec.mode == "chordal")
        forbidden = {"conic_rho", "conic_dep_opt", "include_conic_dep_opt", "leg2_mm"};
    else if (spec.mode == "conic")
        forbidden = {"chordal_length_mm", "leg_value_mode", "include_conic_dep_opt"};
    else if (spec.mode == "g2")
        forbidden = {"chordal_length_mm", "conic_rho", "leg_value_mode", "conic_dep_opt",
                     "leg2_mm"};
    else
        forbidden = {"chordal_length_mm", "conic_rho", "leg_value_mode",
                     "conic_dep_opt",     "leg2_mm",   "include_conic_dep_opt"};
    for (const auto &key : forbidden) {
        if (has_nonnull(env, key.c_str()))
            throw std::runtime_error("SURFACE_ROUND_PROBE_MODE_FIELD_CONFLICT: " + key +
                                     " does not apply to probe mode " + spec.mode);
    }

    spec.include_rolling_ball = strict_json_bool(env, "include_rolling_ball", true);
    spec.create_seam_copies = strict_json_bool(env, "create_seam_copies", false);
    spec.leg1_mm = strict_leg_mm(env, "leg1_mm");
    if (has_nonnull(env, "attach_type")) {
        if (!env.at("attach_type").is_string())
            throw std::runtime_error(
                "SURFACE_ROUND_PROBE_ATTACH_INVALID: attach_type must be string");
        spec.attach_type = env.at("attach_type").get<std::string>();
        if (spec.attach_type != "attached" && spec.attach_type != "unattached")
            throw std::runtime_error(
                "SURFACE_ROUND_PROBE_ATTACH_INVALID: attach_type must be attached/unattached");
    }

    if (spec.mode == "chordal") {
        if (!has_nonnull(env, "chordal_length_mm"))
            throw std::runtime_error(
                "SURFACE_ROUND_CHORDAL_LENGTH_REQUIRED: chordal probe requires chordal_length_mm");
        spec.chordal_length_mm = native_chordal_length(env.at("chordal_length_mm"));
        if (has_nonnull(env, "leg_value_mode")) {
            if (!env.at("leg_value_mode").is_string())
                throw std::runtime_error(
                    "SURFACE_ROUND_PROBE_LEG_VALUE_MODE_INVALID: leg_value_mode must be string");
            spec.leg_value_mode = env.at("leg_value_mode").get<std::string>();
            if (spec.leg_value_mode != "chord" && spec.leg_value_mode != "explicit_leg_value")
                throw std::runtime_error("SURFACE_ROUND_PROBE_LEG_VALUE_MODE_INVALID: expected "
                                         "chord/explicit_leg_value");
        }
        if (spec.leg_value_mode == "explicit_leg_value" && !spec.leg1_mm.has_value())
            throw std::runtime_error(
                "SURFACE_ROUND_PROBE_LEG1_REQUIRED: explicit_leg_value requires leg1_mm");
    } else if (spec.mode == "conic") {
        if (!has_nonnull(env, "conic_rho"))
            throw std::runtime_error(
                "SURFACE_ROUND_CONIC_RHO_REQUIRED: conic probe requires conic_rho");
        spec.conic_rho = native_conic_rho(env.at("conic_rho"));
        if (has_nonnull(env, "conic_dep_opt")) {
            if (!env.at("conic_dep_opt").is_string())
                throw std::runtime_error(
                    "SURFACE_ROUND_PROBE_CONIC_DEP_OPT_INVALID: conic_dep_opt must be string");
            spec.conic_dep_opt = env.at("conic_dep_opt").get<std::string>();
        }
        if (spec.conic_dep_opt != "independent" && spec.conic_dep_opt != "dependent")
            throw std::runtime_error(
                "SURFACE_ROUND_PROBE_CONIC_DEP_OPT_INVALID: expected independent/dependent");
        if (spec.conic_dep_opt == "independent" && !spec.include_rolling_ball)
            throw std::runtime_error(
                "SURFACE_ROUND_COMBINATION_CONFLICT: PRO_ROUND_CONIC_INDEPENDENT requires "
                "PRO_ROUND_ROLLING_BALL per Round_chamfer.html");
        if (spec.conic_dep_opt == "independent")
            spec.leg2_mm = strict_leg_mm(env, "leg2_mm");
    } else if (spec.mode == "g2") {
        spec.include_conic_dep_opt = strict_json_bool(env, "include_conic_dep_opt", false);
    }
    return spec;
}

// Probe-only tree builder following ProRound.h / Round_chamfer.html rules:
// - Chordal: SHAPE_OPTIONS = PRO_ROUND_TYPE_CHORDAL (1<<18), CONIC_TYPE = DISABLE, LEG1 value.
// - Conic (independent, SDK-documented): CONIC_TYPE = ENABLE, CONIC_VALUE = rho,
//   CONIC_DEP_OPT = INDEPENDENT, LEG1 + LEG2 both present, BALL_SPINE = ROLLING_BALL.
//   (generic_round.cpp conic omitted LEG2 and BALL_SPINE; this probe tests the SDK table.)
// - Conic (dependent): CONIC_TYPE = ENABLE, CONIC_VALUE = rho, CONIC_DEP_OPT = DEPENDENT, no LEG2.
// - G2: CONIC_TYPE = PRO_ROUND_CURV_CONTINUOUS (3), no CONIC_VALUE (header requires CONIC_VALUE
//   only for CONIC_ENABLE), LEG1 value = radius_mm (or leg1_mm override).
ProFeature surface_round_advanced_create(const J &op, const J &faces,
                                         const SurfaceRoundProbeSpec &spec, double radius_mm) {
    const double leg1_value = spec.leg1_mm.value_or(radius_mm);
    ProElement root = node(nullptr, PRO_E_FEATURE_TREE);
    integer(root, PRO_E_FEATURE_TYPE, PRO_FEAT_ROUND);
    text(root, PRO_E_STD_FEATURE_NAME, wide(op.at("label")).c_str());
    ProElement set = node(node(root, PRO_E_RNDCH_SETS), PRO_E_RNDCH_SET);
    integer(set, PRO_E_RNDCH_SHAPE_OPTIONS,
            spec.mode == "chordal" ? PRO_ROUND_TYPE_CHORDAL : PRO_ROUND_TYPE_CONSTANT);
    ProElement compound_conic = node(set, PRO_E_RNDCH_COMPOUND_CONIC);
    if (spec.mode == "chordal") {
        integer(compound_conic, PRO_E_RNDCH_CONIC_TYPE, PRO_ROUND_CONIC_DISABLE);
    } else if (spec.mode == "conic") {
        integer(compound_conic, PRO_E_RNDCH_CONIC_TYPE, PRO_ROUND_CONIC_ENABLE);
        real(compound_conic, PRO_E_RNDCH_CONIC_VALUE, spec.conic_rho);
        integer(compound_conic, PRO_E_RNDCH_CONIC_DEP_OPT,
                spec.conic_dep_opt == "independent" ? PRO_ROUND_CONIC_INDEPENDENT
                                                    : PRO_ROUND_CONIC_DEPENDENT);
    } else if (spec.mode == "g2") {
        integer(compound_conic, PRO_E_RNDCH_CONIC_TYPE, PRO_ROUND_CURV_CONTINUOUS);
        if (spec.include_conic_dep_opt)
            integer(compound_conic, PRO_E_RNDCH_CONIC_DEP_OPT, PRO_ROUND_CONIC_DEPENDENT);
    } else { // constant_control
        integer(compound_conic, PRO_E_RNDCH_CONIC_TYPE, PRO_ROUND_CONIC_DISABLE);
    }
    if (spec.include_rolling_ball)
        integer(node(set, PRO_E_RNDCH_COMPOUND_SPINE), PRO_E_RNDCH_BALL_SPINE,
                PRO_ROUND_ROLLING_BALL);
    ProElement references = node(set, PRO_E_RNDCH_REFERENCES);
    integer(references, PRO_E_RNDCH_REFERENCE_TYPE, PRO_ROUND_REF_SURF_SURF);
    ProSelection first = resolve(faces[0]), second = resolve(faces[1]);
    ref(references, PRO_E_RNDCH_REFERENCE_SURFACE1, first);
    ref(references, PRO_E_RNDCH_REFERENCE_SURFACE2, second);
    ProSelectionFree(&first);
    ProSelectionFree(&second);

    ProElement radius_node = node(node(set, PRO_E_RNDCH_RADII), PRO_E_RNDCH_RADIUS);
    ProElement leg1 = node(radius_node, PRO_E_RNDCH_LEG1);
    integer(leg1, PRO_E_RNDCH_LEG_TYPE, PRO_ROUND_RADIUS_TYPE_VALUE);
    double leg1_tree_value = leg1_value;
    if (spec.mode == "chordal") {
        leg1_tree_value = spec.leg_value_mode == "chord" ? spec.chordal_length_mm : leg1_value;
    }
    real(leg1, PRO_E_RNDCH_LEG_VALUE, leg1_tree_value);
    if (spec.mode == "conic" && spec.conic_dep_opt == "independent") {
        const double leg2_value = spec.leg2_mm.value_or(leg1_tree_value);
        ProElement leg2 = node(radius_node, PRO_E_RNDCH_LEG2);
        integer(leg2, PRO_E_RNDCH_LEG_TYPE, PRO_ROUND_RADIUS_TYPE_VALUE);
        real(leg2, PRO_E_RNDCH_LEG_VALUE, leg2_value);
    }
    integer(root, PRO_E_RNDCH_ATTACH_TYPE,
            spec.attach_type == "unattached" ? PRO_ROUND_UNATTACHED : PRO_ROUND_ATTACHED);
    node(root, PRO_E_RNDCH_TRANSITIONS);
    ProFeature feature = create(root);
    CK(ProElementFree(&root));
    return feature;
}

// ---------------------------------------------------------------------------
// Tree readback: ProFeatureElemtreeExtract first, ProFeatureElemtreeCreate
// fallback. Missing values stay JSON null (never 0 or false).
// ---------------------------------------------------------------------------

struct RoundTreeReadbackState {
    std::optional<int> shape_options;
    std::optional<int> conic_type;
    std::optional<double> conic_value;
    std::optional<int> conic_dep_opt;
    std::vector<double> leg_values;
};

ProError round_tree_readback_cb(ProElement, ProElement elem, ProElempath, ProAppData data) {
    auto *state = (RoundTreeReadbackState *)data;
    ProElemId id = (ProElemId)0;
    if (ProElementIdGet(elem, &id) != PRO_TK_NO_ERROR)
        return PRO_TK_NO_ERROR;
    const int eid = (int)id;
    if (eid == PRO_E_RNDCH_SHAPE_OPTIONS && !state->shape_options.has_value()) {
        int value = 0;
        if (ProElementIntegerGet(elem, nullptr, &value) == PRO_TK_NO_ERROR)
            state->shape_options = value;
    } else if (eid == PRO_E_RNDCH_CONIC_TYPE && !state->conic_type.has_value()) {
        int value = 0;
        if (ProElementIntegerGet(elem, nullptr, &value) == PRO_TK_NO_ERROR)
            state->conic_type = value;
    } else if (eid == PRO_E_RNDCH_CONIC_VALUE && !state->conic_value.has_value()) {
        double value = 0.0;
        if (ProElementDoubleGet(elem, nullptr, &value) == PRO_TK_NO_ERROR)
            state->conic_value = value;
    } else if (eid == PRO_E_RNDCH_CONIC_DEP_OPT && !state->conic_dep_opt.has_value()) {
        int value = 0;
        if (ProElementIntegerGet(elem, nullptr, &value) == PRO_TK_NO_ERROR)
            state->conic_dep_opt = value;
    } else if (eid == PRO_E_RNDCH_LEG_VALUE) {
        double value = 0.0;
        if (ProElementDoubleGet(elem, nullptr, &value) == PRO_TK_NO_ERROR)
            state->leg_values.push_back(value);
    }
    return PRO_TK_NO_ERROR;
}

J tree_readback_json(ProFeature feature) {
    ProElement tree = nullptr;
    const ProError extract_code =
        ProFeatureElemtreeExtract(&feature, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &tree);
    ProError fallback_code = PRO_TK_NO_ERROR;
    std::string api;
    ProElement active_tree = nullptr;
    if (extract_code == PRO_TK_NO_ERROR && tree != nullptr) {
        active_tree = tree;
        api = "ProFeatureElemtreeExtract";
    } else {
        if (tree != nullptr) {
            ProFeatureElemtreeFree(&feature, tree);
            tree = nullptr;
        }
        ProElement fallback_tree = nullptr;
        fallback_code = ProFeatureElemtreeCreate(&feature, &fallback_tree);
        if (fallback_code == PRO_TK_NO_ERROR && fallback_tree != nullptr) {
            active_tree = fallback_tree;
            api = "ProFeatureElemtreeCreate";
        }
    }
    RoundTreeReadbackState state;
    ProError visit_code = PRO_TK_NO_ERROR;
    if (active_tree != nullptr) {
        visit_code =
            ProElemtreeElementVisit(active_tree, nullptr, nullptr, round_tree_readback_cb, &state);
        ProFeatureElemtreeFree(&feature, active_tree);
    }
    const bool available = active_tree != nullptr && visit_code == PRO_TK_NO_ERROR;
    J out = {
        {"available", available},
        {"api", api.empty() ? J(nullptr) : J(api)},
        {"extract_code", (int)extract_code},
        {"create_fallback_code",
         extract_code == PRO_TK_NO_ERROR ? J(nullptr) : J((int)fallback_code)},
        {"visit_code", (int)visit_code},
        {"shape_options", state.shape_options.has_value() ? J(*state.shape_options) : J(nullptr)},
        {"conic_type", state.conic_type.has_value() ? J(*state.conic_type) : J(nullptr)},
        {"conic_value", state.conic_value.has_value() ? J(*state.conic_value) : J(nullptr)},
        {"conic_dep_opt", state.conic_dep_opt.has_value() ? J(*state.conic_dep_opt) : J(nullptr)},
        {"leg_values", J::array()}};
    for (double v : state.leg_values)
        out["leg_values"].push_back(v);
    if (!available) {
        out["reason"] = active_tree == nullptr
                            ? "ProFeatureElemtreeExtract and ProFeatureElemtreeCreate both failed"
                            : "ProElemtreeElementVisit failed";
    } else {
        out["reason"] = nullptr;
    }
    return out;
}

// ---------------------------------------------------------------------------
// Chordal / seam geometric measurements on the created round blend face.
// ---------------------------------------------------------------------------

J point_mm_json(const ProVector native_point, double native_to_mm) {
    return J::array({native_point[0] * native_to_mm, native_point[1] * native_to_mm,
                     native_point[2] * native_to_mm});
}

std::optional<double> native_point_dist(const ProVector a, const ProVector b) {
    const double dx = a[0] - b[0], dy = a[1] - b[1], dz = a[2] - b[2];
    const double d = std::sqrt(dx * dx + dy * dy + dz * dz);
    if (!std::isfinite(d))
        return std::nullopt;
    return d;
}

struct EdgeCurveSample {
    bool ok = false;
    ProError query_code = PRO_TK_NO_ERROR;
    ProVector p0{}, p1{};
    double length_native = 0.0;
};

EdgeCurveSample sample_edge_polyline(ProEdge edge) {
    EdgeCurveSample s;
    ProVector deriv1{}, deriv2{}, dir{}, prev{};
    for (int k = 0; k <= 16; ++k) {
        ProVector pt{};
        const double u = (double)k / 16.0;
        const ProError code = ProEdgeXyzdataEval(edge, u, pt, deriv1, deriv2, dir);
        if (code != PRO_TK_NO_ERROR) {
            s.query_code = code;
            return s;
        }
        if (k == 0) {
            for (int i = 0; i < 3; ++i)
                s.p0[i] = pt[i];
        }
        if (k == 16) {
            for (int i = 0; i < 3; ++i)
                s.p1[i] = pt[i];
        }
        if (k > 0) {
            const double seg = std::sqrt((pt[0] - prev[0]) * (pt[0] - prev[0]) +
                                         (pt[1] - prev[1]) * (pt[1] - prev[1]) +
                                         (pt[2] - prev[2]) * (pt[2] - prev[2]));
            s.length_native += seg;
        }
        for (int i = 0; i < 3; ++i)
            prev[i] = pt[i];
    }
    s.ok = s.length_native > 0.0 && std::isfinite(s.length_native);
    if (!s.ok)
        s.query_code = PRO_TK_BAD_INPUTS;
    return s;
}

struct SeamEdgeCollector {
    ProSurface blend_surface = nullptr;
    int blend_id = -1;
    int support1_id = -1;
    int support2_id = -1;
    std::vector<int> seam1_edges;
    std::vector<int> seam2_edges;
    std::vector<int> open_edges;
    bool failed = false;
    ProError error_code = PRO_TK_NO_ERROR;
    bool open_only = false;
};

void push_unique_id(std::vector<int> &ids, int id) {
    if (std::find(ids.begin(), ids.end(), id) == ids.end())
        ids.push_back(id);
}

ProError seam_edge_cb(ProEdge edge, ProError status, ProAppData data) {
    auto *ctx = (SeamEdgeCollector *)data;
    if (status != PRO_TK_NO_ERROR) {
        ctx->failed = true;
        ctx->error_code = status;
        return PRO_TK_NO_ERROR;
    }
    ProEdge next1 = nullptr, next2 = nullptr;
    ProSurface s1 = nullptr, s2 = nullptr;
    const ProError nb_code = ProEdgeNeighborsGet(edge, &next1, &next2, &s1, &s2);
    if (nb_code != PRO_TK_NO_ERROR) {
        ctx->failed = true;
        ctx->error_code = nb_code;
        return PRO_TK_NO_ERROR;
    }
    int edge_id = -1;
    if (ProEdgeIdGet(edge, &edge_id) != PRO_TK_NO_ERROR)
        return PRO_TK_NO_ERROR;
    if (ctx->open_only) {
        if (!(s1 && s2 && s1 != s2))
            push_unique_id(ctx->open_edges, edge_id);
        return PRO_TK_NO_ERROR;
    }
    if (s1 && s2 && s1 != s2) {
        int id1 = -1, id2 = -1;
        ProSurfaceIdGet(s1, &id1);
        ProSurfaceIdGet(s2, &id2);
        if (id1 == ctx->blend_id || id2 == ctx->blend_id) {
            const int other = (id1 == ctx->blend_id) ? id2 : id1;
            if (other == ctx->support1_id)
                push_unique_id(ctx->seam1_edges, edge_id);
            else if (other == ctx->support2_id)
                push_unique_id(ctx->seam2_edges, edge_id);
        }
    }
    return PRO_TK_NO_ERROR;
}

ProError seam_contour_cb(ProContour contour, ProError status, ProAppData data) {
    auto *ctx = (SeamEdgeCollector *)data;
    if (status != PRO_TK_NO_ERROR) {
        ctx->failed = true;
        ctx->error_code = status;
        return PRO_TK_NO_ERROR;
    }
    ProContourEdgeVisit(ctx->blend_surface, contour, seam_edge_cb, nullptr, ctx);
    return PRO_TK_NO_ERROR;
}

SeamEdgeCollector collect_surface_seams(ProSurface surface, int surface_id, int support1_id,
                                        int support2_id, bool open_only) {
    SeamEdgeCollector ctx;
    ctx.blend_surface = surface;
    ctx.blend_id = surface_id;
    ctx.support1_id = support1_id;
    ctx.support2_id = support2_id;
    ctx.open_only = open_only;
    const ProError code = ProSurfaceContourVisit(surface, seam_contour_cb, nullptr, &ctx);
    if (code != PRO_TK_NO_ERROR) {
        ctx.failed = true;
        ctx.error_code = code;
    }
    return ctx;
}

std::optional<ProEdge> init_edge_optional(int edge_id) {
    ProEdge edge = nullptr;
    if (ProEdgeInit((ProSolid)board, edge_id, &edge) != PRO_TK_NO_ERROR || edge == nullptr)
        return std::nullopt;
    return edge;
}

// Given a seam edge id shared by blend and support, compute its polyline length
// (mm) and endpoints (mm). Returns false when geometry cannot be evaluated.
bool edge_endpoints_and_length_mm(int edge_id, double native_to_mm, J &endpoints_out,
                                  double &length_mm_out) {
    auto edge = init_edge_optional(edge_id);
    if (!edge.has_value())
        return false;
    EdgeCurveSample sample = sample_edge_polyline(*edge);
    if (!sample.ok)
        return false;
    endpoints_out =
        J::array({point_mm_json(sample.p0, native_to_mm), point_mm_json(sample.p1, native_to_mm)});
    length_mm_out = sample.length_native * native_to_mm;
    return std::isfinite(length_mm_out);
}

J chordal_measurement_json(ProQuilt result_quilt, const SurfaceRoundMembers &before,
                           const SurfaceRoundMembers &after, const int face_ids[2],
                           double native_to_mm) {
    (void)result_quilt;
    std::vector<int> new_faces;
    for (int id : after.ids) {
        if (std::find(before.ids.begin(), before.ids.end(), id) == before.ids.end())
            new_faces.push_back(id);
    }
    J out = {{"new_face_ids", J::array()}, {"seam_edge_ids_to_face", J::array()}};
    for (int id : new_faces)
        out["new_face_ids"].push_back(id);
    if (new_faces.size() != 1) {
        out["status"] = {
            {"available", false}, {"unit", "mm"}, {"reason", "blend_face_count_not_one"}};
        out["chord_mean_mm"] = nullptr;
        out["chord_min_mm"] = nullptr;
        out["chord_max_mm"] = nullptr;
        out["stations"] = nullptr;
        return out;
    }
    ProSurface blend = nullptr;
    if (ProSurfaceInit((ProMdl)board, new_faces[0], &blend) != PRO_TK_NO_ERROR ||
        blend == nullptr) {
        out["status"] = {
            {"available", false}, {"unit", "mm"}, {"reason", "blend_surface_init_failed"}};
        out["chord_mean_mm"] = nullptr;
        out["chord_min_mm"] = nullptr;
        out["chord_max_mm"] = nullptr;
        out["stations"] = nullptr;
        return out;
    }
    SeamEdgeCollector seams =
        collect_surface_seams(blend, new_faces[0], face_ids[0], face_ids[1], false);
    out["blend_surface_id"] = new_faces[0];
    out["seam_edge_ids_to_face"] = J::array({J(seams.seam1_edges), J(seams.seam2_edges)});
    if (seams.failed || seams.seam1_edges.size() != 1 || seams.seam2_edges.size() != 1) {
        out["status"] = {{"available", false},
                         {"unit", "mm"},
                         {"reason", seams.failed ? "seam_edge_visit_failed"
                                                 : "seam_edge_count_not_one_per_support"},
                         {"query_code", (int)seams.error_code}};
        out["chord_mean_mm"] = nullptr;
        out["chord_min_mm"] = nullptr;
        out["chord_max_mm"] = nullptr;
        out["stations"] = nullptr;
        return out;
    }
    auto edge_a = init_edge_optional(seams.seam1_edges[0]);
    auto edge_b = init_edge_optional(seams.seam2_edges[0]);
    if (!edge_a.has_value() || !edge_b.has_value()) {
        out["status"] = {{"available", false}, {"unit", "mm"}, {"reason", "seam_edge_init_failed"}};
        out["chord_mean_mm"] = nullptr;
        out["chord_min_mm"] = nullptr;
        out["chord_max_mm"] = nullptr;
        out["stations"] = nullptr;
        return out;
    }
    J ep_a, ep_b;
    double len_a = 0.0, len_b = 0.0;
    if (!edge_endpoints_and_length_mm(seams.seam1_edges[0], native_to_mm, ep_a, len_a) ||
        !edge_endpoints_and_length_mm(seams.seam2_edges[0], native_to_mm, ep_b, len_b)) {
        out["status"] = {
            {"available", false}, {"unit", "mm"}, {"reason", "seam_length_eval_failed"}};
        out["chord_mean_mm"] = nullptr;
        out["chord_min_mm"] = nullptr;
        out["chord_max_mm"] = nullptr;
        out["stations"] = nullptr;
        return out;
    }
    out["seam_a_endpoints_mm"] = ep_a;
    out["seam_b_endpoints_mm"] = ep_b;
    out["seam_length_a_mm"] = len_a;
    out["seam_length_b_mm"] = len_b;

    J stations = J::array();
    double sum = 0.0, min_chord = 1e300, max_chord = -1e300;
    for (double u : kStationParams) {
        ProVector p1{}, d1a{}, d2a{}, dir1{}, p2{}, d1b{}, d2b{}, dir2{};
        ProError code = ProEdgeXyzdataEval(*edge_a, u, p1, d1a, d2a, dir1);
        double u2 = 0.0;
        if (code == PRO_TK_NO_ERROR)
            code = ProEdgeParamEval(*edge_b, p1, &u2);
        if (code == PRO_TK_NO_ERROR)
            code = ProEdgeXyzdataEval(*edge_b, u2, p2, d1b, d2b, dir2);
        if (code != PRO_TK_NO_ERROR) {
            out["status"] = {{"available", false},
                             {"unit", "mm"},
                             {"reason", "chord_station_eval_failed"},
                             {"query_code", (int)code},
                             {"failed_u", u}};
            out["chord_mean_mm"] = nullptr;
            out["chord_min_mm"] = nullptr;
            out["chord_max_mm"] = nullptr;
            out["stations"] = nullptr;
            return out;
        }
        const auto dist_native = native_point_dist(p1, p2);
        if (!dist_native.has_value()) {
            out["status"] = {{"available", false},
                             {"unit", "mm"},
                             {"reason", "chord_station_nonfinite"},
                             {"query_code", 0},
                             {"failed_u", u}};
            out["chord_mean_mm"] = nullptr;
            out["chord_min_mm"] = nullptr;
            out["chord_max_mm"] = nullptr;
            out["stations"] = nullptr;
            return out;
        }
        const double chord_mm = *dist_native * native_to_mm;
        stations.push_back({{"u", u},
                            {"chord_mm", chord_mm},
                            {"point1_mm", point_mm_json(p1, native_to_mm)},
                            {"point2_mm", point_mm_json(p2, native_to_mm)},
                            {"seam_b_param", u2}});
        sum += chord_mm;
        min_chord = std::min(min_chord, chord_mm);
        max_chord = std::max(max_chord, chord_mm);
    }
    out["status"] = {{"available", true}, {"unit", "mm"}, {"reason", nullptr}};
    out["chord_mean_mm"] = sum / 3.0;
    out["chord_min_mm"] = min_chord;
    out["chord_max_mm"] = max_chord;
    out["chord_spread_mm"] = max_chord - min_chord;
    out["stations"] = stations;
    return out;
}

// ---------------------------------------------------------------------------
// Isolated single-face measurement quilts for G2 seam inspection via public
// creo_inspect_surface_quality (which only samples open boundary edges).
// Each copy is created from NURBS ProSurfacedata of one source face; we verify
// contours exist AND match an open boundary edge on the copy against the source
// internal seam's endpoints and length before returning its edge id.
// ---------------------------------------------------------------------------

J make_isolated_face_copy(ProSurface source_surf, int source_seam_edge_id, const char *label_suffix,
                          double native_to_mm) {
    J out = {{"available", false},
             {"reason", nullptr},
             {"source_face_seam_edge_id",
              source_seam_edge_id >= 0 ? J(source_seam_edge_id) : J(nullptr)},
             {"source_seam_endpoints_mm", nullptr},
             {"source_seam_length_mm", nullptr},
             {"contour_count", nullptr},
             {"copy_feature_id", nullptr},
             {"copy_surface_ids", nullptr},
             {"matched_open_edge_id", nullptr},
             {"match_endpoint_error_mm", nullptr},
             {"matched_open_edge_length_mm", nullptr}};

    double src_len_mm = 0.0;
    J src_ep = nullptr;
    if (source_seam_edge_id < 0 ||
        !edge_endpoints_and_length_mm(source_seam_edge_id, native_to_mm, src_ep, src_len_mm)) {
        out["reason"] = "source_seam_edge_not_measurable";
        return out;
    }
    out["source_seam_endpoints_mm"] = src_ep;
    out["source_seam_length_mm"] = src_len_mm;

    ProSurfacedata *nurb_data = nullptr;
    ProError code = ProSurfaceToNURBS(source_surf, &nurb_data);
    if (code != PRO_TK_NO_ERROR || nurb_data == nullptr) {
        if (nurb_data != nullptr) {
            ProSurfacedataFree(nurb_data);
        }
        out["reason"] = "ProSurfaceToNURBS failed";
        out["query_code"] = (int)code;
        return out;
    }
    ProContourdata *contours = nullptr;
    code = ProSurfacedataContourArrayGet(nurb_data, &contours);
    int n_contours = 0;
    if (code == PRO_TK_NO_ERROR && contours != nullptr)
        ProArraySizeGet((ProArray)contours, &n_contours);
    out["contour_count"] = n_contours;

    ProIntfData *intf_data = nullptr;
    code = ProIntfDataAlloc(&intf_data);
    if (code != PRO_TK_NO_ERROR || intf_data == nullptr) {
        if (intf_data != nullptr)
            ProIntfDataFree(intf_data);
        ProSurfacedataFree(nurb_data);
        out["reason"] = "ProIntfDataAlloc failed";
        out["query_code"] = (int)code;
        return out;
    }
    code = ProIntfDataSurfaceAppend(intf_data, nurb_data);
    if (code != PRO_TK_NO_ERROR) {
        // Append failed: ownership did not transfer, free nurb_data once here.
        ProIntfDataFree(intf_data);
        ProSurfacedataFree(nurb_data);
        out["reason"] = "ProIntfDataSurfaceAppend failed";
        out["query_code"] = (int)code;
        return out;
    }
    // Append succeeded: ownership of nurb_data moved into intf_data.
    nurb_data = nullptr;

    ProIntfDataSource source{};
    code = ProIntfDataSourceInit(PRO_INTF_NEUTRAL, intf_data, &source);
    ProFeature copy_feat{};
    ProError create_code = code;
    if (code == PRO_TK_NO_ERROR)
        create_code = ProImportfeatCreate((ProSolid)board, &source, nullptr, nullptr, &copy_feat);
    if (code == PRO_TK_NO_ERROR)
        ProIntfDataSourceClean(&source);
    ProIntfDataFree(intf_data);
    intf_data = nullptr;

    out["import_create_code"] = (int)create_code;
    if (create_code != PRO_TK_NO_ERROR || copy_feat.id == 0) {
        out["reason"] = "ProImportfeatCreate failed";
        return out;
    }
    out["copy_feature_id"] = (int)copy_feat.id;
    ProModelitem item{};
    if (ProModelitemInit(board, copy_feat.id, PRO_FEATURE, &item) == PRO_TK_NO_ERROR) {
        std::wstring wname = L"sr_probe_";
        wname += wide(std::string(label_suffix));
        ProModelitemNameSet(&item, const_cast<wchar_t *>(wname.c_str()));
    }

    J copy_surf_items = J::array();
    const ProError visit_code = ProFeatureGeomitemVisit(&copy_feat, PRO_SURFACE, collect_geom_ids,
                                                        nullptr, &copy_surf_items);
    std::vector<int> copy_surf_ids;
    for (const auto &item : copy_surf_items) {
        if (item.is_object() && item.contains("id") && item["id"].is_number_integer())
            copy_surf_ids.push_back(item["id"].get<int>());
    }
    out["copy_surface_ids"] = J(copy_surf_ids);
    if (visit_code != PRO_TK_NO_ERROR || copy_surf_ids.empty()) {
        out["reason"] = "copy_feature_has_no_surfaces";
        out["query_code"] = (int)visit_code;
        return out;
    }

    // Find open boundary edges across the copy feature's surfaces and pick the
    // one whose endpoints and length match the source internal seam.
    const double sx0 = src_ep[0][0].get<double>(), sy0 = src_ep[0][1].get<double>(),
                 sz0 = src_ep[0][2].get<double>();
    const double sx1 = src_ep[1][0].get<double>(), sy1 = src_ep[1][1].get<double>(),
                 sz1 = src_ep[1][2].get<double>();
    double best_score = 1e300;
    std::optional<int> best_edge_id;
    double best_match_err = 0.0, best_len_mm = 0.0;
    const double len_tol_mm = std::fmax(0.05, 0.01 * src_len_mm);

    for (int sid : copy_surf_ids) {
        ProSurface csurf = nullptr;
        if (ProSurfaceInit((ProMdl)board, sid, &csurf) != PRO_TK_NO_ERROR || csurf == nullptr)
            continue;
        SeamEdgeCollector open_ctx = collect_surface_seams(csurf, sid, -1, -1, true);
        for (int eid : open_ctx.open_edges) {
            J ep;
            double len_mm = 0.0;
            if (!edge_endpoints_and_length_mm(eid, native_to_mm, ep, len_mm))
                continue;
            if (std::fabs(len_mm - src_len_mm) > len_tol_mm)
                continue;
            const double ax = ep[0][0].get<double>(), ay = ep[0][1].get<double>(),
                         az = ep[0][2].get<double>();
            const double bx = ep[1][0].get<double>(), by = ep[1][1].get<double>(),
                         bz = ep[1][2].get<double>();
            const double d1 = std::sqrt((ax - sx0) * (ax - sx0) + (ay - sy0) * (ay - sy0) +
                                        (az - sz0) * (az - sz0)) +
                              std::sqrt((bx - sx1) * (bx - sx1) + (by - sy1) * (by - sy1) +
                                        (bz - sz1) * (bz - sz1));
            const double d2 = std::sqrt((ax - sx1) * (ax - sx1) + (ay - sy1) * (ay - sy1) +
                                        (az - sz1) * (az - sz1)) +
                              std::sqrt((bx - sx0) * (bx - sx0) + (by - sy0) * (by - sy0) +
                                        (bz - sz0) * (bz - sz0));
            const double err = std::min(d1, d2);
            // Endpoint sum error must be within 0.1 mm total (0.05 mm per end point).
            if (err <= 0.1 && err < best_score) {
                best_score = err;
                best_edge_id = eid;
                best_match_err = err;
                best_len_mm = len_mm;
            }
        }
    }
    if (!best_edge_id.has_value()) {
        out["reason"] = "no_open_copy_edge_matches_source_seam";
        return out;
    }
    out["available"] = true;
    out["matched_open_edge_id"] = *best_edge_id;
    out["match_endpoint_error_mm"] = best_match_err;
    out["matched_open_edge_length_mm"] = best_len_mm;
    return out;
}

J seam_measurement_copies_json(int blend_surface_id, const int face_ids[2], const J &chordal_block,
                               double native_to_mm) {
    J out = {{"available", false},
             {"reason", nullptr},
             {"interface", "blend_face_to_support1"},
             {"support_face_id", face_ids[0]},
             {"blend_face_id", blend_surface_id},
             {"support_copy", nullptr},
             {"round_copy", nullptr}};
    int seam1_id = -1;
    if (chordal_block.contains("seam_edge_ids_to_face") &&
        chordal_block["seam_edge_ids_to_face"].is_array() &&
        chordal_block["seam_edge_ids_to_face"].size() == 2 &&
        chordal_block["seam_edge_ids_to_face"][0].is_array() &&
        chordal_block["seam_edge_ids_to_face"][0].size() == 1) {
        seam1_id = chordal_block["seam_edge_ids_to_face"][0][0].get<int>();
    }
    if (seam1_id < 0 || blend_surface_id < 0) {
        out["reason"] = "single_blend_seam_to_support1_not_available";
        return out;
    }
    ProSurface blend_surf = nullptr, support_surf = nullptr;
    ProError c1 = ProSurfaceInit((ProMdl)board, blend_surface_id, &blend_surf);
    ProError c2 = ProSurfaceInit((ProMdl)board, face_ids[0], &support_surf);
    if (c1 != PRO_TK_NO_ERROR || c2 != PRO_TK_NO_ERROR || !blend_surf || !support_surf) {
        out["reason"] = "source_surface_init_failed";
        return out;
    }
    out["support_copy"] = make_isolated_face_copy(support_surf, seam1_id, "sup", native_to_mm);
    out["round_copy"] = make_isolated_face_copy(blend_surf, seam1_id, "rnd", native_to_mm);
    const bool ok = out["support_copy"].value("available", false) &&
                    out["round_copy"].value("available", false);
    out["available"] = ok;
    if (!ok)
        out["reason"] = "isolated_copy_open_edge_matching_incomplete";
    return out;
}

} // namespace

void generic_surface_round(const J &op) {
    const bool has_probe_key = has_nonnull(op, kSurfaceRoundProbeKey);
    std::optional<SurfaceRoundProbeSpec> public_advanced;
    if (has_probe_key) {
        if (op.contains("chordal") || op.contains("round_type") || op.contains("conic_rho") ||
            op.contains("g2") || op.contains("curvature_continuous"))
            throw std::runtime_error(
                "SURFACE_ROUND_PROBE_PUBLIC_FIELD_MIX: pass probe options only in "
                "surface_round_probe, never alongside public advanced fields");
        // Parse/validate probe envelope first: bad envelopes fail before any model touch.
        SurfaceRoundProbeSpec probe_spec =
            parse_surface_round_probe_spec(op.at(kSurfaceRoundProbeKey));
        (void)probe_spec;
    } else {
        public_advanced = parse_public_advanced_fields_native(op);
    }

    const J &references = op.at("references");
    if (references.size() != 1 || !references[0].is_object() || !references[0].contains("surfaces"))
        throw std::runtime_error(
            "surface_round accepts exactly one {\"surfaces\":[...]} reference set; "
            "edge chains, multiple sets and transitions are not accepted");
    const J &faces = references[0]["surfaces"];
    if (!faces.is_array() || faces.size() != 2)
        throw std::runtime_error("surface_round requires exactly two member faces");
    const J &raw_radius = op.at("radius");
    if (!raw_radius.is_number() || !std::isfinite(raw_radius.get<double>()) ||
        !(raw_radius.get<double>() > 0.0))
        throw std::runtime_error("surface_round radius must be a finite value greater than zero");
    const double radius_mm = raw_radius.get<double>();

    int face_ids[2] = {-1, -1};
    surface_round_ids(faces, face_ids);

    auto units = inspect_length_units(board);
    auto scale = length_scale_to_mm(board, units);
    ProSelection target = resolve_quilt_reference(op.at("target"), (ProSolid)board, units, scale);
    int quilt_id = quilt_selection_id(target);
    ProSelectionFree(&target);
    ProQuilt quilt = nullptr;
    ProError init_code = ProQuiltInit((ProSolid)board, quilt_id, &quilt);
    if (init_code)
        throw std::runtime_error("surface_round target quilt " + std::to_string(quilt_id) +
                                 " could not be initialised (code " +
                                 std::to_string((int)init_code) + ")");
    SurfaceRoundMembers before = surface_round_members(quilt);
    if (!before.visit_ok || before.query_code)
        throw std::runtime_error("surface_round cannot enumerate the faces of quilt " +
                                 std::to_string(quilt_id) + " (code " +
                                 std::to_string((int)before.query_code) + ")");
    if (before.ids.empty())
        throw std::runtime_error("surface_round target quilt " + std::to_string(quilt_id) +
                                 " has no faces; it is not a usable surface");
    for (int id : face_ids) {
        if (std::find(before.ids.begin(), before.ids.end(), id) == before.ids.end())
            throw std::runtime_error(
                "surface_round face id " + std::to_string(id) + " is not a member of quilt " +
                std::to_string(quilt_id) +
                "; pass two PRO_SURFACE member faces of that quilt, not a solid face or "
                "another quilt's face");
    }
    MeasurementOutcome area_before = quilt_area_native(quilt);
    MeasurementOutcome closed_before = quilt_closed_native(quilt);

    ProFeature feature{};
    std::optional<SurfaceRoundProbeSpec> probe;
    J probe_block;
    if (has_probe_key) {
        probe = parse_surface_round_probe_spec(op.at(kSurfaceRoundProbeKey));
        try {
            feature = surface_round_advanced_create(op, faces, *probe, radius_mm);
        } catch (const std::exception &e) {
            J details = {{"quilt_id", quilt_id},
                         {"feature_id", nullptr},
                         {"face_ids", J::array({face_ids[0], face_ids[1]})}};
            probe_block = {{"mode", probe->mode},
                           {"probe_only", true},
                           {"created", false},
                           {"create_error", e.what()},
                           {"feature_error_report", last_feature_error_report}};
            details["surface_round_probe"] = probe_block;
            stage_operation_result(details);
            throw std::runtime_error(std::string("SURFACE_ROUND_PROBE_CREATE_FAILED [") +
                                     probe->mode + "]: " + e.what());
        }
    } else if (public_advanced.has_value()) {
        probe = public_advanced;
        feature = surface_round_advanced_create(op, faces, *probe, radius_mm);
    } else {
        feature = surface_round_create(op, faces, radius_mm);
    }
    ProFeatStatus status = PRO_FEAT_ACTIVE;
    CK(ProFeatureStatusGet(&feature, &status));
    ProFeattype feature_type = 0;
    CK(ProFeatureTypeGet(&feature, &feature_type));

    ProQuilt result_quilt = nullptr;
    ProError result_init = ProQuiltInit((ProSolid)board, quilt_id, &result_quilt);
    SurfaceRoundMembers after;
    MeasurementOutcome area_after, closed_after;
    if (result_init) {
        after.visit_ok = false;
        after.query_code = result_init;
        area_after.reason = "quilt_init_failed";
        area_after.query_code = result_init;
        closed_after.reason = "quilt_init_failed";
        closed_after.query_code = result_init;
    } else {
        after = surface_round_members(result_quilt);
        area_after = quilt_area_native(result_quilt);
        closed_after = quilt_closed_native(result_quilt);
    }
    const char *closure = quilt_closed_is_open(closed_after) ? "open"
                          : closed_after.available           ? "closed"
                                                             : "unknown";
    // Solid-face evidence is read from the kernel's own solid-face collection;
    // a quilt round must leave the quilt a quilt, so a nonzero count is
    // reported rather than inferred away.
    J state = inspection(false);
    J solid_faces = state.contains("surfaces") && state["surfaces"].is_array()
                        ? J((int)state["surfaces"].size())
                        : J(nullptr);

    J details = {{"radius", radius_mm},
                 {"quilt_id", quilt_id},
                 {"face_ids", J::array({face_ids[0], face_ids[1]})},
                 {"feature_id", (int)feature.id},
                 {"feature_status", (int)status},
                 {"feature_type", (int)feature_type},
                 {"face_count_before",
                  before.visit_ok && before.query_code == PRO_TK_NO_ERROR && !before.ids.empty()
                      ? J((int)before.ids.size())
                      : J(nullptr)},
                 {"closed", quilt_closed_is_open(closed_after) ? J(false)
                            : closed_after.available           ? J(true)
                                                               : J(nullptr)},
                 {"closed_status", measurement_status_json(closed_after, units, scale)},
                 {"quilt_closed_native", closure},
                 {"has_solid", state["has_solid"]},
                 {"solid_surface_count", solid_faces},
                 {"reference_application", round_reference_application(feature, 1)}};
    J before_closed = nullptr;
    if (closed_before.available)
        before_closed = true;
    else if (quilt_closed_is_open(closed_before))
        before_closed = false;
    details["closed_before"] = before_closed;
    J before_fields =
        area_fields_json(area_before, units, scale, "area_before_mm2", "area_before_status");
    for (auto it = before_fields.begin(); it != before_fields.end(); ++it)
        details[it.key()] = it.value();
    J after_fields = area_fields_json(area_after, units, scale, "area_mm2", "area_status");
    for (auto it = after_fields.begin(); it != after_fields.end(); ++it)
        details[it.key()] = it.value();
    details["face_count_before_status"] = surface_round_face_count_status(before, units, scale);
    details["face_count"] =
        after.visit_ok && after.query_code == PRO_TK_NO_ERROR && !after.ids.empty()
            ? J((int)after.ids.size())
            : J(nullptr);
    details["face_count_status"] = surface_round_face_count_status(after, units, scale);

    if (probe.has_value()) {
        ProBoolean incomplete = PRO_B_FALSE;
        ProError inc_code = ProFeatureIsIncomplete(&feature, &incomplete);
        probe_block = {{"mode", probe->mode},
                       {"probe_only", true},
                       {"created", (int)feature.id != 0},
                       {"feature_incomplete",
                        inc_code == PRO_TK_NO_ERROR ? J(incomplete == PRO_B_TRUE) : J(nullptr)},
                       {"feature_incomplete_query_code", (int)inc_code},
                       {"tree_readback", tree_readback_json(feature)},
                       {"chordal_measurement", nullptr},
                       {"seam_measurement_copies", nullptr}};
        if (status == PRO_FEAT_ACTIVE && !result_init && after.visit_ok &&
            after.query_code == PRO_TK_NO_ERROR) {
            J cm = chordal_measurement_json(result_quilt, before, after, face_ids, scale.scale);
            probe_block["chordal_measurement"] = cm;
            int blend_surface_id = -1;
            if (cm.contains("blend_surface_id") && cm.at("blend_surface_id").is_number_integer())
                blend_surface_id = cm.at("blend_surface_id").get<int>();
            if (probe->create_seam_copies) {
                probe_block["seam_measurement_copies"] =
                    seam_measurement_copies_json(blend_surface_id, face_ids, cm, scale.scale);
            }
        }
        if (!probe_block.contains("chordal_measurement") ||
            probe_block.at("chordal_measurement").is_null()) {
            probe_block["chordal_measurement"] = {
                {"status",
                 {{"available", false},
                  {"unit", "mm"},
                  {"reason", status != PRO_FEAT_ACTIVE ? "round_feature_not_active"
                                                       : "result_quilt_not_readable"}}},
                {"chord_mean_mm", nullptr}};
        }
        details["surface_round_probe"] = probe_block;
    }

    // The failed feature's record keeps the ids and the measured before side,
    // so a caller can tell "the faces do not share an edge" apart from an
    // unmeasured quilt.
    stage_operation_result(details);

    if (status != PRO_FEAT_ACTIVE) {
        last_feature_error_report = feature_error_report("ProFeatureStatusGet", (ProError)status,
                                                         "surface_round_regeneration");
        throw std::runtime_error(
            "surface_round regeneration failed (feature_status=" + std::to_string((int)status) +
            ", feature_id=" + std::to_string((int)feature.id) +
            ", quilt_id=" + std::to_string(quilt_id) + ", faces=" + std::to_string(face_ids[0]) +
            "/" + std::to_string(face_ids[1]) +
            "); the two faces must share an edge of that quilt (2026-11-08 H08: a "
            "non-adjacent pair fails regeneration and rolls back)");
    }
    if (feature_type != PRO_FEAT_ROUND)
        throw std::runtime_error("surface_round produced feature type " +
                                 std::to_string((int)feature_type) + " instead of a round");
    if (!after.visit_ok || after.query_code)
        throw std::runtime_error("surface_round cannot re-read the result quilt faces (code " +
                                 std::to_string((int)after.query_code) + ")");
    if (!area_after.available)
        throw std::runtime_error(std::string("surface_round result quilt is not measurable") +
                                 (area_after.reason ? ": " : "") +
                                 (area_after.reason ? area_after.reason : ""));
    // A round removes a corner from the quilt; an unchanged or larger area is
    // a silent no-op, not a success. Unattached diagnostic probes do not merge
    // into the target quilt, so the area-drop rule only applies to attached ones.
    const bool attached_mode = !probe.has_value() || (probe->attach_type != "unattached");
    if (attached_mode && area_before.available && area_after.available &&
        area_after.value >= area_before.value)
        throw std::runtime_error(
            "surface_round removed no area (before=" + std::to_string(area_before.value) +
            " after=" + std::to_string(area_after.value) +
            " native units); the faces may not share the selected edge or the radius may "
            "not cut this quilt");
    remember(op, feature, {{"quilt_id", quilt_id}});
}
