// Shared raster preview step (DEV-047 T07 / BUG-066).
//
// The automatic job preview and every explicit JPEG export must take the same
// screenshot of the same target window: bind the model to a window, prove that
// window belongs to that model, make it current, apply the fixed view matrix,
// refit/refresh/repaint in one order and then call ProRasterFileWrite. Keeping
// the sequence here is what stops the two paths from drifting apart again.
//
// Nothing in this header throws or aborts a job. Each Toolkit call is recorded
// with its raw return code so a failed capture can be reported beside a model
// save that did succeed (preview failure is not a modeling failure).
#pragma once
#include "geometry_diagnostics.h"
#include "assembly_units.h"
#include "solid_bounds.h"
#include "third_party/json.hpp"
#include <ProMdl.h>
#include <ProFeature.h>
#include <ProFeatType.h>
#include <ProSolid.h>
#include <ProLayer.h>
#include <ProModelitem.h>
#include <ProToolkit.h>
#include <ProUtil.h>
#include <ProView.h>
#include <ProWindows.h>
#include <Windows.h>
#include <wincodec.h>
#pragma comment(lib, "windowscodecs.lib")
#pragma comment(lib, "ole32.lib")
#include <cmath>
#include <cstring>
#include <filesystem>
#include <string>
#include <system_error>
#include <vector>

// Canonical 3/4 view used by every preview and export. Each row is unit length
// and the rows are orthogonal, which the SDK view-matrix setter requires.
// Mutable only because the SDK signature takes a non-const ProMatrix.
static ProMatrix preview_isometric_view = {
    {0.7071067811865476, -0.4082482904638631, 0.5773502691896258, 0},
    {0.7071067811865476, 0.4082482904638631, -0.5773502691896258, 0},
    {0, 0.8164965809277260, 0.5773502691896258, 0},
    {0, 0, 0, 1}};

// One session display option behind the datum display (planes, axes, points,
// coordinate systems). The previous value is read first so it can be put back
// exactly as it was; an option whose previous value cannot be read is never
// hidden, because it could not be restored afterwards.
struct PreviewDatumOptionOutcome {
    std::wstring name;
    int get_code = 0;
    int hide_code = 0;
    int restore_code = 0;
    std::wstring previous_value;
    bool previous_known = false;
    bool hidden = false;
    bool restored = false;
};

struct PreviewStepOutcome {
    std::wstring path;
    bool skipped_no_geometry = false;
    nlohmann::json empty_geometry_basis = nullptr;
    int window = -1;
    int display_code = 0;
    int window_get_code = 0;
    int window_model_code = 0;
    int current_set_code = 0;
    int current_get_code = 0;
    int activate_code = 0;
    int view_matrix_set_code = 0;
    int view_matrix_get_code = 0;
    int refit_code = 0;
    int pan_zoom_code = 0;
    nlohmann::json focus_box = nullptr;
    double padding = 0.08;
    bool focus_applied = false;
    bool view_restored = false;
    double effective_zoom = 1.0;
    bool has_tight_used_span = false;
    double tight_used_virtual_w = 0.0;
    double tight_used_virtual_h = 0.0;
    bool aspect_crop_applied = false;
    bool has_viewport_model_bbox = false;
    double viewport_model_bbox_min[3] = {0.0, 0.0, 0.0};
    double viewport_model_bbox_max[3] = {0.0, 0.0, 0.0};
    std::string viewport_bbox_basis;
    bool viewport_bbox_excludes_hidden_curves = false;
    std::string fit_scope = "solids";
    int hidden_curve_feature_count = 0;
    int hidden_curve_geomitem_count = 0;
    int hidden_curve_import_feature_count = 0;
    int refresh_code = 0;
    int repaint_code = 0;
    int raster_code = 0;
    bool window_matches_model = false;
    bool current_window_matches = false;
    bool view_matrix_matches = false;
    long long file_bytes = -1;
    // Filesystem confirmation of the raster output, recorded separately from
    // the raster code: a zero return only says Creo accepted the request, and a
    // failed confirmation must show its own real error instead of a single
    // borrowed "not found" code (BUG-088).
    bool file_check_absolute = false;
    bool file_check_parent_exists = false;
    bool file_check_exists = false;
    bool file_check_regular = false;
    long long file_check_size = -1;
    int file_check_code = 0;
    std::string file_check_category;
    std::string file_check_message;
    std::string failed_step;
    int failed_code = 0;
    // FEAT-008/BUG-088 (H): datum-occlusion diagnostics in a separate block.
    // These fields never rewrite the capture status or the raw codes above;
    // the empty-model skip states of P11 stay a separate concern.
    std::string datum_model_type = "unknown";
    int datum_type_query_code = 0;
    bool datum_applicable = false;
    bool datum_attempted = false;
    std::string datum_hide_status = "not_attempted";
    std::string datum_restore_status = "not_attempted";
    std::vector<PreviewDatumOptionOutcome> datum_options;
    std::string display_style_requested = "default";
    int display_style_get_code = 0;
    int display_style_set_code = 0;
    int display_style_restore_code = 0;
    bool display_style_applied = false;
    bool display_style_restored = false;
};

// A zero solid volume is not an empty preview: sketches and surfaces are
// visible too. Only an inspected part or assembly with no active feature beyond datum
// planes/axes/points and coordinate systems is safe to skip. Query failures
// leave the answer unknown and preserve the original capture path.
struct PreviewGeometryProbe {
    bool renderable = false;
    bool unknown = false;
    int non_datum_feature_count = 0;
};

static ProError preview_geometry_feature(ProFeature *feature, ProError status, ProAppData data) {
    auto *probe = static_cast<PreviewGeometryProbe *>(data);
    if (status != PRO_TK_NO_ERROR) {
        probe->unknown = true;
        return PRO_TK_NO_ERROR;
    }
    ProFeattype type;
    ProFeatStatus state;
    if (ProFeatureTypeGet(feature, &type) != PRO_TK_NO_ERROR ||
        ProFeatureStatusGet(feature, &state) != PRO_TK_NO_ERROR) {
        probe->unknown = true;
        return PRO_TK_NO_ERROR;
    }
    if (state != PRO_FEAT_ACTIVE) {
        if (state != PRO_FEAT_SUPPRESSED)
            probe->unknown = true;
        return PRO_TK_NO_ERROR;
    }
    if (type != PRO_FEAT_CSYS && type != PRO_FEAT_DATUM && type != PRO_FEAT_DATUM_AXIS &&
        type != PRO_FEAT_DATUM_POINT) {
        probe->renderable = true;
        probe->non_datum_feature_count++;
    }
    return PRO_TK_NO_ERROR;
}

static bool preview_has_no_geometry(ProMdl model, nlohmann::json &basis) {
    ProMdlType kind;
    if (ProMdlTypeGet(model, &kind) != PRO_TK_NO_ERROR ||
        (kind != PRO_MDL_PART && kind != PRO_MDL_ASSEMBLY))
        return false;
    PreviewGeometryProbe probe;
    ProError code = ProSolidFeatVisit((ProSolid)model, preview_geometry_feature, nullptr, &probe);
    const bool visit_complete = code == PRO_TK_NO_ERROR || code == PRO_TK_E_NOT_FOUND;
    basis = {{"feature_visit_code", code},
             {"non_datum_feature_count", (probe.unknown || !visit_complete)
                                             ? nlohmann::json(nullptr)
                                             : nlohmann::json(probe.non_datum_feature_count)}};
    // The SDK also returns NOT_FOUND when a solid has no features at all.
    return geometry_diagnostics::preview_skip(kind == PRO_MDL_PART, kind == PRO_MDL_ASSEMBLY,
                                              probe.renderable, visit_complete && !probe.unknown);
}

