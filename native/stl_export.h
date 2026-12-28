// BUG-130: official file-based STL export through the Toolkit slice API.
//
// The old worker path walked ProSurfaceTessellationData's nested pointers and
// hit an access violation when the SDK returned a non-zero facet count with a
// null facet array. This path asks Creo itself to write the ASCII STL, then
// validates and publishes the file. It never reads the tessellation arrays.
#pragma once

#include "stl_file_check.h"
#include "stl_mesh_check.h"
#include "toolkit_raii.h"

#include <ProSolidBody.h>
#include <ProSurface.h>
#include <ProUtil.h>

#include <algorithm>
#include <charconv>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <queue>
#include <sstream>
#include <string>
#include <system_error>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

enum class StlExportMethod {
    official_file,
    per_surface
};

struct StlExportOptions {
    double chord_height_mm = 0.05;
    double angle_control = 0.1;
    // BUG-400: official file export is the default for standard models so
    // Creo's B-rep edge-shared tessellator handles orientation, inner loops,
    // and cross-face seams. write_stl() switches to per_surface for extreme
    // scale/chord ratios (e.g. 14m models) or MECHDOG_STL_PER_SURFACE=1.
    StlExportMethod method = StlExportMethod::official_file;
    bool stitch_seams = true;
    // BUG-130: the SDK stops refining a surface near 204k facets, so the
    // requested chord height is not reached on very large faces. Surfaces at
    // or above refine_min_facets are split in parameter space and re-sampled
    // until the measured chord height meets the requested value (bounded by
    // the facet caps below, which are reported, never silently applied).
    bool refine_capped_surfaces = true;
    std::uint64_t refine_min_facets = 2000;
    std::uint64_t refine_max_output_facets = 1500000;
    // Shared cap for the additional vertices across all surfaces.
    std::uint64_t refine_max_new_vertices = 750000;
    // Bound work on nearly singular surface parameterisations.
    int refine_max_rounds = 6;

    void (*progress)(const char *) = nullptr;

    void stage(const char *name) const {
        if (progress)
            progress(name);
    }
};

struct StlExportReport {
    std::string method = "ProIntfSliceFileWithOptionsMdlnameExport";
    double requested_chord_height_mm = 0.0;
    double requested_angle_control = 0.0;
    double length_scale_to_mm = 0.0;
    double passed_chord_height_native = 0.0;
    double passed_angle_control = 0.0;
    double passed_step_size_native = 0.0;
    int config_flags = PRO_FACET_STEP_SIZE_OFF;
    ProError parameter_alloc_code = PRO_TK_NO_ERROR;
    ProError api_code = PRO_TK_NO_ERROR;
    ProError parameter_free_code = PRO_TK_NO_ERROR;
    ProError directory_save_code = PRO_TK_NO_ERROR;
    ProError directory_change_code = PRO_TK_NO_ERROR;
    ProError directory_restore_code = PRO_TK_NO_ERROR;
    bool staging_file_written = false;
    bool published = false;
    bool success = false;
    std::string error;
    std::string file_error;
    StlFileStats file;
};

namespace stl_export_detail {

inline bool to_pro_path(const std::filesystem::path &value, ProPath output) {
    const std::wstring text = value.wstring();
    if (text.empty() || text.size() >= PRO_PATH_SIZE)
        return false;
    wcscpy_s(output, PRO_PATH_SIZE, text.c_str());
    return true;
}

inline bool to_mdl_file_name(const std::wstring &value, ProMdlFileName output) {
    if (value.empty() || value.size() >= PRO_FILE_MDLNAME_SIZE)
        return false;
    wcscpy_s(output, PRO_FILE_MDLNAME_SIZE, value.c_str());
    return true;
}

struct DirectoryRestore {
    ProPath previous{};
    ProError code = PRO_TK_NO_ERROR;
    bool active = true;

    explicit DirectoryRestore(const ProPath value) {
        wcscpy_s(previous, PRO_PATH_SIZE, value);
    }
    ProError restore() {
        if (!active)
            return code;
        code = ProDirectoryChange(previous);
        active = false;
        return code;
    }
    ~DirectoryRestore() {
        restore();
    }
};

inline std::string publish(const std::filesystem::path &staging_file,
                           const std::filesystem::path &destination) {
    std::error_code exists_error;
    const bool exists = std::filesystem::exists(destination, exists_error);
    if (exists_error)
        return "cannot inspect the STL destination: " + exists_error.message();
    if (exists)
        return "the STL destination already exists: " + destination.string();
    std::error_code rename_error;
    std::filesystem::rename(staging_file, destination, rename_error);
    if (rename_error)
        return "cannot publish the STL file: " + rename_error.message();
    return {};
}

} // namespace stl_export_detail

