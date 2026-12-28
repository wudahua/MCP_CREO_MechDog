#include "pch.h"
#include "generic_api.h"
#include "surface_measure.h"
#include <ProCurve.h>
// spatial_curve.cpp — FEAT-100 / BUG-399: 3D spatial curves from point lists
// (in-memory PRO_INTF_NEUTRAL cubic B-spline with zero external IBL link),
// two-projection sketches (PRO_CURVE_TYPE_TWO_PROJ), and surface-UV point
// prototypes.
//
// Contract: docs/development/G5-NATIVE-CONTRACT.md §4.4.1 (every measurement
// ships its unit context, never fabricates zero on failure).
//
// Included by generic.cpp after project_curve.cpp / surface_curvature.cpp.
#include "spatial_curve_math.h"
#include <ProATB.h>
#include <ProCurvedata.h>
#include <ProDatumdata.h>
#include <ProDtmCrv.h>
#include <ProGeomitem.h>
#include <ProImportfeat.h>
#include <ProIntfData.h>
#include <ProSurface.h>
#include <ProUvStat.h>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

struct SpatialCurveCandidate {
    int id = -1;
    ProEnttype ent_type = PRO_ENT_NONE;
    bool composite = false;
    ProCurve curve = nullptr;
    MeasurementOutcome length;
    bool endpoints_known = false;
    ProVector start_pt{};
    ProVector end_pt{};
};

static std::vector<SpatialCurveCandidate> collect_spatial_curves(ProFeature &feat,
                                                                 const MillimeterScale &scale) {
    J raw_ids = J::array();
    ProError visit_code =
        ProFeatureGeomitemVisit(&feat, PRO_CURVE, collect_geom_ids, nullptr, &raw_ids);
    if (visit_code || raw_ids.empty())
        return {};
    std::vector<SpatialCurveCandidate> out;
    for (const auto &entry : raw_ids) {
        SpatialCurveCandidate c;
        c.id = entry.at("id").get<int>();
        if (ProCurveInit((ProSolid)board, c.id, &c.curve) != PRO_TK_NO_ERROR || !c.curve)
            continue;
        ProEnttype type = PRO_ENT_NONE;
        if (ProCurveTypeGet(c.curve, &type) == PRO_TK_NO_ERROR) {
            c.ent_type = type;
            c.composite = (type == PRO_ENT_CMP_CRV);
        }
        c.length = curve_length_native(c.curve);
        if (curve_endpoints_native(c.curve).available && scale.known) {
            c.endpoints_known = true;
            for (int i = 0; i < 3; i++) {
                c.start_pt[i] = curve_endpoint_start[i];
                c.end_pt[i] = curve_endpoint_end[i];
            }
        }
        out.push_back(c);
    }
    return out;
}

static void measure_point_errors_against_curve(ProCurve curve,
                                               const std::vector<std::array<double, 3>> &pts_mm,
                                               const MillimeterScale &scale, J &errors_out,
                                               double &max_err_mm, bool &errors_ok) {
    errors_out = J::array();
    max_err_mm = 0.0;
    errors_ok = false;
    if (!curve || !scale.known)
        return;
    bool all_ok = true;
    for (const auto &p_mm : pts_mm) {
        ProVector xyz_native = {p_mm[0] / scale.scale, p_mm[1] / scale.scale,
                                p_mm[2] / scale.scale};
        double param = 0.0;
        if (ProCurveParamEval(curve, xyz_native, &param) != PRO_TK_NO_ERROR ||
            !std::isfinite(param)) {
            all_ok = false;
            errors_out.push_back(nullptr);
            continue;
        }
        ProVector on_curve = {0.0, 0.0, 0.0};
        if (ProCurveXyzdataEval(curve, param, on_curve, nullptr, nullptr) != PRO_TK_NO_ERROR) {
            all_ok = false;
            errors_out.push_back(nullptr);
            continue;
        }
        const double dx = (on_curve[0] * scale.scale) - p_mm[0];
        const double dy = (on_curve[1] * scale.scale) - p_mm[1];
        const double dz = (on_curve[2] * scale.scale) - p_mm[2];
        const double dist = std::sqrt(dx * dx + dy * dy + dz * dz);
        if (!std::isfinite(dist)) {
            all_ok = false;
            errors_out.push_back(nullptr);
            continue;
        }
        max_err_mm = std::max(max_err_mm, dist);
        errors_out.push_back(dist);
    }
    errors_ok = all_ok && !pts_mm.empty();
}