static std::string preview_utf8(const std::wstring &value) {
    int size = WideCharToMultiByte(CP_UTF8, 0, value.data(), (int)value.size(), nullptr, 0, nullptr,
                                   nullptr);
    std::string result(size, '\0');
    WideCharToMultiByte(CP_UTF8, 0, value.data(), (int)value.size(), result.data(), size, nullptr,
                        nullptr);
    return result;
}

// Return codes are recorded, never thrown: the caller decides whether a failed
// capture is fatal (explicit export) or only diagnostic (automatic preview).
static void preview_record(PreviewStepOutcome &outcome, const char *step, int code) {
    if (code != PRO_TK_NO_ERROR && outcome.failed_step.empty()) {
        outcome.failed_step = step;
        outcome.failed_code = code;
    }
}

// Windows/localized system messages can be long; the diagnostic keeps its
// first characters so the response budget is not spent on one string.
static std::string preview_truncate(const std::string &value, size_t limit = 160) {
    if (value.size() <= limit)
        return value;
    return value.substr(0, limit);
}

// "Nothing at that path" is a specific filesystem outcome, not every failure.
// Comparison covers both the generic and the Windows system category because
// std::filesystem reports ENOENT either way depending on the call.
static bool preview_is_missing(const std::error_code &error) {
    if (!error)
        return true;
    return error == std::errc::no_such_file_or_directory || error.value() == ERROR_FILE_NOT_FOUND ||
           error.value() == ERROR_PATH_NOT_FOUND;
}

static bool preview_rotation_matches(const ProMatrix actual, const ProMatrix expected) {
    for (int row = 0; row < 3; row++) {
        const double length = std::hypot(actual[row][0], actual[row][1], actual[row][2]);
        if (!std::isfinite(length) || length <= 0.0)
            return false;
        for (int column = 0; column < 3; column++)
            if (std::fabs(actual[row][column] / length - expected[row][column]) > 1e-3)
                return false;
    }
    return true;
}

// FEAT-008/BUG-088 (H): temporary datum-display hide/restore around an
// assembly capture. Assemblies drown their preview in displayed datums, so
// the session display options behind planes, axes, points and coordinate
// systems are read first, set to "no" for the duration of the capture and put
// back exactly as they were. ProConfigoptSet only changes the session value:
// the user's config.pro is never written. The guard restores on every exit
// path of the capture, failed steps included (its destructor is the safety
// net), and the per-option codes land in the separate `datum_display` block -
// preview.status and the raw capture codes are never rewritten by it.
static wchar_t preview_datum_option_names[][PRO_NAME_SIZE] = {
    L"DATUM_DISPLAY",      L"AXIS_DISPLAY",       L"DATUM_POINT_DISPLAY", L"DISPLAY_COORDINATE_SYS",
    L"DISPLAY_PLANES",     L"DISPLAY_PLANE_TAGS", L"DISPLAY_AXES",        L"DISPLAY_AXIS_TAGS",
    L"DISPLAY_POINTS",     L"DISPLAY_POINT_TAGS", L"DISPLAY_COORD_SYS",   L"DISPLAY_COORD_SYS_TAGS",
    L"SPIN_CENTER_DISPLAY"};

struct PreviewDatumDisplayGuard {
    PreviewStepOutcome &outcome;
    bool armed = false;
    std::vector<ProModelitem> hidden_axes;
    std::vector<ProModelitem> hidden_curve_features;
    std::vector<ProModelitem> hidden_curve_items;
    int hidden_import_curve_features = 0;

    explicit PreviewDatumDisplayGuard(PreviewStepOutcome &target) : outcome(target) {
    }
    ~PreviewDatumDisplayGuard() {
        restore();
    }

    static ProError hide_axis_geomitem_cb(ProGeomitem *item, ProError status, ProAppData appdata) {
        if (status || !item)
            return PRO_TK_NO_ERROR;
        auto *self = static_cast<PreviewDatumDisplayGuard *>(appdata);
        ProModelitem mi{};
        if (ProModelitemInit((ProMdl)item->owner, item->id, item->type, &mi) == PRO_TK_NO_ERROR) {
            ProBoolean is_hidden = PRO_B_FALSE;
            if (ProModelitemIsHidden(&mi, &is_hidden) == PRO_TK_NO_ERROR &&
                is_hidden == PRO_B_FALSE && ProModelitemHide(&mi) == PRO_TK_NO_ERROR)
                self->hidden_axes.push_back(mi);
        }
        return PRO_TK_NO_ERROR;
    }

    static ProError hide_curve_geomitem_cb(ProGeomitem *item, ProError status, ProAppData appdata) {
        if (status || !item)
            return PRO_TK_NO_ERROR;
        auto *self = static_cast<PreviewDatumDisplayGuard *>(appdata);
        ProModelitem mi{};
        if (ProModelitemInit((ProMdl)item->owner, item->id, item->type, &mi) == PRO_TK_NO_ERROR) {
            ProBoolean is_hidden = PRO_B_FALSE;
            if (ProModelitemIsHidden(&mi, &is_hidden) == PRO_TK_NO_ERROR &&
                is_hidden == PRO_B_FALSE && ProModelitemHide(&mi) == PRO_TK_NO_ERROR)
                self->hidden_curve_items.push_back(mi);
        }
        return PRO_TK_NO_ERROR;
    }

    static ProError count_geomitem_cb(ProGeomitem *item, ProError status, ProAppData appdata) {
        if (status == PRO_TK_NO_ERROR && item && appdata)
            ++(*static_cast<int *>(appdata));
        return PRO_TK_NO_ERROR;
    }