// Exports one part to ASCII STL under a short staged name, validates the
// produced file and atomically publishes it to ``destination``. The model is
// only read; nothing is saved and the revision is not advanced. Any SDK, IO or
// validation failure leaves ``success`` false and never publishes a file.
inline StlExportReport write_stl_file(ProMdl model, const std::filesystem::path &destination,
                                      const std::filesystem::path &staging_directory,
                                      const std::wstring &staging_name,
                                      const StlExportOptions &options, double length_scale_to_mm,
                                      const StlOutputLimits &limits = {}) {
    using namespace stl_export_detail;
    StlExportReport report;
    report.requested_chord_height_mm = options.chord_height_mm;
    report.requested_angle_control = options.angle_control;
    report.length_scale_to_mm = length_scale_to_mm;
    if (!std::isfinite(length_scale_to_mm) || length_scale_to_mm <= 0.0) {
        report.error = "the model length unit scale is unknown; refusing to guess STL quality";
        return report;
    }
    if (!std::isfinite(options.chord_height_mm) || options.chord_height_mm <= 0.0) {
        report.error = "chord_height_mm must be a finite positive number";
        return report;
    }
    if (!std::isfinite(options.angle_control) || options.angle_control < 0.0 ||
        options.angle_control > 1.0) {
        report.error = "angle_control must be finite and within 0.0..1.0";
        return report;
    }
    report.passed_chord_height_native = options.chord_height_mm / length_scale_to_mm;
    report.passed_angle_control = options.angle_control;
    report.passed_step_size_native = 0.0;

    std::error_code directory_error;
    std::filesystem::create_directories(staging_directory, directory_error);
    if (directory_error) {
        report.error = "cannot create the STL staging directory: " + directory_error.message();
        return report;
    }
    const std::filesystem::path staging_file = staging_directory / staging_name;

    ProPath previous{}, target{};
    if (!to_pro_path(staging_directory, target)) {
        report.error = "the STL staging directory exceeds PRO_PATH_SIZE";
        return report;
    }
    report.directory_save_code = ProDirectoryCurrentGet(previous);
    if (report.directory_save_code != PRO_TK_NO_ERROR) {
        report.error = "cannot read the current Creo directory";
        return report;
    }
    DirectoryRestore restore{previous};
    report.directory_change_code = ProDirectoryChange(target);
    if (report.directory_change_code != PRO_TK_NO_ERROR) {
        report.error = "cannot enter the STL staging directory";
        report.directory_restore_code = restore.restore();
        return report;
    }

    mechdog::raii::ProArrayHandle<double> parameters;
    report.parameter_alloc_code = parameters.allocate(3);
    if (report.parameter_alloc_code != PRO_TK_NO_ERROR || !parameters) {
        report.error = "cannot allocate the STL quality parameter array";
        report.directory_restore_code = restore.restore();
        return report;
    }
    double *values = parameters.get();
    values[0] = report.passed_chord_height_native;
    values[1] = report.passed_angle_control;
    values[2] = report.passed_step_size_native;

    ProMdlFileName name{};
    if (!to_mdl_file_name(staging_name, name)) {
        report.error = "the staged STL file name exceeds PRO_FILE_MDLNAME_SIZE";
        report.parameter_free_code = parameters.reset_with_code();
        report.directory_restore_code = restore.restore();
        return report;
    }
    options.stage("stl_toolkit_export");
    report.api_code = ProIntfSliceFileWithOptionsMdlnameExport(
        model, name, PRO_SLA_ASCII_FILE, values, PRO_FACET_STEP_SIZE_OFF, nullptr, nullptr);
    report.parameter_free_code = parameters.reset_with_code();
    report.directory_restore_code = restore.restore();
    report.staging_file_written = std::filesystem::is_regular_file(staging_file);
    if (report.directory_restore_code != PRO_TK_NO_ERROR) {
        report.error = "cannot restore the Creo working directory";
        return report;
    }
    if (report.api_code != PRO_TK_NO_ERROR) {
        report.error = "ProIntfSliceFileWithOptionsMdlnameExport returned code " +
                       std::to_string(static_cast<int>(report.api_code));
        return report;
    }
    if (!report.staging_file_written) {
        report.error = "the export API reported success but wrote no staging file";
        return report;
    }
    options.stage("stl_validate_mesh");
    try {
        report.file = validate_ascii_stl(staging_file, limits);
        if (limits.volume_check && !limits.volume_check->accepts(report.file.signed_volume)) {
            if (limits.volume_check->kernel <= 0) {
                report.error = "STL kernel volume unavailable; cannot verify mesh";
                return report;
            }
            report.error = "STL volume consistency failed before publication: mesh=" +
                           std::to_string(report.file.signed_volume) +
                           ", kernel=" + std::to_string(limits.volume_check->kernel) +
                           " (model units cubed)";
            return report;
        }
    } catch (const StlFileError &error) {
        report.file_error = error.what();
        return report;
    }
    std::error_code output_error;
    std::filesystem::create_directories(destination.parent_path(), output_error);
    if (output_error) {
        report.error = "cannot create the STL output directory: " + output_error.message();
        return report;
    }
    options.stage("stl_publish_verified_mesh");
    const std::string publish_error = publish(staging_file, destination);
    if (!publish_error.empty()) {
        report.error = publish_error;
        return report;
    }
    report.published = true;
    report.success = true;
    return report;
}

struct StlPerSurfaceReport {
    std::string method = "ProSurfaceTessellationGet";
    double requested_chord_height_mm = 0.0;
    double requested_angle_control = 0.0;
    double length_scale_to_mm = 0.0;
    double passed_chord_height_native = 0.0;
    double passed_angle_control = 0.0;
    std::uint64_t surface_count = 0;
    std::uint64_t facet_count = 0;
    std::uint64_t zero_area_facets = 0;
    std::uint64_t normal_surfaces = 0;
    std::uint64_t normal_flipped_facets = 0;
    std::uint64_t stitched_triangles = 0;
    std::uint64_t inverted_stitch_facets = 0;
    std::uint64_t winding_flipped_facets = 0;
    std::uint64_t winding_conflicts = 0;
    double signed_volume_mm3 = 0.0;
    bool global_flipped = false;
    // Optional sampled distance from triangle interiors to the native surface
    // they were tessellated from (diagnostic, see MECHDOG_STL_DEVIATION).
    bool deviation_requested = false;
    std::uint64_t deviation_samples = 0;
    std::uint64_t deviation_failed = 0;
    double deviation_max_mm = 0.0;
    double deviation_mean_mm = 0.0;
    double deviation_p99_mm = 0.0;
    std::uint64_t deviation_vertex_samples = 0;
    double deviation_vertex_max_mm = 0.0;
    int deviation_worst_surface_id = -1;
    std::array<double, 3> deviation_worst_point = {0.0, 0.0, 0.0};
    // Parameter-space refinement of surfaces that the SDK tessellated coarser
    // than the requested chord height.
    bool refine_enabled = false;
    double refine_target_native = 0.0;
    std::uint64_t refined_surfaces = 0;
    std::uint64_t refine_input_facets = 0;
    std::uint64_t refine_output_facets = 0;
    std::uint64_t refine_created_vertices = 0;
    std::uint64_t refine_pinned_triangles = 0;
    std::uint64_t refine_rejected_edges = 0;
    std::uint64_t refine_skipped_uv = 0;
    std::uint64_t refine_skipped_uv_query = 0;
    std::uint64_t refine_skipped_uv_mismatch = 0;
    std::uint64_t refine_skipped_normals = 0;
    double refine_uv_max_mismatch = 0.0;
    double refine_max_estimated_sag = 0.0;
    std::uint64_t refine_limited_surfaces = 0;
    std::uint64_t refine_zero_area_facets = 0;
    int refine_max_level = 0;
    // Stop reason and final count above the heuristic threshold.
    std::string refine_stop_reason;
    std::uint64_t refine_remaining_candidates = 0;
    // Per-surface facet counts make a per-surface tessellation ceiling visible.
    std::vector<std::pair<int, std::uint64_t>> surface_facets;
    // Per-surface refinement budget: the area weight the surface carries
    // and the vertices it actually spent. It shows how the vertex budget
    // was shared between the surfaces of the model.
    std::vector<std::array<double, 4>> refine_shares;
    int failed_surface_id = -1;
    int failed_facet_index = -1;
    std::string failed_indices;
    std::string failed_stage;
    ProError failed_code = PRO_TK_NO_ERROR;
    bool staging_file_written = false;
    bool published = false;
    bool success = false;
    std::string error;
    std::string file_error;
    StlFileStats file;
};