static bool is_feature_atb_linked(ProFeature &feat) {
    ProBoolean has_tim = PRO_B_FALSE;
    if (ProModelHasTIMFeature(board, &has_tim) != PRO_TK_NO_ERROR || has_tim != PRO_B_TRUE)
        return false;
    int *feat_ids = nullptr;
    if (ProModelListTIMFeatures(board, &feat_ids) != PRO_TK_NO_ERROR || !feat_ids)
        return false;
    int n = 0;
    bool linked = false;
    if (ProArraySizeGet((ProArray)feat_ids, &n) == PRO_TK_NO_ERROR) {
        for (int i = 0; i < n; ++i) {
            if (feat_ids[i] == feat.id) {
                linked = true;
                break;
            }
        }
    }
    ProArrayFree((ProArray *)&feat_ids);
    return linked;
}

struct ClosureMetrics {
    bool measured = false;
    double endpoint_gap_mm = 0.0;
    bool closure_verified = false;
    bool tangent_measured = false;
    double endpoint_tangent_angle_deg = 0.0;
    bool tangent_continuous = false;
};

static ClosureMetrics measure_curve_closure(ProCurve curve, const MillimeterScale &scale) {
    ClosureMetrics m;
    if (!curve || !scale.known || !(scale.scale > 0.0))
        return m;
    ProVector p0 = {0.0, 0.0, 0.0};
    ProVector p1 = {0.0, 0.0, 0.0};
    ProVector t0 = {0.0, 0.0, 0.0};
    ProVector t1 = {0.0, 0.0, 0.0};
    const ProError c0 = ProCurveXyzdataEval(curve, 0.0, p0, t0, nullptr);
    const ProError c1 = ProCurveXyzdataEval(curve, 1.0, p1, t1, nullptr);
    if (c0 != PRO_TK_NO_ERROR || c1 != PRO_TK_NO_ERROR)
        return m;
    const double dx = (p1[0] - p0[0]) * scale.scale;
    const double dy = (p1[1] - p0[1]) * scale.scale;
    const double dz = (p1[2] - p0[2]) * scale.scale;
    const double gap = std::sqrt(dx * dx + dy * dy + dz * dz);
    if (!std::isfinite(gap))
        return m;
    m.measured = true;
    m.endpoint_gap_mm = gap;
    m.closure_verified = (gap <= 1e-3);

    const double n0 = std::sqrt(t0[0] * t0[0] + t0[1] * t0[1] + t0[2] * t0[2]);
    const double n1 = std::sqrt(t1[0] * t1[0] + t1[1] * t1[1] + t1[2] * t1[2]);
    if (std::isfinite(n0) && std::isfinite(n1) && n0 > 1e-12 && n1 > 1e-12) {
        double cos_ang = (t0[0] * t1[0] + t0[1] * t1[1] + t0[2] * t1[2]) / (n0 * n1);
        cos_ang = std::clamp(cos_ang, -1.0, 1.0);
        constexpr double kRadToDeg = 180.0 / 3.14159265358979323846;
        m.endpoint_tangent_angle_deg = std::acos(cos_ang) * kRadToDeg;
        m.tangent_measured = true;
        m.tangent_continuous = m.closure_verified && (m.endpoint_tangent_angle_deg <= 1.0);
    }
    return m;
}

