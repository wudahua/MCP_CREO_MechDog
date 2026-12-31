// assembly_constraints.cpp - assembly constraints and components.
// DEV-004 P3: one domain split out of advanced.cpp; shared symbols live in
// generic_internal.h.
#include "pch.h"
#include "toolkit_raii.h"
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
#include <ProFit.h>
#include "geometry_diagnostics.h"
#include "preview.h"
#include "appearance.h"
#include "flange_profile.h"
#include <ProCurve.h>
#include <iomanip>
#include <sstream>

// ProAsmcompconstraintArrayFree deep-frees allocated constraints, so this array
// keeps its own owner instead of the generic ProArrayFree guard.
using ConstraintSelection = mechdog::raii::ProSelectionHandle;
struct ConstraintArray {
    ProAsmcompconstraint *value = nullptr;
    ~ConstraintArray() {
        if (value)
            ProAsmcompconstraintArrayFree(value);
    }
};

static void fix_component(ProAsmcomp *c) {
    ConstraintArray list;
    CK(ProArrayAlloc(1, sizeof(ProAsmcompconstraint), 1, (ProArray *)&list.value));
    CK(ProAsmcompconstraintAlloc(&list.value[0]));
    CK(ProAsmcompconstraintTypeSet(list.value[0], PRO_ASM_FIX));
    ProError e = ProAsmcompConstraintsSet(nullptr, c, list.value);
    check(e, "FixComponent");
}
static J component_aliases_for(int component_id, const J &saved_aliases) {
    J result = J::object();
    for (auto item : saved_aliases)
        if (item.value("feature_id", -1) == component_id)
            result = item.value("component_aliases", J::object());
    if (component_aliases_in_flight.count(component_id))
        result = component_aliases_in_flight.at(component_id);
    return result;
}
static ProSelection component_reference(ProAsmcomp *component, const J &reference) {
    ProMdl child;
    CK(ProAsmcompMdlGet(component, &child));
    ProMdl saved = board;
    J saved_aliases = aliases;
    ProSelection local;
    board = child;
    aliases = component_aliases_for(component->id, saved_aliases);
    // DEV-089 T1: the moving component is being placed by this very job, so it
    // has no solved occurrence pose. An assembly-space selector cannot name it.
    const bool saved_placement = occurrence_placement_available;
    occurrence_placement_available = false;
    try {
        local = resolve(reference);
    } catch (...) {
        occurrence_placement_available = saved_placement;
        board = saved;
        aliases = saved_aliases;
        throw;
    }
    occurrence_placement_available = saved_placement;
    board = saved;
    aliases = saved_aliases;
    ProModelitem mi;
    CK(ProSelectionModelitemGet(local, &mi));
    ProSelectionFree(&local);
    ProIdTable ids = {};
    ids[0] = component->id;
    ProAsmcomppath path;
    CK(ProAsmcomppathInit((ProSolid)board, ids, 1, &path));
    mechdog::raii::ProSelectionHandle contextual;
    CK(ProSelectionAlloc(&path, &mi, contextual.out()));
    return contextual.release();
}
// FEAT-068 A1: a geometric selector resolves to a surface id, but a constraint
// is only legal on a real plane (mate/align families) or a real cylinder (insert).
// The Python layer can only filter by shape, so the measured type is re-checked
// here after resolution instead of trusting the selector. BUG-136: the message
// names the constraint type that actually failed; the old text always said
// "concentric/insert" even when the rejected slot was a mate_offset.
static void require_constraint_surface_type(ProSelection selection, const char *role,
                                            bool plane_required, const J &reference,
                                            const std::string &constraint_type) {
    ProModelitem mi;
    CK(ProSelectionModelitemGet(selection, &mi));
    if (mi.type != PRO_SURFACE)
        throw std::runtime_error(std::string(role) +
                                 " selector resolved to a non-surface item; name a surface "
                                 "selector or an explicit {kind:'surface',id:N}");
    ProSurface surface;
    CK(ProSurfaceInit((ProSolid)mi.owner, mi.id, &surface));
    ProGeomitemdata *data = nullptr;
    CK(ProSurfaceDataGet(surface, &data));
    int actual = data && data->data.p_surface_data ? data->data.p_surface_data->type : -1;
    if (data)
        ProGeomitemdataFree(&data);
    const std::string relation = constraint_type.empty() ? "constraint" : constraint_type;
    if (plane_required && actual != PRO_SRF_PLANE)
        throw std::runtime_error(
            std::string(role) + " selector resolved to surface type " + std::to_string(actual) +
            " (" + selector_surface_type_name(actual) + "), but " + relation +
            " needs a real plane (PRO_SRF_PLANE); a cylindrical or free-form surface is not "
            "silently accepted as a plane");
    if (!plane_required && actual != PRO_SRF_CYL) {
        // BUG-132: the old text always said "add radius_mm", even when the
        // caller had already supplied it. The real cause there was a points_mm
        // anchor landing on a cylinder's planar end face. Name the measured type
        // and separate "radius filter" from "surface-type filter".
        const bool has_radius = reference.is_object() && reference.contains("radius_mm");
        std::string text = std::string(role) + " selector resolved to surface type " +
                           std::to_string(actual) + " (" + selector_surface_type_name(actual) +
                           "), but " + relation + " needs a real cylinder (PRO_SRF_CYL). ";
        if (has_radius)
            text +=
                "radius_mm was supplied, so the radius was not the problem: radius_mm filters a "
                "cylinder's radius and is not a surface-type filter. A points_mm anchor that "
                "lies on a cylinder's planar end face resolves to that plane. Move points_mm "
                "onto the cylindrical wall of one piece, pass {kind:'surface',id:N}, or "
                "(insert/concentric only) set coaxial:'any'.";
        else
            text += "add radius_mm+axis so the selector cannot match a plane, or pass an explicit "
                    "cylindrical surface id.";
        throw std::runtime_error(text);
    }
}
// T09: the assembly side of a constraint is either the assembly's own geometry
// (no assembly_component) or a same-level sibling component named explicitly by
// label or feature id. The sibling's model is the resolution context, so a
// reference such as {kind:surface,id:...} means that component's own geometry;
// identity is never inferred from an item_id in another model.
static ProSelection assembly_reference(const J &constraint) {
    const J &reference = constraint.at("assembly_reference");
    const bool sibling =
        constraint.contains("assembly_component") && !constraint.at("assembly_component").is_null();
    ProMdl saved = board;
    J saved_aliases = aliases;
    ProFeature sibling_row = {};
    ProAsmcomp *sibling_component = nullptr;
    if (sibling) {
        sibling_row = feature(constraint.at("assembly_component"));
        ProFeattype type;
        CK(ProFeatureTypeGet(&sibling_row, &type));
        if (type != PRO_FEAT_COMPONENT)
            throw std::runtime_error("assembly_component must name a component of this assembly");
        sibling_component = (ProAsmcomp *)&sibling_row;
        ProMdl child;
        CK(ProAsmcompMdlGet(sibling_component, &child));
        board = child;
        aliases = component_aliases_for(sibling_component->id, saved_aliases);
    }
    ProSelection local;
    bool saved_placement = occurrence_placement_available;
    ProMatrix saved_matrix;
    memcpy(saved_matrix, occurrence_placement, sizeof(ProMatrix));
    occurrence_placement_available = false;
    if (sibling_component) {
        // DEV-089 T1: the sibling is an already placed component, so its
        // occurrence placement maps assembly coordinates into that part's frame.
        // Only the assembly side uses this window; the moving component is
        // resolved with it cleared so its pose is never guessed.
        CK(ProAsmcompPositionGet(sibling_component, occurrence_placement));
        occurrence_placement_available = true;
    }
    try {
        local = resolve(reference);
    } catch (...) {
        occurrence_placement_available = saved_placement;
        memcpy(occurrence_placement, saved_matrix, sizeof(ProMatrix));
        board = saved;
        aliases = saved_aliases;
        throw;
    }
    occurrence_placement_available = saved_placement;
    memcpy(occurrence_placement, saved_matrix, sizeof(ProMatrix));
    board = saved;
    aliases = saved_aliases;
    ProModelitem mi;
    CK(ProSelectionModelitemGet(local, &mi));
    ProSelectionFree(&local);
    ProIdTable ids = {};
    int levels = 0;
    if (sibling_component) {
        ids[0] = sibling_component->id;
        levels = 1;
    }
    ProAsmcomppath context;
    CK(ProAsmcomppathInit((ProSolid)board, ids, levels, &context));
    mechdog::raii::ProSelectionHandle result;
    CK(ProSelectionAlloc(&context, &mi, result.out()));
    return result.release();
}
static ProDatumside constraint_side(const J &spec, const char *key) {
    std::string value = spec.value(key, "yellow");
    if (value == "yellow")
        return PRO_DATUM_SIDE_YELLOW;
    if (value == "red")
        return PRO_DATUM_SIDE_RED;
    if (value == "none")
        return PRO_DATUM_SIDE_NONE;
    throw std::runtime_error(std::string(key) + " must be yellow, red or none");
}
// AssemblyConstraintFailure and PendingConstraintPlacement are declared in
// generic_api.h (generic.cpp's verify_pending_placements iterates them).
AssemblyConstraintFailure last_constraint_failure;