namespace stl_surface_detail {

struct SurfaceInputGuard {
    ProSurfaceTessellationInput input = nullptr;
    ~SurfaceInputGuard() {
        if (input)
            ProSurfacetessellationinputFree(input);
    }
};

struct TessellationGuard {
    ProTessellation tessellation = nullptr;
    ~TessellationGuard() {
        if (tessellation)
            ProTessellationFree(tessellation);
    }
};

struct ProArrayGuard {
    ProArray array = nullptr;
    explicit ProArrayGuard(ProArray value) : array(value) {
    }
    ~ProArrayGuard() {
        if (array)
            ProArrayFree(&array);
    }
};

struct WeldKey {
    std::int64_t x = 0, y = 0, z = 0;
    bool operator==(const WeldKey &other) const {
        return x == other.x && y == other.y && z == other.z;
    }
};

struct WeldKeyHash {
    std::size_t operator()(const WeldKey &key) const {
        std::size_t value = static_cast<std::size_t>(key.x) * 73856093u;
        value ^= static_cast<std::size_t>(key.y) * 19349663u;
        value ^= static_cast<std::size_t>(key.z) * 83492791u;
        return value;
    }
};

struct BoundaryEdge {
    int count = 0;
    int first = 0;
    int second = 0;
    std::array<double, 3> normal = {0.0, 0.0, 0.0};
};

struct DeviationSample {
    ProSurface surface = nullptr;
    int surface_id = -1;
    std::array<double, 3> point = {0.0, 0.0, 0.0};
    // Tessellation vertices lie on the native surface by construction, so their
    // measured distance is a self-check of the projection API.
    bool vertex = false;
};

// Collects the refinement budget share of every surface that will be
// visited. The share is proportional to the surface area, because the
// number of vertices a surface needs to reach the target chord height
// grows with its area, not with the number of surfaces in the model.
// Splitting the budget equally instead starves a model that has one large
// face and several small ones: the small faces cannot use their share and
// the large face is cut off before it reaches the target.
struct RefineSurfaceShare {
    int surface_id = -1;
    double area = 0.0;
    // Share of the model this surface represents, used to draw the
    // refinement budget from the pool.
    double weight = 0.0;
    // The absolute number of vertices this surface may draw from the pool.
    std::uint64_t allowance = 0;
    // Vertices already drawn from the pool.
    std::uint64_t drawn = 0;
    // Vertices actually spent.
    std::uint64_t spent = 0;
    bool refined = false;
    // Set when the share has been handed to its surface, so a second visit
    // of the same surface cannot claim the budget twice.
    bool matched = false;
};

struct Context {
    std::ofstream *out = nullptr;
    double chord_height_native = 0.0;
    double angle_control = 0.1;
    StlMeshBudget budget;
    std::uint64_t surface_count = 0;
    std::uint64_t normal_surfaces = 0;
    std::uint64_t normal_flipped_facets = 0;
    std::uint64_t stitched_triangles = 0;
    std::uint64_t inverted_stitch_facets = 0;
    double signed_volume = 0.0;
    double weld_tolerance = 0.001;
    bool deviation_enabled = false;
    std::uint64_t deviation_seen = 0;
    // Projecting a sample point onto a trimmed B-spline surface is expensive
    // (tens of milliseconds), so only a small, deterministic subset of facets
    // is sampled: one facet per 500, four points each.
    std::uint64_t deviation_stride = 500;
    std::size_t deviation_limit = 8000;
    std::vector<DeviationSample> deviation_samples;
    std::vector<std::pair<int, std::uint64_t>> surface_facets;
    bool refine_enabled = false;
    double refine_target = 0.0;
    std::uint64_t refine_min_facets = 0;
    std::uint64_t refine_max_output_facets = 0;
    std::uint64_t refine_vertex_budget = 0;
    int refine_max_rounds = 6;
    // Per-surface refinement shares, collected before any surface is
    // visited so the vertex budget can follow the surface areas.
    std::vector<RefineSurfaceShare> refine_shares;
    std::uint64_t refined_surfaces = 0;
    std::uint64_t refine_input_facets = 0;
    std::uint64_t refine_output_facets = 0;
    std::uint64_t refine_created_vertices = 0;
    std::uint64_t refine_pinned_triangles = 0;
    std::uint64_t refine_rejected_edges = 0;
    std::uint64_t refine_skipped_uv = 0;
    std::uint64_t refine_skipped_uv_query = 0;
    std::uint64_t refine_skipped_uv_mismatch = 0;
    std::uint64_t refine_skipped_normals = 0;
    double refine_uv_max_mismatch = 0.0;
    double refine_max_estimated_sag = 0.0;
    std::uint64_t refine_limited_surfaces = 0;
    int refine_max_level = 0;
    std::uint64_t refine_zero_area_facets = 0;
    // The worst stop reason over the refined surfaces and the triangles that
    // were still above the target when the refinement stopped.
    std::string refine_stop_reason;
    std::uint64_t refine_remaining_candidates = 0;
    std::unordered_map<WeldKey, int, WeldKeyHash> weld;
    std::vector<std::array<double, 3>> welded_points;
    std::vector<std::array<double, 3>> stitch_centers;
    std::unordered_map<std::uint64_t, BoundaryEdge> edges;
    int failed_surface_id = -1;
    int failed_facet_index = -1;
    std::string failed_indices;
    std::string failed_stage;
    ProError failed_code = PRO_TK_NO_ERROR;
    std::string error;
};

inline int weld_vertex(Context &context, const std::array<double, 3> &point) {
    const std::int64_t scale = static_cast<std::int64_t>(1.0 / context.weld_tolerance);
    const WeldKey key{static_cast<std::int64_t>(std::llround(point[0] * scale)),
                      static_cast<std::int64_t>(std::llround(point[1] * scale)),
                      static_cast<std::int64_t>(std::llround(point[2] * scale))};
    const auto found = context.weld.find(key);
    if (found != context.weld.end())
        return found->second;
    // Check the neighbouring cells so a coordinate on a cell boundary does not
    // create a duplicate vertex within the tolerance.
    for (int dx = -1; dx <= 1; ++dx) {
        for (int dy = -1; dy <= 1; ++dy) {
            for (int dz = -1; dz <= 1; ++dz) {
                if (!dx && !dy && !dz)
                    continue;
                const auto neighbour =
                    context.weld.find(WeldKey{key.x + dx, key.y + dy, key.z + dz});
                if (neighbour == context.weld.end())
                    continue;
                const auto &other = context.welded_points[neighbour->second];
                if (std::abs(other[0] - point[0]) <= context.weld_tolerance &&
                    std::abs(other[1] - point[1]) <= context.weld_tolerance &&
                    std::abs(other[2] - point[2]) <= context.weld_tolerance)
                    return neighbour->second;
            }
        }
    }
    const int id = static_cast<int>(context.welded_points.size());
    context.welded_points.push_back(point);
    context.weld.emplace(key, id);
    return id;
}

inline bool weld_collision(const Context &context, const std::array<double, 3> &point) {
    for (const auto &other : context.welded_points) {
        if (std::abs(other[0] - point[0]) <= context.weld_tolerance &&
            std::abs(other[1] - point[1]) <= context.weld_tolerance &&
            std::abs(other[2] - point[2]) <= context.weld_tolerance)
            return true;
    }
    for (const auto &other : context.stitch_centers) {
        if (std::abs(other[0] - point[0]) <= context.weld_tolerance &&
            std::abs(other[1] - point[1]) <= context.weld_tolerance &&
            std::abs(other[2] - point[2]) <= context.weld_tolerance)
            return true;
    }
    return false;
}

inline std::uint64_t edge_key(int first, int second) {
    const std::uint64_t low = static_cast<std::uint64_t>(std::min(first, second));
    const std::uint64_t high = static_cast<std::uint64_t>(std::max(first, second));
    return (low << 32) | high;
}

inline char *write_coordinate(char *out, double value) {
    // At the scale of the 14 m fixture this preserves sub-nanometre
    // differences for the winding check, which rereads the ASCII file.
    const std::to_chars_result result =
        std::to_chars(out, out + 32, value, std::chars_format::general, 15);
    return result.ptr;
}

// Writes one facet to a stream. The template keeps the format testable
// with a string stream while the export writes to a file stream.
template <typename Stream>
inline bool write_facet(Stream &out, const std::array<double, 3> &normal,
                        const std::array<double, 3> &a, const std::array<double, 3> &b,
                        const std::array<double, 3> &c) {
    // One buffer per facet keeps the formatting out of the stream, so the
    // file is written in large blocks instead of many tiny ones.
    char buffer[512];
    char *cursor = buffer;
    std::memcpy(cursor, "facet normal ", 13);
    cursor += 13;
    cursor = write_coordinate(cursor, normal[0]);
    *cursor++ = ' ';
    cursor = write_coordinate(cursor, normal[1]);
    *cursor++ = ' ';
    cursor = write_coordinate(cursor, normal[2]);
    std::memcpy(cursor, "\n outer loop\n", 13);
    cursor += 13;
    for (const std::array<double, 3> *point : {&a, &b, &c}) {
        std::memcpy(cursor, "  vertex ", 9);
        cursor += 9;
        cursor = write_coordinate(cursor, (*point)[0]);
        *cursor++ = ' ';
        cursor = write_coordinate(cursor, (*point)[1]);
        *cursor++ = ' ';
        cursor = write_coordinate(cursor, (*point)[2]);
        *cursor++ = '\n';
    }
    std::memcpy(cursor, " endloop\nendfacet\n", 18);
    cursor += 18;
    out.write(buffer, static_cast<std::streamsize>(cursor - buffer));
    return static_cast<bool>(out);
}

inline ProError fail(Context &context, int surface_id, const char *stage,
                     const std::string &message, ProError code) {
    context.failed_surface_id = surface_id;
    context.failed_stage = stage;
    context.failed_code = code;
    context.error = std::string(stage) + ": " + message;
    return code != PRO_TK_NO_ERROR ? code : PRO_TK_GENERAL_ERROR;
}

inline std::array<double, 3> safe_normal(const StlPoint &a, const StlPoint &b, const StlPoint &c) {
    const double u[3] = {b[0] - a[0], b[1] - a[1], b[2] - a[2]};
    const double v[3] = {c[0] - a[0], c[1] - a[1], c[2] - a[2]};
    const std::array<double, 3> cross = {u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2],
                                         u[0] * v[1] - u[1] * v[0]};
    const double length =
        std::sqrt(cross[0] * cross[0] + cross[1] * cross[1] + cross[2] * cross[2]);
    if (!std::isfinite(length) || length <= 0.0)
        return {0.0, 0.0, 0.0};
    return {cross[0] / length, cross[1] / length, cross[2] / length};
}

