// generic_api.h - the generic job translation unit's interface to domain TUs.
//
// DEV-003/DEV-004: domain implementation files were text-included into
// generic.cpp, so they could call its file-scope helpers directly. Once a domain
// file compiles as its own TU, every helper it consumes is declared here and its
// definition in generic.cpp (or the owning domain file) keeps external linkage.
// Only genuinely shared helpers belong here; TU-private helpers stay `static`
// where they are defined.
#pragma once
#include <cmath>
#include <functional>

#include "worker_core.h"
#include "assembly_units.h"
#include <ProToolkitDll.h>

// Probbl.h defines this macro only; keep its documented value when the optional
// documentation header is absent. surface_boundary_fill.cpp reuses it.
#ifndef PRO_E_DTM_SRF_TYPE_BND_BLEND
#define PRO_E_DTM_SRF_TYPE_BND_BLEND 11
#endif

// --- Shared domain types -----------------------------------------------------
// Moved out of the defining .cpp so both that file and its consumers agree on
// one definition (a text include used to provide this implicitly).

// FEAT-034/T02: a stored section arc in the user's logical start/end frame.
struct ArcRepresentation {
    double start_angle, end_angle; // section frame, counterclockwise, end > start
    bool swapped;                  // the stored start angle is the logical end
};

// BUG-108: how the coordinate profile deviation gate is applied.
struct DeviationPolicy {
    double tolerance;
    bool enforce;
    const char *source;
    bool strict_position;
};

// DEV-074/H08: the kernel's own UV extents of one surface.
struct CurvatureUvRange {
    bool available = false;
    ProError query_code = PRO_TK_NO_ERROR;
    const char *reason = nullptr;
    double u_min = 0.0;
    double u_max = 0.0;
    double v_min = 0.0;
    double v_max = 0.0;
};

// FEAT-102: the closest point of a keep reference projected onto a quilt.
struct KeepPointProjection {
    bool available = false;       // a closest face was found and evaluated
    const char *reason = nullptr; // why not
    ProError query_code = PRO_TK_NO_ERROR;
    ProVector point{0.0, 0.0, 0.0};  // Q, native units
    ProVector normal{0.0, 0.0, 0.0}; // face normal at Q, as the kernel orients it
    int face_id = -1;
    double distance = 0.0; // |P - Q|, native units
    bool on_face = false;  // Q's UV lies inside the face contour
};

// geometry_selectors.cpp: the whole matching rule's outcome for one selector.
struct GeometrySelectorOutcome {
    bool matched = false;
    int id = -1;
    std::string target;
    J diagnostic = J::object();
    std::string error;
};

// FEAT-058: evidence read back from the sheetmetal template's bodies.
struct PlanarWallBodies {
    int total = 0;
    int sheetmetal = 0;
    int material = 0;
    double thickness = 0;
    bool thickness_known = false;
    int thickness_code = 0;
    // FEAT-058/R03: how the gauge was (or was not) obtained.
    std::string gauge_source = "not_measured";
    std::string gauge_reason;
    ProOutline outline = {};
    bool outline_known = false;
    double geometry_span = 0;
    bool geometry_known = false;
    bool linked = false;
    bool linked_known = false;
};

// DEV-092/T4: the constraint slot that failed.
struct AssemblyConstraintFailure {
    bool active = false;
    int index = -1;
    std::string type;
    std::string stage;
    std::string reason;
};

struct PendingConstraintPlacement {
    int operation_index;
    J expected;
    std::vector<int> planar_slots;
    std::vector<int> angle_slots;
};