static J constraint_reference(ProSelection ref);
static J inspect_constraints(ProAsmcomp *comp);

std::map<int, PendingConstraintPlacement> pending_constraint_placements;
J constraint_placement_failure;

static bool planar_constraint_reference(ProSelection selection) {
    ProModelitem item;
    CK(ProSelectionModelitemGet(selection, &item));
    if (item.type != PRO_SURFACE)
        return false;
    ProGeomitemdata *data = nullptr;
    CK(ProGeomitemdataGet(&item, &data));
    const auto *shape = data ? data->data.p_surface_data : nullptr;
    const bool readable = shape != nullptr;
    const bool planar = readable && shape->type == PRO_SRF_PLANE;
    if (data)
        ProGeomitemdataFree(&data);
    if (!readable)
        throw std::runtime_error("Cannot determine constraint surface geometry");
    return planar;
}

static J constraint_input_reference(ProSelection selection) {
    J result = constraint_reference(selection);
    if (!result.is_object() || !result.contains("component_path"))
        throw std::runtime_error("Cannot read resolved constraint reference identity");
    return result;
}

static mechdog_constraints::PlacementPlane constraint_plane(const J &reference, ProDatumside side,
                                                            double owner_scale) {
    const J &path = reference.at("component_path");
    ProMdl owner = board;
    ProMatrix transform = {};
    for (int i = 0; i < 4; ++i)
        transform[i][i] = 1.0;
    if (!path.empty()) {
        if (path.size() != 1)
            throw std::runtime_error("Cannot measure a constraint with a nested reference");
        ProAsmcomp instance;
        CK(ProModelitemInit(board, path.at(0).get<int>(), PRO_FEATURE, &instance));
        CK(ProAsmcompMdlGet(&instance, &owner));
        CK(component_to_assembly_transform(&instance, transform));
        if (!matrix_entries_finite(transform))
            throw std::runtime_error("Cannot measure a non-finite component transform");
    }
    ProGeomitem item;
    CK(ProModelitemInit(owner, reference.at("id").get<int>(), PRO_SURFACE, &item));
    ProGeomitemdata *data = nullptr;
    CK(ProGeomitemdataGet(&item, &data));
    const auto *shape = data ? data->data.p_surface_data : nullptr;
    const bool planar = shape && shape->type == PRO_SRF_PLANE;
    ProPlanedata plane = {};
    ProSurfaceOrient orientation = PRO_SURF_ORIENT_NONE;
    if (planar) {
        plane = shape->srf_shape.plane;
        orientation = shape->orient;
    }
    if (data)
        ProGeomitemdataFree(&data);
    if (!planar)
        throw std::runtime_error("Constraint reference no longer resolves to a plane");
    ProFeature feature_owner;
    CK(ProGeomitemFeatureGet(&item, &feature_owner));
    ProFeattype feature_type;
    CK(ProFeatureTypeGet(&feature_owner, &feature_type));
    const bool datum = feature_type == PRO_FEAT_DATUM;
    double direction;
    if (datum) {
        if (side == PRO_DATUM_SIDE_NONE)
            throw std::runtime_error(
                "Datum plane constraint requires an explicit yellow or red side");
        direction = side == PRO_DATUM_SIDE_RED ? -1.0 : 1.0;
    } else {
        if (orientation == PRO_SURF_ORIENT_NONE)
            throw std::runtime_error("Cannot determine the planar surface orientation");
        direction = orientation == PRO_SURF_ORIENT_IN ? -1.0 : 1.0;
    }
    mechdog_constraints::PlacementPlane result = {};
    transform_point(transform, plane.origin, result.origin.data());
    for (int column = 0; column < 3; ++column)
        for (int row = 0; row < 3; ++row)
            result.normal[column] += plane.e3[row] * transform[row][column];
    result.origin = scale(result.origin, owner_scale);
    result.normal = normalized(scale(result.normal, direction));
    // A red datum flips the facing normal. Creo's offset is signed along the
    // underlying datum normal for both mate_offset and align_offset.
    if (datum)
        result.offset_axis_sign = direction;
    return result;
}

static bool is_angle_constraint_type(int type) {
    return type == PRO_ASM_ALIGN_NODEP_ANGLE || type == PRO_ASM_MATE_NODEP_ANGLE ||
           type == PRO_ASM_ALIGN_ANG_OFF || type == PRO_ASM_MATE_ANG_OFF;
}

static bool constraint_readback_matches(const J &expected, const J &actual, double owner_scale) {
    if (!actual.is_object() || expected.at("type") != actual.value("type", -1))
        return false;
    for (const char *field :
         {"assembly_reference", "component_reference", "assembly_side", "component_side"})
        if (expected.at(field) != actual.value(field, J(nullptr)))
            return false;
    const int type = expected.at("type").get<int>();
    if (is_angle_constraint_type(type)) {
        const double angle_deg = actual.value("offset", std::numeric_limits<double>::quiet_NaN());
        return std::isfinite(angle_deg) &&
               std::abs(expected.at("offset_mm").get<double>() - angle_deg) <=
                   mechdog_constraints::plane_angle_tolerance_deg;
    }
    if (type != PRO_ASM_MATE_OFF && type != PRO_ASM_ALIGN_OFF)
        return true;
    const double offset = actual.value("offset", std::numeric_limits<double>::quiet_NaN());
    return std::abs(expected.at("offset_mm").get<double>() - offset * owner_scale) <=
           mechdog_constraints::plane_distance_tolerance_mm;
}