static ProFeature create_curve_in_memory_neutral(
    const std::string &label, const mechdog::spatial_curve_math::NormalizedCurvePoints &norm,
    const MillimeterScale &scale) {
    using namespace mechdog::spatial_curve_math;
    if (!scale.known || !(scale.scale > 0.0))
        throw std::runtime_error("curve_from_points requires a known model length unit scale");

    const ClampedCubicBspline bs = fit_clamped_cubic_bspline(norm.points, norm.closed);

    ProIntfData *intf_data = nullptr;
    ProError code = ProIntfDataAlloc(&intf_data);
    if (code != PRO_TK_NO_ERROR || !intf_data)
        throw std::runtime_error("ProIntfDataAlloc failed with code " + std::to_string((int)code));

    ProCurvedata *curve_data = nullptr;
    ProDatumdata *datum_data = nullptr;
    double *knots_arr = nullptr;
    ProPoint3d *cpts_arr = nullptr;

    auto cleanup_temp = [&]() {
        if (knots_arr) {
            ProArrayFree((ProArray *)&knots_arr);
            knots_arr = nullptr;
        }
        if (cpts_arr) {
            ProArrayFree((ProArray *)&cpts_arr);
            cpts_arr = nullptr;
        }
        if (curve_data) {
            ProCurvedataFree(curve_data);
            curve_data = nullptr;
        }
        if (datum_data) {
            ProDatumdataMemoryFree(datum_data);
            datum_data = nullptr;
        }
        if (intf_data) {
            ProIntfDataFree(intf_data);
            intf_data = nullptr;
        }
    };

    try {
        double min_x = 1e300, min_y = 1e300, min_z = 1e300;
        double max_x = -1e300, max_y = -1e300, max_z = -1e300;
        for (const auto &p : bs.control_pts) {
            min_x = std::min(min_x, p[0] / scale.scale);
            min_y = std::min(min_y, p[1] / scale.scale);
            min_z = std::min(min_z, p[2] / scale.scale);
            max_x = std::max(max_x, p[0] / scale.scale);
            max_y = std::max(max_y, p[1] / scale.scale);
            max_z = std::max(max_z, p[2] / scale.scale);
        }
        const double pad =
            std::max(1e-3, 0.01 * std::max({max_x - min_x, max_y - min_y, max_z - min_z, 1.0}));
        ProOutline outline = {{min_x - pad, min_y - pad, min_z - pad},
                              {max_x + pad, max_y + pad, max_z + pad}};
        code = ProIntfDataAccuracytypeSet(intf_data, PRO_ACCU_RELATIVE);
        if (code != PRO_TK_NO_ERROR)
            throw std::runtime_error("ProIntfDataAccuracytypeSet failed: " +
                                     std::to_string((int)code));
        code = ProIntfDataAccuracySet(intf_data, 0.0012);
        if (code != PRO_TK_NO_ERROR)
            throw std::runtime_error("ProIntfDataAccuracySet failed: " + std::to_string((int)code));
        code = ProIntfDataOutlineSet(intf_data, outline);
        if (code != PRO_TK_NO_ERROR)
            throw std::runtime_error("ProIntfDataOutlineSet failed: " + std::to_string((int)code));

        code = ProCurvedataAlloc(&curve_data);
        if (code != PRO_TK_NO_ERROR || !curve_data)
            throw std::runtime_error("ProCurvedataAlloc failed: " + std::to_string((int)code));

        if (bs.is_line) {
            Pro3dPnt e1 = {bs.control_pts[0][0] / scale.scale, bs.control_pts[0][1] / scale.scale,
                           bs.control_pts[0][2] / scale.scale};
            Pro3dPnt e2 = {bs.control_pts[1][0] / scale.scale, bs.control_pts[1][1] / scale.scale,
                           bs.control_pts[1][2] / scale.scale};
            code = ProLinedataInit(e1, e2, curve_data);
            if (code != PRO_TK_NO_ERROR)
                throw std::runtime_error("ProLinedataInit failed: " + std::to_string((int)code));
        } else {
            const int n_knots = static_cast<int>(bs.knots.size());
            const int n_cpts = static_cast<int>(bs.control_pts.size());
            code = ProArrayAlloc(n_knots, sizeof(double), 1, (ProArray *)&knots_arr);
            if (code != PRO_TK_NO_ERROR || !knots_arr)
                throw std::runtime_error("ProArrayAlloc(knots) failed: " +
                                         std::to_string((int)code));
            code = ProArrayAlloc(n_cpts, sizeof(ProPoint3d), 1, (ProArray *)&cpts_arr);
            if (code != PRO_TK_NO_ERROR || !cpts_arr)
                throw std::runtime_error("ProArrayAlloc(cpts) failed: " +
                                         std::to_string((int)code));
            for (int i = 0; i < n_knots; ++i)
                knots_arr[i] = bs.knots[static_cast<std::size_t>(i)];
            for (int i = 0; i < n_cpts; ++i) {
                cpts_arr[i][0] = bs.control_pts[static_cast<std::size_t>(i)][0] / scale.scale;
                cpts_arr[i][1] = bs.control_pts[static_cast<std::size_t>(i)][1] / scale.scale;
                cpts_arr[i][2] = bs.control_pts[static_cast<std::size_t>(i)][2] / scale.scale;
            }
            code = ProBsplinedataInit(bs.degree, knots_arr, nullptr, cpts_arr, n_knots, n_cpts,
                                      curve_data);
            if (code != PRO_TK_NO_ERROR)
                throw std::runtime_error("ProBsplinedataInit failed: " + std::to_string((int)code));
        }

        ProDatumobject datum_obj{};
        code = ProDatumCurvedataInit(curve_data, &datum_obj);
        if (code != PRO_TK_NO_ERROR)
            throw std::runtime_error("ProDatumCurvedataInit failed: " + std::to_string((int)code));

        code = ProDatumdataAlloc(&datum_data);
        if (code != PRO_TK_NO_ERROR || !datum_data)
            throw std::runtime_error("ProDatumdataAlloc failed: " + std::to_string((int)code));

        ProName datum_name{};
        const std::wstring wlabel = wide(label);
        wcsncpy_s(datum_name, PRO_NAME_SIZE, wlabel.c_str(), _TRUNCATE);
        code = ProDatumdataInit(1, PRO_CURVE, datum_name, &datum_obj, datum_data);
        if (code != PRO_TK_NO_ERROR)
            throw std::runtime_error("ProDatumdataInit failed: " + std::to_string((int)code));

        // ProIntfDataDatumAppend takes ownership of datum_data (and embedded curve arrays).
        code = ProIntfDataDatumAppend(intf_data, datum_data);
        if (code != PRO_TK_NO_ERROR)
            throw std::runtime_error("ProIntfDataDatumAppend failed: " + std::to_string((int)code));
        datum_data = nullptr;
        curve_data = nullptr;
        knots_arr = nullptr;
        cpts_arr = nullptr;

        ProIntfDataSource source{};
        code = ProIntfDataSourceInit(PRO_INTF_NEUTRAL, intf_data, &source);
        if (code != PRO_TK_NO_ERROR)
            throw std::runtime_error("ProIntfDataSourceInit(PRO_INTF_NEUTRAL) failed: " +
                                     std::to_string((int)code));

        ProFeature feat{};
        code = ProImportfeatCreate((ProSolid)board, &source, nullptr, nullptr, &feat);
        ProIntfDataSourceClean(&source);
        ProIntfDataFree(intf_data);
        intf_data = nullptr;

        if (code != PRO_TK_NO_ERROR)
            throw std::runtime_error("ProImportfeatCreate(PRO_INTF_NEUTRAL) failed with code " +
                                     std::to_string((int)code));

        ProModelitem item{};
        if (ProModelitemInit(board, feat.id, PRO_FEATURE, &item) == PRO_TK_NO_ERROR)
            ProModelitemNameSet(&item, const_cast<wchar_t *>(wlabel.c_str()));

        return feat;
    } catch (...) {
        cleanup_temp();
        throw;
    }
}