    static ProError hide_axis_feature_cb(ProFeature *feat, ProError status, ProAppData appdata) {
        if (status || !feat)
            return PRO_TK_NO_ERROR;
        auto *self = static_cast<PreviewDatumDisplayGuard *>(appdata);
        ProFeattype ftype = PRO_FEAT_FIRST_FEAT;
        if (ProFeatureTypeGet(feat, &ftype) == PRO_TK_NO_ERROR && ftype == PRO_FEAT_COMPONENT) {
            ProMdl comp_mdl = nullptr;
            if (ProAsmcompMdlGet(feat, &comp_mdl) == PRO_TK_NO_ERROR && comp_mdl) {
                ProMdlType ctype = PRO_MDL_UNUSED;
                if (ProMdlTypeGet(comp_mdl, &ctype) == PRO_TK_NO_ERROR &&
                    (ctype == PRO_PART || ctype == PRO_ASSEMBLY)) {
                    ProSolidFeatVisit((ProSolid)comp_mdl, hide_axis_feature_cb, nullptr, appdata);
                }
            }
            return PRO_TK_NO_ERROR;
        }
        ProFeatureGeomitemVisit(feat, PRO_AXIS, hide_axis_geomitem_cb, nullptr, appdata);
        // BUG-350 / BUG-386: hide standalone sketch/datum curve features as whole feature
        // modelitems (section curves inside a sketch reject per-geomitem Hide with
        // PRO_TK_INVALID_TYPE), plus hide any directly hideable PRO_CURVE items. Restore
        // unhides exactly the items and features this guard hid.
        bool is_import_curve = false;
        if (ftype == PRO_FEAT_IMPORT) {
            // BUG-416: generic_curve_from_points uses ProImportfeatCreate so its
            // ftype is PRO_FEAT_IMPORT, which slipped past ftype==PRO_FEAT_CURVE
            // and occluded every loft/thread preview. Hide curve-only import
            // features (0 PRO_SURFACE and >=1 PRO_CURVE) during capture and
            // restore them afterwards; never hide imported solid/surface bodies.
            int surface_count = 0, curve_count = 0;
            ProFeatureGeomitemVisit(feat, PRO_SURFACE, count_geomitem_cb, nullptr, &surface_count);
            ProFeatureGeomitemVisit(feat, PRO_CURVE, count_geomitem_cb, nullptr, &curve_count);
            is_import_curve = (surface_count == 0 && curve_count > 0);
        }
        if (ftype == PRO_FEAT_CURVE || is_import_curve) {
            ProFeatureGeomitemVisit(feat, PRO_CURVE, hide_curve_geomitem_cb, nullptr, appdata);
            ProModelitem fmi{};
            if (ProModelitemInit((ProMdl)feat->owner, feat->id, PRO_FEATURE, &fmi) ==
                PRO_TK_NO_ERROR) {
                ProBoolean already_hidden = PRO_B_FALSE;
                if (ProModelitemIsHidden(&fmi, &already_hidden) == PRO_TK_NO_ERROR &&
                    already_hidden == PRO_B_FALSE && ProModelitemHide(&fmi) == PRO_TK_NO_ERROR) {
                    self->hidden_curve_features.push_back(fmi);
                    if (is_import_curve)
                        ++self->hidden_import_curve_features;
                }
            }
        }
        return PRO_TK_NO_ERROR;
    }

    void hide(ProMdl model) {
        ProMdlType model_type = PRO_MDL_UNUSED;
        outcome.datum_type_query_code = ProMdlTypeGet(model, &model_type);
        if (outcome.datum_type_query_code != PRO_TK_NO_ERROR) {
            outcome.datum_hide_status = "unknown";
            outcome.datum_restore_status = "unknown";
            return;
        }
        outcome.datum_model_type = model_type == PRO_ASSEMBLY  ? "assembly"
                                   : model_type == PRO_PART    ? "part"
                                   : model_type == PRO_DRAWING ? "drawing"
                                                               : "other";
        // FEAT-077: hide datum planes/axes/points/csys during preview capture
        // for both assemblies and parts so acceptance screenshots are not
        // occluded by datum planes or PRT_CSYS_DEF. Drawings remain unchanged.
        if (model_type != PRO_ASSEMBLY && model_type != PRO_PART) {
            outcome.datum_hide_status = "not_applicable";
            outcome.datum_restore_status = "not_applicable";
            return;
        }
        outcome.datum_applicable = true;
        outcome.datum_attempted = true;
        int hidden_count = 0;
        int known_count = 0;
        for (size_t index = 0;
             index < sizeof(preview_datum_option_names) / sizeof(preview_datum_option_names[0]);
             index++) {
            PreviewDatumOptionOutcome option;
            option.name = preview_datum_option_names[index];
            ProPath value = {};
            option.get_code = ProConfigoptionGet(preview_datum_option_names[index], value);
            if (option.get_code == PRO_TK_NO_ERROR) {
                known_count++;
                option.previous_value = value;
                option.previous_known = true;
                ProPath hidden_value = {};
                wcscpy_s(hidden_value, PRO_PATH_SIZE, L"no");
                option.hide_code = ProConfigoptSet(preview_datum_option_names[index], hidden_value);
                option.hidden = option.hide_code == PRO_TK_NO_ERROR;
                if (option.hidden) {
                    armed = true;
                    hidden_count++;
                }
            }
            // An option whose previous value cannot be read is never hidden:
            // it could not be restored afterwards. Its codes stay recorded.
            outcome.datum_options.push_back(option);
        }
        // BUG-344: ProConfigoptSet(AXIS_DISPLAY=no) alone can leave axis lines
        // in Creo's raster under display freeze / cached window display state.
        // Layer-hide visible PRO_AXIS model items for the capture and unhide
        // exactly those items (and only those) after raster completes.
        ProSolidFeatVisit((ProSolid)model, hide_axis_feature_cb, nullptr, this);
        outcome.hidden_curve_feature_count = static_cast<int>(hidden_curve_features.size());
        outcome.hidden_curve_geomitem_count = static_cast<int>(hidden_curve_items.size());
        outcome.hidden_curve_import_feature_count = hidden_import_curve_features;
        if (!hidden_axes.empty() || !hidden_curve_features.empty() || !hidden_curve_items.empty())
            armed = true;
        outcome.datum_hide_status = hidden_count == 0             ? "failed"
                                    : hidden_count == known_count ? "hidden"
                                                                  : "partial";
    }

    void restore() {
        if (!armed && hidden_axes.empty() && hidden_curve_features.empty() &&
            hidden_curve_items.empty())
            return;
        for (ProModelitem &mi : hidden_curve_items)
            ProModelitemUnhide(&mi);
        hidden_curve_items.clear();
        for (ProModelitem &mi : hidden_curve_features)
            ProModelitemUnhide(&mi);
        hidden_curve_features.clear();
        for (ProModelitem &mi : hidden_axes)
            ProModelitemUnhide(&mi);
        hidden_axes.clear();
        armed = false;
        int hidden_count = 0;
        int restored_count = 0;
        for (PreviewDatumOptionOutcome &option : outcome.datum_options) {
            if (!option.hidden)
                continue;
            hidden_count++;
            ProName key = {};
            ProPath value = {};
            wcscpy_s(key, PRO_NAME_SIZE, option.name.c_str());
            if (option.previous_known) {
                wcscpy_s(value, PRO_PATH_SIZE, option.previous_value.c_str());
                option.restore_code = ProConfigoptSet(key, value);
            } else {
                option.restore_code = PRO_TK_BAD_INPUTS;
            }
            option.restored = option.restore_code == PRO_TK_NO_ERROR;
            if (option.restored)
                restored_count++;
        }
        if (hidden_count > 0)
            outcome.datum_restore_status = restored_count == hidden_count ? "restored"
                                           : restored_count == 0          ? "failed"
                                                                          : "partial";
    }
};