void verify_constraint_placement(ProAsmcomp *component, const PendingConstraintPlacement &pending,
                                 const char *phase, J &evidence) {
    using namespace mechdog_constraints;
    last_constraint_failure = {true, -1, "", phase, "placement_unverified"};
    evidence = {{"component_id", component->id},
                {"phase", phase},
                {"scope", "planar"},
                {"constraint_count", pending.expected.size()},
                {"placement_matches_constraints", nullptr},
                {"distance_tolerance_mm", plane_distance_tolerance_mm},
                {"angle_tolerance_deg", plane_angle_tolerance_deg},
                {"measured_count", 0},
                {"max_distance_error_mm", nullptr},
                {"max_angle_error_deg", nullptr},
                {"residuals", J::array()}};
    const MillimeterScale owner_scale = length_scale_to_mm(board, inspect_length_units(board));
    if (!owner_scale.known)
        throw std::runtime_error("Cannot verify planar constraints with unknown assembly units");
    const J actual = inspect_constraints(component);
    if (actual.size() != pending.expected.size()) {
        last_constraint_failure.reason = "constraint_readback_mismatch";
        throw std::runtime_error("Stored constraint count differs from the requested group");
    }
    for (size_t i = 0; i < pending.expected.size(); ++i) {
        if (!constraint_readback_matches(pending.expected[i], actual[i], owner_scale.scale)) {
            last_constraint_failure.index = (int)i;
            last_constraint_failure.type = pending.expected[i].at("type_name").get<std::string>();
            last_constraint_failure.reason = "constraint_readback_mismatch";
            throw std::runtime_error("Stored constraint type, reference, side or offset differs "
                                     "from the requested group (slot " +
                                     std::to_string(i) + " expected=" + pending.expected[i].dump() +
                                     " actual=" + actual[i].dump() + ")");
        }
    }
    ProMatrix transform = {};
    CK(component_to_assembly_transform(component, transform));
    if (!matrix_entries_finite(transform))
        throw std::runtime_error("Cannot verify planar constraints with a non-finite pose");
    evidence["transform"] = matrix_json(transform);
    double max_distance = 0, max_angle = 0;
    int failed = -1;
    for (int index : pending.planar_slots) {
        const J &row = actual.at(index);
        const J &input = pending.expected.at(index);
        const std::string type = input.at("type_name").get<std::string>();
        last_constraint_failure.index = index;
        last_constraint_failure.type = type;
        const auto a =
            constraint_plane(row.at("assembly_reference"),
                             (ProDatumside)row.at("assembly_side").get<int>(), owner_scale.scale);
        const auto b =
            constraint_plane(row.at("component_reference"),
                             (ProDatumside)row.at("component_side").get<int>(), owner_scale.scale);
        const bool mate = type == "mate" || type == "mate_offset";
        const auto residual = plane_residual(a, b, mate, input.at("offset_mm").get<double>());
        if (!residual.known())
            throw std::runtime_error("Planar constraint residual is not finite");
        max_distance = std::max(max_distance, std::abs(residual.distance_mm));
        max_angle = std::max(max_angle, residual.angle_deg);
        evidence["residuals"].push_back({{"index", index},
                                         {"type", type},
                                         {"signed_distance_error_mm", residual.distance_mm},
                                         {"angle_error_deg", residual.angle_deg}});
        evidence["measured_count"] = evidence["residuals"].size();
        evidence["max_distance_error_mm"] = max_distance;
        evidence["max_angle_error_deg"] = max_angle;
        if (!residual.matches() && failed < 0)
            failed = index;
    }
    for (int index : pending.angle_slots) {
        const J &row = actual.at(index);
        const J &input = pending.expected.at(index);
        const std::string type = input.at("type_name").get<std::string>();
        last_constraint_failure.index = index;
        last_constraint_failure.type = type;
        const auto a =
            constraint_plane(row.at("assembly_reference"),
                             (ProDatumside)row.at("assembly_side").get<int>(), owner_scale.scale);
        const auto b =
            constraint_plane(row.at("component_reference"),
                             (ProDatumside)row.at("component_side").get<int>(), owner_scale.scale);
        const double cosine =
            a.normal[0] * b.normal[0] + a.normal[1] * b.normal[1] + a.normal[2] * b.normal[2];
        const double sine = std::hypot(a.normal[1] * b.normal[2] - a.normal[2] * b.normal[1],
                                       a.normal[2] * b.normal[0] - a.normal[0] * b.normal[2],
                                       a.normal[0] * b.normal[1] - a.normal[1] * b.normal[0]);
        const double measured_deg = std::atan2(sine, cosine) * 180.0 / std::acos(-1.0);
        const double target_deg = std::abs(input.at("offset_mm").get<double>());
        const double err_deg = std::abs(measured_deg - target_deg);
        if (!std::isfinite(err_deg))
            throw std::runtime_error("Angle constraint residual is not finite");
        max_angle = std::max(max_angle, err_deg);
        evidence["residuals"].push_back({{"index", index},
                                         {"type", type},
                                         {"measured_angle_deg", measured_deg},
                                         {"target_angle_deg", target_deg},
                                         {"angle_error_deg", err_deg}});
        evidence["measured_count"] = evidence["residuals"].size();
        evidence["max_angle_error_deg"] = max_angle;
        if (err_deg > plane_angle_tolerance_deg && failed < 0)
            failed = index;
    }
    evidence["placement_matches_constraints"] = failed < 0;
    if (failed >= 0) {
        last_constraint_failure.index = failed;
        last_constraint_failure.type =
            pending.expected.at(failed).at("type_name").get<std::string>();
        last_constraint_failure.reason = "placement_mismatch";
        throw std::runtime_error(
            "The component pose does not satisfy the stored planar constraints");
    }
    last_constraint_failure = AssemblyConstraintFailure();
}

