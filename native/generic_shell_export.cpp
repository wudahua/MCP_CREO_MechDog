#include "pch.h"
#include "shell_selectors.h"
#include "generic_internal.h"
#include "stl_export.h"

J generic_shell(const J &op) {
    ProElement root = node(nullptr, PRO_E_FEATURE_TREE);
    integer(root, PRO_E_FEATURE_TYPE, PRO_FEAT_SHELL);
    text(root, PRO_E_STD_FEATURE_NAME, wide(op.at("label")).c_str());
    ProElement b = node(root, PRO_E_BODY);
    integer(b, PRO_E_BODY_USE, PRO_BODY_USE_SELECTED);
    int resolved_body_id = 0;
    ProSelection body = nullptr;
    if (op.contains("body_id") && !op["body_id"].is_null()) {
        resolved_body_id = op["body_id"].get<int>();
        require_scopable_body(resolved_body_id);
        body = selection(resolved_body_id, PRO_BODY);
    } else {
        ProSolidBody def_body;
        CK(ProSolidDefaultBodyGet((ProSolid)board, &def_body));
        resolved_body_id = def_body.id;
        body = selection(resolved_body_id, PRO_BODY);
    }
    ref(b, PRO_E_BODY_SELECT, body);
    ProSelectionFree(&body);
    real(root, PRO_E_SHELL_THICK, op.at("thickness"));
    integer(root, PRO_E_SHELL_FLIP,
            op.value("outward", false) ? PRO_SHELL_OUTSIDE : PRO_SHELL_INSIDE);
    J expanded_remove = J::array();
    J resolved_remove_ids = J::array();
    if (!op["remove_surfaces"].empty()) {
        expand_shell_remove_surfaces(op["remove_surfaces"], resolved_body_id, expanded_remove,
                                     resolved_remove_ids);
        set_refs(node(root, PRO_E_SHELL_SRF), expanded_remove);
    }
    ProFeature f = create(root);
    CK(ProElementFree(&root));
    remember(op, f);
    J out = {{"body_id", resolved_body_id}};
    if (!resolved_remove_ids.empty())
        out["resolved_remove_surface_ids"] = resolved_remove_ids;
    return out;
}
ProElement tree_from_json(const J &spec, ProElement parent, int depth) {
    if (depth > 40)
        throw std::runtime_error("Element tree is too deep");
    ProElement e = node(parent, constant(spec.at("id")));
    if (spec.contains("integer"))
        CK(ProElementIntegerSet(e, constant(spec["integer"])));
    if (spec.contains("double")) {
        CK(ProElementDecimalsSet(e, 8));
        CK(ProElementDoubleSet(e, spec["double"]));
    }
    if (spec.contains("string"))
        CK(ProElementWstringSet(e, const_cast<wchar_t *>(wide(spec["string"]).c_str())));
    if (spec.contains("reference")) {
        ProSelection s = resolve(spec["reference"]);
        ProReference r;
        CK(ProSelectionToReference(s, &r));
        CK(ProElementReferenceSet(e, r));
        ProSelectionFree(&s);
    }
    if (spec.contains("references"))
        set_refs(e, spec["references"]);
    if (spec.contains("curve_collection"))
        curve_collection(e, spec["curve_collection"]);
    for (auto child : spec.value("children", J::array()))
        tree_from_json(child, e, depth + 1);
    return e;
}
void parameters(const J &op) {
    ProModelitem owner;
    CK(ProMdlToModelitem(board, &owner));
    for (auto it = op["values"].begin(); it != op["values"].end(); ++it) {
        ProName name;
        wcscpy_s(name, wide(it.key()).c_str());
        ProParamvalue v = {};
        J value = it.value();
        if (value.is_boolean()) {
            v.type = PRO_PARAM_BOOLEAN;
            v.value.l_val = value.get<bool>() ? 1 : 0;
        } else if (value.is_number_integer()) {
            v.type = PRO_PARAM_INTEGER;
            v.value.i_val = value.get<int>();
        } else if (value.is_number()) {
            v.type = PRO_PARAM_DOUBLE;
            v.value.d_val = value.get<double>();
        } else {
            v.type = PRO_PARAM_STRING;
            wcscpy_s(v.value.s_val, wide(value).c_str());
        }
        ProParameter param;
        ProError e = ProParameterInit(&owner, name, &param);
        if (e == PRO_TK_E_NOT_FOUND)
            CK(ProParameterWithUnitsCreate(&owner, name, &v, nullptr, &param));
        else {
            check(e, "FindParameter");
            CK(ProParameterValueWithUnitsSet(&param, &v, nullptr));
        }
    }
}
// BUG-130 Task 1: the old STL path dereferenced the whole-part tessellation
// array without checking the returned pointer/counts and left no stage boundary
// after ProArraySizeGet. Every stage below is flushed by log(); the last line
// before an access violation now identifies the surface/facet/IO/free step.
static ProError free_stl_tessellation(ProSurfaceTessellationData **surfaces) {
    if (!surfaces || !*surfaces) {
        log("STL_TESS_FREE_SKIP ptr=null\n");
        return PRO_TK_NO_ERROR;
    }
    log("STL_TESS_FREE_BEGIN ptr=%p\n", static_cast<void *>(*surfaces));
    ProError code = ProPartTessellationFree(surfaces);
    log("STL_TESS_FREE_END code=%d ptr=%p\n", static_cast<int>(code),
        static_cast<void *>(*surfaces));
    return code;
}
struct StlTessellationGuard {
    ProSurfaceTessellationData **surfaces;
    ~StlTessellationGuard() {
        if (surfaces && *surfaces)
            free_stl_tessellation(surfaces);
    }
};
// BUG-130 diagnostic-only legacy path. It is never used as a fallback: the
// access violation it reproduces must stay observable, so it runs only when
// MECHDOG_STL_LEGACY_TESSELLATE=1 is set explicitly for a controlled probe.
static void write_stl_tessellated(const std::wstring &file) {
    log("STL_LEGACY_TESSELLATE_BEGIN file=%s\n", utf8(file).c_str());
    ProSurfaceTessellationData *surfaces = nullptr;
    log("STL_TESS_BEGIN\n");
    ProError tess_code = ProPartTessellate((ProPart)board, 0.05, 0.1, PRO_B_FALSE, &surfaces);
    log("STL_TESS_END code=%d ptr=%p\n", static_cast<int>(tess_code),
        static_cast<void *>(surfaces));
    if (tess_code != PRO_TK_NO_ERROR)
        throw std::runtime_error("ProPartTessellate failed with code " +
                                 std::to_string(static_cast<int>(tess_code)));
    StlTessellationGuard guard{&surfaces};
    if (!surfaces)
        throw std::runtime_error("ProPartTessellate returned a null surface array");
    int n = 0;
    ProError size_code = ProArraySizeGet((ProArray)surfaces, &n);
    log("STL_OUTER_ARRAY_COUNT code=%d n=%d\n", static_cast<int>(size_code), n);
    if (size_code != PRO_TK_NO_ERROR)
        throw std::runtime_error("ProArraySizeGet failed with code " +
                                 std::to_string(static_cast<int>(size_code)));
    if (n <= 0)
        throw std::runtime_error("ProPartTessellate returned no surfaces");
    std::ofstream out(file);
    log("STL_OUTPUT_OPEN file=%s ok=%d\n", utf8(file).c_str(), out ? 1 : 0);
    if (!out)
        throw std::runtime_error("Cannot open STL output");
    out.precision(12);
    out << "solid creo_native\n";
    log("STL_OUTPUT_HEADER\n");
    int count = 0;
    for (int i = 0; i < n; i++) {
        auto s = surfaces[i];
        log("STL_SURFACE_BEGIN index=%d n_vertices=%d vertices_null=%d n_facets=%d "
            "facets_null=%d\n",
            i, s.n_vertices, s.vertices ? 0 : 1, s.n_facets, s.facets ? 0 : 1);
        int surface_id = -1;
        ProError id_code = ProSurfaceIdGet(s.surface, &surface_id);
        log("STL_SURFACE_ID index=%d surface_id=%d code=%d\n", i, surface_id,
            static_cast<int>(id_code));
        if (s.n_vertices < 0 || s.n_facets < 0 || (s.n_vertices > 0 && !s.vertices) ||
            (s.n_facets > 0 && !s.facets))
            throw std::runtime_error("Invalid tessellation surface array at index " +
                                     std::to_string(i));
        for (int j = 0; j < s.n_facets; j++) {
            auto indices = s.facets[j];
            if (indices[0] < 0 || indices[1] < 0 || indices[2] < 0 || indices[0] >= s.n_vertices ||
                indices[1] >= s.n_vertices || indices[2] >= s.n_vertices) {
                log("STL_BAD_INDEX index=%d surface_id=%d facet=%d indices=%d,%d,%d "
                    "n_vertices=%d\n",
                    i, surface_id, j, indices[0], indices[1], indices[2], s.n_vertices);
                throw std::runtime_error("Tessellation facet index out of range");
            }
            V a = {s.vertices[indices[0]][0], s.vertices[indices[0]][1], s.vertices[indices[0]][2]},
              b = {s.vertices[indices[1]][0], s.vertices[indices[1]][1], s.vertices[indices[1]][2]},
              c = {s.vertices[indices[2]][0], s.vertices[indices[2]][1], s.vertices[indices[2]][2]};
            if (!std::isfinite(a[0]) || !std::isfinite(a[1]) || !std::isfinite(a[2]) ||
                !std::isfinite(b[0]) || !std::isfinite(b[1]) || !std::isfinite(b[2]) ||
                !std::isfinite(c[0]) || !std::isfinite(c[1]) || !std::isfinite(c[2])) {
                log("STL_NONFINITE_VERTEX index=%d surface_id=%d facet=%d\n", i, surface_id, j);
                throw std::runtime_error("Tessellation vertex is not finite");
            }
            V normal = normalized(cross(add(b, scale(a, -1)), add(c, scale(a, -1))));
            if (!std::isfinite(normal[0]) || !std::isfinite(normal[1]) || !std::isfinite(normal[2]))
                log("STL_NONFINITE_NORMAL index=%d surface_id=%d facet=%d\n", i, surface_id, j);
            out << "facet normal " << normal[0] << ' ' << normal[1] << ' ' << normal[2]
                << "\n outer loop\n";
            for (auto v : {a, b, c})
                out << " vertex " << v[0] << ' ' << v[1] << ' ' << v[2] << '\n';
            out << " endloop\nendfacet\n";
            count++;
            if (count % 4096 == 0)
                log("STL_FACET_BATCH facets=%d index=%d surface_id=%d\n", count, i, surface_id);
        }
        log("STL_SURFACE_END index=%d surface_id=%d facets=%d\n", i, surface_id, s.n_facets);
    }
    out << "endsolid creo_native\n";
    out.flush();
    log("STL_FILE_FLUSH ok=%d facets=%d\n", out ? 1 : 0, count);
    if (!out)
        throw std::runtime_error("STL write/flush failed");
    out.close();
    log("STL_FILE_CLOSE ok=%d\n", out ? 1 : 0);
    if (!out)
        throw std::runtime_error("STL close failed");
    if (!count)
        throw std::runtime_error("No solid facets to export");
    log("STL_EXPORT_END facets=%d\n", count);
    // Preserve the historical free-failure behavior while still logging both
    // sides of the call; the guard must not free a second time.
    guard.surfaces = nullptr;
    CK(free_stl_tessellation(&surfaces));
}