// --- generic.cpp helpers reused by domain translation units -----------------
inline bool points_coincide_2d(const J &a, const J &b, double tol = 1e-9) {
    if (!a.is_array() || !b.is_array() || a.size() < 2 || b.size() < 2)
        return false;
    if (!a[0].is_number() || !a[1].is_number() || !b[0].is_number() || !b[1].is_number())
        return false;
    const double dx = a[0].get<double>() - b[0].get<double>();
    const double dy = a[1].get<double>() - b[1].get<double>();
    return std::isfinite(dx) && std::isfinite(dy) && std::hypot(dx, dy) <= tol;
}
int feature_id(const J &ref);
ProError collect_geom_ids(ProGeomitem *item, ProError status, ProAppData data);
ProElement get_optional(ProElement root, std::initializer_list<int> ids, ProError *code);
void curve_collection(ProElement element, const J &refs);
J feature_error_report(const char *api, ProError code, const char *failed_stage);
void redefine(ProFeature *f, ProElement root);
void remember(const J &op, ProFeature f, J extra = J::object());
J mass_properties_json(const J &op);
extern J last_feature_error_report;
J matrix_json(const ProMatrix matrix);
J length_unit_json(const InspectionLengthUnits &units, const MillimeterScale &scale);
void delete_feature_quiet(int feat_id);

// Vector, reference and sketch helpers shared by the domain files.
V vec(const J &j);
double dot(const V &a, const V &b);
V scale(const V &a, double s);
V add(const V &a, const V &b);
V normalized(const V &a);
J xyz(const double *a);
const J *alias_entry(const std::string &label);
ProFeature feature(const J &ref);
std::string type_name(int t);
int active_body_count();
ProSelection resolve(const J &r);
void set_refs(ProElement e, const J &refs);
void clear_created_labels();
bool created_this_job(const std::string &label);
void mark_sketch_geometry_stale();
void body_options(ProElement root, const J &op);
int resolve_body_label_to_id(const std::string &label);
int arc_direction(const J &e);
ArcRepresentation arc_representation(double logical_start, double logical_end, int dir,
                                     bool mirrored);
ProSelection selected(ProSection section, int id, ProSectionPointType type);
J section_profile_summary(ProSection section, const char *phase);
J arc_geometry_report(ProSection section, ProError unavailable_code, const J &entity_specs,
                      const std::map<std::string, int> &entities, const V &origin, const V &u,
                      const V &v, const ProMatrix &loc, bool mirrored);
J sketch(J op);
J extrude_or_revolve(const J &op, bool revolve);
J reference_application_block(int requested, const J &applied, const char *source, ProError code);
J round_reference_application(ProFeature &f, int requested);
bool feature_is_healthy_active(ProFeature *f);
J populate_profile(ProSection section, const J &op);

// Job state shared across the domain files.
extern J gfeatures;
extern int temporarily_suppressed_loft;
extern bool pre_solved_with_autodim;
extern J feature_tombstones;
extern J suppressed_features;
extern std::set<int> recorded_suppressed;
extern J feature_state_effects;
extern bool feature_state_touched;
extern bool occurrence_placement_available;
extern ProMatrix occurrence_placement;
extern std::map<int, bool> arc_endpoint_swapped;
extern std::map<std::string, bool> arc_logical_swapped;

// --- geometry_selectors.cpp -------------------------------------------------
std::string selector_surface_type_name(int type);
GeometrySelectorOutcome match_geometry_selector(const J &selector, const J &state, double mm_scale);
std::vector<int> expand_edge_filter_ids(const J &filter, const J &state, double mm_scale,
                                        J &diag_out);
J selector_to_component_model(const J &selector, const ProMatrix &position);
J model_point_to_assembly(const J &item, const ProMatrix &position);
J model_vector_to_assembly(const J &item, const ProMatrix &position);
bool selector_edge_matches_adjacent_normals(const J &spec, const J &edge, const J &state,
                                            const V *probe_pt_mm, double mm_scale);

// --- sketch_coordinates.cpp -------------------------------------------------
extern J last_sketch_reference_info;
J profile_dimensioning_choice(const J &op);
void pin_coordinate_origin(ProSection section, int origin, const std::vector<int> &anchors,
                           J &dimensions);
J coordinate_dimensions(ProSection section, int origin, const std::map<std::string, int> &entities,
                        const std::array<int, 2> &axes, const std::vector<int> &anchors,
                        bool origin_already_pinned = false);
J verify_coordinate_plan(ProSection section, const J &targets, int origin,
                         const DeviationPolicy &policy);