static J component_constraints(ProAsmcomp *c, const J &constraints,
                               bool preserve_fixed_pose = false) {
    last_constraint_failure = AssemblyConstraintFailure();
    last_constraint_failure.active = true;
    last_constraint_failure.reason = "constraint_rejected";
    ConstraintArray list;
    CK(ProArrayAlloc(0, sizeof(ProAsmcompconstraint), 1, (ProArray *)&list.value));
    bool has_fix = false;
    int lock_constraint_count = 0;
    bool effective_preserve_fixed = preserve_fixed_pose;
    for (size_t i = 0; i < constraints.size(); i++) {
        const std::string t = constraints[i].value("type", "");
        if (t == "lock" || t == "fixed") {
            lock_constraint_count++;
            effective_preserve_fixed = true;
        }
    }
    if (effective_preserve_fixed) {
        ProAsmcompconstraint fix_entry = nullptr;
        CK(ProAsmcompconstraintAlloc(&fix_entry));
        ProError appended = ProArrayObjectAdd((ProArray *)&list.value, -1, 1, &fix_entry);
        if (appended)
            ProAsmcompconstraintFree(fix_entry);
        check(appended, "ProArrayObjectAddFix");
        CK(ProAsmcompconstraintTypeSet(fix_entry, PRO_ASM_FIX));
        has_fix = true;
    }
    PendingConstraintPlacement pending{operation_position, J::array(), {}, {}};
    std::map<std::string, ProAsmcompConstrType> types = {{"mate", PRO_ASM_MATE},
                                                         {"align", PRO_ASM_ALIGN},
                                                         {"mate_offset", PRO_ASM_MATE_OFF},
                                                         {"align_offset", PRO_ASM_ALIGN_OFF},
                                                         {"insert", PRO_ASM_INSERT},
                                                         {"csys", PRO_ASM_CSYS},
                                                         {"angle", PRO_ASM_ALIGN_NODEP_ANGLE},
                                                         {"tangent", PRO_ASM_TANGENT},
                                                         {"perpendicular", PRO_ASM_LINE_NORMAL}};
    for (size_t i = 0; i < constraints.size(); i++) {
        auto spec = constraints[i];
        last_constraint_failure.index = (int)i;
        const std::string type = spec.value("type", "");
        last_constraint_failure.type = type;
        last_constraint_failure.stage = "type";
        if (type == "lock" || type == "fixed") {
            // FEAT-225: folded into the leading PRO_ASM_FIX entry above.
            (void)has_fix;
            continue;
        }
        auto found = types.find(type);
        if (found == types.end())
            throw std::runtime_error("Unsupported assembly constraint type: " + type);
        // DEV-089 T2 / BUG-041 backstop: PRO_ASM_MATE/PRO_ASM_ALIGN/INSERT/CSYS
        // carry no offset, so a stored value would be read as zero and the pose
        // would not match the request. The Python contract rejects this first.
        last_constraint_failure.stage = "offset";
        const double requested_offset = spec.value("offset", 0.0);
        if ((type == "mate" || type == "align" || type == "insert" || type == "csys") &&
            fabs(requested_offset) > 1e-12)
            throw std::runtime_error("Assembly constraint type '" + type +
                                     "' has no offset; use mate_offset or align_offset instead "
                                     "of storing a value the kernel ignores");
        last_constraint_failure.stage = "self_reference";
        if (spec.contains("assembly_component") && !spec.at("assembly_component").is_null() &&
            feature_id(spec.at("assembly_component")) == c->id)
            throw std::runtime_error("A component constraint cannot reference its own component "
                                     "as the assembly side");
        last_constraint_failure.stage = "allocation";
        ProAsmcompconstraint entry = nullptr;
        CK(ProAsmcompconstraintAlloc(&entry));
        ProError appended = ProArrayObjectAdd((ProArray *)&list.value, -1, 1, &entry);
        if (appended)
            ProAsmcompconstraintFree(entry);
        check(appended, "ProArrayObjectAdd");
        CK(ProAsmcompconstraintTypeSet(entry, found->second));
        last_constraint_failure.stage = "reference";
        ConstraintSelection a{assembly_reference(spec)};
        ConstraintSelection b{component_reference(c, spec["component_reference"])};
        // FEAT-068 A1: resolved selector references must be the surface type
        // their relationship requires, not merely something the selector shape
        // allowed.
        last_constraint_failure.stage = "surface_type";
        // BUG-136: the mate/align families are planar relations; only insert is
        // coaxial. The old code checked "type == mate" here, so every mate_offset
        // was validated as if it needed a cylinder and a rejected mate_offset was
        // reported with the concentric/insert wording.
        const bool plane_required = type == "mate" || type == "mate_offset" || type == "align" ||
                                    type == "align_offset" || type == "angle";
        const bool cylinder_required = type == "insert";
        if (plane_required || cylinder_required) {
            if (spec["assembly_reference"].value("kind", std::string()) == "geometry_selector")
                require_constraint_surface_type(a.value, "assembly_reference", plane_required,
                                                spec["assembly_reference"], type);
            if (spec["component_reference"].value("kind", std::string()) == "geometry_selector")
                require_constraint_surface_type(b.value, "component_reference", plane_required,
                                                spec["component_reference"], type);
        }
        if (type == "angle" && planar_constraint_reference(a.value) &&
            planar_constraint_reference(b.value))
            pending.angle_slots.push_back((int)i);
        else if (plane_required && planar_constraint_reference(a.value) &&
                 planar_constraint_reference(b.value))
            pending.planar_slots.push_back((int)i);
        last_constraint_failure.stage = "side";
        const ProDatumside assembly_side = constraint_side(spec, "assembly_side");
        const ProDatumside component_side = constraint_side(spec, "component_side");
        CK(ProAsmcompconstraintAsmreferenceSet(entry, a.value, assembly_side));
        CK(ProAsmcompconstraintCompreferenceSet(entry, b.value, component_side));
        pending.expected.push_back({{"type", (int)found->second},
                                    {"type_name", type},
                                    {"assembly_reference", constraint_input_reference(a.value)},
                                    {"component_reference", constraint_input_reference(b.value)},
                                    {"assembly_side", (int)assembly_side},
                                    {"component_side", (int)component_side},
                                    {"offset_mm", requested_offset}});
        last_constraint_failure.stage = "offset_write";
        CK(ProAsmcompconstraintOffsetSet(entry, requested_offset));
        if (effective_preserve_fixed) {
            last_constraint_failure.stage = "attributes";
            CK(ProAsmcompconstraintAttributesSet(entry, PRO_ASM_CONSTR_ATTR_INACTIVE));
        }
    }
    // The kernel sets or solves the whole array at once: a failure here names no
    // individual item, so the index stays empty and the raw code is preserved.
    last_constraint_failure.stage = "solve";
    last_constraint_failure.reason = "solver_failed";
    last_constraint_failure.index = -1;
    last_constraint_failure.type.clear();
    CK(ProAsmcompConstraintsSet(nullptr, c, list.value));
    pending_constraint_placements.erase(c->id);
    last_constraint_failure = AssemblyConstraintFailure();
    if (effective_preserve_fixed) {
        J receipt = {{"preserve_fixed_pose", true},
                     {"recorded_constraint_count", (int)constraints.size() - lock_constraint_count},
                     {"attribute", "PRO_ASM_CONSTR_ATTR_INACTIVE"}};
        if (lock_constraint_count > 0) {
            receipt["lock_as_fixed"] = true;
            receipt["lock_constraint_count"] = lock_constraint_count;
        }
        return receipt;
    }
    if (pending.planar_slots.empty() && pending.angle_slots.empty())
        return nullptr;
    constraint_placement_failure = nullptr;
    verify_constraint_placement(c, pending, "after_write", constraint_placement_failure);
    pending_constraint_placements.emplace(c->id, std::move(pending));
    J evidence = std::move(constraint_placement_failure);
    constraint_placement_failure = nullptr;
    return evidence;
}
// T09: a replay plan binds the source revision and file digest. The Python
// admission already re-read the registry and file bytes; the native executor
// re-checks the revision it actually received before loading the source so a
// plan cannot silently rebuild from a different revision.
static void verify_rebuild_binding(const J &op, const J &source) {
    if (!op.contains("rebuild_binding") || op.at("rebuild_binding").is_null())
        return;
    const J &binding = op.at("rebuild_binding");
    if (!binding.is_object())
        throw std::runtime_error("rebuild_binding must be an object");
    const std::string model_id = op.at("source_model_id").get<std::string>();
    if (binding.value("source_model_id", "") != model_id)
        throw std::runtime_error(
            "Rebuild binding names a different source model than source_model_id");
    const int bound = binding.value("source_revision", -1);
    const int current = source.value("revision", -1);
    if (bound != current)
        throw std::runtime_error("Rebuild source revision changed after planning (bound " +
                                 std::to_string(bound) + ", current " + std::to_string(current) +
                                 "); collect a new snapshot and plan again instead of rebuilding "
                                 "from a different revision");
}
// R05 (BUG-045/FEAT-012): the placement receipt names the row-vector convention
// and reports the transform the kernel actually stored — a fresh query, never a
// copy of the requested pose. An unreadable transform stays null with its raw
// query code instead of echoing the request as if it had been measured.
static J assembly_pose_receipt(ProAsmcomp *component, const J &op) {
    ProMatrix position = {};
    const ProError code = component_to_assembly_transform(component, position);
    auto units = inspect_length_units((ProMdl)board);
    MillimeterScale scale = length_scale_to_mm((ProMdl)board, units);
    // BUG-133/FEAT-012: name the request's own convention and the effective
    // admission tolerance so the receipt and the gate cannot disagree.
    return {{"rotation_convention", assembly_rotation_convention()},
            {"input_rotation_convention", assembly_input_convention(op)},
            {"rotation_tolerance", assembly_effective_tolerance(op)},
            {"transform", code ? J(nullptr) : matrix_json(position)},
            {"transform_source", "component_to_assembly"},
            {"transform_code", (int)code},
            {"length_unit", length_unit_json(units, scale)}};
}
// FEAT-124: per-job frozen snapshot cache keyed by (source_model_id, revision)
// so multi-instance assemblies load, verify, and ProMdlnameCopy each unique
// source part/subassembly once instead of repeating full inspection per instance.
struct AssembledSnapshotEntry {
    std::wstring snapshot_name;
    ProMdl child = nullptr;
    ProMdlType child_type = PRO_MDL_PART;
    std::string source_model_type = "part";
    int source_component_count = 0;
};
static std::map<std::pair<std::string, int>, AssembledSnapshotEntry> g_assembled_snapshot_cache;

void assembly_snapshot_cache_reset() {
    g_assembled_snapshot_cache.clear();
}