static J stl_file_stats_json(const StlFileStats &file) {
    J out = {{"facet_count", file.facet_count},
             {"bytes", file.bytes},
             {"min", file.min},
             {"max", file.max},
             {"topology_checked", file.topology_checked}};
    if (file.topology_checked) {
        out["vertex_count"] = file.vertex_count;
        out["edge_count"] = file.edge_count;
        out["open_boundary_edges"] = file.open_boundary_edges;
        out["non_manifold_edges"] = file.non_manifold_edges;
        out["euler_number"] = file.euler_number;
        out["is_watertight"] = file.is_watertight;
    }
    return out;
}

static J stl_export_report_json(const StlExportReport &report) {
    J result = J::object();
    result["method"] = report.method;
    result["requested"] = {{"chord_height_mm", report.requested_chord_height_mm},
                           {"angle_control", report.requested_angle_control}};
    result["length_scale_to_mm"] = report.length_scale_to_mm;
    result["passed"] = {{"chord_height_native", report.passed_chord_height_native},
                        {"angle_control", report.passed_angle_control},
                        {"step_size_native", report.passed_step_size_native},
                        {"config_flags", report.config_flags}};
    result["codes"] = {{"parameter_alloc", static_cast<int>(report.parameter_alloc_code)},
                       {"api", static_cast<int>(report.api_code)},
                       {"parameter_free", static_cast<int>(report.parameter_free_code)},
                       {"directory_save", static_cast<int>(report.directory_save_code)},
                       {"directory_change", static_cast<int>(report.directory_change_code)},
                       {"directory_restore", static_cast<int>(report.directory_restore_code)}};
    result["staging_file_written"] = report.staging_file_written;
    result["published"] = report.published;
    result["success"] = report.success;
    if (!report.error.empty())
        result["error"] = report.error;
    if (!report.file_error.empty())
        result["file_error"] = report.file_error;
    result["file"] = stl_file_stats_json(report.file);
    return result;
}