J sketch_shift_block(const J &verification, const DeviationPolicy &policy);
J section_target_snapshot(ProSection section, const std::map<std::string, int> &entities);
J unavailable_deviation_stage(const std::string &reason);
J geometry_deviation_stage(ProSection section, const J &targets, const DeviationPolicy &policy);
J skipped_geometry_deviation(const std::string &reason);
J geometry_deviation_report(const J &regenerate_stage, const J &feature_stage, double tolerance_mm,
                            bool enforce, const char *source);
DeviationPolicy resolve_geometry_tolerance(const J &op, const std::string &mode,
                                           bool inclined_plane = false);
void enforce_geometry_deviation(const J &report, const DeviationPolicy &policy,
                                const char *context);

// --- sketch_solver.cpp ------------------------------------------------------
extern J last_sketch_solver_info;
ProSectionPointType point_type(const std::string &s);
ProSectionPointType logical_point(int entity, ProSectionPointType type);
J sketch_solver_receipt(const J &info);
J solve_profile(ProSection section, const J &op, const std::function<void()> &on_solved = {});
bool resolve_sketch_constraint_type(const std::string &ctype_name, size_t n_refs,
                                    ProConstraintType &out_ct);
J run_sketch_intent_sandbox(ProSection section, int csid, const J &op,
                            const std::map<std::string, int> &entities,
                            const std::map<std::string, ProSecdimType> &dt,
                            const std::function<void(const J &, double *)> &project,
                            const DeviationPolicy &deviation_policy, J &dims, J &deviation_targets);

// --- mirror/draft/sweep, sheetmetal wall/bend/flange and assembly ----------
// Each entry is defined by its own split TU: mirror_draft_sweep.cpp,
// smt_wall_bend.cpp, smt_flange.cpp and assembly_constraints.cpp.
ProElement get_path(ProElement root, const J &ids);
void surface_collection(ProElement element, const J &refs);
bool sheetmetal_body_thickness_mm(double *value);
J generic_mirror(const J &op);
J generic_draft(const J &op);
J generic_sweep(const J &op);
void generic_sheetmetal_wall(const J &op);
void generic_sheetmetal_unbend(const J &op);
void generic_sheetmetal_bend(const J &op);
void generic_sheetmetal_rip(const J &op);
void generic_sheetmetal_split_area(const J &op);
void generic_sheetmetal_flange(const J &op);
void assemble_component(const J &op);
void modify_component(const J &op);
J assembly_inspection();
extern AssemblyConstraintFailure last_constraint_failure;
extern std::map<int, PendingConstraintPlacement> pending_constraint_placements;
extern J constraint_placement_failure;
void verify_constraint_placement(ProAsmcomp *component, const PendingConstraintPlacement &pending,
                                 const char *phase, J &evidence);

// --- surface_curvature.cpp --------------------------------------------------
CurvatureUvRange curvature_uv_range(ProSurface surface);

// --- surface_trim.cpp -------------------------------------------------------
KeepPointProjection keep_point_project(ProQuilt quilt, ProSolid solid, ProVector &point);

// --- surface_group.cpp: the shared surface group receipt --------------------
J surface_group_receipt(const std::vector<int> &quilt_ids, double tolerance_mm,
                        double gap_search_mm, bool with_open_edge_records = false);

// --- loft_mode.cpp ----------------------------------------------------------
template <typename Call> ProError trace_blend_call(const char *name, Call call) {
    const auto started = GetTickCount64();
    log("PHASE=%s\n", name);
    log("TK_CALL_BEGIN name=%s tick_ms=%llu\n", name, started);
    ProError code = call();
    log("TK_CALL_END name=%s code=%d elapsed_ms=%llu\n", name, code, GetTickCount64() - started);
    return code;
}
J blend_window_state();
void activate_blend_context();
J read_blend_setting(int feature_id, const std::wstring &phase);
J verify_loft_settings(const std::wstring &phase);

// --- planar_wall.cpp --------------------------------------------------------
J planar_wall_envelope(const J &bounds, const V &origin, const V &u, const V &v, const V &n);
J planar_wall_material_bounds(const J &state);
PlanarWallBodies planar_wall_bodies();
double planar_wall_measured_volume(const J &state);