void generic_curve_from_points(const J &op) {
    const std::string label = op.at("label").get<std::string>();
    const J &raw_pts = op.at("points");
    if (!raw_pts.is_array() || raw_pts.size() < 2)
        throw std::runtime_error("curve_from_points requires at least 2 [x,y,z] points");
    const bool closed = op.value("closed", false);

    std::vector<std::array<double, 3>> pts_mm;
    pts_mm.reserve(raw_pts.size());
    for (const auto &pt : raw_pts) {
        if (!pt.is_array() || pt.size() != 3)
            throw std::runtime_error("curve_from_points points must be [x,y,z] arrays");
        const double x = pt[0].get<double>();
        const double y = pt[1].get<double>();
        const double z = pt[2].get<double>();
        if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z))
            throw std::runtime_error("curve_from_points coordinates must be finite");
        pts_mm.push_back({x, y, z});
    }

    const auto norm = mechdog::spatial_curve_math::normalize_spatial_curve_points(pts_mm, closed);
    auto units = inspect_length_units(board);
    auto scale = length_scale_to_mm(board, units);
    ProFeature feat = create_curve_in_memory_neutral(label, norm, scale);

    auto candidates = collect_spatial_curves(feat, scale);
    if (candidates.empty())
        throw std::runtime_error("curve_from_points created feature " + std::to_string(feat.id) +
                                 " but produced no curve geometry item");

    const SpatialCurveCandidate *chosen = &candidates[0];
    for (const auto &c : candidates) {
        if (!c.composite) {
            chosen = &c;
            break;
        }
    }

    const ClosureMetrics closure = measure_curve_closure(chosen->curve, scale);
    if (closed && (!closure.measured || !closure.closure_verified)) {
        std::ostringstream oss;
        oss << "curve_from_points requested closed=true but measured endpoint_gap_mm=";
        if (closure.measured)
            oss << closure.endpoint_gap_mm;
        else
            oss << "unavailable";
        throw std::runtime_error(oss.str());
    }

    const bool atb_linked = is_feature_atb_linked(feat);

    J curve_ids = J::array();
    for (const auto &c : candidates)
        curve_ids.push_back(c.id);

    J errors_mm = J::array();
    double max_err_mm = 0.0;
    bool errors_ok = false;
    measure_point_errors_against_curve(chosen->curve, norm.points, scale, errors_mm, max_err_mm,
                                       errors_ok);

    J details = {{"op", "curve_from_points"},
                 {"label", label},
                 {"feature_id", (int)feat.id},
                 {"curve_id", chosen->id},
                 {"curve_ids", curve_ids},
                 {"point_count", (int)pts_mm.size()},
                 {"closed", closed},
                 {"closed_requested", closed},
                 {"input_repeated_start", norm.input_repeated_start},
                 {"endpoint_gap_mm", closure.measured ? J(closure.endpoint_gap_mm) : J(nullptr)},
                 {"closure_verified", closure.closure_verified},
                 {"tangent_continuous",
                  closure.tangent_measured ? J(closure.tangent_continuous) : J(nullptr)},
                 {"endpoint_tangent_angle_deg",
                  closure.tangent_measured ? J(closure.endpoint_tangent_angle_deg) : J(nullptr)},
                 {"implementation", "ProImportfeatCreate(PRO_INTF_NEUTRAL)"},
                 {"external_reference", false},
                 {"atb_linked", atb_linked},
                 {"temp_ibl_removed", nullptr},
                 {"unit_name", units.length.name[0] ? J(utf8(units.length.name)) : J(nullptr)},
                 {"length_scale_to_mm", scale.known ? J(scale.scale) : J(nullptr)},
                 {"curve_length_mm", chosen->length.available && scale.known
                                         ? J(chosen->length.value * scale.scale)
                                         : J(nullptr)},
                 {"endpoints_mm", chosen->endpoints_known
                                      ? J(J::array({xyz_json(chosen->start_pt, scale),
                                                    xyz_json(chosen->end_pt, scale)}))
                                      : J(nullptr)},
                 {"max_point_error_mm", errors_ok ? J(max_err_mm) : J(nullptr)},
                 {"point_errors_mm", errors_mm},
                 {"parametric_point_edit_supported", false}};
    remember(op, feat, {{"curve_points_spec", {{"points", op["points"]}, {"closed", closed}}}});
    stage_operation_result(details);
}