static J stl_per_surface_report_json(const StlPerSurfaceReport &report) {
    J result = J::object();
    result["method"] = report.method;
    result["requested"] = {{"chord_height_mm", report.requested_chord_height_mm},
                           {"angle_control", report.requested_angle_control}};
    result["length_scale_to_mm"] = report.length_scale_to_mm;
    result["passed"] = {{"chord_height_native", report.passed_chord_height_native},
                        {"angle_control", report.passed_angle_control}};
    result["surface_count"] = report.surface_count;
    result["facet_count"] = report.facet_count;
    result["zero_area_facets"] = report.zero_area_facets;
    result["normal_surfaces"] = report.normal_surfaces;
    result["normal_flipped_facets"] = report.normal_flipped_facets;
    result["stitched_triangles"] = report.stitched_triangles;
    result["inverted_stitch_facets"] = report.inverted_stitch_facets;
    result["winding_flipped_facets"] = report.winding_flipped_facets;
    result["winding_conflicts"] = report.winding_conflicts;
    result["signed_volume_mm3"] = report.signed_volume_mm3;
    result["global_flipped"] = report.global_flipped;
    result["deviation_requested"] = report.deviation_requested;
    result["deviation_measured"] = report.deviation_samples > 0;
    result["deviation_scope"] = "pre_stitch_surface_samples";
    result["deviation_samples"] = report.deviation_samples;
    result["deviation_failed"] = report.deviation_failed;
    result["deviation_max_mm"] = report.deviation_samples ? J(report.deviation_max_mm) : J(nullptr);
    result["deviation_mean_mm"] =
        report.deviation_samples ? J(report.deviation_mean_mm) : J(nullptr);
    result["deviation_p99_mm"] = report.deviation_samples ? J(report.deviation_p99_mm) : J(nullptr);
    result["deviation_vertex_samples"] = report.deviation_vertex_samples;
    result["deviation_vertex_max_mm"] =
        report.deviation_vertex_samples ? J(report.deviation_vertex_max_mm) : J(nullptr);
    result["deviation_worst_surface_id"] = report.deviation_worst_surface_id;
    result["deviation_worst_point"] = {report.deviation_worst_point[0],
                                       report.deviation_worst_point[1],
                                       report.deviation_worst_point[2]};
    if (!report.deviation_samples) {
        result["deviation_worst_surface_id"] = nullptr;
        result["deviation_worst_point"] = nullptr;
    }
    // Parameter-space refinement of surfaces the SDK tessellated coarser than
    // the requested chord height (see native/stl_export.h).
    result["refine"] = {{"enabled", report.refine_enabled},
                        {"target_native", report.refine_target_native},
                        {"surfaces", report.refined_surfaces},
                        {"input_facets", report.refine_input_facets},
                        {"output_facets", report.refine_output_facets},
                        {"created_vertices", report.refine_created_vertices},
                        {"pinned_triangles", report.refine_pinned_triangles},
                        {"rejected_edges", report.refine_rejected_edges},
                        {"skipped_uv_surfaces", report.refine_skipped_uv},
                        {"skipped_uv_query", report.refine_skipped_uv_query},
                        {"skipped_uv_mismatch", report.refine_skipped_uv_mismatch},
                        {"skipped_normals", report.refine_skipped_normals},
                        {"uv_max_mismatch", report.refine_uv_max_mismatch},
                        {"max_estimated_sag", report.refine_max_estimated_sag},
                        {"limited_surfaces", report.refine_limited_surfaces},
                        {"zero_area_facets", report.refine_zero_area_facets},
                        {"max_level", report.refine_max_level},
                        {"stop_reason", report.refine_stop_reason},
                        {"remaining_candidates", report.refine_remaining_candidates}};
    J surface_facets = J::array();
    for (const auto &entry : report.surface_facets)
        surface_facets.push_back({{"surface_id", entry.first}, {"facets", entry.second}});
    result["surface_facets"] = surface_facets;
    J refine_shares = J::array();
    for (const auto &entry : report.refine_shares)
        refine_shares.push_back({{"surface_id", static_cast<int>(entry[0])},
                                 {"area_weight", entry[1]},
                                 {"vertices_spent", static_cast<std::uint64_t>(entry[2])},
                                 {"vertices_drawn", static_cast<std::uint64_t>(entry[3])}});
    result["refine_shares"] = refine_shares;
    result["failed_surface_id"] = report.failed_surface_id;
    result["failed_facet_index"] = report.failed_facet_index;
    if (!report.failed_indices.empty())
        result["failed_indices"] = report.failed_indices;
    if (!report.failed_stage.empty())
        result["failed_stage"] = report.failed_stage;
    result["failed_code"] = static_cast<int>(report.failed_code);
    result["staging_file_written"] = report.staging_file_written;
    result["published"] = report.published;
    result["success"] = report.success;
    if (!report.error.empty())
        result["error"] = report.error;
    if (!report.file_error.empty())
        result["file_error"] = report.file_error;
    result["file"] = stl_file_stats_json(report.file);
    return result;
}