// Filesystem confirmation of the raster output (BUG-088). This is a separate
// stage from the raster call: the probe records the target path shape, the
// parent directory, existence, size and the real std::error_code, so a failed
// confirmation shows why it failed instead of a single borrowed code. Nothing
// here retries the capture or the modeling job.
static void preview_confirm_file(PreviewStepOutcome &outcome) {
    const std::filesystem::path target(outcome.path);
    outcome.file_check_absolute = target.is_absolute();
    std::error_code parent_error;
    outcome.file_check_parent_exists =
        std::filesystem::is_directory(target.parent_path(), parent_error);
    std::error_code error;
    bool exists = std::filesystem::exists(target, error);
    outcome.file_check_exists = !error && exists;
    if (!error) {
        std::error_code size_error;
        auto size = std::filesystem::file_size(target, size_error);
        if (size_error) {
            error = size_error;
        } else {
            outcome.file_bytes = static_cast<long long>(size);
            outcome.file_check_size = outcome.file_bytes;
            std::error_code type_error;
            outcome.file_check_regular = std::filesystem::is_regular_file(target, type_error);
        }
    }
    if (error) {
        outcome.file_check_code = error.value();
        outcome.file_check_category = error.category().name();
        outcome.file_check_message = preview_truncate(error.message());
    }
    if (error || outcome.file_bytes <= 0) {
        outcome.failed_step = "output_file";
        // Only "nothing at that path" maps to NOT_FOUND. A sharing violation,
        // access denial or I/O failure keeps its own code and message.
        outcome.failed_code = (!error || preview_is_missing(error)) && !outcome.file_check_exists
                                  ? PRO_TK_E_NOT_FOUND
                                  : PRO_TK_GENERAL_ERROR;
    }
}

// FEAT-052: the window-binding half of the shared capture - display the
// model, prove that window belongs to it and make it current. Shared with the
// display-only repaint after appearance changes, which never takes a raster.
// Returns false when a binding step failed; every raw code is recorded.
static bool bind_model_window(ProMdl model, PreviewStepOutcome &outcome) {
    int code = ProMdlDisplay(model);
    outcome.display_code = code;
    preview_record(outcome, "display", code);
    if (code != PRO_TK_NO_ERROR)
        return false;

    code = ProMdlWindowGet(model, &outcome.window);
    outcome.window_get_code = code;
    preview_record(outcome, "window_get", code);
    if (code != PRO_TK_NO_ERROR)
        return false;

    // Target-window selection: the window must show this very model. A stale
    // window left over from another job would capture the wrong solid even
    // though every later call succeeds.
    ProMdl window_model = nullptr;
    code = ProWindowMdlGet(outcome.window, &window_model);
    outcome.window_model_code = code;
    preview_record(outcome, "window_model_get", code);
    outcome.window_matches_model = code == PRO_TK_NO_ERROR && window_model == model;
    if (code == PRO_TK_NO_ERROR && !outcome.window_matches_model) {
        // Two handles can differ while naming the same session model; compare
        // names before reporting a stale window.
        ProMdlName window_name = {}, model_named = {};
        if (ProMdlMdlnameGet(window_model, window_name) == PRO_TK_NO_ERROR &&
            ProMdlMdlnameGet(model, model_named) == PRO_TK_NO_ERROR)
            outcome.window_matches_model = !wcscmp(window_name, model_named);
    }
    if (code != PRO_TK_NO_ERROR)
        return false;
    if (!outcome.window_matches_model) {
        outcome.failed_step = "window_model_mismatch";
        outcome.failed_code = PRO_TK_GENERAL_ERROR;
        return false;
    }

    code = ProWindowCurrentSet(outcome.window);
    outcome.current_set_code = code;
    preview_record(outcome, "current_set", code);
    if (code != PRO_TK_NO_ERROR)
        return false;

    int current = -1;
    code = ProWindowCurrentGet(&current);
    outcome.current_get_code = code;
    preview_record(outcome, "current_get", code);
    outcome.current_window_matches = code == PRO_TK_NO_ERROR && current == outcome.window;
    if (code != PRO_TK_NO_ERROR)
        return false;

    // ProWindowActivate only takes effect after control returns to Creo, so it
    // is recorded but never treated as a step that can fail the capture.
    outcome.activate_code = ProWindowActivate(outcome.window);
    return true;
}