void assemble_component(const J &op) {
    ProMatrix position;
    assembly_rigid_transform(op, position);
    const std::string src_model_id = op["source_model_id"].get<std::string>();
    J source = component_sources.at(src_model_id);
    verify_rebuild_binding(op, source);
    const int src_rev = source.value("revision", -1);
    const bool allow_reuse = op.value("reuse_snapshot", true);
    const auto cache_key = std::make_pair(src_model_id, src_rev);

    ProMdl child = nullptr;
    ProMdlType child_type = PRO_MDL_PART;
    std::string source_model_type = "other";
    int source_component_count = 0;
    std::wstring snapshot;
    bool snapshot_reused = false;

    auto cached =
        allow_reuse ? g_assembled_snapshot_cache.find(cache_key) : g_assembled_snapshot_cache.end();
    if (cached != g_assembled_snapshot_cache.end() && cached->second.child != nullptr) {
        child = cached->second.child;
        child_type = cached->second.child_type;
        source_model_type = cached->second.source_model_type;
        source_component_count = cached->second.source_component_count;
        snapshot = cached->second.snapshot_name;
        snapshot_reused = true;
    } else if (allow_reuse && aliases.is_object()) {
        for (auto it = aliases.begin(); it != aliases.end(); ++it) {
            const J &a = it.value();
            if (!a.is_object() || a.value("op", "") != "assemble_component")
                continue;
            if (a.value("source_model_id", "") == src_model_id &&
                a.value("source_revision", -999) == src_rev && a.contains("snapshot_name") &&
                a["snapshot_name"].is_string()) {
                std::wstring cand_w = wide(a["snapshot_name"].get<std::string>());
                ProName cand_name = {};
                wcscpy_s(cand_name, cand_w.c_str());
                std::string cand_type_str = a.value("source_model_type", "part");
                ProMdlType cand_type =
                    (cand_type_str == "assembly") ? PRO_MDL_ASSEMBLY : PRO_MDL_PART;
                ProMdl existing = nullptr;
                if (ProMdlInit(cand_name, cand_type, &existing) == PRO_TK_NO_ERROR && existing) {
                    child = existing;
                    child_type = cand_type;
                    source_model_type = cand_type_str;
                    source_component_count = a.value("component_count", 0);
                    snapshot = cand_w;
                    snapshot_reused = true;
                    g_assembled_snapshot_cache[cache_key] = {
                        snapshot, child, child_type, source_model_type, source_component_count};
                    break;
                }
            }
        }
    }

    if (!snapshot_reused) {
        ProPath file;
        path(file, wide(source["part_file"]));
        CK(ProMdlFiletypeLoad(file, PRO_MDLFILE_UNUSED, PRO_B_FALSE, &child));
        ProMdl owner = board;
        board = child;
        try {
            verify_saved(source["inspection"], inspection());
        } catch (...) {
            board = owner;
            throw;
        }
        board = owner;
        CK(ProMdlTypeGet(child, &child_type));
        if (child_type == PRO_MDL_ASSEMBLY) {
            source_model_type = "assembly";
            for (const auto &item : gfeatures)
                if (item["type"].get<int>() == PRO_FEAT_COMPONENT)
                    source_component_count++;
        } else if (child_type == PRO_MDL_PART) {
            ProMdlsubtype subtype;
            source_model_type =
                (!ProMdlSubtypeGet(child, &subtype) && subtype == PROMDLSTYPE_PART_SHEETMETAL)
                    ? "sheetmetal"
                    : "part";
        }
        std::wstring token = std::filesystem::path(generic_job).filename().wstring();
        wchar_t copy_text[PRO_MDLNAME_SIZE] = {};
        swprintf_s(copy_text, L"c_%s_%u", token.substr(0, 16).c_str(),
                   (unsigned)generated_identity_index());
        snapshot = copy_text;
        ProMdlName copy_name;
        wcscpy_s(copy_name, snapshot.c_str());
        ProMdl copy;
        CK(ProMdlnameCopy(child, copy_name, &copy));
        child = copy;
        g_assembled_snapshot_cache[cache_key] = {snapshot, child, child_type, source_model_type,
                                                 source_component_count};
    }
    ProAsmcomp comp;
    CK(ProAsmcompAssemble((ProAssembly)board, (ProSolid)child, position, &comp));
    component_aliases_in_flight[comp.id] = source["aliases"];
    std::string placement = op.value("placement", "fixed");
    J constraint_placement = nullptr;
    if (placement == "fixed")
        fix_component(&comp);
    else if (placement == "fixed_with_constraints")
        constraint_placement = component_constraints(&comp, op["constraints"], true);
    else if (placement == "constraints")
        constraint_placement = component_constraints(&comp, op["constraints"], false);
    else if (placement == "packaged") {
        // FEAT-088: keep the supplied transform from ProAsmcompAssemble with no constraints.
    } else {
        ConstraintArray list;
        CK(ProArrayAlloc(1, sizeof(ProAsmcompconstraint), 1, (ProArray *)&list.value));
        CK(ProAsmcompconstraintAlloc(&list.value[0]));
        CK(ProAsmcompconstraintTypeSet(list.value[0], PRO_ASM_DEF_PLACEMENT));
        ProError e = ProAsmcompConstraintsSet(nullptr, &comp, list.value);
        check(e, "DefaultPlacement");
    }
    ProName name;
    wcscpy_s(name, wide(op["label"]).c_str());
    CK(ProModelitemNameSet(&comp, name));
    J pose_receipt = assembly_pose_receipt(&comp, op);
    pose_receipt["placement"] = placement;
    pose_receipt["snapshot_reused"] = snapshot_reused;
    if (!constraint_placement.is_null())
        pose_receipt["constraint_placement"] = std::move(constraint_placement);
    {
        ProAsmcompconstraint *actual_cs = nullptr;
        int actual_count = 0;
        ProError cs_code = ProAsmcompConstraintsWithDtmOrientGet(&comp, &actual_cs);
        if (cs_code == PRO_TK_NO_ERROR && actual_cs) {
            ProArraySizeGet((ProArray)actual_cs, &actual_count);
            ProAsmcompconstraintArrayFree(actual_cs);
        } else if (cs_code == PRO_TK_E_NOT_FOUND) {
            actual_count = 0;
        }
        pose_receipt["constraint_count"] = actual_count;
    }
    stage_operation_result(pose_receipt);
    J receipt = {{"source_model_id", op["source_model_id"]},
                 {"source_revision", source["revision"]},
                 {"source_model_type", source_model_type},
                 {"placement", placement},
                 {"source_snapshot", true},
                 {"snapshot_name", utf8(std::filesystem::path(snapshot))},
                 {"component_aliases", source["aliases"]}};
    if (child_type == PRO_MDL_ASSEMBLY)
        receipt["component_count"] = source_component_count;
    remember(op, comp, receipt);
}
static J constraint_reference(ProSelection ref) {
    if (!ref)
        return nullptr;
    ProModelitem mi;
    if (ProSelectionModelitemGet(ref, &mi))
        return nullptr;
    // BUG-070: the deprecated ProMdlNameGet left an uninitialized ProName
    // untouched and stale bytes surfaced as a garbled model name. The
    // successor fills a zeroed buffer (see worker.cpp).
    ProMdlName owner = {};
    CK(ProMdlMdlnameGet(mi.owner, owner));
    J result = {{"id", mi.id}, {"type", (int)mi.type}, {"owner", utf8(owner)}};
    ProAsmcomppath context;
    if (!ProSelectionAsmcomppathGet(ref, &context)) {
        J ids = J::array();
        for (int i = 0; i < context.table_num; i++)
            ids.push_back(context.comp_id_table[i]);
        result["component_path"] = ids;
    }
    return result;
}
static J inspect_constraints(ProAsmcomp *comp) {
    ConstraintArray list;
    ProError collected = ProAsmcompConstraintsWithDtmOrientGet(comp, &list.value);
    if (collected == PRO_TK_E_NOT_FOUND)
        return J::array();
    check(collected, "CollectComponentConstraints");
    int n = 0;
    CK(ProArraySizeGet((ProArray)list.value, &n));
    J result = J::array();
    for (int i = 0; i < n; i++) {
        ProAsmcompConstrType type;
        CK(ProAsmcompconstraintTypeGet(list.value[i], &type));
        J item = {{"type", (int)type}};
        // Keep the numeric SDK code and add the shared readable symbol; an
        // unrecognized code stays numeric with an explicit "unknown" symbol.
        const char *type_name = assembly_constraint_type_name((int)type);
        item["type_name"] = type_name ? type_name : "unknown";
        int constr_attrs = 0;
        if (!ProAsmcompconstraintAttributesGet(list.value[i], &constr_attrs)) {
            item["attributes"] = constr_attrs;
            item["inactive"] = (constr_attrs & PRO_ASM_CONSTR_ATTR_INACTIVE) != 0;
        }
        if (type == PRO_ASM_FIX || type == PRO_ASM_DEF_PLACEMENT) {
            result.push_back(item);
            continue;
        }
        double offset = 0;
        if (!ProAsmcompconstraintOffsetGet(list.value[i], &offset))
            item["offset"] = offset;
        ProSelection r = nullptr;
        ProDatumside side;
        if (!ProAsmcompconstraintAsmreferenceGet(list.value[i], &r, &side) && r) {
            item["assembly_reference"] = constraint_reference(r);
            item["assembly_side"] = (int)side;
            ProSelectionFree(&r);
        }
        r = nullptr;
        if (!ProAsmcompconstraintCompreferenceGet(list.value[i], &r, &side) && r) {
            item["component_reference"] = constraint_reference(r);
            item["component_side"] = (int)side;
            ProSelectionFree(&r);
        }
        result.push_back(item);
    }
    return result;
}
J assembly_inspection() {
    J components = J::array();
    for (auto item : gfeatures)
        if (item["type"].get<int>() == PRO_FEAT_COMPONENT) {
            ProAsmcomp comp;
            CK(ProModelitemInit(board, item["id"], PRO_FEATURE, &comp));
            ProMdl child = nullptr;
            ProError child_code = ProAsmcompMdlGet(&comp, &child);
            if (child_code || !child) {
                // FEAT-052: an unresolvable component model cannot be queried
                // for appearance; the record keeps the three-state shape with
                // the raw model query code instead of a fabricated state.
                components.push_back({{"feature_id", comp.id},
                                      {"model_name", nullptr},
                                      {"model_type", nullptr},
                                      {"missing", true},
                                      {"model_query_code", (int)child_code},
                                      {"appearance",
                                       {{"state", "query_failed"},
                                        {"rgb", nullptr},
                                        {"query_code", (int)child_code}}}});
                continue;
            }
            ProMdlType child_type;
            CK(ProMdlTypeGet(child, &child_type));
            // BUG-070: the deprecated ProMdlNameGet left an uninitialized
            // ProName untouched and stale bytes surfaced as a garbled model
            // name. The successor fills a zeroed buffer (see worker.cpp).
            ProMdlName name = {};
            ProError name_code = ProMdlMdlnameGet(child, name);
            if (name_code) {
                components.push_back({{"feature_id", comp.id},
                                      {"model_name", nullptr},
                                      {"model_type", nullptr},
                                      {"missing", true},
                                      {"model_query_code", (int)name_code},
                                      {"appearance",
                                       {{"state", "query_failed"},
                                        {"rgb", nullptr},
                                        {"query_code", (int)name_code}}}});
                continue;
            }
            ProMatrix position;
            CK(component_to_assembly_transform(&comp, position));
            ProMatrix initial;
            CK(ProAsmcompPositionGet(&comp, initial));
            J matrix = J::array();
            J initial_matrix = J::array();
            for (int i = 0; i < 4; i++) {
                matrix.push_back(
                    J::array({position[i][0], position[i][1], position[i][2], position[i][3]}));
                initial_matrix.push_back(
                    J::array({initial[i][0], initial[i][1], initial[i][2], initial[i][3]}));
            }
            ProBoolean packaged = PRO_B_FALSE, under = PRO_B_FALSE;
            ProAsmcompIsPackaged(&comp, &packaged);
            ProAsmcompIsUnderconstrained(&comp, &under);
            components.push_back(
                {{"feature_id", comp.id},
                 {"model_name", utf8(name)},
                 {"model_type", child_type == PRO_MDL_ASSEMBLY ? "assembly" : "part"},
                 {"transform", matrix},
                 {"transform_source", "component_to_assembly"},
                 {"initial_transform", initial_matrix},
                 {"packaged", packaged == PRO_B_TRUE},
                 {"underconstrained", under == PRO_B_TRUE},
                 // FEAT-052: three-state component appearance record
                 // (present / absent / query_failed) with the raw query code.
                 {"appearance", component_appearance_record(&comp, child)},
                 {"constraints", inspect_constraints(&comp)}});
        }
    return components;
}
void modify_component(const J &op) {
    ProAsmcomp comp = feature(op["component"]);
    ProFeattype type;
    CK(ProFeatureTypeGet(&comp, &type));
    if (type != PRO_FEAT_COMPONENT)
        throw std::runtime_error("Reference is not an assembly component");
    std::string action = op["op"];
    if (action == "component_constraints") {
        const bool preserve_fixed = op.value("preserve_fixed_pose", false);
        J placement = component_constraints(&comp, op["constraints"], preserve_fixed);
        if (!placement.is_null())
            stage_operation_result({{"constraint_placement", std::move(placement)}});
    } else if (action == "component_placement") {
        ProMatrix position;
        assembly_rigid_transform(op, position);
        CK(ProAsmcompAllConstrRemove(&comp));
        CK(ProAsmcompPositionSet(nullptr, &comp, position));
        fix_component(&comp);
        pending_constraint_placements.erase(comp.id);
        stage_operation_result(assembly_pose_receipt(&comp, op));
    } else {
        mechdog::raii::ProArrayHandle<int> ids;
        mechdog::raii::ProArrayHandle<ProFeatureDeleteOptions> options;
        CK(ids.allocate(1));
        ids[0] = comp.id;
        CK(options.allocate(1));
        options[0] = PRO_FEAT_DELETE_NO_OPTS;
        ProError e = ProFeatureWithoptionsDelete((ProSolid)board, ids.get(), options.get(),
                                                 PRO_REGEN_NO_FLAGS);
        check(e, "RemoveComponent");
        pending_constraint_placements.erase(comp.id);
        std::vector<std::string> obsolete;
        for (auto it = aliases.begin(); it != aliases.end(); ++it)
            if (it.value()["feature_id"] == comp.id)
                obsolete.push_back(it.key());
        for (auto key : obsolete)
            aliases.erase(key);
    }
}