// --- Parameter-space refinement of a capped surface tessellation -------------
//
// ProSurfaceTessellationGet stops refining very large surfaces around 204k
// facets, so the requested chord height is not reached there. The tessellation
// carries the surface UV of every vertex (PRO_SRFTESS_NO_PROJECTION), which
// lets this path split triangles in parameter space and evaluate the exact
// surface point of each new vertex. Only interior edges are split: the trim
// boundary keeps the SDK vertices, so neighbouring surfaces still meet as
// before and the existing weld/stitch pass is unchanged.

struct RefineStats {
    std::uint64_t input_facets = 0;
    std::uint64_t output_facets = 0;
    std::uint64_t created_vertices = 0;
    std::uint64_t pinned_triangles = 0;
    std::uint64_t rejected_edges = 0;
    std::uint64_t zero_area_facets = 0;
    double max_estimated_sag = 0.0;
    int levels = 0;
    bool limited = false;
    // Why the refinement stopped. A surface that stops with triangles far
    // above the target has to say so, otherwise a stopped refinement looks
    // like a finished one.
    enum class Stop {
        converged,
        budget,
        facet_cap,
        rounds,
        fineness,
        blocked,
    } stop = Stop::converged;
    // Triangles still above the target when the refinement stopped.
    std::uint64_t remaining_candidates = 0;
};