// FEAT-052 / FEAT-160 / FEAT-162 / BUG-292: the refit/refresh/repaint tail shared by the
// raster capture and the display-only repaint after appearance changes.
static ProError preview_set_rotation(ProMdl model, ProMatrix rotation) {
    return ProViewMatrixSet(model, nullptr, rotation);
}
static ProError preview_repaint(int window) {
    return ProWindowRepaint(window);
}
static bool repaint_bound_window(int window, PreviewStepOutcome &outcome, double zoom = 1.0,
                                 ProMdl model = nullptr, bool has_target = false,
                                 const double target_mm[3] = nullptr,
                                 const double (*view_matrix)[4] = nullptr, bool tight_fit = false,
                                 double raster_width = 10.0, double raster_height = 8.4375,
                                 bool solids_only_tight = true) {
    int code = ProWindowRefit(window);
    outcome.refit_code = code;
    preview_record(outcome, "refit", code);
    if (code != PRO_TK_NO_ERROR)
        return false;

    // FEAT-160 (A9) / FEAT-162 (P2-2) / BUG-287 / BUG-289 (N3):
    // Adaptive tight/bbox fit + optional zoom and target_mm pan on top of ProWindowRefit:
    // Instead of a hardcoded 1.8x zoom multiplier (which clipped 7/8 of high-aspect-ratio
    // models such as 85.6 m x 13.8 m hulls), project all 8 corners of the solid 3D bbox
    // through cur_vm and solve for the exact scale that fills ~90% of Creo's virtual
    // window [0, 1000] x [0, 843.75], then apply any explicit user zoom on top.
    // Best-effort: never fails export.
    (void)view_matrix;
    outcome.effective_zoom = zoom;
    const bool apply_zoom = std::isfinite(zoom) && zoom > 0.0 && std::fabs(zoom - 1.0) > 1e-4;
    if ((apply_zoom || has_target || tight_fit) && model != nullptr) {
        ProMatrix cur_vm = {};
        ProMatrix cur_pz = {};
        Pro3dPnt outline[2] = {};
        bool have_outline = ProSolidOutlineGet((ProSolid)model, outline) == PRO_TK_NO_ERROR;
        const MillimeterScale length_scale = length_scale_to_mm(model, inspect_length_units(model));
        const double mm_per_unit =
            (length_scale.known && length_scale.scale > 0.0) ? length_scale.scale : 1.0;
        outcome.viewport_bbox_basis = have_outline ? "solid_outline" : "none";
        outcome.fit_scope = solids_only_tight ? "solids" : "all_geometry";
        bool mm_bounds_from_tess = false;
        bool bounds_from_excluding_outline = false;
        double tess_mm_lo[3]{};
        double tess_mm_hi[3]{};
        // BUG-386 / BUG-410: for tight fit with fit_scope='solids' (default), frame and report the
        // tight bounding box of active non-construction solid bodies' faces only (excludes
        // standalone construction quilts, trimming curtains and sketch wireframes) for both
        // PRO_PART and PRO_ASSEMBLY. Assembly tessellation unions component occurrence solids
        // in root coordinates; ProSolidOutlineGet alone returns ~5x inflated boxes on assemblies
        // with internal datum/curve geometry. Falls back to ProSolidOutlineCompute excluding
        // datums and curves, then ProSolidOutlineGet for pure-surface models.
        if (!outcome.focus_box.is_null()) {
            if (!length_scale.known || length_scale.scale <= 0)
                throw std::runtime_error("unit_scale_unknown");
            have_outline = true;
            outcome.viewport_bbox_basis = "focus_box_mm";
            for (int i = 0; i < 2; ++i)
                for (int k = 0; k < 3; ++k)
                    outline[i][k] = outcome.focus_box.at(i).at(k).get<double>() / mm_per_unit;
        } else if (tight_fit && solids_only_tight) {
            ProMdlType mtype = PRO_MDL_UNUSED;
            if (ProMdlTypeGet(model, &mtype) == PRO_TK_NO_ERROR &&
                (mtype == PRO_PART || mtype == PRO_ASSEMBLY)) {
                ProMatrix to_mm = {};
                to_mm[0][0] = mm_per_unit;
                to_mm[1][1] = mm_per_unit;
                to_mm[2][2] = mm_per_unit;
                to_mm[3][3] = 1.0;
                solid_bounds::Bounds sb;
                const ProError scan_code =
                    (mtype == PRO_PART)
                        ? solid_bounds::scan_part((ProSolid)model, to_mm, sb)
                        : solid_bounds::scan_assembly((ProSolid)model, length_scale, sb);
                if (scan_code == PRO_TK_NO_ERROR && !sb.reason && sb.faces > 0 && sb.facets > 0 &&
                    std::isfinite(sb.lo[0]) && std::isfinite(sb.hi[0]) && sb.lo[0] < sb.hi[0] &&
                    sb.lo[1] < sb.hi[1] && sb.lo[2] < sb.hi[2]) {
                    for (int a = 0; a < 3; ++a) {
                        tess_mm_lo[a] = sb.lo[a];
                        tess_mm_hi[a] = sb.hi[a];
                        outline[0][a] = sb.lo[a] / mm_per_unit;
                        outline[1][a] = sb.hi[a] / mm_per_unit;
                    }
                    have_outline = true;
                    mm_bounds_from_tess = true;
                    outcome.viewport_bbox_basis = "solid_tessellation";
                }
            }
            if (!mm_bounds_from_tess) {
                ProSolidOutlExclTypes excludes[] = {
                    PRO_OUTL_EXC_DATUM_PLANE, PRO_OUTL_EXC_DATUM_POINT, PRO_OUTL_EXC_DATUM_CSYS,
                    PRO_OUTL_EXC_DATUM_AXES, PRO_OUTL_EXC_ALL_CRVS};
                ProMatrix identity = {{1, 0, 0, 0}, {0, 1, 0, 0}, {0, 0, 1, 0}, {0, 0, 0, 1}};
                Pro3dPnt ex_outline[2] = {};
                if (ProSolidOutlineCompute((ProSolid)model, identity, excludes, 5, ex_outline) ==
                    PRO_TK_NO_ERROR) {
                    for (int a = 0; a < 3; ++a) {
                        outline[0][a] = std::min(ex_outline[0][a], ex_outline[1][a]);
                        outline[1][a] = std::max(ex_outline[0][a], ex_outline[1][a]);
                    }
                    have_outline = true;
                    bounds_from_excluding_outline = true;
                    outcome.viewport_bbox_basis = "solid_outline_excluding_datums_curves";
                }
            }
        }
        outcome.viewport_bbox_excludes_hidden_curves =
            mm_bounds_from_tess || bounds_from_excluding_outline;
        if (have_outline) {
            outcome.has_viewport_model_bbox = true;
            for (int a = 0; a < 3; ++a) {
                outcome.viewport_model_bbox_min[a] =
                    mm_bounds_from_tess ? tess_mm_lo[a] : outline[0][a] * mm_per_unit;
                outcome.viewport_model_bbox_max[a] =
                    mm_bounds_from_tess ? tess_mm_hi[a] : outline[1][a] * mm_per_unit;
            }
        }
        if (ProViewMatrixGet(model, nullptr, cur_vm) == PRO_TK_NO_ERROR &&
            ProWindowCurrentMatrixGet(cur_pz) == PRO_TK_NO_ERROR && (has_target || have_outline)) {
            const double virtual_center[3] = {500.0, 421.875, 0.0};
            double base_scale = cur_pz[0][0];
            Pro3dPnt scrpnt = {};
            bool have_scrpnt = false;

            if (tight_fit && have_outline) {
                double min_sx = 1e300, max_sx = -1e300;
                double min_sy = 1e300, max_sy = -1e300;
                bool any_corner = false;
                for (int ix = 0; ix < 2; ++ix) {
                    for (int iy = 0; iy < 2; ++iy) {
                        for (int iz = 0; iz < 2; ++iz) {
                            Pro3dPnt corner = {outline[ix][0], outline[iy][1], outline[iz][2]};
                            Pro3dPnt sp = {};
                            if (ProPntTrfEval(corner, cur_vm, sp) == PRO_TK_NO_ERROR &&
                                std::isfinite(sp[0]) && std::isfinite(sp[1])) {
                                min_sx = std::min(min_sx, sp[0]);
                                max_sx = std::max(max_sx, sp[0]);
                                min_sy = std::min(min_sy, sp[1]);
                                max_sy = std::max(max_sy, sp[1]);
                                any_corner = true;
                            }
                        }
                    }
                }
                if (any_corner) {
                    const double span_x = std::max(max_sx - min_sx, 1e-9);
                    const double span_y = std::max(max_sy - min_sy, 1e-9);
                    // Creo's ProRasterFileWrite always clips to the graphics window's
                    // [0, 1000] x [0, 843.75] virtual viewport (aspect ~1.185:1). Fit all 8
                    // projected bbox corners to ~90% of that viewport so nothing is ever
                    // clipped; wide/tall pixel aspect ratios are then handled cleanly in
                    // capture_preview_steps via native-aspect overscan + WIC center-crop.
                    (void)raster_width;
                    (void)raster_height;
                    const double fraction =
                        outcome.focus_box.is_null() ? 0.90 : 1.0 / (1 + 2 * outcome.padding);
                    const double avail_x = 1000.0 * fraction;
                    const double avail_y = 843.75 * fraction;
                    const double fit_scale = std::min(avail_x / span_x, avail_y / span_y);
                    if (std::isfinite(fit_scale) && fit_scale > 0.0 && cur_pz[0][0] > 0.0) {
                        // BUG-410: allow large/small ratio corrections when refit's base scale
                        // started far from the tight envelope (previously clamped to [0.5, 10]).
                        const double ratio =
                            std::max(0.05, std::min(200.0, fit_scale / cur_pz[0][0]));
                        base_scale = cur_pz[0][0] * ratio;
                        const double eff_zoom = apply_zoom ? zoom : 1.0;
                        outcome.effective_zoom = ratio * eff_zoom;
                        const double final_scale = eff_zoom * base_scale;
                        outcome.tight_used_virtual_w = span_x * final_scale;
                        outcome.tight_used_virtual_h = span_y * final_scale;
                        outcome.has_tight_used_span = true;
                    }
                    if (!has_target) {
                        scrpnt[0] = 0.5 * (min_sx + max_sx);
                        scrpnt[1] = 0.5 * (min_sy + max_sy);
                        scrpnt[2] = 0.0;
                        have_scrpnt = true;
                    }
                }
            }

            if (!have_scrpnt) {
                Pro3dPnt t_point = {};
                if (has_target && target_mm != nullptr) {
                    t_point[0] = target_mm[0];
                    t_point[1] = target_mm[1];
                    t_point[2] = target_mm[2];
                } else {
                    t_point[0] = 0.5 * (outline[0][0] + outline[1][0]);
                    t_point[1] = 0.5 * (outline[0][1] + outline[1][1]);
                    t_point[2] = 0.5 * (outline[0][2] + outline[1][2]);
                }
                have_scrpnt = (ProPntTrfEval(t_point, cur_vm, scrpnt) == PRO_TK_NO_ERROR);
            }

            if (have_scrpnt) {
                const double eff_zoom = apply_zoom ? zoom : 1.0;
                const double scale = eff_zoom * base_scale;
                if (std::isfinite(scale) && scale > 0.0) {
                    ProMatrix zoom_matrix = {};
                    for (int j = 0; j < 3; ++j) {
                        zoom_matrix[j][j] = scale;
                        zoom_matrix[3][j] = virtual_center[j] - scrpnt[j] * scale;
                    }
                    zoom_matrix[3][3] = 1.0;
                    outcome.pan_zoom_code = ProWindowPanZoomMatrixSet(window, zoom_matrix);
                    outcome.focus_applied = !outcome.focus_box.is_null() &&
                                            outcome.has_tight_used_span &&
                                            outcome.pan_zoom_code == 0;
                }
            }
        }
    }

    // Refresh clears temporary graphics without dropping highlights; Repaint is
    // the full redraw. Both are recorded because a display-list capture that
    // runs before them is exactly the stale/blank image BUG-066 reports.
    outcome.refresh_code = ProWindowRefresh(window);
    code = preview_repaint(window);
    outcome.repaint_code = code;
    preview_record(outcome, "repaint", code);
    return code == PRO_TK_NO_ERROR;
}