static J describe_interference_part(ProSelection sel) {
    J out = {{"component_path", J::array()}, {"model_name", nullptr}};
    ProAsmcomppath path = {};
    if (ProSelectionAsmcomppathGet(sel, &path) == PRO_TK_NO_ERROR) {
        for (int i = 0; i < path.table_num; ++i)
            out["component_path"].push_back(path.comp_id_table[i]);
        ProMdl leaf = nullptr;
        if (ProAsmcomppathMdlGet(&path, &leaf) == PRO_TK_NO_ERROR && leaf) {
            ProName wname = {};
            if (ProMdlNameGet(leaf, wname) == PRO_TK_NO_ERROR)
                out["model_name"] = utf8(wname);
        }
    }
    return out;
}

static ProError collect_top_components_cb(ProFeature *feat, ProError status, ProAppData data) {
    if (status != PRO_TK_NO_ERROR)
        return PRO_TK_NO_ERROR;
    ProFeattype ftype = PRO_FEAT_FIRST_FEAT;
    if (ProFeatureTypeGet(feat, &ftype) == PRO_TK_NO_ERROR && ftype == PRO_FEAT_COMPONENT) {
        ProFeatStatus fst = PRO_FEAT_INVALID;
        if (ProFeatureStatusGet(feat, &fst) == PRO_TK_NO_ERROR && fst == PRO_FEAT_ACTIVE) {
            auto *vec_out = static_cast<std::vector<ProFeature> *>(data);
            vec_out->push_back(*feat);
        }
    }
    return PRO_TK_NO_ERROR;
}

static J clearance_path(const J &ref) {
    if (ref.is_array())
        return ref;
    std::string name = ref.get<std::string>();
    if (aliases.contains(name) && aliases.at(name).contains("source_model_id"))
        return J::array({aliases.at(name).at("feature_id")});
    std::vector<ProFeature> comps;
    CK(ProSolidFeatVisit((ProSolid)board, collect_top_components_cb, nullptr, &comps));
    J found = J::array();
    for (auto &comp : comps) {
        ProMdl model = nullptr;
        ProName wname = {};
        CK(ProAsmcompMdlGet(&comp, &model));
        CK(ProMdlNameGet(model, wname));
        if (!_stricmp(utf8(wname).c_str(), name.c_str()))
            found.push_back(comp.id);
    }
    if (found.size() != 1)
        throw std::runtime_error("unknown or ambiguous component: " + name);
    return found;
}

static void select_part(const J &path, ConstraintSelection &sel) {
    ProIdTable ids = {};
    if (path.empty() || path.size() > sizeof(ids) / sizeof(ids[0]))
        throw std::runtime_error("invalid occurrence path");
    for (size_t i = 0; i < path.size(); ++i)
        ids[i] = path.at(i).get<int>();
    ProAsmcomppath occurrence = {};
    CK(ProAsmcomppathInit((ProSolid)board, ids, (int)path.size(), &occurrence));
    ProMdl model = nullptr;
    CK(ProAsmcomppathMdlGet(&occurrence, &model));
    ProModelitem item = {};
    CK(ProMdlToModelitem(model, &item));
    if (item.type != PRO_PART)
        throw std::runtime_error("clearance requires part occurrences");
    CK(ProSelectionAlloc(&occurrence, &item, sel.out()));
}

static J measure_clearances(const J &requests, const J &interferences, double mm) {
    J rows = J::array();
    for (auto &request : requests) {
        J a = clearance_path(request.at("a")), b = clearance_path(request.at("b"));
        if (a == b)
            throw std::runtime_error("identical occurrences");
        ConstraintSelection sa, sb;
        select_part(a, sa);
        select_part(b, sb);
        double dist = -1, projected = 0;
        ProBoolean overlap = PRO_B_FALSE;
        Pro3dPnt points[2] = {};
        CK(ProFitClearanceCompute(sa.get(), PRO_FIT_INCLUDE_NONE, sb.get(), PRO_FIT_INCLUDE_NONE,
                                  PRO_FIT_WHOLE_SURFACE, nullptr, PRO_B_FALSE, &dist, &projected,
                                  &overlap, points));
        for (auto &pair : interferences) {
            auto &x = pair.at("part_1").at("component_path"),
                 &y = pair.at("part_2").at("component_path");
            if ((a == x && b == y) || (a == y && b == x))
                overlap = PRO_B_TRUE;
        }
        double d = overlap ? 0 : dist * mm;
        double check = 0;
        for (int k = 0; k < 3; ++k)
            check = std::hypot(check, (points[0][k] - points[1][k]) * mm);
        if (!std::isfinite(check) || !std::isfinite(d) || d < 0 ||
            (!overlap && std::abs(check - d) > 0.01))
            throw std::runtime_error("inconsistent ProFit clearance");
        auto point = [&](int i) {
            return J::array({points[i][0] * mm, points[i][1] * mm, points[i][2] * mm});
        };
        J row = request;
        row["path_a"] = a;
        row["path_b"] = b;
        row["min_distance_mm"] = d;
        row["point_a_mm"] = point(0);
        row["point_b_mm"] = point(1);
        row["status"] = overlap ? "interference" : "clear";
        if (request.contains("min_ok_mm") && !request.at("min_ok_mm").is_null())
            row["clearance_status"] = overlap || d < request.at("min_ok_mm").get<double>()
                                          ? "too_close"
                                      : d > request.at("max_ok_mm").get<double>() ? "floating_gap"
                                                                                  : "ok";
        rows.push_back(row);
    }
    return rows;
}