using SurfaceUv = std::array<double, 2>;

// Diagnostic hooks: the worker installs a log sink only when MECHDOG_STL_TRACE
// is set, so the offline tests stay silent and the live run can time each phase.
inline void (*trace_hook)(const char *) = nullptr;
inline std::uint64_t evaluation_count = 0;

inline void trace(const std::string &text) {
    if (trace_hook)
        trace_hook(text.c_str());
}

inline long long elapsed_ms(std::chrono::steady_clock::time_point start) {
    return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() -
                                                                 start)
        .count();
}

inline bool evaluate_surface_uv(ProSurface surface, const SurfaceUv &uv, StlPoint &xyz,
                                StlPoint *normal_out = nullptr) {
    ++evaluation_count;
    ProUvParam parameter = {uv[0], uv[1]};
    ProVector point = {0.0, 0.0, 0.0};
    ProVector deriv1[2] = {};
    ProVector deriv2[3] = {};
    ProVector normal = {0.0, 0.0, 0.0};
    if (ProSurfaceXyzdataEval(surface, parameter, point, deriv1, deriv2, normal) != PRO_TK_NO_ERROR)
        return false;
    for (int axis = 0; axis < 3; ++axis) {
        if (!std::isfinite(point[axis]))
            return false;
        xyz[axis] = point[axis];
        if (normal_out)
            (*normal_out)[axis] = std::isfinite(normal[axis]) ? normal[axis] : 0.0;
    }
    return true;
}

// Angle between two vertex normals, in radians; zero when either is missing.
inline double normal_angle(const StlPoint &a, const StlPoint &b) {
    const double length_a = std::sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2]);
    const double length_b = std::sqrt(b[0] * b[0] + b[1] * b[1] + b[2] * b[2]);
    if (!(length_a > 0.0) || !(length_b > 0.0))
        return 0.0;
    double cosine = (a[0] * b[0] + a[1] * b[1] + a[2] * b[2]) / (length_a * length_b);
    cosine = std::max(-1.0, std::min(1.0, cosine));
    return std::acos(cosine);
}

inline double point_distance(const StlPoint &a, const StlPoint &b) {
    const double dx = a[0] - b[0], dy = a[1] - b[1], dz = a[2] - b[2];
    return std::sqrt(dx * dx + dy * dy + dz * dz);
}

inline double triangle_area(const StlPoint &a, const StlPoint &b, const StlPoint &c) {
    const double u[3] = {b[0] - a[0], b[1] - a[1], b[2] - a[2]};
    const double v[3] = {c[0] - a[0], c[1] - a[1], c[2] - a[2]};
    const double cross[3] = {u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2],
                             u[0] * v[1] - u[1] * v[0]};
    return 0.5 * std::sqrt(cross[0] * cross[0] + cross[1] * cross[1] + cross[2] * cross[2]);
}

inline bool surface_uv_roundtrip_ok(ProSurface surface, const std::vector<StlPoint> &points,
                                    const std::vector<SurfaceUv> &uvs, double tolerance,
                                    double &worst) {
    worst = 0.0;
    if (points.size() != uvs.size() || points.empty())
        return false;
    const std::size_t step = std::max<std::size_t>(1, points.size() / 32);
    int checked = 0, failed = 0;
    for (std::size_t index = 0; index < points.size() && checked < 32; index += step) {
        StlPoint evaluated = {0.0, 0.0, 0.0};
        ++checked;
        if (!evaluate_surface_uv(surface, uvs[index], evaluated)) {
            ++failed;
            continue;
        }
        const double distance = point_distance(evaluated, points[index]);
        worst = std::max(worst, distance);
        if (distance > tolerance)
            ++failed;
    }
    // A parameterisation that does not round-trip would put refined vertices
    // somewhere else on the surface, so it is rejected instead of guessed.
    return checked > 0 && failed * 10 <= checked;
}