// Compact raw-code report for the display-only repaint path (FEAT-052): the
// same recorded steps as the raster capture minus the raster itself.
static nlohmann::json preview_window_codes_json(const PreviewStepOutcome &outcome) {
    return {{"display", outcome.display_code},
            {"window_get", outcome.window_get_code},
            {"window_model_get", outcome.window_model_code},
            {"current_set", outcome.current_set_code},
            {"current_get", outcome.current_get_code},
            {"activate", outcome.activate_code},
            {"refit", outcome.refit_code},
            {"refresh", outcome.refresh_code},
            {"repaint", outcome.repaint_code},
            {"window_matches_model", outcome.window_matches_model},
            {"failed_step", outcome.failed_step.empty() ? nlohmann::json(nullptr)
                                                        : nlohmann::json(outcome.failed_step)},
            {"failed_code", outcome.failed_code}};
}

// BUG-292 (N3): Center-crop an overscanned JPEG to the exact requested pixel
// dimensions using Windows Imaging Component (WIC), eliminating ProRasterFileWrite
// pillarbox/letterbox margins on wide/tall tight-fit renders with zero extra deps.
static bool preview_center_crop_jpeg(const std::wstring &src_path, const std::wstring &dst_path,
                                     UINT target_w, UINT target_h) {
    if (target_w == 0 || target_h == 0)
        return false;
    HRESULT co_hr = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    const bool did_init = SUCCEEDED(co_hr);
    if (FAILED(co_hr) && co_hr != RPC_E_CHANGED_MODE)
        return false;
    bool ok = false;
    IWICImagingFactory *factory = nullptr;
    IWICBitmapDecoder *decoder = nullptr;
    IWICBitmapFrameDecode *frame = nullptr;
    IWICBitmapClipper *clipper = nullptr;
    IWICStream *stream = nullptr;
    IWICBitmapEncoder *encoder = nullptr;
    IWICBitmapFrameEncode *enc_frame = nullptr;
    do {
        if (FAILED(CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER,
                                    IID_PPV_ARGS(&factory))))
            break;
        if (FAILED(factory->CreateDecoderFromFilename(src_path.c_str(), nullptr, GENERIC_READ,
                                                      WICDecodeMetadataCacheOnLoad, &decoder)))
            break;
        if (FAILED(decoder->GetFrame(0, &frame)))
            break;
        UINT src_w = 0, src_h = 0;
        if (FAILED(frame->GetSize(&src_w, &src_h)) || src_w < target_w || src_h < target_h)
            break;
        WICRect rect = {};
        rect.X = static_cast<INT>((src_w - target_w) / 2);
        rect.Y = static_cast<INT>((src_h - target_h) / 2);
        rect.Width = static_cast<INT>(target_w);
        rect.Height = static_cast<INT>(target_h);
        if (FAILED(factory->CreateBitmapClipper(&clipper)))
            break;
        if (FAILED(clipper->Initialize(frame, &rect)))
            break;
        if (FAILED(factory->CreateStream(&stream)))
            break;
        if (FAILED(stream->InitializeFromFilename(dst_path.c_str(), GENERIC_WRITE)))
            break;
        if (FAILED(factory->CreateEncoder(GUID_ContainerFormatJpeg, nullptr, &encoder)))
            break;
        if (FAILED(encoder->Initialize(stream, WICBitmapEncoderNoCache)))
            break;
        if (FAILED(encoder->CreateNewFrame(&enc_frame, nullptr)))
            break;
        if (FAILED(enc_frame->Initialize(nullptr)))
            break;
        if (FAILED(enc_frame->SetSize(target_w, target_h)))
            break;
        WICPixelFormatGUID fmt = GUID_WICPixelFormat24bppBGR;
        enc_frame->SetPixelFormat(&fmt);
        if (FAILED(enc_frame->WriteSource(clipper, nullptr)))
            break;
        if (FAILED(enc_frame->Commit()))
            break;
        if (FAILED(encoder->Commit()))
            break;
        ok = true;
    } while (false);
    if (enc_frame)
        enc_frame->Release();
    if (encoder)
        encoder->Release();
    if (stream)
        stream->Release();
    if (clipper)
        clipper->Release();
    if (frame)
        frame->Release();
    if (decoder)
        decoder->Release();
    if (factory)
        factory->Release();
    if (did_init)
        CoUninitialize();
    return ok;
}

struct PreviewDisplayStyleGuard {
    PreviewStepOutcome &outcome;
    bool active = false;
    bool has_previous = false;
    ProLine previous_value = {};

    explicit PreviewDisplayStyleGuard(PreviewStepOutcome &target) : outcome(target) {
    }
    ~PreviewDisplayStyleGuard() {
        restore();
    }

    void apply(const std::string &style) {
        outcome.display_style_requested = style;
        if (style.empty() || style == "default")
            return;
        const wchar_t *creo_val = nullptr;
        if (style == "shaded")
            creo_val = L"shade";
        else if (style == "shaded_with_edges")
            creo_val = L"shadewithedges";
        else if (style == "shaded_with_reflection")
            creo_val = L"shadewithreflection";
        else
            return;
        ProName key = {};
        wcscpy_s(key, PRO_NAME_SIZE, L"display");
        outcome.display_style_get_code = ProConfigoptionGet(key, previous_value);
        has_previous = (outcome.display_style_get_code == PRO_TK_NO_ERROR);
        ProLine target_val = {};
        wcscpy_s(target_val, PRO_LINE_SIZE, creo_val);
        outcome.display_style_set_code = ProConfigoptSet(key, target_val);
        if (outcome.display_style_set_code == PRO_TK_NO_ERROR) {
            active = true;
            outcome.display_style_applied = true;
        }
    }