void generic_curve_two_projections(const J &op) {
    const std::string label = op.at("label").get<std::string>();
    const std::string first_sketch = op.at("first_sketch").get<std::string>();
    const std::string second_sketch = op.at("second_sketch").get<std::string>();
    if (first_sketch == second_sketch)
        throw std::runtime_error("curve_two_projections requires two distinct sketches");

    ProFeature f1 = feature(first_sketch);
    ProFeature f2 = feature(second_sketch);
    ProSelection sel1 = selection(f1.id, PRO_FEATURE);
    ProSelection sel2 = selection(f2.id, PRO_FEATURE);

    ProElement root = node(nullptr, PRO_E_FEATURE_TREE);
    integer(root, PRO_E_FEATURE_TYPE, PRO_FEAT_CURVE);
    integer(root, PRO_E_CURVE_TYPE, PRO_CURVE_TYPE_TWO_PROJ);
    text(root, PRO_E_STD_FEATURE_NAME, wide(label).c_str());
    integer(root, PRO_E_CRV_IP_REF_TYPE, PRO_CURVE_TYPE_TWO_PROJ);
    ref(node(node(root, PRO_E_CRV_IP_COMP_SEC1), PRO_E_STD_SECTION), PRO_E_SEC_USE_SKETCH, sel1);
    ref(node(node(root, PRO_E_CRV_IP_COMP_SEC2), PRO_E_STD_SECTION), PRO_E_SEC_USE_SKETCH, sel2);
    ProSelectionFree(&sel1);
    ProSelectionFree(&sel2);

    ProFeature feat = create(root);
    ProFeatStatus status = PRO_FEAT_INVALID;
    CK(ProFeatureStatusGet(&feat, &status));
    if (status != PRO_FEAT_ACTIVE)
        throw std::runtime_error("curve_two_projections regeneration failed (feature_status=" +
                                 std::to_string((int)status) +
                                 ", feature_id=" + std::to_string((int)feat.id) + ")");

    auto units = inspect_length_units(board);
    auto scale = length_scale_to_mm(board, units);
    auto candidates = collect_spatial_curves(feat, scale);
    if (candidates.empty())
        throw std::runtime_error("curve_two_projections produced no curve geometry item");

    std::vector<const SpatialCurveCandidate *> simple_branches;
    J all_ids = J::array();
    J branch_records = J::array();
    for (const auto &c : candidates) {
        all_ids.push_back(c.id);
        if (!c.composite) {
            simple_branches.push_back(&c);
            branch_records.push_back(
                {{"curve_id", c.id},
                 {"length_mm",
                  c.length.available && scale.known ? J(c.length.value * scale.scale) : J(nullptr)},
                 {"endpoints_mm", c.endpoints_known ? J(J::array({xyz_json(c.start_pt, scale),
                                                                  xyz_json(c.end_pt, scale)}))
                                                    : J(nullptr)}});
        }
    }

    const int branch_count =
        simple_branches.empty() ? (int)candidates.size() : (int)simple_branches.size();
    const bool multiple_branches = branch_count > 1;
    const SpatialCurveCandidate *primary =
        simple_branches.empty() ? &candidates[0] : simple_branches[0];

    J details = {{"op", "curve_two_projections"},
                 {"label", label},
                 {"first_sketch", first_sketch},
                 {"second_sketch", second_sketch},
                 {"feature_id", (int)feat.id},
                 {"curve_id", primary->id},
                 {"curve_ids", all_ids},
                 {"branch_count", branch_count},
                 {"multiple_branches", multiple_branches},
                 {"branch_notice",
                  multiple_branches
                      ? J("Two-projection intersection produced multiple curve branches; inspect "
                          "branches[] and curve_ids to pick the intended branch")
                      : J(nullptr)},
                 {"branches", branch_records},
                 {"curve_length_mm", primary->length.available && scale.known
                                         ? J(primary->length.value * scale.scale)
                                         : J(nullptr)},
                 {"unit_name", units.length.name[0] ? J(utf8(units.length.name)) : J(nullptr)},
                 {"length_scale_to_mm", scale.known ? J(scale.scale) : J(nullptr)},
                 {"associative_to_sketches", true}};
    stage_operation_result(details);
}