// The share of its allowance a surface takes before it has to ask the pool
// for more. The first slice has to cover the first refinement round, so it
// scales with the number of facets the surface brought in; the rest of the
// allowance stays available for the rounds in which the surface still has
// triangles above the target.
inline std::uint64_t first_refine_slice(std::uint64_t input_facets) {
    const std::uint64_t slice = input_facets / 2 + 1024;
    return slice;
}

// Draws the vertex budget for one surface from the pool. The surface may
// draw up to its own allowance, and the pool only holds what the surfaces
// visited earlier did not use, so a small surface that finishes early leaves
// its remainder for the surfaces visited after it.
//
// The surface takes a first slice of its allowance and keeps the rest for
// the rounds in which it still has triangles above the target. Taking the
// whole allowance up front would leave nothing to draw later, which is how
// a surface used to stop early while a third of the model budget sat unused.
inline std::uint64_t claim_refine_budget(RefineSurfaceShare &share, std::uint64_t &pool,
                                         std::uint64_t limit) {
    if (pool == 0)
        return 0;
    const std::uint64_t left = share.allowance > share.drawn ? share.allowance - share.drawn : 0;
    if (left == 0)
        return 0;
    const std::uint64_t capped = limit > 0 && limit < left ? limit : left;
    const std::uint64_t claim = capped < pool ? capped : pool;
    pool -= claim;
    share.drawn += claim;
    return claim;
}

// Draws an additional amount of vertices from the shared pool. The surface
// may draw up to the absolute amount its area share of the model budget
// allows, so a small surface cannot take the pool away from a large one
// that is still waiting for its turn.
inline std::uint64_t draw_refine_budget(std::uint64_t &pool, std::uint64_t requested,
                                        std::uint64_t *drawn = nullptr) {
    if (pool == 0 || requested == 0)
        return 0;
    const std::uint64_t granted = requested < pool ? requested : pool;
    pool -= granted;
    if (drawn != nullptr)
        *drawn += granted;
    return granted;
}

// Names why a refinement stopped, so the receipt can tell a surface that
// reached the target from one that ran out of budget or hit a cap.
inline std::string describe_refine_stop(const RefineStats &stats) {
    switch (stats.stop) {
    case RefineStats::Stop::converged:
        return "converged";
    case RefineStats::Stop::budget:
        return "budget";
    case RefineStats::Stop::facet_cap:
        return "facet_cap";
    case RefineStats::Stop::rounds:
        return "rounds";
    case RefineStats::Stop::fineness:
        return "fineness";
    case RefineStats::Stop::blocked:
        return "blocked";
    }
    return "";
}