    void restore() {
        if (!active)
            return;
        active = false;
        if (!has_previous)
            return;
        ProName key = {};
        wcscpy_s(key, PRO_NAME_SIZE, L"display");
        outcome.display_style_restore_code = ProConfigoptSet(key, previous_value);
        outcome.display_style_restored = (outcome.display_style_restore_code == PRO_TK_NO_ERROR);
    }
};

// One capture attempt. Shared step body: the datum-display guard writes its
// restore evidence into `outcome` by reference, so every exit path - failed
// steps included - leaves the original display state restored.
static void capture_preview_steps(ProMdl model, const std::wstring &file, bool apply_view_matrix,
                                  double width_inches, double height_inches, ProRasterType type,
                                  PreviewStepOutcome &outcome, ProMatrix view_matrix,
                                  double zoom = 1.0, bool has_target = false,
                                  const double target_mm[3] = nullptr, bool tight_fit = false,
                                  bool solids_only_tight = true,
                                  const std::string &display_style = "default") {
    outcome.path = file;
    if (preview_has_no_geometry(model, outcome.empty_geometry_basis)) {
        outcome.skipped_no_geometry = true;
        outcome.raster_code = PRO_TK_GENERAL_ERROR; // no raster call was made
        return;
    }
    if (!bind_model_window(model, outcome))
        return;

    struct RestoreView {
        ProMdl model;
        PreviewStepOutcome &out;
        ProMatrix view = {}, pan = {};
        bool active = false;
        ~RestoreView() {
            if (active) {
                auto v = preview_set_rotation(model, view);
                auto p = ProWindowPanZoomMatrixSet(out.window, pan);
                ProMatrix after = {}, zoom = {};
                out.view_restored = !v && !p && !preview_repaint(out.window) &&
                                    !ProViewMatrixGet(model, nullptr, after) &&
                                    preview_rotation_matches(after, view) &&
                                    !ProWindowCurrentMatrixGet(zoom);
                for (int i = 0; i < 4; ++i)
                    for (int j = 0; j < 4; ++j)
                        if (std::abs(zoom[i][j] - pan[i][j]) > 1e-5)
                            out.view_restored = false;
            }
        }
    } restore{model, outcome};
    if (!outcome.focus_box.is_null()) {
        if (ProViewMatrixGet(model, nullptr, restore.view) ||
            ProWindowCurrentMatrixGet(restore.pan))
            throw std::runtime_error("cannot snapshot view");
        // ProViewMatrixGet includes Creo's auto-fit scale and shift. Set accepts rotation only.
        for (int i = 0; i < 3; ++i) {
            auto &row = restore.view[i];
            double length = std::hypot(row[0], row[1], row[2]);
            if (!(length > 0) || !std::isfinite(length))
                throw std::runtime_error("invalid saved rotation");
            for (int j = 0; j < 3; ++j)
                row[j] /= length;
            row[3] = restore.view[3][i] = 0;
        }
        restore.view[3][3] = 1;
        restore.active = true;
    }
    PreviewDatumDisplayGuard datums(outcome);
    datums.hide(model);
    PreviewDisplayStyleGuard style_guard(outcome);
    style_guard.apply(display_style);

    if (apply_view_matrix) {
        int code = preview_set_rotation(model, view_matrix);
        outcome.view_matrix_set_code = code;
        preview_record(outcome, "view_matrix_set", code);
        if (code != PRO_TK_NO_ERROR)
            return;
        ProMatrix actual = {};
        code = ProViewMatrixGet(model, nullptr, actual);
        outcome.view_matrix_get_code = code;
        preview_record(outcome, "view_matrix_get", code);
        if (code != PRO_TK_NO_ERROR)
            return;
        // Creo applies its own shift and scale to the requested matrix, so only
        // the rotation can be compared. A mismatch is reported, not fatal.
        outcome.view_matrix_matches = preview_rotation_matches(actual, view_matrix);
    }

    if (!repaint_bound_window(outcome.window, outcome, zoom, model, has_target, target_mm,
                              apply_view_matrix ? view_matrix : nullptr, tight_fit, width_inches,
                              height_inches, solids_only_tight))
        return;

    if (file.size() >= PRO_PATH_SIZE) {
        outcome.failed_step = "output_path";
        outcome.failed_code = PRO_TK_BAD_INPUTS;
        return;
    }
    // BUG-292 (N3): When tight_fit is requested with a wide or tall pixel aspect ratio
    // that differs from Creo's ~1.185:1 graphics window, ProRasterFileWrite pillarboxes
    // or letterboxes the model into a small central strip. If the model fits comfortably
    // within the requested short dimension at full long-dimension fill, capture at the
    // native window aspect ratio and center-crop via WIC to the exact requested size.
    const double win_aspect = 1000.0 / 843.75;
    const double req_aspect = (height_inches > 0.0) ? (width_inches / height_inches) : win_aspect;
    bool use_overscan_crop = false;
    double capture_w = width_inches;
    double capture_h = height_inches;
    if (tight_fit && outcome.has_tight_used_span && type == PRORASTERTYPE_JPEG &&
        width_inches > 0.0 && height_inches > 0.0) {
        if (req_aspect > win_aspect + 0.05) {
            const double cand_h = width_inches / win_aspect;
            const double model_h_in = (outcome.tight_used_virtual_h / 843.75) * cand_h;
            if (model_h_in <= height_inches * 0.92) {
                capture_w = width_inches;
                capture_h = cand_h;
                use_overscan_crop = true;
            }
        } else if (req_aspect < win_aspect - 0.05) {
            const double cand_w = height_inches * win_aspect;
            const double model_w_in = (outcome.tight_used_virtual_w / 1000.0) * cand_w;
            if (model_w_in <= width_inches * 0.92) {
                capture_w = cand_w;
                capture_h = height_inches;
                use_overscan_crop = true;
            }
        }
    }

    int code = PRO_TK_GENERAL_ERROR;
    if (use_overscan_crop) {
        const std::wstring overscan = file + L".overscan.jpg";
        if (overscan.size() < PRO_PATH_SIZE) {
            ProPath tmp_out;
            wcscpy_s(tmp_out, PRO_PATH_SIZE, overscan.c_str());
            code = ProRasterFileWrite(outcome.window, PRORASTERDEPTH_24, capture_w, capture_h,
                                      PRORASTERDPI_100, type, tmp_out);
            if (code == PRO_TK_NO_ERROR) {
                const UINT tw = static_cast<UINT>(std::llround(width_inches * 100.0));
                const UINT th = static_cast<UINT>(std::llround(height_inches * 100.0));
                if (preview_center_crop_jpeg(overscan, file, tw, th)) {
                    outcome.aspect_crop_applied = true;
                } else {
                    use_overscan_crop = false;
                }
            } else {
                use_overscan_crop = false;
            }
            std::error_code rm_ec;
            std::filesystem::remove(overscan, rm_ec);
        } else {
            use_overscan_crop = false;
        }
    }
    if (!use_overscan_crop) {
        ProPath output;
        wcscpy_s(output, PRO_PATH_SIZE, file.c_str());
        code = ProRasterFileWrite(outcome.window, PRORASTERDEPTH_24, width_inches, height_inches,
                                  PRORASTERDPI_100, type, output);
    }
    outcome.raster_code = code;
    preview_record(outcome, "raster", code);
    if (code != PRO_TK_NO_ERROR)
        return;

    preview_confirm_file(outcome);
}