// --- import_geometry.cpp ----------------------------------------------------
void import_geometry_reset();
void assembly_snapshot_cache_reset();
const J *import_geometry_choice(const J &request);
ProMdl import_geometry_create(const J &op, const std::wstring &model_name, J &report);
void generic_import_geometry(const J &op);

// --- loft_seed.cpp ----------------------------------------------------------
ProMdl load_isolated_loft_seed(const std::wstring &filename, J &observation);
void suppress_seed_for_profiles(int feature_id, bool suppress);
J bind_loft_seed(const J &binding, const J &original_profiles);
J validate_loft_seed(const J &binding);

// --- blend_create.cpp -------------------------------------------------------
ProToolkitDllHandle resident_blend_callback(const std::filesystem::path &build,
                                            std::string &command);
[[noreturn]] void require_blend_callback_setup(const std::filesystem::path &build);
void resident_blend_task(ProToolkitDllHandle module, const char *function,
                         const std::wstring &request_file);
J generic_loft(const J &op);

// --- surface_loft.cpp: the dispatcher entry point ---------------------------
void generic_surface_loft(const J &op);
// Bounded boundary-blend tree sample, reused by surface_boundary_fill.cpp
// (both callers compile only when MECHDOG_HAS_BNBLN_TREE is set).
J loft_element_json(ProElement element, int depth, int &budget, bool *truncated = nullptr);

// --- Domain dispatcher entry points called by generic.cpp -------------------
void generic_csys(const J &op);
void generic_points(const J &op);
void generic_fill(const J &op);
// FEAT-270: relation-backed associativity (assoc_relations.cpp,
// mirror_draft_sweep.cpp). append_part_relations appends to the part relation set.
void append_part_relations(const std::vector<std::string> &new_lines,
                           std::vector<std::string> &accepted_lines);
J bind_flange_offset_to_thickness(ProFeature &f, double sentinel_mm, double expected_mm);
J bind_sketch_section_dimensions(int target_fid, int source_fid);
void generic_surface_solid(const J &op);
void generic_surface_offset(const J &op);
void generic_boolean(const J &op);
void generic_rib(const J &op);
void generic_surface_trim(const J &op);
void generic_surface_extend(const J &op);
void generic_delete_body(const J &op);
void generic_delete_quilt(const J &op);
void generic_surface_group_measure(const J &op);
void generic_surface_curvature(const J &op);
void generic_surface_quality_inspect(const J &op);
void generic_curve_from_points(const J &op);
void generic_curve_two_projections(const J &op);
void generic_curve_from_surface_uv(const J &op);
// FEAT-271 Task 2.1 probe-only candidates (UNAVAILABLE_OPERATIONS; require job permit).
void generic_intersect_curve(const J &op);
void generic_surface_curve_offset(const J &op);
void generic_project_curve_chain(const J &op);
void generic_wireframe_chain_loft(const J &op);
J generic_edge_nearest(const J &op);
J generic_probe_points(const J &op);
J generic_export_ir_source(const J &op);
void generic_surface_round(const J &op);
void generic_surface_boundary_fill(const J &op);
void generic_quilt_merge(const J &op);
void generic_project_curve(const J &op);
void generic_udf(const J &op);
void generic_sketch_edit(const J &op);
void generic_sheetmetal_corner_relief(const J &op);
void generic_sheetmetal_quilt_form(const J &op);
void generic_sheetmetal_planar_wall(const J &op);
void generic_sheetmetal_attached_wall(const J &op);
void generic_resize_sheetmetal_planar_wall(const J &op);
void generic_sheetmetal_base_flange(const J &op);
void generic_reorder(const J &op);
void generic_group(const J &op);
void generic_axis_pattern(const J &op);
void generic_transform(const J &op);
void generic_transform_update(const J &op);
extern J transform_selection;
double normalized_rotation_deg(double value);
void generic_linear_pattern(const J &op);
void generic_curve_pattern(const J &op);
J generic_feature_state(const J &op);