// BUG-130 / BUG-400: official file export is the default for standard models
// writes the official file itself; the per-surface path only borrows one
// surface at a time and streams its facets, so the worker never walks the
// nested ProSurfaceTessellationData array that crashed the old path.
J write_stl(ProMdl model, const std::wstring &destination, const StlExportOptions &options) {
    // BUG-407 (R-T04): reject pure-surface/quilt parts before creating staging
    // directories or calling the Creo slice API. Does not require single solid:
    // multi-body solids, holed solids, and solid+surface mixes are all allowed.
    if (!assembly_model() && !model_has_solid()) {
        J result = {
            {"method", "precheck_solid_required"},
            {"error_code", "STL_REQUIRES_ACTIVE_SOLID"},
            {"success", false},
            {"published", false},
            {"staging_file_written", false},
            {"error",
             "STL_REQUIRES_ACTIVE_SOLID: model has no active material-bearing solid body; "
             "export format='step' (or 'iges') for surface/quilt models, or solidify/thicken "
             "first."}};
        stage_operation_result({{"stl_export", result}});
        throw std::runtime_error(result["error"].get<std::string>());
    }
    const char *legacy_probe = std::getenv("MECHDOG_STL_LEGACY_TESSELLATE");
    const InspectionLengthUnits units = inspect_length_units(model);
    const MillimeterScale scale = length_scale_to_mm(model, units);
    log("STL_EXPORT_PARAMS requested_chord_mm=%g requested_angle=%g scale_known=%d scale=%g\n",
        options.chord_height_mm, options.angle_control, scale.known ? 1 : 0, scale.scale);
    const std::wstring staging_name =
        L"stl_" + std::to_wstring(generated_identity_index()) + L".stl";
    StlExportOptions effective = options;
    effective.progress = [](const char *name) { generic_substage(name); };
    // Diagnostic quality override for deviation studies; the public export
    // operation still requests the fixed default.
    const char *chord_probe = std::getenv("MECHDOG_STL_CHORD_MM");
    if (chord_probe && *chord_probe) {
        const double value = std::strtod(chord_probe, nullptr);
        if (std::isfinite(value) && value > 0.0) {
            effective.chord_height_mm = value;
            log("STL_EXPORT_CHORD_OVERRIDE=%g\n", value);
        }
    }
    const char *angle_probe = std::getenv("MECHDOG_STL_ANGLE");
    if (angle_probe && *angle_probe) {
        const double value = std::strtod(angle_probe, nullptr);
        if (std::isfinite(value) && value >= 0.0 && value <= 1.0) {
            effective.angle_control = value;
            log("STL_EXPORT_ANGLE_OVERRIDE=%g\n", value);
        }
    }
    // Diagnostic gate for the parameter-space refinement; the public export
    // still uses the built-in defaults.
    const char *refine_min_probe = std::getenv("MECHDOG_STL_REFINE_MIN");
    if (refine_min_probe && *refine_min_probe) {
        const double value = std::strtod(refine_min_probe, nullptr);
        if (std::isfinite(value) && value >= 0.0) {
            effective.refine_min_facets = static_cast<std::uint64_t>(value);
            log("STL_EXPORT_REFINE_MIN_OVERRIDE=%g\n", value);
        }
    }
    const char *refine_max_probe = std::getenv("MECHDOG_STL_REFINE_MAX");
    if (refine_max_probe && *refine_max_probe) {
        const double value = std::strtod(refine_max_probe, nullptr);
        if (std::isfinite(value) && value >= 1.0) {
            effective.refine_max_output_facets = static_cast<std::uint64_t>(value);
            log("STL_EXPORT_REFINE_MAX_OVERRIDE=%g\n", value);
        }
    }
    const char *refine_rounds_probe = std::getenv("MECHDOG_STL_REFINE_ROUNDS");
    if (refine_rounds_probe && *refine_rounds_probe) {
        const double value = std::strtod(refine_rounds_probe, nullptr);
        if (std::isfinite(value) && value >= 0.0 && value <= 16.0) {
            effective.refine_max_rounds = static_cast<int>(value);
            log("STL_EXPORT_REFINE_ROUNDS_OVERRIDE=%g\n", value);
        }
    }
    const char *refine_vertices_probe = std::getenv("MECHDOG_STL_REFINE_VERTICES");
    if (refine_vertices_probe && *refine_vertices_probe) {
        const double value = std::strtod(refine_vertices_probe, nullptr);
        if (std::isfinite(value) && value >= 0.0) {
            effective.refine_max_new_vertices = static_cast<std::uint64_t>(value);
            log("STL_EXPORT_REFINE_VERTICES_OVERRIDE=%g\n", value);
        }
    }
    const char *trace_probe = std::getenv("MECHDOG_STL_TRACE");
    if (trace_probe && *trace_probe == '1')
        stl_surface_detail::trace_hook = [](const char *text) { log("STL_TRACE %s\n", text); };
    const char *official_probe = std::getenv("MECHDOG_STL_OFFICIAL_FILE");
    const char *per_surface_probe = std::getenv("MECHDOG_STL_PER_SURFACE");
    if (official_probe && *official_probe == '1') {
        effective.method = StlExportMethod::official_file;
    } else if (per_surface_probe && *per_surface_probe == '1') {
        effective.method = StlExportMethod::per_surface;
    } else {
        // BUG-400 (Layer 1): default to Creo's native edge-shared STL exporter
        // for standard models; switch to bounded per-surface export only for
        // extreme scale/chord ratios (e.g. 14 m hulls at fine chord height).
        effective.method = StlExportMethod::official_file;
        const double chord_native =
            (scale.known && scale.scale > 0.0) ? (effective.chord_height_mm / scale.scale) : 0.0;
        Pro3dPnt outline[2] = {};
        if (chord_native > 0.0 && ProSolidOutlineGet((ProSolid)model, outline) == PRO_TK_NO_ERROR) {
            const double dx = outline[1][0] - outline[0][0];
            const double dy = outline[1][1] - outline[0][1];
            const double dz = outline[1][2] - outline[0][2];
            const double diag = std::sqrt(dx * dx + dy * dy + dz * dz);
            if (std::isfinite(diag) && diag / chord_native > 50000.0) {
                effective.method = StlExportMethod::per_surface;
                log("STL_AUTO_ROUTE=per_surface diag=%g chord_native=%g ratio=%g\n", diag,
                    chord_native, diag / chord_native);
            }
        }
    }
    J result;
    std::string failure;
    // BUG-396: compare the final serialized triangles against the same live solid.
    ProMassProperty mass = {};
    // Unit density works on fresh parts without an assigned material, matching inspection().
    const ProError mass_code = ProSolidMassPropertyWithDensityGet(
        (ProSolid)model, nullptr, PRO_MP_DENS_USE_ALWAYS, 1.0, &mass);
    const bool known = mass_code == PRO_TK_NO_ERROR && std::isfinite(mass.volume) &&
                       mass.volume > 0 && scale.known && scale.scale > 0;
    // A chord-height shell bounds the scale of discretization error. Never allow
    // coarse requests or thin walls to relax the gate past two percent.
    const double tolerance =
        known && std::isfinite(mass.surface_area)
            ? std::clamp(effective.chord_height_mm / scale.scale * mass.surface_area / mass.volume,
                         0.005, 0.02)
            : 0.005;
    StlOutputLimits limits;
    limits.volume_check = StlVolumeCheck{known ? mass.volume : 0.0, tolerance};
    double mesh_volume = 0;
    if (legacy_probe && *legacy_probe == '1') {
        const auto staged = std::filesystem::path(generic_job) / L"staging" / staging_name;
        std::filesystem::create_directories(staged.parent_path());
        write_stl_tessellated(staged.wstring());
        mesh_volume = validate_ascii_stl(staged, limits).signed_volume;
        if (!limits.volume_check->accepts(mesh_volume))
            failure = "STL volume consistency failed before publication";
        else {
            std::filesystem::create_directories(std::filesystem::path(destination).parent_path());
            failure = stl_export_detail::publish(staged, destination);
        }
        result = {{"method", "ProPartTessellate legacy diagnostic"},
                  {"success", failure.empty()},
                  {"published", failure.empty()}};
    } else if (effective.method == StlExportMethod::per_surface) {
        log("STL_EXPORT_METHOD=per_surface\n");
        const StlPerSurfaceReport report =
            write_stl_per_surface(model, std::filesystem::path(destination),
                                  std::filesystem::path(generic_job + L"\\staging"), staging_name,
                                  effective, scale.known ? scale.scale : 0.0, limits);
        mesh_volume = report.file.signed_volume;
        result = stl_per_surface_report_json(report);
        if (!report.success) {
            failure = "STL export failed";
            if (!report.error.empty())
                failure += ": " + report.error;
            else if (!report.file_error.empty())
                failure += " during file validation: " + report.file_error;
            else
                failure += " at " + report.failed_stage + " (code " +
                           std::to_string(static_cast<int>(report.failed_code)) + ")";
        } else {
            log("STL_EXPORT_END facets=%llu bytes=%llu surfaces=%llu\n",
                static_cast<unsigned long long>(report.file.facet_count),
                static_cast<unsigned long long>(report.file.bytes),
                static_cast<unsigned long long>(report.surface_count));
        }
    } else {
        log("STL_EXPORT_METHOD=official_file\n");
        const StlExportReport report =
            write_stl_file(model, std::filesystem::path(destination),
                           std::filesystem::path(generic_job + L"\\staging"), staging_name,
                           effective, scale.known ? scale.scale : 0.0, limits);
        mesh_volume = report.file.signed_volume;
        result = stl_export_report_json(report);
        if (!report.success) {
            failure = "STL export failed";
            if (!report.error.empty())
                failure += ": " + report.error;
            else if (!report.file_error.empty())
                failure += " during file validation: " + report.file_error;
            else
                failure += " with code " + std::to_string(static_cast<int>(report.api_code));
        } else {
            log("STL_EXPORT_END facets=%llu bytes=%llu\n",
                static_cast<unsigned long long>(report.file.facet_count),
                static_cast<unsigned long long>(report.file.bytes));
        }
    }
    const double cube = scale.scale * scale.scale * scale.scale;
    result["volume_reference_code"] = static_cast<int>(mass_code);
    result["kernel_volume_mm3"] = known ? J(mass.volume * cube) : J(nullptr);
    result["signed_volume_mm3"] = scale.known ? J(mesh_volume * cube) : J(nullptr);
    result["volume_relative_error"] =
        known ? J(std::abs(mesh_volume / mass.volume - 1)) : J(nullptr);
    result["volume_relative_limit"] = tolerance;
    result["volume_check"] = !known                                      ? "reference_unavailable"
                             : limits.volume_check->accepts(mesh_volume) ? "passed"
                                                                         : "failed";
    result["length_unit"] = length_unit_json(units, scale);
    log("STL_EXPORT_REPORT=%s\n", result.dump().c_str());
    if (!failure.empty()) {
        stage_operation_result({{"stl_export", result}});
        throw std::runtime_error(failure);
    }
    return result;
}