J generic_check_interference(const J &op) {
    ProMdlType mdl_type = PRO_MDL_UNUSED;
    CK(ProMdlTypeGet(board, &mdl_type));
    if (mdl_type != PRO_MDL_ASSEMBLY)
        throw std::runtime_error("check_interference requires an assembly model");
    // BUG-276: Force regeneration before ProFitGlobalinterferenceCompute so Creo 10
    // invalidates any stale session-global interference cache from a previous assembly.
    ProMdlDisplay(board);
    int win_id = -1;
    if (ProMdlWindowGet(board, &win_id) == PRO_TK_NO_ERROR && win_id >= 0) {
        ProWindowCurrentSet(win_id);
        ProWindowActivate(win_id);
        ProWindowRepaint(win_id);
    }
    CK(ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS));
    auto units = inspect_length_units(board);
    auto scale = length_scale_to_mm(board, units);
    double len_scale = (scale.known && scale.scale > 0.0) ? scale.scale : 1.0;
    double vol_scale = len_scale * len_scale * len_scale;

    bool incl_sub = op.value("include_subassemblies", false);
    // BUG-276: Use PRO_FIT_PART / PRO_FIT_SUB_ASSEMBLY (not *_DETAILED, which includes
    // zero-volume tangent/touching pairs whose interference volume cannot be calculated and
    // triggers a stale volume readback in Creo 10's ProFitInterferencevolumeCompute).
    ProFitComputeSetup setup = incl_sub ? PRO_FIT_SUB_ASSEMBLY : PRO_FIT_PART;
    ProInterferenceInfo *infos = nullptr;
    ProError err = ProFitGlobalinterferenceCompute((ProAssembly)board, setup, PRO_B_FALSE,
                                                   PRO_B_FALSE, PRO_B_FALSE, &infos);
    int count = 0;
    J pairs = J::array();
    double total_vol_mm3 = 0.0;
    if (err == PRO_TK_NO_ERROR) {
        if (infos) {
            ProArraySizeGet((ProArray)infos, &count);
            for (int i = 0; i < count; ++i) {
                double raw_vol = 0.0;
                ProError vc = ProFitInterferencevolumeCompute(infos[i].interf_data, &raw_vol);
                double vol_mm3 = (vc == PRO_TK_NO_ERROR) ? (raw_vol * vol_scale) : 0.0;
                total_vol_mm3 += vol_mm3;
                pairs.push_back({{"part_1", describe_interference_part(infos[i].part_1)},
                                 {"part_2", describe_interference_part(infos[i].part_2)},
                                 {"volume_mm3", vol_mm3},
                                 {"volume_query_code", (int)vc}});
            }
            ProInterferenceInfoProarrayFree(infos);
        }
        J report = {{"has_interference", count > 0},
                    {"interference_count", count},
                    {"total_interference_volume_mm3", total_vol_mm3},
                    {"method", "pro_fit_exact"},
                    {"exact_check_available", true},
                    {"pro_fit_code", (int)err},
                    {"interferences", pairs}};
        if (op.contains("pairs")) {
            if (!scale.known || scale.scale <= 0)
                throw std::runtime_error("unit_scale_unknown");
            report["clearances"] = measure_clearances(op.at("pairs"), pairs, len_scale);
        }
        return report;
    }

    if (op.contains("pairs"))
        throw std::runtime_error("exact interference unavailable");
    // Only fall back to coarse AABB proxy when ProFitGlobalinterferenceCompute itself fails.
    std::vector<ProFeature> comps;
    ProSolidFeatVisit((ProSolid)board, collect_top_components_cb, nullptr, &comps);
    struct CompBox {
        int feat_id;
        std::string name;
        double bmin[3];
        double bmax[3];
    };
    std::vector<CompBox> boxes;
    for (auto &comp : comps) {
        ProMdl mdl = nullptr;
        if (ProAsmcompMdlGet(&comp, &mdl) != PRO_TK_NO_ERROR || !mdl)
            continue;
        Pro3dPnt local_ext[2] = {};
        if (ProSolidOutlineGet((ProSolid)mdl, local_ext) != PRO_TK_NO_ERROR)
            continue;
        ProAsmcomppath path = {};
        ProIdTable idt = {comp.id};
        ProAsmcomppathInit((ProSolid)board, idt, 1, &path);
        ProMatrix trf = {};
        if (ProAsmcomppathTrfGet(&path, PRO_B_TRUE, trf) != PRO_TK_NO_ERROR)
            continue;
        auto m_units = inspect_length_units(mdl);
        auto m_scale = length_scale_to_mm(mdl, m_units);
        double c_scale = (m_scale.known && m_scale.scale > 0.0) ? m_scale.scale : len_scale;
        CompBox cb = {comp.id, "", {1e30, 1e30, 1e30}, {-1e30, -1e30, -1e30}};
        ProName wname = {};
        if (ProMdlNameGet(mdl, wname) == PRO_TK_NO_ERROR)
            cb.name = utf8(wname);
        for (int ix = 0; ix < 2; ++ix) {
            for (int iy = 0; iy < 2; ++iy) {
                for (int iz = 0; iz < 2; ++iz) {
                    double lx = local_ext[ix][0];
                    double ly = local_ext[iy][1];
                    double lz = local_ext[iz][2];
                    double wx =
                        (lx * trf[0][0] + ly * trf[1][0] + lz * trf[2][0] + trf[3][0]) * c_scale;
                    double wy =
                        (lx * trf[0][1] + ly * trf[1][1] + lz * trf[2][1] + trf[3][1]) * c_scale;
                    double wz =
                        (lx * trf[0][2] + ly * trf[1][2] + lz * trf[2][2] + trf[3][2]) * c_scale;
                    cb.bmin[0] = std::min(cb.bmin[0], wx);
                    cb.bmin[1] = std::min(cb.bmin[1], wy);
                    cb.bmin[2] = std::min(cb.bmin[2], wz);
                    cb.bmax[0] = std::max(cb.bmax[0], wx);
                    cb.bmax[1] = std::max(cb.bmax[1], wy);
                    cb.bmax[2] = std::max(cb.bmax[2], wz);
                }
            }
        }
        boxes.push_back(cb);
    }
    for (size_t i = 0; i < boxes.size(); ++i) {
        for (size_t j = i + 1; j < boxes.size(); ++j) {
            double ox = std::min(boxes[i].bmax[0], boxes[j].bmax[0]) -
                        std::max(boxes[i].bmin[0], boxes[j].bmin[0]);
            double oy = std::min(boxes[i].bmax[1], boxes[j].bmax[1]) -
                        std::max(boxes[i].bmin[1], boxes[j].bmin[1]);
            double oz = std::min(boxes[i].bmax[2], boxes[j].bmax[2]) -
                        std::max(boxes[i].bmin[2], boxes[j].bmin[2]);
            if (ox > 1e-3 && oy > 1e-3 && oz > 1e-3) {
                double vol_mm3 = ox * oy * oz;
                pairs.push_back({{"part_1",
                                  {{"component_path", J::array({boxes[i].feat_id})},
                                   {"model_name", boxes[i].name}}},
                                 {"part_2",
                                  {{"component_path", J::array({boxes[j].feat_id})},
                                   {"model_name", boxes[j].name}}},
                                 {"volume_mm3", vol_mm3},
                                 {"overlap_extents_mm", {ox, oy, oz}}});
            }
        }
    }
    count = (int)pairs.size();
    return {
        {"has_interference", nullptr},
        {"interference_count", nullptr},
        {"total_interference_volume_mm3", nullptr},
        {"method", "aabb_proxy_only"},
        {"exact_check_available", false},
        {"pro_fit_code", (int)err},
        {"interferences", J::array()},
        {"aabb_overlap_detected", count > 0},
        {"aabb_overlap_count", count},
        {"aabb_overlaps", pairs},
        {"warning", "ProFitGlobalinterferenceCompute failed (code=" + std::to_string((int)err) +
                        "); AABB overlap is a coarse proxy and cannot prove solid interference for "
                        "nested or hollow components."}};
}