void generic_curve_from_surface_uv(const J &op) {
    const std::string label = op.at("label").get<std::string>();
    const J &surf_ref = op.at("surface");
    if (!surf_ref.is_object() || surf_ref.value("kind", "") != "surface" ||
        !surf_ref.contains("id") || !surf_ref.at("id").is_number_integer())
        throw std::runtime_error("curve_from_surface_uv surface must be {kind:\"surface\",id:N}");
    const int surface_id = surf_ref.at("id").get<int>();
    const J &raw_uv = op.at("uv_points");
    if (!raw_uv.is_array() || raw_uv.size() < 2)
        throw std::runtime_error("curve_from_surface_uv requires at least 2 [u,v] points");
    const bool closed = op.value("closed", false);

    ProSurface surf = nullptr;
    if (ProSurfaceInit((ProSolid)board, surface_id, &surf) != PRO_TK_NO_ERROR || !surf)
        throw std::runtime_error("curve_from_surface_uv could not resolve surface " +
                                 std::to_string(surface_id));

    auto units = inspect_length_units(board);
    auto scale = length_scale_to_mm(board, units);
    if (!scale.known || !(scale.scale > 0.0))
        throw std::runtime_error("curve_from_surface_uv requires a known model length unit scale");

    std::vector<std::array<double, 3>> pts_mm;
    pts_mm.reserve(raw_uv.size());
    int outside_count = 0;
    for (const auto &uv_item : raw_uv) {
        if (!uv_item.is_array() || uv_item.size() != 2)
            throw std::runtime_error("curve_from_surface_uv uv_points must be [u,v] arrays");
        ProUvParam uv = {uv_item[0].get<double>(), uv_item[1].get<double>()};
        if (!std::isfinite(uv[0]) || !std::isfinite(uv[1]))
            throw std::runtime_error("curve_from_surface_uv UV coordinates must be finite");
        ProUvStatus uv_stat = PRO_UV_OUTSIDE;
        if (ProSurfaceUvpntVerify((ProSolid)board, surf, uv, &uv_stat) == PRO_TK_NO_ERROR &&
            uv_stat != PRO_UV_INSIDE)
            outside_count++;
        ProVector xyz{}, d1[2]{}, d2[3]{}, nrm{};
        const ProError eval_code = ProSurfaceXyzdataEval(surf, uv, xyz, d1, d2, nrm);
        if (eval_code != PRO_TK_NO_ERROR)
            throw std::runtime_error("ProSurfaceXyzdataEval failed at UV with code " +
                                     std::to_string((int)eval_code));
        pts_mm.push_back({xyz[0] * scale.scale, xyz[1] * scale.scale, xyz[2] * scale.scale});
    }

    const auto norm = mechdog::spatial_curve_math::normalize_spatial_curve_points(pts_mm, closed);
    ProFeature feat = create_curve_in_memory_neutral(label, norm, scale);
    auto candidates = collect_spatial_curves(feat, scale);
    if (candidates.empty())
        throw std::runtime_error("curve_from_surface_uv produced no curve geometry item");

    const SpatialCurveCandidate *chosen = &candidates[0];
    for (const auto &c : candidates) {
        if (!c.composite) {
            chosen = &c;
            break;
        }
    }

    const ClosureMetrics closure = measure_curve_closure(chosen->curve, scale);
    if (closed && (!closure.measured || !closure.closure_verified)) {
        std::ostringstream oss;
        oss << "curve_from_surface_uv requested closed=true but measured endpoint_gap_mm=";
        if (closure.measured)
            oss << closure.endpoint_gap_mm;
        else
            oss << "unavailable";
        throw std::runtime_error(oss.str());
    }

    const bool atb_linked = is_feature_atb_linked(feat);

    J errors_mm = J::array();
    double max_err_mm = 0.0;
    bool errors_ok = false;
    measure_point_errors_against_curve(chosen->curve, norm.points, scale, errors_mm, max_err_mm,
                                       errors_ok);

    J details = {
        {"op", "curve_from_surface_uv"},
        {"prototype", true},
        {"label", label},
        {"surface_id", surface_id},
        {"feature_id", (int)feat.id},
        {"curve_id", chosen->id},
        {"uv_point_count", (int)pts_mm.size()},
        {"outside_contour_count", outside_count},
        {"closed", closed},
        {"closed_requested", closed},
        {"input_repeated_start", norm.input_repeated_start},
        {"endpoint_gap_mm", closure.measured ? J(closure.endpoint_gap_mm) : J(nullptr)},
        {"closure_verified", closure.closure_verified},
        {"tangent_continuous",
         closure.tangent_measured ? J(closure.tangent_continuous) : J(nullptr)},
        {"endpoint_tangent_angle_deg",
         closure.tangent_measured ? J(closure.endpoint_tangent_angle_deg) : J(nullptr)},
        {"implementation", "ProImportfeatCreate(PRO_INTF_NEUTRAL)"},
        {"external_reference", false},
        {"atb_linked", atb_linked},
        {"max_point_error_mm", errors_ok ? J(max_err_mm) : J(nullptr)},
        {"curve_length_mm",
         chosen->length.available ? J(chosen->length.value * scale.scale) : J(nullptr)},
        {"associative_to_parent_surface", false},
        {"prototype_note",
         "Creo TOOLKIT has no documented parametric UV-point-list curve-on-surface tree; "
         "this prototype evaluates UV on the target surface into an in-memory PRO_INTF_NEUTRAL "
         "datum curve (no external IBL link), so cross-seam spans are not bridged and "
         "parent-surface edits do not update the curve"}};
    stage_operation_result(details);
}