// One capture attempt. apply_view_matrix is false for drawings, whose view is
// owned by the drawing view rather than by the model orientation.
static PreviewStepOutcome capture_preview(
    ProMdl model, const std::wstring &file, bool apply_view_matrix, double width_inches,
    double height_inches, ProRasterType type, ProMatrix view_matrix = preview_isometric_view,
    double zoom = 1.0, bool has_target = false, const double target_mm[3] = nullptr,
    bool tight_fit = false, bool solids_only_tight = true,
    const std::string &display_style = "default", const nlohmann::json &options = nullptr) {
    PreviewStepOutcome outcome;
    if (options.contains("focus_box_mm") && !options.at("focus_box_mm").is_null()) {
        outcome.focus_box = options.at("focus_box_mm");
        outcome.padding = options.value("padding_ratio", 0.08);
        tight_fit = true;
    }
    capture_preview_steps(model, file, apply_view_matrix, width_inches, height_inches, type,
                          outcome, view_matrix, zoom, has_target, target_mm, tight_fit,
                          solids_only_tight, display_style);
    return outcome;
}

static bool preview_written(const PreviewStepOutcome &outcome) {
    return !outcome.skipped_no_geometry && outcome.failed_step.empty() &&
           outcome.raster_code == PRO_TK_NO_ERROR && outcome.file_bytes > 0;
}

// Result/diagnostic block. Raw codes are kept as returned; status is derived
// only from them plus the written file size, never from assumptions.
static nlohmann::json preview_outcome_json(const PreviewStepOutcome &outcome) {
    nlohmann::json codes = {{"display", outcome.display_code},
                            {"window_get", outcome.window_get_code},
                            {"window_model_get", outcome.window_model_code},
                            {"current_set", outcome.current_set_code},
                            {"current_get", outcome.current_get_code},
                            {"activate", outcome.activate_code},
                            {"view_matrix_set", outcome.view_matrix_set_code},
                            {"view_matrix_get", outcome.view_matrix_get_code},
                            {"refit", outcome.refit_code},
                            {"pan_zoom", outcome.pan_zoom_code},
                            {"effective_zoom", outcome.effective_zoom},
                            {"refresh", outcome.refresh_code},
                            {"repaint", outcome.repaint_code},
                            {"raster", outcome.raster_code}};
    // The filesystem stage is only meaningful after a zero raster code; before
    // that there is no file to confirm and the block stays null.
    nlohmann::json file_check = nullptr;
    if (!outcome.skipped_no_geometry && outcome.raster_code == PRO_TK_NO_ERROR)
        file_check = {{"stage", "after_raster"},
                      {"absolute", outcome.file_check_absolute},
                      {"parent_exists", outcome.file_check_parent_exists},
                      {"exists", outcome.file_check_exists},
                      {"is_file", outcome.file_check_regular},
                      {"size", outcome.file_check_size},
                      {"error_code", outcome.file_check_code},
                      {"error_category", outcome.file_check_category.empty()
                                             ? nlohmann::json(nullptr)
                                             : nlohmann::json(outcome.file_check_category)},
                      {"error_message", outcome.file_check_message.empty()
                                            ? nlohmann::json(nullptr)
                                            : nlohmann::json(outcome.file_check_message)}};
    if (outcome.skipped_no_geometry)
        for (auto &entry : codes.items())
            entry.value() = nullptr; // no Toolkit capture step was attempted
    // FEAT-008/BUG-088 (H): occlusion diagnostics in their own block. The
    // capture status and the raw codes above are never rewritten here.
    nlohmann::json datum_options = nlohmann::json::array();
    for (const PreviewDatumOptionOutcome &option : outcome.datum_options) {
        datum_options.push_back(
            {{"name", preview_utf8(option.name)},
             {"get_code", option.get_code},
             {"hide_code", option.hide_code},
             {"restore_code", option.restore_code},
             {"previous_value", option.previous_known
                                    ? nlohmann::json(preview_utf8(option.previous_value))
                                    : nlohmann::json(nullptr)},
             {"hidden", option.hidden},
             {"restored", option.restored}});
    }
    nlohmann::json result = {
        {"status", outcome.skipped_no_geometry ? "skipped_no_geometry"
                   : preview_written(outcome)  ? "written"
                                               : "failed"},
        {"path", outcome.path.empty() ? nlohmann::json(nullptr)
                                      : nlohmann::json(preview_utf8(outcome.path))},
        {"empty_geometry_basis", outcome.empty_geometry_basis},
        {"bytes", outcome.file_bytes},
        {"file_check", file_check},
        {"window", outcome.window},
        {"window_matches_model", outcome.window_matches_model},
        {"current_window_matches", outcome.current_window_matches},
        {"view_matrix_matches", outcome.view_matrix_matches},
        {"effective_zoom", outcome.skipped_no_geometry ? nlohmann::json(nullptr)
                                                       : nlohmann::json(outcome.effective_zoom)},
        {"aspect_crop_applied", outcome.aspect_crop_applied},
        {"codes", codes},
        {"failed_step", outcome.failed_step.empty() ? nlohmann::json(nullptr)
                                                    : nlohmann::json(outcome.failed_step)},
        {"failed_code", outcome.skipped_no_geometry ? nlohmann::json(nullptr)
                                                    : nlohmann::json(outcome.failed_code)},
        {"datum_display",
         {{"model_type", outcome.datum_model_type},
          {"type_query_code", outcome.datum_type_query_code},
          {"applicable", outcome.datum_applicable},
          {"attempted", outcome.datum_attempted},
          {"hide_status", outcome.datum_hide_status},
          {"restore_status", outcome.datum_restore_status},
          {"options", datum_options},
          // Session display options only: ProConfigoptSet changes the
          // session value and the guard restores it; the user's config.pro
          // is never written by a capture.
          {"config_file_written", false},
          {"hidden_curve_feature_count", outcome.hidden_curve_feature_count},
          {"hidden_curve_geomitem_count", outcome.hidden_curve_geomitem_count},
          {"hidden_curve_import_feature_count", outcome.hidden_curve_import_feature_count}}}};
    if (outcome.has_viewport_model_bbox) {
        result["viewport_model_bbox_basis"] =
            outcome.viewport_bbox_basis.empty() ? "solid_outline" : outcome.viewport_bbox_basis;
        result["viewport_bbox_excludes_hidden_curves"] =
            outcome.viewport_bbox_excludes_hidden_curves;
        result["fit_scope"] = outcome.fit_scope;
        result["viewport_model_bbox_mm"] = {
            {"min", nlohmann::json::array({outcome.viewport_model_bbox_min[0],
                                           outcome.viewport_model_bbox_min[1],
                                           outcome.viewport_model_bbox_min[2]})},
            {"max", nlohmann::json::array({outcome.viewport_model_bbox_max[0],
                                           outcome.viewport_model_bbox_max[1],
                                           outcome.viewport_model_bbox_max[2]})}};
    }
    return result;
}