static void erase_session_model_and_wait(ProMdl handle, const wchar_t *name_w, ProMdlType type,
                                         const char *label) {
    if (handle)
        CK(ProMdlErase(handle));
    ProName nm = {};
    wcscpy_s(nm, name_w);
    const auto deadline = GetTickCount64() + 1000;
    for (;;) {
        ProMdl resident = nullptr;
        ProError found = ProMdlInit(nm, type, &resident);
        if (found == PRO_TK_E_NOT_FOUND)
            return;
        check(found, label);
        if (GetTickCount64() >= deadline)
            throw std::runtime_error(
                std::string(
                    "reload_components blocked: model stayed in Creo memory after erase (") +
                label + ")");
        Sleep(25);
    }
}

J reload_assembly_components(const J &op) {
    const bool do_reload = op.value("reload_components", false);
    if (!do_reload) {
        if (op.contains("stale_component_sources") && op["stale_component_sources"].is_array() &&
            !op["stale_component_sources"].empty()) {
            return {{"components_reloaded", false},
                    {"reloaded_component_count", 0},
                    {"stale_component_sources", op["stale_component_sources"]},
                    {"note",
                     "assembly snapshots were not refreshed (reload_components=false); pass "
                     "reload_components=true to update stale component snapshots from disk"}};
        }
        return J::object();
    }
    ProMdlType board_type = PRO_MDL_UNUSED;
    if (!board || ProMdlTypeGet(board, &board_type) != PRO_TK_NO_ERROR ||
        board_type != PRO_MDL_ASSEMBLY) {
        return {{"components_reloaded", false},
                {"reloaded_component_count", 0},
                {"reloaded_components", J::array()}};
    }
    const J targets = op.contains("reload_targets") && op["reload_targets"].is_array()
                          ? op["reload_targets"]
                          : J::array();
    if (targets.empty()) {
        return {{"components_reloaded", false},
                {"reloaded_component_count", 0},
                {"reloaded_components", J::array()},
                {"note", "all assembly component snapshots already match latest source revisions"}};
    }
    // FEAT-124: capture pre-reload component transforms to verify zero pose drift
    // after snapshot replacement and assembly regeneration.
    std::map<int, std::array<double, 3>> pre_reload_origins;
    auto capture_comp_origins = [&](ProAssembly asm_mdl,
                                    std::map<int, std::array<double, 3>> &out_map) {
        struct OriginWalk {
            ProAssembly asm_mdl;
            std::map<int, std::array<double, 3>> *out;
        } ow = {asm_mdl, &out_map};
        ProSolidFeatVisit((ProSolid)asm_mdl,
                          [](ProFeature *feat, ProError status, ProAppData data) -> ProError {
                              if (status != PRO_TK_NO_ERROR)
                                  return PRO_TK_NO_ERROR;
                              auto *w = static_cast<OriginWalk *>(data);
                              ProFeattype ft = PRO_FEAT_INVALID;
                              if (ProFeatureTypeGet(feat, &ft) != PRO_TK_NO_ERROR ||
                                  ft != PRO_FEAT_COMPONENT)
                                  return PRO_TK_NO_ERROR;
                              ProMatrix mat = {};
                              if (ProAsmcompPositionGet((ProAsmcomp *)feat, mat) == PRO_TK_NO_ERROR)
                                  (*w->out)[feat->id] = {mat[3][0], mat[3][1], mat[3][2]};
                              return PRO_TK_NO_ERROR;
                          },
                          nullptr, &ow);
    };
    capture_comp_origins((ProAssembly)board, pre_reload_origins);

    ProPath asm_origin = {};
    CK(ProMdlOriginGet(board, asm_origin));
    ProMdlName asm_name = {};
    CK(ProMdlMdlnameGet(board, asm_name));
    ProMdl old_board = board;
    board = nullptr;
    erase_session_model_and_wait(old_board, asm_name, PRO_MDL_ASSEMBLY,
                                 "ProMdlInit(reload_assembly)");

    // Deduplicate reloads when multiple instances share the same frozen snapshot_name.
    std::set<std::string> reloaded_snapshots;
    int unique_snapshots_reloaded = 0;
    J reloaded = J::array();
    for (const auto &target : targets) {
        const std::string comp_label = target.at("label").get<std::string>();
        const std::string snap_str = target.at("snapshot_name").get<std::string>();
        const std::string src_id = target.at("source_model_id").get<std::string>();
        const std::string src_type_str = target.value("source_model_type", std::string("part"));
        const ProMdlType child_type =
            (src_type_str == "assembly") ? PRO_MDL_ASSEMBLY : PRO_MDL_PART;
        const J &source = component_sources.at(src_id);
        const bool snap_deduped = !reloaded_snapshots.insert(snap_str).second;
        if (!snap_deduped) {
            const std::wstring snap_w = wide(snap_str);
            ProName snap_name = {};
            wcscpy_s(snap_name, snap_w.c_str());
            ProMdl old_snap = nullptr;
            if (ProMdlInit(snap_name, child_type, &old_snap) == PRO_TK_NO_ERROR && old_snap) {
                erase_session_model_and_wait(old_snap, snap_w.c_str(), child_type,
                                             "ProMdlInit(reload_snapshot)");
            }
            ProPath src_file = {};
            path(src_file, wide(source.at("part_file").get<std::string>()));
            ProMdl src_mdl = nullptr;
            CK(ProMdlFiletypeLoad(src_file, PRO_MDLFILE_UNUSED, PRO_B_FALSE, &src_mdl));
            board = src_mdl;
            try {
                verify_saved(source.at("inspection"), inspection());
            } catch (...) {
                board = nullptr;
                throw;
            }
            board = nullptr;
            ProMdl copy_mdl = nullptr;
            CK(ProMdlnameCopy(src_mdl, snap_name, &copy_mdl));
            unique_snapshots_reloaded++;
        }
        if (aliases.is_object() && aliases.contains(comp_label) &&
            aliases[comp_label].is_object()) {
            aliases[comp_label]["source_model_id"] = src_id;
            aliases[comp_label]["source_revision"] = source.at("revision");
            if (source.contains("aliases"))
                aliases[comp_label]["component_aliases"] = source.at("aliases");
        }
        const std::string old_src_id = target.value("old_source_model_id", src_id);
        reloaded.push_back(
            {{"label", comp_label},
             {"snapshot_name", snap_str},
             {"snapshot_deduplicated", snap_deduped},
             {"source_model_id", src_id},
             {"old_source_model_id", old_src_id},
             {"rebound", old_src_id != src_id},
             {"old_source_revision", target.value("old_source_revision", J(nullptr))},
             {"new_source_revision", source.at("revision")}});
    }
    CK(ProMdlFiletypeLoad(asm_origin, PRO_MDLFILE_UNUSED, PRO_B_FALSE, &board));
    CK(ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS));
    std::map<int, std::array<double, 3>> post_reload_origins;
    capture_comp_origins((ProAssembly)board, post_reload_origins);
    double max_pose_drift = 0.0;
    for (const auto &kv : pre_reload_origins) {
        auto found = post_reload_origins.find(kv.first);
        if (found != post_reload_origins.end()) {
            double dx = found->second[0] - kv.second[0];
            double dy = found->second[1] - kv.second[1];
            double dz = found->second[2] - kv.second[2];
            double d = std::sqrt(dx * dx + dy * dy + dz * dz);
            if (d > max_pose_drift)
                max_pose_drift = d;
        }
    }
    return {{"components_reloaded", true},
            {"reloaded_component_count", (int)reloaded.size()},
            {"unique_snapshots_reloaded", unique_snapshots_reloaded},
            {"max_pose_drift_mm", max_pose_drift},
            {"pose_zero_drift_verified", max_pose_drift < 1e-4},
            {"reloaded_components", reloaded}};
}