// Splitting is adaptive red-green refinement: a triangle over the target chord
// height splits every interior edge it has, and neighbours follow so no
// T-junction is left behind. Both adjacent triangles split a shared edge into
// the same two halves, keeping the surface mesh conforming.
//
// The surface draws its vertices from the shared pool round by round instead
// of reserving a fixed share up front. A fixed share stopped a surface that
// still had triangles far above the target while a third of the model budget
// sat unused, because the surface could not draw more once it had taken its
// share, and the surfaces visited later could not use what it had left.
// Drawing per round keeps the budget with the surface that still needs it,
// and returns whatever a surface does not spend.
inline void refine_surface_mesh(ProSurface surface, std::vector<StlPoint> &points,
                                std::vector<StlPoint> &vertex_normals, std::vector<SurfaceUv> &uvs,
                                std::vector<StlTriangle> &faces, double target,
                                std::uint64_t max_output_facets, std::uint64_t &vertex_budget,
                                int max_rounds, RefineStats &stats, std::uint64_t *pool = nullptr,
                                std::uint64_t share_allowance = 0,
                                std::uint64_t *share_drawn = nullptr, double area_weight = 0.0,
                                double min_edge_length = 0.0) {
    stats.input_facets = static_cast<std::uint64_t>(faces.size());
    // The welded mesh keeps two vertices apart only when they are farther
    // apart than the weld tolerance. A split that lands a new vertex on top
    // of an existing one is therefore not a refinement: the weld joins the
    // two and the mesh stops being the mesh that was written. The grid
    // finds such a vertex in constant time, and it grows with the mesh.
    const double cell_size = min_edge_length > 0.0 ? min_edge_length : 0.008;
    const auto cell_key = [](std::int64_t x, std::int64_t y, std::int64_t z) {
        return (static_cast<std::uint64_t>(x) * 0x9e3779b97f4a7c15ull) ^
               (static_cast<std::uint64_t>(y) * 0xc2b2ae3d27d4eb4full) ^
               (static_cast<std::uint64_t>(z) * 0x165667b19e3779f9ull);
    };
    const auto cell_of = [&cell_size](const StlPoint &point) {
        return std::make_tuple(static_cast<std::int64_t>(std::floor(point[0] / cell_size)),
                               static_cast<std::int64_t>(std::floor(point[1] / cell_size)),
                               static_cast<std::int64_t>(std::floor(point[2] / cell_size)));
    };
    std::unordered_map<std::uint64_t, std::vector<int>> occupancy;
    for (std::size_t index = 0; index < points.size(); ++index) {
        const auto [cx, cy, cz] = cell_of(points[index]);
        occupancy[cell_key(cx, cy, cz)].push_back(static_cast<int>(index));
    }
    const auto too_close = [&points, &occupancy, &cell_key, &cell_of,
                            min_edge_length](const StlPoint &point) {
        if (!(min_edge_length > 0.0))
            return false;
        const auto [cx, cy, cz] = cell_of(point);
        for (int dx = -1; dx <= 1; ++dx)
            for (int dy = -1; dy <= 1; ++dy)
                for (int dz = -1; dz <= 1; ++dz) {
                    const auto found = occupancy.find(cell_key(cx + dx, cy + dy, cz + dz));
                    if (found == occupancy.end())
                        continue;
                    for (int index : found->second)
                        if (point_distance(point, points[index]) < min_edge_length)
                            return true;
                }
        return false;
    };
    // Use the normal change to rank candidates and their shortest edge to
    // screen out splits near the stitching resolution.
    const auto measure = [&points, &vertex_normals](const StlTriangle &face) {
        const double longest = std::max({point_distance(points[face[0]], points[face[1]]),
                                         point_distance(points[face[1]], points[face[2]]),
                                         point_distance(points[face[2]], points[face[0]])});
        const double shortest = std::min({point_distance(points[face[0]], points[face[1]]),
                                          point_distance(points[face[1]], points[face[2]]),
                                          point_distance(points[face[2]], points[face[0]])});
        const double turn =
            std::max({normal_angle(vertex_normals[face[0]], vertex_normals[face[1]]),
                      normal_angle(vertex_normals[face[1]], vertex_normals[face[2]]),
                      normal_angle(vertex_normals[face[2]], vertex_normals[face[0]])});
        return std::make_tuple(longest, shortest, turn);
    };
    // The number of vertices this surface has created. It keeps the surface
    // inside its own share of the model budget.
    std::uint64_t used = 0;
    stats.stop = RefineStats::Stop::rounds;
    for (int round = 0; round < max_rounds; ++round) {
        const auto round_start = std::chrono::steady_clock::now();
        if (vertex_budget == 0) {
            // The surface used its share but still has triangles above the
            // target. It draws from the shared pool instead of stopping, so
            // a surface that needs more is not cut off by a share it took
            // earlier. It stays inside its own allowance, so a small
            // surface cannot take the pool away from a large one that is
            // still waiting for its turn.
            if (pool != nullptr && *pool > 0) {
                // The surface may use the rest of its own share, and it may
                // also take what the pool holds beyond that when the other
                // surfaces do not need it. A surface that still has
                // triangles above the target is the one that decides
                // whether the model reaches the target chord height.
                // The surface may use the rest of its own share. It may
                // also take what the pool holds beyond that share when the
                // other surfaces do not need it, but not more than the pool
                // holds: a small surface must not take the budget away from
                // a large one that is still waiting for its turn.
                const std::uint64_t room = share_allowance > used ? share_allowance - used : 0;
                std::uint64_t limit = room;
                if (area_weight > 0.0) {
                    const auto share_of_pool =
                        static_cast<std::uint64_t>(static_cast<double>(*pool) * area_weight);
                    if (limit < share_of_pool)
                        limit = share_of_pool;
                }
                const std::uint64_t requested = limit < *pool ? limit : *pool;
                const std::uint64_t granted = draw_refine_budget(*pool, requested, share_drawn);
                if (granted == 0) {
                    stats.limited = true;
                    stats.stop = RefineStats::Stop::budget;
                    break;
                }
                vertex_budget += granted;
            } else {
                stats.limited = true;
                stats.stop = RefineStats::Stop::budget;
                break;
            }
        }
        std::unordered_map<std::uint64_t, int> uses;
        uses.reserve(faces.size() * 3);
        for (const StlTriangle &face : faces)
            for (int pair = 0; pair < 3; ++pair)
                ++uses[edge_key(face[pair], face[(pair + 1) % 3])];
        // The chord error is estimated from how far the vertex normals turn
        // across a triangle (sag ~ L * turn / 8). This needs no surface
        // evaluation at all: a Creo surface point costs about 0.3 ms here,
        // which rules out scanning 200k triangles per round.
        std::vector<std::pair<double, int>> order;
        order.reserve(faces.size());
        bool below_resolution = false;
        for (std::size_t index = 0; index < faces.size(); ++index) {
            const StlTriangle &face = faces[index];
            const auto [longest, shortest, turn] = measure(face);
            // Estimated chord error: sag ~ L * turn / 8 for a triangle whose
            // vertex normals turn by `turn` across it.
            const double sag = 0.125 * longest * turn;
            if (!(sag > target))
                continue;
            if (min_edge_length > 0.0 && shortest < min_edge_length) {
                // The triangle is above the target but too small to split.
                // The welded mesh cannot keep two vertices closer than its
                // own tolerance, so a split here would put the new vertex on
                // top of its neighbours, the weld would join them and the
                // mesh would stop being a manifold. The floor belongs on the
                // shortest edge: that is the edge the split halves, so it is
                // the one that decides how close the new vertex lands to
                // the two it joins.
                below_resolution = true;
                continue;
            }
            order.push_back({sag, static_cast<int>(index)});
        }
        if (order.empty()) {
            stats.stop =
                below_resolution ? RefineStats::Stop::fineness : RefineStats::Stop::converged;
            break;
        }
        std::sort(order.begin(), order.end(),
                  [](const std::pair<double, int> &left, const std::pair<double, int> &right) {
                      return left.first > right.first;
                  });
        std::unordered_map<std::uint64_t, int> splits;
        std::uint64_t planned = 0;
        for (const auto &candidate : order) {
            const StlTriangle &face = faces[static_cast<std::size_t>(candidate.second)];
            bool interior = false;
            std::uint64_t needed = 0;
            for (int pair = 0; pair < 3; ++pair) {
                const std::uint64_t key = edge_key(face[pair], face[(pair + 1) % 3]);
                if (uses[key] != 2)
                    continue;
                interior = true;
                if (splits.find(key) == splits.end())
                    ++needed;
            }
            if (!interior) {
                // Nothing can be split without opening the trim boundary.
                ++stats.pinned_triangles;
                continue;
            }
            if (needed > vertex_budget - planned) {
                // The round needs more vertices than this surface holds. It
                // draws the shortfall from the shared pool, so a surface
                // that still has triangles above the target is not stopped
                // by a share it took earlier and did not need.
                if (pool != nullptr) {
                    // The round needs more vertices than this surface holds.
                    // It draws the shortfall from the shared pool, so a
                    // surface that still has triangles above the target is
                    // not stopped by a share it took earlier and did not
                    // need. It may use what is left of its own share and
                    // what the pool holds beyond it, because the surface
                    // that still has triangles above the target decides
                    // whether the model reaches the target chord height.
                    const std::uint64_t shortfall = needed - (vertex_budget - planned);
                    const std::uint64_t granted = draw_refine_budget(*pool, shortfall, share_drawn);
                    vertex_budget += granted;
                    if (granted < shortfall) {
                        stats.limited = true;
                        stats.stop = RefineStats::Stop::budget;
                        break;
                    }
                } else {
                    stats.limited = true;
                    stats.stop = RefineStats::Stop::budget;
                    break;
                }
            }
            for (int pair = 0; pair < 3; ++pair) {
                const std::uint64_t key = edge_key(face[pair], face[(pair + 1) % 3]);
                if (uses[key] == 2)
                    splits.emplace(key, -1);
            }
            planned += needed;
        }
        if (splits.empty()) {
            if (stats.stop != RefineStats::Stop::budget)
                stats.stop = RefineStats::Stop::blocked;
            break;
        }
        for (auto &entry : splits) {
            const int first = static_cast<int>(entry.first >> 32);
            const int second = static_cast<int>(entry.first & 0xffffffffu);
            const SurfaceUv midpoint = {(uvs[first][0] + uvs[second][0]) / 2.0,
                                        (uvs[first][1] + uvs[second][1]) / 2.0};
            const double length = point_distance(points[first], points[second]);
            StlPoint evaluated = {0.0, 0.0, 0.0};
            StlPoint evaluated_normal = {0.0, 0.0, 0.0};
            if (!evaluate_surface_uv(surface, midpoint, evaluated, &evaluated_normal) ||
                point_distance(evaluated, points[first]) > length * 0.75 + target ||
                point_distance(evaluated, points[second]) > length * 0.75 + target ||
                too_close(evaluated)) {
                // The edge keeps its whole length, and so does the edge of
                // the triangle on the other side of it: neither triangle is
                // split, so the mesh stays conforming.
                ++stats.rejected_edges;
                continue;
            }
            entry.second = static_cast<int>(points.size());
            points.push_back(evaluated);
            vertex_normals.push_back(evaluated_normal);
            uvs.push_back(midpoint);
            {
                const auto [cx, cy, cz] = cell_of(evaluated);
                occupancy[cell_key(cx, cy, cz)].push_back(static_cast<int>(points.size() - 1));
            }
            if (vertex_budget > 0)
                --vertex_budget;
            ++used;
            ++stats.created_vertices;
        }
        std::vector<StlTriangle> next;
        next.reserve(faces.size() + splits.size());
        std::uint64_t round_zero_area = 0;
        const auto split_of = [&splits](int first, int second) {
            const auto found = splits.find(edge_key(first, second));
            return found == splits.end() ? -1 : found->second;
        };
        for (const StlTriangle &face : faces) {
            const int first = face[0];
            const int second = face[1];
            const int third = face[2];
            const int m0 = split_of(first, second);
            const int m1 = split_of(second, third);
            const int m2 = split_of(third, first);
            const int count = (m0 >= 0 ? 1 : 0) + (m1 >= 0 ? 1 : 0) + (m2 >= 0 ? 1 : 0);
            const auto emit = [&points, &next, &round_zero_area](int a, int b, int c) {
                if (triangle_area(points[a], points[b], points[c]) <= 0.0)
                    ++round_zero_area;
                next.push_back({a, b, c});
            };
            if (count == 3) {
                emit(first, m0, m2);
                emit(m0, second, m1);
                emit(m2, m1, third);
                emit(m0, m1, m2);
            } else if (count == 2 && m0 >= 0 && m1 >= 0) {
                emit(first, m0, m1);
                emit(m0, second, m1);
                emit(first, m1, third);
            } else if (count == 2 && m1 >= 0 && m2 >= 0) {
                emit(first, second, m1);
                emit(first, m1, m2);
                emit(m2, m1, third);
            } else if (count == 2 && m0 >= 0 && m2 >= 0) {
                emit(first, m0, m2);
                emit(m0, second, m2);
                emit(second, third, m2);
            } else if (count == 1 && m0 >= 0) {
                emit(first, m0, third);
                emit(m0, second, third);
            } else if (count == 1 && m1 >= 0) {
                emit(first, second, m1);
                emit(first, m1, third);
            } else if (count == 1 && m2 >= 0) {
                emit(first, second, m2);
                emit(second, third, m2);
            } else {
                emit(first, second, third);
            }
        }
        trace("refine_round=" + std::to_string(round + 1) + " facets=" +
              std::to_string(faces.size()) + " candidates=" + std::to_string(order.size()) +
              " splits=" + std::to_string(splits.size()) + " next=" + std::to_string(next.size()) +
              " created=" + std::to_string(stats.created_vertices) + " evals=" +
              std::to_string(evaluation_count) + " ms=" + std::to_string(elapsed_ms(round_start)));
        if (next.size() <= faces.size()) {
            if (stats.stop != RefineStats::Stop::budget)
                stats.stop = RefineStats::Stop::blocked;
            break;
        }
        if (next.size() > max_output_facets) {
            stats.limited = true;
            stats.stop = RefineStats::Stop::facet_cap;
            break;
        }
        faces.swap(next);
        stats.zero_area_facets += round_zero_area;
        ++stats.levels;
    }
    stats.output_facets = static_cast<std::uint64_t>(faces.size());
    for (const StlTriangle &face : faces) {
        const auto [longest, shortest, turn] = measure(face);
        const double sag = 0.125 * longest * turn;
        stats.max_estimated_sag = std::max(stats.max_estimated_sag, sag);
        if (sag > target)
            ++stats.remaining_candidates;
    }
    if (stats.remaining_candidates == 0)
        stats.stop = RefineStats::Stop::converged;
}

#include "stl_export_io.h"
