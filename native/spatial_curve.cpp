#include "pch.h"
#include "generic_api.h"
#include "surface_measure.h"
#include <ProCurve.h>
#include <ProEdge.h>
#include <ProFeature.h>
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
#include "toolkit_raii.h"
#include "wireframe_chain_math.h"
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
#include <limits>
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
                                                                 const MillimeterScale &scale,
                                                                 bool strict = false) {
    J raw_ids = J::array();
    ProError visit_code =
        ProFeatureGeomitemVisit(&feat, PRO_CURVE, collect_geom_ids, nullptr, &raw_ids);
    if (strict && visit_code != PRO_TK_NO_ERROR && visit_code != PRO_TK_E_NOT_FOUND)
        CK(visit_code);
    if (visit_code || raw_ids.empty())
        return {};
    std::vector<SpatialCurveCandidate> out;
    for (const auto &entry : raw_ids) {
        SpatialCurveCandidate c;
        c.id = entry.at("id").get<int>();
        const auto init_code = ProCurveInit((ProSolid)board, c.id, &c.curve);
        if (strict && (init_code != PRO_TK_NO_ERROR || !c.curve))
            throw std::runtime_error("INTERSECT_BRANCH_INCOMPLETE ProCurveInit code=" +
                                     std::to_string(init_code));
        if (init_code != PRO_TK_NO_ERROR || !c.curve)
            continue;
        ProEnttype type = PRO_ENT_NONE;
        const auto type_code = ProCurveTypeGet(c.curve, &type);
        if (strict && type_code != PRO_TK_NO_ERROR)
            throw std::runtime_error("INTERSECT_BRANCH_INCOMPLETE ProCurveTypeGet code=" +
                                     std::to_string(type_code));
        if (type_code == PRO_TK_NO_ERROR) {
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

// FEAT-271 Task 2.1 probe-only native branches.
//
// These functions are NOT published MCP capabilities. Each entry checks a
// job-scoped permit in request.json (top-level native_probe_permit_ops plus
// new=true) that Python general.submit writes only for allow_unavailable_probe_ops
// on model_id=None. Plan JSON cannot carry an operation-level permit (StrictModel
// extra='forbid'). All refusal codes and measurements are logged as JSON lines
// starting with TASK21_ and thrown so the runner rolls back the job checkpoint.
namespace {

using mechdog::wireframe_math::BranchCandidate;
using mechdog::wireframe_math::BranchReport;
using mechdog::wireframe_math::ChainReport;
using mechdog::wireframe_math::SegmentInput;

constexpr const char *kTask21SdkIntersect =
    "ProDtmCrv.h:144-234 (INTERSECT tree & Table 2), 686-728 (ProCurveType / ProCrvIpSelType); "
    "Creo 10 protkdoc/manual0/Datum_curves.html#Intersect Curves";
constexpr const char *kTask21SdkOffset =
    "ProDtmCrv.h:331-445 (PRO_E_CRV_OFFS_* tree & Table 3, OFFSET_IN_QUILT unsupported note); "
    "Datum_curves.html#Curve Offset Normal to a Surface (lines 387-488)";

bool task21_probe_permitted(const std::string &kind) {
    if (kind != "intersect_curve" && kind != "surface_curve_offset" &&
        kind != "project_curve_chain" && kind != "wireframe_chain_loft")
        return false;
    try {
        std::ifstream in(generic_job + L"\\request.json", std::ios::binary);
        if (!in)
            return false;
        J req;
        in >> req;
        if (!req.is_object() || !req.contains("model") || !req["model"].is_object())
            return false;
        const J &model = req["model"];
        if (model.value("status", std::string()) != "new" || !model.contains("part_file") ||
            !model["part_file"].is_null() || model.value("revision", -1) != 0)
            return false;
        if (!req.contains("native_probe_permit_ops") || !req["native_probe_permit_ops"].is_array())
            return false;
        for (const auto &name : req["native_probe_permit_ops"]) {
            if (name.is_string() && name.get<std::string>() == kind)
                return true;
        }
    } catch (const std::exception &) {
        return false;
    }
    return false;
}

void task21_require_probe_permit(const J &op, const std::string &kind) {
    if (task21_probe_permitted(kind))
        return;
    J diag = {{"code", "TASK21_PROBE_NOT_AUTHORIZED"},
              {"op", kind},
              {"label", op.value("label", std::string())},
              {"native_executed", false},
              {"reason",
               "probe-only op requires general.submit(allow_unavailable_probe_ops=...) on a new "
               "model (model_id=None -> request.model.status=='new', part_file=null, revision=0); "
               "plan JSON and manifest operations cannot self-authorize"}};
    log("TASK21_PROBE_REFUSAL=%s\n", diag.dump().c_str());
    throw std::runtime_error("TASK21_PROBE_NOT_AUTHORIZED: " + kind +
                             " lacks an explicit new-model job probe permit");
}

J task21_point_json(const ProVector &p, const MillimeterScale &scale) {
    if (!scale.known)
        return nullptr;
    return J::array({p[0] * scale.scale, p[1] * scale.scale, p[2] * scale.scale});
}

bool task21_tangent_unit(ProCurve curve, double t, std::array<double, 3> &out) {
    ProVector xyz = {0.0, 0.0, 0.0}, d1 = {0.0, 0.0, 0.0};
    if (!curve || ProCurveXyzdataEval(curve, t, xyz, d1, nullptr) != PRO_TK_NO_ERROR)
        return false;
    const double n = std::sqrt(d1[0] * d1[0] + d1[1] * d1[1] + d1[2] * d1[2]);
    if (!(n > 1e-12) || !std::isfinite(n))
        return false;
    out = {d1[0] / n, d1[1] / n, d1[2] / n};
    return true;
}

J task21_unit_json(const std::array<double, 3> &u, bool ok) {
    if (!ok)
        return nullptr;
    return J::array({u[0], u[1], u[2]});
}

J task21_chord_unit_json(const std::array<double, 3> &a, const std::array<double, 3> &b) {
    std::array<double, 3> u{};
    if (!mechdog::wireframe_math::chord_unit3(a, b, u))
        return nullptr;
    return task21_unit_json(u, true);
}

J task21_chain_json(const ChainReport &r) {
    J components = nullptr;
    if (r.component_indices_known) {
        components = J::array();
        for (const auto &c : r.component_indices)
            components.push_back(c);
    }
    J branch_vertex = nullptr;
    if (r.branch_vertex_known) {
        if (r.code == "CHAIN_JUNCTION_AMBIGUOUS") {
            branch_vertex = {{"point_mm", r.branch_vertex_mm},
                             {"component_diameter_mm", r.branch_vertex_diameter_mm},
                             {"incident_indices", r.branch_vertex_incident_indices}};
        } else {
            branch_vertex = {{"point_mm", r.branch_vertex_mm},
                             {"degree", r.branch_vertex_degree},
                             {"incident_indices", r.branch_vertex_incident_indices}};
        }
    }
    J self_crossing = nullptr;
    if (r.self_crossing_pair.size() == 2) {
        self_crossing = {{"pair_indices", r.self_crossing_pair},
                         {"chord_distance_mm", r.self_crossing_chord_distance_mm}};
    }
    J gaps = nullptr;
    J members = nullptr;
    if (r.passed) {
        gaps = r.junction_gaps_mm;
        members = J::array();
        for (const auto &m : r.members) {
            members.push_back({{"index", m.index},
                               {"kind", m.kind},
                               {"id", m.id},
                               {"reversed", m.reversed},
                               {"direction", m.direction}});
        }
    }
    J relation = nullptr;
    J closed_val = nullptr;
    if (r.endpoint_relation_known) {
        relation = r.endpoint_relation();
        closed_val = r.closed;
    }
    J failure_index = r.failure_index >= 0 ? J(r.failure_index) : J(nullptr);
    J conflict_pos = r.conflict_position >= 0 ? J(r.conflict_position) : J(nullptr);
    J suggested = r.suggested_order_indices.empty() ? J(nullptr) : J(r.suggested_order_indices);
    return {{"status", r.passed ? "passed" : "failed"},
            {"passed", r.passed},
            {"code", r.code},
            {"message", r.message},
            {"units", "mm"},
            {"basis", "native_model_measured_endpoints_converted_to_mm"},
            {"tolerance_mm", r.tolerance_mm >= 0.0 ? J(r.tolerance_mm) : J(nullptr)},
            {"closed_required", r.closed_required},
            {"endpoint_relation", relation},
            {"closed", closed_val},
            {"component_count", r.component_count >= 0 ? J(r.component_count) : J(nullptr)},
            {"closure_gap_mm", r.closure_gap_known ? J(r.closure_gap_mm) : J(nullptr)},
            {"open_end_nearest_gap_mm",
             r.open_end_nearest_gap_mm >= 0.0 ? J(r.open_end_nearest_gap_mm) : J(nullptr)},
            {"min_cross_component_gap_mm",
             r.min_cross_component_gap_mm >= 0.0 ? J(r.min_cross_component_gap_mm) : J(nullptr)},
            {"components", components},
            {"failure_index", failure_index},
            {"conflict_position", conflict_pos},
            {"branch_vertex", branch_vertex},
            {"self_crossing", self_crossing},
            {"junction_gaps_mm", gaps},
            {"members", members},
            {"suggested_order_indices", suggested},
            {"start_mm", r.endpoints_mm_known ? J(r.start_mm) : J(nullptr)},
            {"end_mm", r.endpoints_mm_known ? J(r.end_mm) : J(nullptr)},
            {"global_reversal_equivalent", r.global_reversal_equivalent},
            {"never_reorders", true},
            {"never_merges", true}};
}

J task21_branch_report_json(const BranchReport &br, const J &branch_records) {
    J selected_records = J::array();
    for (int idx : br.selected_indices) {
        if (idx >= 0 && static_cast<std::size_t>(idx) < branch_records.size())
            selected_records.push_back(branch_records[static_cast<std::size_t>(idx)]);
    }
    return {{"passed", br.passed},
            {"code", br.code},
            {"message", br.message},
            {"branch_count", br.branch_count},
            {"multiple_branches", br.multiple_branches},
            {"ambiguous", br.ambiguous},
            {"unique_branch_resolved", br.unique_branch_resolved},
            {"never_merged", br.never_merged},
            {"selected_indices", br.selected_indices},
            {"selected_curve_ids", br.selected_curve_ids},
            {"selected_branches", selected_records},
            {"distances_mm", br.distances_known ? J(br.distances_mm) : J(nullptr)},
            {"margin_gap_mm", br.margin_gap_known ? J(br.margin_gap_mm) : J(nullptr)}};
}

J task21_branch_records(const std::vector<SpatialCurveCandidate> &cands,
                        const MillimeterScale &scale, std::vector<BranchCandidate> *pure_out) {
    J records = J::array();
    if (pure_out)
        pure_out->clear();
    for (const auto &c : cands) {
        if (c.composite)
            continue;
        const bool have_mm = c.endpoints_known && scale.known;
        BranchCandidate bc;
        bc.curve_id = c.id;
        bc.length_known = c.length.available && scale.known;
        bc.length_mm = bc.length_known ? c.length.value * scale.scale : 0.0;
        J start_mm = nullptr, end_mm = nullptr, mid_mm = nullptr;
        if (have_mm) {
            const auto s =
                std::array<double, 3>{c.start_pt[0] * scale.scale, c.start_pt[1] * scale.scale,
                                      c.start_pt[2] * scale.scale};
            const auto e = std::array<double, 3>{
                c.end_pt[0] * scale.scale, c.end_pt[1] * scale.scale, c.end_pt[2] * scale.scale};
            bc.start_mm = s;
            bc.end_mm = e;
            const auto m = mechdog::wireframe_math::midpoint3(s, e);
            start_mm = {s[0], s[1], s[2]};
            end_mm = {e[0], e[1], e[2]};
            mid_mm = {m[0], m[1], m[2]};
        } else {
            const double nan = std::numeric_limits<double>::quiet_NaN();
            bc.start_mm = {nan, nan, nan};
            bc.end_mm = {nan, nan, nan};
        }
        std::array<double, 3> tan0{}, tan1{};
        bool tan0_ok = false, tan1_ok = false;
        if (have_mm) {
            ProCurve crv = nullptr;
            if (ProCurveInit((ProSolid)board, c.id, &crv) == PRO_TK_NO_ERROR) {
                tan0_ok = task21_tangent_unit(crv, 0.0, tan0);
                tan1_ok = task21_tangent_unit(crv, 1.0, tan1);
            }
        }
        records.push_back(
            {{"curve_id", c.id},
             {"start_mm", start_mm},
             {"end_mm", end_mm},
             {"chord_midpoint_mm", mid_mm},
             {"chord_unit", have_mm ? task21_chord_unit_json(bc.start_mm, bc.end_mm) : J(nullptr)},
             {"length_mm", bc.length_known ? J(bc.length_mm) : J(nullptr)},
             {"length_known", bc.length_known},
             {"start_tangent_unit", task21_unit_json(tan0, tan0_ok)},
             {"end_tangent_unit", task21_unit_json(tan1, tan1_ok)},
             {"direction",
              {{"convention", "curve_parameter_start_to_end"},
               {"parameter_start_mm", start_mm},
               {"parameter_end_mm", end_mm},
               {"start_tangent_unit", task21_unit_json(tan0, tan0_ok)},
               {"end_tangent_unit", task21_unit_json(tan1, tan1_ok)},
               {"chord_unit",
                have_mm ? task21_chord_unit_json(bc.start_mm, bc.end_mm) : J(nullptr)}}},
             {"never_merged", true}});
        if (pure_out)
            pure_out->push_back(bc);
    }
    return records;
}

BranchReport task21_run_branch_policy(const J &op, const std::vector<BranchCandidate> &bcands) {
    const std::string policy = op.value("branch_policy", std::string("all_branches"));
    const double margin = op.value("selection_margin_mm", 0.5);
    std::array<double, 3> near_pt{};
    const std::array<double, 3> *near_ptr = nullptr;
    if (op.contains("near_point_mm") && op["near_point_mm"].is_array() &&
        op["near_point_mm"].size() == 3) {
        for (int i = 0; i < 3; ++i)
            near_pt[i] = op["near_point_mm"][i].get<double>();
        near_ptr = &near_pt;
    }
    return mechdog::wireframe_math::select_intersect_branches(bcands, policy, near_ptr, margin);
}

J task21_release_numeric_json() {
    int rel = 0;
    const ProError code = ProEngineerReleaseNumericversionGet(&rel);
    return (code == PRO_TK_NO_ERROR) ? J(rel) : J(nullptr);
}

struct Task21ElementGuard {
    ProElement e = nullptr;
    ~Task21ElementGuard() {
        if (e)
            ProElementFree(&e);
    }
};

ProError task21_collect_ids_cb(ProModelitem *item, ProError status, ProAppData data) {
    auto *ids = static_cast<std::vector<int> *>(data);
    if (status != PRO_TK_NO_ERROR || !item || !ids)
        return PRO_TK_NO_ERROR;
    ids->push_back(item->id);
    return PRO_TK_NO_ERROR;
}

// Resolve {kind:'curve',id}, {kind:'edge',id} or {kind:'feature',id|label} (single
// PRO_CURVE feature) into a real PRO_CURVE / PRO_EDGE geomitem and measure endpoints
// in native units (caller converts to mm with scale.scale).
struct Task21MemberGeom {
    std::string kind;
    int id = -1;
    ProVector start{}, end{};
    bool endpoints_known = false;
    bool length_known = false;
    double length_native = 0.0;
};

Task21MemberGeom task21_resolve_member(const J &m) {
    Task21MemberGeom out;
    const std::string kind = m.value("kind", std::string());
    ProModelitem probe{};
    if (kind == "feature") {
        ProFeature f = feature(m.contains("label") ? m.at("label") : m.at("id"));
        std::vector<int> ids;
        const ProError code =
            ProFeatureGeomitemVisit(&f, PRO_CURVE, task21_collect_ids_cb, nullptr, &ids);
        if (code != PRO_TK_NO_ERROR || ids.size() != 1) {
            throw std::runtime_error(
                "TASK21_FEATURE_REF_NOT_SINGLE_CURVE: feature reference " + m.dump() +
                " resolved to " + std::to_string(ids.size()) + " PRO_CURVE items (visit code " +
                std::to_string((int)code) +
                "); pass a single curve feature label or a {kind:'curve',id:N}");
        }
        out.kind = "curve";
        out.id = ids.front();
    } else if (kind == "curve" || kind == "edge") {
        out.kind = kind;
        out.id = m.at("id").get<int>();
    } else {
        throw std::runtime_error("TASK21_MEMBER_KIND_INVALID: unsupported member kind " + kind);
    }
    if (out.id < 0 || ProModelitemInit(board, out.id, out.kind == "curve" ? PRO_CURVE : PRO_EDGE,
                                       &probe) != PRO_TK_NO_ERROR)
        throw std::runtime_error("TASK21_MEMBER_NOT_FOUND: " + out.kind + " id " +
                                 std::to_string(out.id) + " is not a model geometry item");
    if (out.kind == "curve") {
        ProCurve crv = nullptr;
        if (ProCurveInit((ProSolid)board, out.id, &crv) != PRO_TK_NO_ERROR || !crv)
            throw std::runtime_error("TASK21_CURVE_INIT_FAILED: ProCurveInit failed for id " +
                                     std::to_string(out.id));
        const auto ends = curve_endpoints_native(crv);
        out.endpoints_known = ends.available;
        if (ends.available) {
            for (int i = 0; i < 3; ++i) {
                out.start[i] = curve_endpoint_start[i];
                out.end[i] = curve_endpoint_end[i];
            }
        }
        const auto len = curve_length_native(crv);
        out.length_known = len.available;
        out.length_native = len.available ? len.value : 0.0;
    } else {
        ProEdge edge = nullptr;
        if (ProEdgeInit((ProSolid)board, out.id, &edge) != PRO_TK_NO_ERROR || !edge)
            throw std::runtime_error("TASK21_EDGE_INIT_FAILED: ProEdgeInit failed for id " +
                                     std::to_string(out.id));
        const ProError e0 = ProEdgeXyzdataEval(edge, 0.0, out.start, nullptr, nullptr, nullptr);
        const ProError e1 = ProEdgeXyzdataEval(edge, 1.0, out.end, nullptr, nullptr, nullptr);
        out.endpoints_known = (e0 == PRO_TK_NO_ERROR && e1 == PRO_TK_NO_ERROR);
        double len = 0.0;
        if (ProEdgeLengthEval(edge, &len) == PRO_TK_NO_ERROR && std::isfinite(len) && len >= 0.0) {
            out.length_known = true;
            out.length_native = len;
        }
    }
    return out;
}

ProCurve task21_curve_handle_from_ref(const J &ref, int &curve_id_out) {
    if (ref.at("kind").get<std::string>() == "feature") {
        ProFeature f = feature(ref.contains("label") ? ref.at("label") : ref.at("id"));
        std::vector<int> ids;
        const ProError code =
            ProFeatureGeomitemVisit(&f, PRO_CURVE, task21_collect_ids_cb, nullptr, &ids);
        if (code != PRO_TK_NO_ERROR || ids.size() != 1) {
            throw std::runtime_error(
                "SURFACE_OFFSET_SOURCE_AMBIGUOUS: source feature reference resolved to " +
                std::to_string(ids.size()) +
                " PRO_CURVE items; pass one curve_from_points feature or {kind:'curve',id:N}");
        }
        curve_id_out = ids.front();
    } else {
        curve_id_out = ref.at("id").get<int>();
    }
    selection(curve_id_out, PRO_CURVE); // throws if not a valid PRO_CURVE item
    ProCurve crv = nullptr;
    if (curve_id_out < 0 || ProCurveInit((ProSolid)board, curve_id_out, &crv) != PRO_TK_NO_ERROR ||
        !crv)
        throw std::runtime_error("SURFACE_OFFSET_SOURCE_NOT_CURVE: source is not a PRO_CURVE item");
    return crv;
}

} // namespace

void generic_intersect_curve(const J &op) {
    const std::string label = op.at("label").get<std::string>();
    task21_require_probe_permit(op, "intersect_curve");
    const auto units = inspect_length_units(board);
    const auto scale = length_scale_to_mm(board, units);
    if (!scale.known || scale.scale <= 0.0)
        throw std::runtime_error(
            "INTERSECT_LENGTH_SCALE_UNKNOWN: length_scale_to_mm unknown; refusing mm conversion");

    const std::string mode = op.value("mode", std::string("quilt_quilt"));
    const std::string dp_sel_type =
        op.value("datum_plane_selection_type", std::string("datum_plane"));
    ProSelection sel1 = resolve(op.at("first"));
    ProModelitem item1{};
    CK(ProSelectionModelitemGet(sel1, &item1));
    if (item1.type != PRO_QUILT) {
        throw std::runtime_error("INTERSECT_FIRST_NOT_QUILT: first reference resolved to ProType " +
                                 std::to_string((int)item1.type) + " (expected PRO_QUILT)");
    }

    Task21ElementGuard root_guard{node(nullptr, PRO_E_FEATURE_TREE)};
    ProElement root = root_guard.e;
    integer(root, PRO_E_FEATURE_TYPE, PRO_FEAT_CURVE);
    integer(root, PRO_E_CURVE_TYPE, PRO_CURVE_TYPE_INTSRF);
    text(root, PRO_E_STD_FEATURE_NAME, wide(label).c_str());
    integer(root, PRO_E_CRV_IP_REF_TYPE, PRO_CURVE_TYPE_INTSRF);

    ProElement one = node(root, PRO_E_CRV_IP_COMP_REF1);
    ref(one, PRO_E_CRV_IP_REF1, sel1);
    integer(one, PRO_E_CRV_IP_REF_SEL1_TYPE, PRO_CURVE_TYPE_WHOLE);

    if (mode == "quilt_quilt") {
        ProSelection sel2 = resolve(op.at("second"));
        ProModelitem item2{};
        CK(ProSelectionModelitemGet(sel2, &item2));
        if (item2.type != PRO_QUILT) {
            throw std::runtime_error(
                "INTERSECT_SECOND_NOT_QUILT: second reference resolved to ProType " +
                std::to_string((int)item2.type) + " (expected PRO_QUILT)");
        }
        ProElement two = node(root, PRO_E_CRV_IP_COMP_REF2);
        ref(two, PRO_E_CRV_IP_REF2, sel2);
        integer(two, PRO_E_CRV_IP_REF_SEL2_TYPE, PRO_CURVE_TYPE_WHOLE);
    } else {
        ProSelection plane_sel = resolve(op.at("second"));
        ProModelitem plane_item{};
        CK(ProSelectionModelitemGet(plane_sel, &plane_item));
        ProElement two = node(root, PRO_E_CRV_IP_COMP_REF2);
        if (dp_sel_type == "surface") {
            // ProDtmCrv.h Table 2: PRO_SURFACE selections use MULTIPLE_SEL even for one surface.
            J refs = J::array({{{"kind", "surface"}, {"id", plane_item.id}}});
            set_refs(node(two, PRO_E_CRV_IP_REF2), refs);
            integer(two, PRO_E_CRV_IP_REF_SEL2_TYPE, PRO_CURVE_TYPE_MULTIPLE_SEL);
        } else {
            throw std::runtime_error(
                "INTERSECT_WHOLE_DATUM_UNSUPPORTED: Creo 10 ProModelitemInit(PRO_DATUM_PLANE) "
                "returned -23; explicitly select surface");
        }
    }

    log("TASK21_INTERSECT_TREE_PLAN={\"label\":\"%s\",\"mode\":\"%s\","
        "\"datum_plane_selection_type\":\"%s\"}\n",
        label.c_str(), mode.c_str(), dp_sel_type.c_str());
    ProFeature feat{};
    try {
        feat = create(root);
    } catch (const std::exception &e) {
        stage_operation_result({{"op", "intersect_curve"},
                                {"label", label},
                                {"code", "INTERSECT_CREATE_FAILED"},
                                {"mode", mode},
                                {"datum_plane_selection_type", dp_sel_type},
                                {"error", e.what()}});
        throw;
    }

    ProFeatStatus status = PRO_FEAT_INVALID;
    CK(ProFeatureStatusGet(&feat, &status));
    auto candidates = collect_spatial_curves(feat, scale, true);
    int composite_count = 0;
    J all_ids = J::array();
    std::vector<SpatialCurveCandidate> simple;
    for (const auto &c : candidates) {
        all_ids.push_back(c.id);
        if (c.composite)
            ++composite_count;
        else
            simple.push_back(c);
    }
    if (simple.empty()) {
        stage_operation_result({{"op", "intersect_curve"},
                                {"label", label},
                                {"code", "INTERSECT_NO_SIMPLE_BRANCHES"},
                                {"feature_id", (int)feat.id},
                                {"feature_status", (int)status},
                                {"geometry_item_count", (int)candidates.size()},
                                {"composite_wrapper_count", composite_count},
                                {"geometry_ids", all_ids},
                                {"branch_count", nullptr},
                                {"branches", J::array()}});
        throw std::runtime_error(
            "INTERSECT_NO_SIMPLE_BRANCHES: intersect curve feature produced 0 simple PRO_CURVE "
            "branches (total geometry items=" +
            std::to_string(candidates.size()) +
            ", composite wrappers=" + std::to_string(composite_count) + ")");
    }

    std::vector<BranchCandidate> bcands;
    J branch_records = task21_branch_records(simple, scale, &bcands);
    bool all_endpoints_known = true;
    for (const auto &c : simple)
        all_endpoints_known = all_endpoints_known && c.endpoints_known;
    BranchReport br;
    if (!all_endpoints_known) {
        br.branch_count = (int)simple.size();
        br.multiple_branches = br.branch_count > 1;
        br.ambiguous = true;
        br.code = "INTERSECT_BRANCH_ENDPOINTS_UNKNOWN";
        br.message = "one or more branch endpoint evaluations failed; refusing to invent endpoints";
    } else {
        br = task21_run_branch_policy(op, bcands);
    }

    const std::string policy = op.value("branch_policy", std::string("all_branches"));
    const bool unique_ok = br.passed && br.unique_branch_resolved && !br.selected_curve_ids.empty();
    J curve_id = unique_ok ? J(br.selected_curve_ids.front()) : J(nullptr);
    J details = {
        {"op", "intersect_curve"},
        {"label", label},
        {"mode", mode},
        {"datum_plane_selection_type", mode == "quilt_datum_plane" ? J(dp_sel_type) : J(nullptr)},
        {"sdk_basis", kTask21SdkIntersect},
        {"feature_id", (int)feat.id},
        {"feature_status", (int)status},
        {"branch_policy", policy},
        {"branch_count", (int)simple.size()},
        {"multiple_branches", (int)simple.size() > 1},
        {"ambiguous", br.ambiguous},
        {"unique_branch_resolved", unique_ok},
        {"never_merged", true},
        {"composite_wrapper_count", composite_count},
        {"geometry_ids", all_ids},
        {"branches", branch_records},
        {"branch_selection", task21_branch_report_json(br, branch_records)},
        {"selected_curve_ids", br.selected_curve_ids},
        {"selected_indices", br.selected_indices},
        // Single convenience curve_id is ONLY populated when uniquely resolved.
        // Multi-branch all_branches leaves curve_id=null so callers cannot pick [0] blindly.
        {"curve_id", curve_id},
        {"length_scale_to_mm", scale.known ? J(scale.scale) : J(nullptr)},
        {"release_numeric", task21_release_numeric_json()},
        {"associative_to_sources", nullptr}};
    remember(op, feat, {{"branch_count", (int)simple.size()}});
    stage_operation_result(details);

    if (status != PRO_FEAT_ACTIVE) {
        throw std::runtime_error("INTERSECT_FEATURE_NOT_ACTIVE: ProFeatureStatusGet=" +
                                 std::to_string((int)status));
    }
    if (!br.passed) {
        log("TASK21_BRANCH_REFUSAL=%s\n",
            task21_branch_report_json(br, branch_records).dump().c_str());
        throw std::runtime_error("INTERSECT_BRANCH_CONTRACT_REFUSED: " + br.code + ": " +
                                 br.message);
    }
}

struct Task21QuiltSurfaceIds {
    std::vector<int> ids;
    bool visit_ok = true;
};

ProError task21_quilt_surface_cb(ProSurface surface, ProError status, ProAppData data) {
    auto *acc = static_cast<Task21QuiltSurfaceIds *>(data);
    if (status) {
        acc->visit_ok = false;
        return PRO_TK_NO_ERROR;
    }
    int id = -1;
    if (!ProSurfaceIdGet(surface, &id))
        acc->ids.push_back(id);
    return PRO_TK_NO_ERROR;
}

// Resolve the surface argument of PRO_CURVE_TYPE_OFFSET (PRO_OFFSET_FROM_SURFACE) to a
// genuine PRO_SURFACE selection. A quilt/quilt_feature argument is accepted only when it
// owns exactly one PRO_SURFACE; multi-face quilts fail closed so callers pick explicitly.
ProSelection task21_offset_surface_selection(const J &srf) {
    const std::string kind = srf.at("kind").get<std::string>();
    if (kind == "surface") {
        return selection(srf.at("id").get<int>(), PRO_SURFACE);
    }
    if (kind == "feature_face") {
        ProSelection s = resolve(srf);
        ProModelitem item{};
        CK(ProSelectionModelitemGet(s, &item));
        if (item.type != PRO_SURFACE) {
            ProSelectionFree(&s);
            throw std::runtime_error("SURFACE_OFFSET_FEATURE_FACE_NOT_SURFACE: resolved type=" +
                                     std::to_string((int)item.type));
        }
        return s;
    }
    int quilt_id = -1;
    if (kind == "quilt") {
        quilt_id = srf.at("id").get<int>();
    } else if (kind == "quilt_feature") {
        ProFeature qf = feature(srf.at("label"));
        J qids = J::array();
        CK(ProFeatureGeomitemVisit(&qf, PRO_QUILT, collect_geom_ids, nullptr, &qids));
        if (qids.size() != 1 || !qids[0].contains("id"))
            throw std::runtime_error("SURFACE_OFFSET_QUILT_FEATURE_AMBIGUOUS: feature does not own "
                                     "exactly one PRO_QUILT");
        quilt_id = qids[0]["id"].get<int>();
    } else {
        throw std::runtime_error("SURFACE_OFFSET_SURFACE_KIND_UNSUPPORTED: kind=" + kind);
    }
    ProQuilt q = nullptr;
    CK(ProQuiltInit((ProSolid)board, quilt_id, &q));
    Task21QuiltSurfaceIds members;
    const ProError visit = ProQuiltSurfaceVisit(q, task21_quilt_surface_cb, nullptr, &members);
    if (visit != PRO_TK_NO_ERROR || !members.visit_ok)
        throw std::runtime_error("SURFACE_OFFSET_QUILT_VISIT_FAILED: code=" +
                                 std::to_string((int)visit));
    if (members.ids.size() != 1) {
        throw std::runtime_error(
            "SURFACE_OFFSET_QUILT_SURFACE_NOT_UNIQUE: quilt surface count=" +
            std::to_string(members.ids.size()) +
            "; pass explicit {\"kind\":\"feature_face\",\"feature\":\"<label>\",\"face\":...} "
            "or {\"kind\":\"surface\",\"id\":...}");
    }
    return selection(members.ids[0], PRO_SURFACE);
}

void generic_surface_curve_offset(const J &op) {
    const std::string label = op.at("label").get<std::string>();
    task21_require_probe_permit(op, "surface_curve_offset");
    const auto units = inspect_length_units(board);
    const auto scale = length_scale_to_mm(board, units);
    if (!scale.known || scale.scale <= 0.0)
        throw std::runtime_error(
            "SURFACE_OFFSET_LENGTH_SCALE_UNKNOWN: length_scale_to_mm unknown; refusing conversion");
    if (op.value("offset_semantics", std::string()) != "kernel_normal_to_surface")
        throw std::runtime_error(
            "SURFACE_OFFSET_SEMANTICS_UNSUPPORTED: only kernel_normal_to_surface is eligible");

    int src_curve_id = -1;
    ProCurve src_crv = task21_curve_handle_from_ref(op.at("source"), src_curve_id);
    ProSelection curve_sel = selection(src_curve_id, PRO_CURVE);
    ProSelection surface_sel = task21_offset_surface_selection(op.at("surface"));
    ProModelitem srf_item{};
    CK(ProSelectionModelitemGet(surface_sel, &srf_item));

    const double distance_mm = op.at("distance_mm").get<double>();
    const double native_dist = distance_mm / scale.scale;
    const std::string side = op.value("side", std::string("positive"));
    const int flip_val = side == "negative" ? PRO_OFFSET_DIR_FLIP_FLIP : PRO_OFFSET_DIR_FLIP_OK;
    const std::string variant = op.value("tree_variant", std::string("minimal"));
    if (!(native_dist > 0.0) || !std::isfinite(native_dist))
        throw std::runtime_error("SURFACE_OFFSET_DISTANCE_INVALID: non-positive native distance");

    Task21ElementGuard root_guard{node(nullptr, PRO_E_FEATURE_TREE)};
    ProElement root = root_guard.e;
    integer(root, PRO_E_FEATURE_TYPE, PRO_FEAT_CURVE);
    integer(root, PRO_E_CURVE_TYPE, PRO_CURVE_TYPE_OFFSET);
    text(root, PRO_E_STD_FEATURE_NAME, wide(label).c_str());
    integer(root, PRO_E_CRV_OFFS_FEAT_TYPE, PRO_OFFSET_FROM_SURFACE);
    ref(root, PRO_E_CRV_OFFS_SRF_REF, surface_sel);
    integer(root, PRO_E_CRV_OFFS_DIR_FLIP, flip_val);
    ref(root, PRO_E_CRV_OFFS_CRV_REF, curve_sel);
    real(root, PRO_E_DATUM_CURVE_OFFSET_VAL, native_dist);
    if (variant == "with_st_end")
        integer(root, PRO_E_CRV_OFFS_ST_END, PRO_OFFSET_ST_GRAPH);

    ProFeature feat{};
    try {
        feat = create(root);
    } catch (const std::exception &e) {
        stage_operation_result({{"op", "surface_curve_offset"},
                                {"label", label},
                                {"code", "SURFACE_OFFSET_CREATE_FAILED"},
                                {"tree_variant", variant},
                                {"offset_semantics", "kernel_normal_to_surface"},
                                {"error", e.what()}});
        throw;
    }

    ProFeatStatus status = PRO_FEAT_INVALID;
    CK(ProFeatureStatusGet(&feat, &status));
    auto candidates = collect_spatial_curves(feat, scale, true);
    std::vector<SpatialCurveCandidate> simple;
    int composite_count = 0;
    for (const auto &c : candidates) {
        if (c.composite)
            ++composite_count;
        else
            simple.push_back(c);
    }
    std::vector<BranchCandidate> bcands;
    J branch_records = task21_branch_records(simple, scale, &bcands);
    bool endpoints_ok = !simple.empty();
    for (const auto &c : simple)
        endpoints_ok = endpoints_ok && c.endpoints_known;
    BranchReport br;
    if (!endpoints_ok) {
        br.branch_count = (int)simple.size();
        br.multiple_branches = br.branch_count > 1;
        br.ambiguous = true;
        br.code = "SURFACE_OFFSET_BRANCH_ENDPOINTS_UNKNOWN";
        br.message = "offset branch endpoints could not be measured; refusing unknown-as-zero";
    } else {
        br = task21_run_branch_policy(op, bcands);
    }

    // Geometric readback only: 3D projection distances to the result curve are NOT
    // geodesic or on-surface distance proofs, and are labelled as such.
    J sample_distances_mm = J::array();
    const bool unique_ok =
        br.passed && br.unique_branch_resolved && br.selected_indices.size() == 1;
    const auto *selected = unique_ok ? &simple.at(br.selected_indices.front()) : nullptr;
    bool samples_ok = unique_ok;
    double max_sample_distance_mm = 0.0;
    if (selected) {
        ProCurve result_crv = nullptr;
        const int selected_curve_id = selected->id;
        if (ProCurveInit((ProSolid)board, selected_curve_id, &result_crv) == PRO_TK_NO_ERROR &&
            result_crv) {
            for (int k = 0; k < 5; ++k) {
                const double t = 0.25 * static_cast<double>(k);
                ProVector sp{}, rp{};
                double param = 0.0;
                if (ProCurveXyzdataEval(src_crv, t, sp, nullptr, nullptr) != PRO_TK_NO_ERROR ||
                    ProCurveParamEval(result_crv, sp, &param) != PRO_TK_NO_ERROR ||
                    ProCurveXyzdataEval(result_crv, param, rp, nullptr, nullptr) !=
                        PRO_TK_NO_ERROR) {
                    sample_distances_mm.push_back(nullptr);
                    samples_ok = false;
                    continue;
                }
                const double d = std::sqrt((rp[0] - sp[0]) * (rp[0] - sp[0]) +
                                           (rp[1] - sp[1]) * (rp[1] - sp[1]) +
                                           (rp[2] - sp[2]) * (rp[2] - sp[2])) *
                                 scale.scale;
                sample_distances_mm.push_back(d);
                max_sample_distance_mm = std::max(max_sample_distance_mm, d);
            }
        } else {
            for (int k = 0; k < 5; ++k)
                sample_distances_mm.push_back(nullptr);
            samples_ok = false;
        }
    }

    J details = {{"op", "surface_curve_offset"},
                 {"label", label},
                 {"sdk_basis", kTask21SdkOffset},
                 {"offset_semantics", "kernel_normal_to_surface"},
                 {"offset_semantics_description",
                  "Creo kernel normal-to-surface offset (PRO_CURVE_TYPE_OFFSET / "
                  "PRO_OFFSET_FROM_SURFACE); distance_mm is the kernel offset value in mm, NOT "
                  "geodesic distance and NOT on-surface arc length"},
                 {"geodesic_verified", false},
                 {"on_surface_offset_verified", false},
                 {"tree_variant", variant},
                 {"feature_id", (int)feat.id},
                 {"feature_status", (int)status},
                 {"source_curve_id", src_curve_id},
                 {"surface_ref_type", (int)srf_item.type},
                 {"requested_distance_mm", distance_mm},
                 {"native_offset_value", native_dist},
                 {"side", side},
                 {"dir_flip_value", flip_val},
                 {"length_scale_to_mm", scale.known ? J(scale.scale) : J(nullptr)},
                 {"branch_count", (int)simple.size()},
                 {"multiple_branches", (int)simple.size() > 1},
                 {"composite_wrapper_count", composite_count},
                 {"unique_branch_resolved", unique_ok},
                 {"never_merged", true},
                 {"branches", branch_records},
                 {"branch_selection", task21_branch_report_json(br, branch_records)},
                 {"selected_curve_ids", br.selected_curve_ids},
                 {"curve_id", unique_ok ? J(br.selected_curve_ids.front()) : J(nullptr)},
                 {"release_numeric", task21_release_numeric_json()},
                 {"curve_length_mm", (selected && selected->length.available && scale.known)
                                         ? J(selected->length.value * scale.scale)
                                         : J(nullptr)},
                 {"sample_parameters", {0.0, 0.25, 0.5, 0.75, 1.0}},
                 {"sample_3d_projection_distances_mm", sample_distances_mm},
                 {"max_sample_3d_projection_distance_mm",
                  samples_ok ? J(max_sample_distance_mm) : J(nullptr)},
                 {"projection_distance_note",
                  "3D point-to-curve projection distances only; they never establish geodesic "
                  "or on-surface offset semantics"},
                 {"associative_to_sources", nullptr}};
    remember(op, feat, {{"branch_count", (int)simple.size()}});
    stage_operation_result(details);

    if (status != PRO_FEAT_ACTIVE) {
        throw std::runtime_error("SURFACE_OFFSET_FEATURE_NOT_ACTIVE: ProFeatureStatusGet=" +
                                 std::to_string((int)status));
    }
    if (!br.passed) {
        log("TASK21_BRANCH_REFUSAL=%s\n",
            task21_branch_report_json(br, branch_records).dump().c_str());
        throw std::runtime_error("SURFACE_OFFSET_BRANCH_CONTRACT_REFUSED: " + br.code + ": " +
                                 br.message);
    }
}

void generic_project_curve_chain(const J &op) {
    const std::string label = op.at("label").get<std::string>();
    task21_require_probe_permit(op, "project_curve_chain");

    // Fail-Closed by construction: native Project curve has NO documented element
    // tree in C TOOLKIT. PRO_CURVE_TYPE_PROJECTED is 'Reserved for future use' in
    // ProDtmCrv.h and Datum_curves.html lists Project under 'Other Datum Curve Types'
    // with no element-tree access. Do NOT assemble PRO_E_PROJ_CRV_* / PRO_E_COPYTRIM_*
    // guesses (7 candidate layouts already failed ProFeatureCreate with -1 on
    // 2026-11-04). Only report which numeric IDs exist in this binary's SDK headers.
    J ids_present = J::object();
#ifdef PRO_E_PROJ_CRV_CURVE
    ids_present["PRO_E_PROJ_CRV_CURVE"] = (int)PRO_E_PROJ_CRV_CURVE;
#else
    ids_present["PRO_E_PROJ_CRV_CURVE"] = nullptr;
#endif
#ifdef PRO_E_PROJ_CRV_SURFS
    ids_present["PRO_E_PROJ_CRV_SURFS"] = (int)PRO_E_PROJ_CRV_SURFS;
#else
    ids_present["PRO_E_PROJ_CRV_SURFS"] = nullptr;
#endif
#ifdef PRO_E_PROJ_CRV_DIR
    ids_present["PRO_E_PROJ_CRV_DIR"] = (int)PRO_E_PROJ_CRV_DIR;
#else
    ids_present["PRO_E_PROJ_CRV_DIR"] = nullptr;
#endif
#ifdef PRO_E_PROJ_CRV_PROJ_TYPE
    ids_present["PRO_E_PROJ_CRV_PROJ_TYPE"] = (int)PRO_E_PROJ_CRV_PROJ_TYPE;
#else
    ids_present["PRO_E_PROJ_CRV_PROJ_TYPE"] = nullptr;
#endif
#ifdef PRO_E_PROJ_CRV_ONESRF_REF
    ids_present["PRO_E_PROJ_CRV_ONESRF_REF"] = (int)PRO_E_PROJ_CRV_ONESRF_REF;
#else
    ids_present["PRO_E_PROJ_CRV_ONESRF_REF"] = nullptr;
#endif
#ifdef PRO_E_COPYTRIM_CURVES
    ids_present["PRO_E_COPYTRIM_CURVES"] = (int)PRO_E_COPYTRIM_CURVES;
#else
    ids_present["PRO_E_COPYTRIM_CURVES"] = nullptr;
#endif
#ifdef PRO_E_COPYTRIM_SURFS
    ids_present["PRO_E_COPYTRIM_SURFS"] = (int)PRO_E_COPYTRIM_SURFS;
#else
    ids_present["PRO_E_COPYTRIM_SURFS"] = nullptr;
#endif
#ifdef PRO_E_COPYTRIM_DIR
    ids_present["PRO_E_COPYTRIM_DIR"] = (int)PRO_E_COPYTRIM_DIR;
#else
    ids_present["PRO_E_COPYTRIM_DIR"] = nullptr;
#endif
    J diag = {
        {"code", "PROJECT_CURVE_CHAIN_ELEMENT_TREE_UNAVAILABLE"},
        {"op", "project_curve_chain"},
        {"label", label},
        {"feature_created", false},
        {"native_tree_attempted", false},
        {"source_member_count",
         op.at("source_chain").is_array() ? (int)op.at("source_chain").size() : -1},
        {"target_count", op.at("targets").is_array() ? (int)op.at("targets").size() : -1},
        {"pro_curve_type_projected_reserved_value", 8},
        {"sdk_evidence",
         "ProDtmCrv.h ProCurveType: PRO_CURVE_TYPE_PROJECTED=8 Reserved for future use; "
         "Creo 10 protkdoc/manual0/Datum_curves.html lines 768-784 'Other Datum Curve Types': "
         "'Copy, Project, Boundary Offset' do not provide element tree access; "
         "ProElemId.h defines PRO_E_PROJ_CRV_* IDs without a published parent tree"},
        {"element_ids_in_compiled_sdk", ids_present},
        {"next_probe_step",
         "capture GUI Project Curve feature trees via ProFeatureElemtreeExtract on Creo 10 "
         "reference models before writing any creation tree"}};
    log("TASK21_PROJECT_CURVE_CHAIN_REFUSAL=%s\n", diag.dump().c_str());
    stage_operation_result(diag);
    throw std::runtime_error(
        "PROJECT_CURVE_CHAIN_ELEMENT_TREE_UNAVAILABLE: native Project curve has no documented C "
        "TOOLKIT element tree (PRO_CURVE_TYPE_PROJECTED=8 reserved; Project excluded in "
        "Datum_curves.html); refusing to guess PRO_E_PROJ_CRV_* tree; public project_curve remains "
        "single-curve/single-quilt swept-surface route");
}

namespace {

struct Task21PointOnSurfacesCtx {
    std::vector<ProSurface> surfaces;
};

ProError task21_collect_surfaces_cb(ProModelitem *item, ProError status, ProAppData data) {
    auto *ctx = static_cast<Task21PointOnSurfacesCtx *>(data);
    if (status != PRO_TK_NO_ERROR || !item || !ctx)
        return PRO_TK_NO_ERROR;
    ProSurface surf = nullptr;
    if (ProSurfaceInit((ProSolid)board, item->id, &surf) == PRO_TK_NO_ERROR && surf)
        ctx->surfaces.push_back(surf);
    return PRO_TK_NO_ERROR;
}

// Closest distance in mm from an mm point to any member surface of the patch.
// Uses ProSurfaceParamEval (closest UV) + ProSurfaceXyzdataEval (closest XYZ).
bool task21_point_surface_distance_mm(const std::vector<ProSurface> &surfaces,
                                      const std::array<double, 3> &p_mm, double scale,
                                      double &best_mm_out) {
    if (surfaces.empty() || !(scale > 0.0) || !std::isfinite(scale))
        return false;
    ProVector q_native = {p_mm[0] / scale, p_mm[1] / scale, p_mm[2] / scale};
    double best_native2 = std::numeric_limits<double>::infinity();
    for (ProSurface surf : surfaces) {
        ProUvParam uv = {0.0, 0.0};
        if (ProSurfaceParamEval((ProSolid)board, surf, q_native, uv) != PRO_TK_NO_ERROR)
            continue;
        ProVector proj = {0.0, 0.0, 0.0};
        if (ProSurfaceXyzdataEval(surf, uv, proj, nullptr, nullptr, nullptr) != PRO_TK_NO_ERROR)
            continue;
        const double dx = proj[0] - q_native[0], dy = proj[1] - q_native[1],
                     dz = proj[2] - q_native[2];
        const double d2 = dx * dx + dy * dy + dz * dz;
        if (d2 < best_native2)
            best_native2 = d2;
    }
    if (!std::isfinite(best_native2))
        return false;
    best_mm_out = std::sqrt(best_native2) * scale;
    return std::isfinite(best_mm_out);
}

[[noreturn]] void task21_reject_chain(const std::string &label, const std::string &code,
                                      const std::string &why, J extra_details) {
    extra_details["code"] = code;
    extra_details["op"] = "wireframe_chain_loft";
    extra_details["label"] = label;
    extra_details["message"] = why;
    log("TASK21_CHAIN_PRECHECK_REFUSAL=%s\n", extra_details.dump().c_str());
    stage_operation_result(extra_details);
    throw std::runtime_error(code + ": " + why);
}

} // namespace

// Keep a side in one One-by-One instruction. Regenerate the collection
// before feature creation so a partial or reordered chain fails closed.
static void task21_side_collection(ProElement element, const J &members) {
    struct Resources {
        ProCollection collection = nullptr;
        ProCrvcollinstr instruction = nullptr;
        ProSelection *resolved = nullptr;
        ~Resources() {
            if (resolved)
                ProSelectionarrayFree(resolved);
            if (instruction)
                ProCrvcollinstrFree(instruction);
            if (collection)
                ProCollectionFree(&collection);
        }
    } r;
    CK(ProCrvcollectionAlloc(&r.collection));
    CK(ProCrvcollinstrAlloc(PRO_CURVCOLL_ADD_ONE_INSTR, &r.instruction));
    for (const auto &member : members) {
        mechdog::raii::ProSelectionHandle selected;
        *selected.out() = resolve(member);
        ProReference reference = nullptr;
        CK(ProSelectionToReference(selected.get(), &reference));
        CK(ProCrvcollinstrReferenceAdd(r.instruction, reference));
    }
    CK(ProCrvcollectionInstructionAdd(r.collection, r.instruction));
    int count = -1;
    CK(ProCrvcollectionRegenerate(r.collection, &r.resolved, &count));
    log("TASK21_CHAIN_REGENERATED count=%d members=%s\n", count, members.dump().c_str());
    if (!r.resolved || count != static_cast<int>(members.size()))
        throw std::runtime_error("CHAIN_REGEN_COUNT_MISMATCH");
    for (int i = 0; i < count; ++i) {
        ProModelitem item{};
        CK(ProSelectionModelitemGet(r.resolved[i], &item));
        if (item.id != members[i].at("id").get<int>() ||
            item.type != (members[i].at("kind") == "edge" ? PRO_EDGE : PRO_CURVE))
            throw std::runtime_error("CHAIN_REGEN_ORDER_MISMATCH");
    }
    CK(ProElementCollectionSet(element, r.collection));
}

void generic_wireframe_chain_loft(const J &op) {
    const std::string label = op.at("label").get<std::string>();
    task21_require_probe_permit(op, "wireframe_chain_loft");

    const auto units = inspect_length_units(board);
    const auto scale = length_scale_to_mm(board, units);
    if (!scale.known || scale.scale <= 0.0)
        throw std::runtime_error(
            "WIREFRAME_LOFT_LENGTH_SCALE_UNKNOWN: length_scale_to_mm unknown; refusing mm math");
    const double tol_mm = op.value("tolerance_mm", 0.05);
    const double verify_tol_mm = op.value("verify_tolerance_mm", 0.5);

    const J &chains = op.at("chains");
    J chain_reports_json = J::array();
    J member_refs_json = J::array();
    std::vector<ChainReport> chain_reports;
    std::vector<std::vector<SegmentInput>> rails;
    for (int ci = 0; ci < 2; ++ci) {
        std::vector<SegmentInput> segs;
        J refs = J::array();
        const J &members = chains[static_cast<std::size_t>(ci)].at("members");
        for (const auto &m : members) {
            Task21MemberGeom g = task21_resolve_member(m);
            if (!g.endpoints_known) {
                task21_reject_chain(label, "WIRE_FRAME_MEMBER_ENDPOINTS_UNKNOWN",
                                    "member endpoints could not be measured from the model; "
                                    "refusing to run topology precheck with unknown endpoints",
                                    {{"chain_index", ci},
                                     {"member_id", g.id},
                                     {"member_kind", g.kind},
                                     {"start_mm", nullptr},
                                     {"end_mm", nullptr}});
            }
            SegmentInput s;
            s.kind = g.kind;
            s.id = g.id;
            s.start_mm = {g.start[0] * scale.scale, g.start[1] * scale.scale,
                          g.start[2] * scale.scale};
            s.end_mm = {g.end[0] * scale.scale, g.end[1] * scale.scale, g.end[2] * scale.scale};
            s.direction = m.value("direction", std::string("auto"));
            segs.push_back(s);
            refs.push_back({{"kind", g.kind}, {"id", g.id}});
        }
        ChainReport cr = mechdog::wireframe_math::validate_chain(segs, tol_mm, false);
        chain_reports_json.push_back(task21_chain_json(cr));
        member_refs_json.push_back(refs);
        chain_reports.push_back(cr);
        rails.push_back(std::move(segs));
        if (!cr.passed) {
            task21_reject_chain(label, cr.code, cr.message,
                                {{"failed_chain_index", ci},
                                 {"chain_precheck", chain_reports_json},
                                 {"geometry_created", false}});
        }
    }

    // Corner pairing check: both open rails must run from the same start corner to
    // the same end corner so the 1DIR patch closes on the four-sided perimeter
    // without adding connector diagonals. Never reorders chains automatically.
    const auto &r0 = chain_reports[0];
    const auto &r1 = chain_reports[1];
    const double ss = mechdog::wireframe_math::dist3(r0.start_mm, r1.start_mm);
    const double ee = mechdog::wireframe_math::dist3(r0.end_mm, r1.end_mm);
    const double se = mechdog::wireframe_math::dist3(r0.start_mm, r1.end_mm);
    const double es = mechdog::wireframe_math::dist3(r0.end_mm, r1.start_mm);
    J pairing_gaps = {{"start_to_start_mm", ss},
                      {"end_to_end_mm", ee},
                      {"start_to_end_mm", se},
                      {"end_to_start_mm", es}};
    if (!(ss <= tol_mm && ee <= tol_mm)) {
        J advisory = J::array();
        for (auto it = r1.members.rbegin(); it != r1.members.rend(); ++it)
            advisory.push_back(it->index);
        const std::string code = (se <= tol_mm && es <= tol_mm) ? "CHAIN_RAIL_DIRECTION_MISMATCH"
                                                                : "CHAIN_RAIL_ENDPOINTS_UNPAIRED";
        const std::string why =
            (se <= tol_mm && es <= tol_mm)
                ? "chains[1] runs from chains[0]'s end corner to its start corner (anti-parallel "
                  "rails would twist the patch); submit chains[1].members in matching start->end "
                  "corner order"
                : "chain start/end corners do not pair within tolerance_mm; a closed four-sided "
                  "wireframe perimeter corner pairing is required";
        task21_reject_chain(label, code, why,
                            {{"chain_precheck", chain_reports_json},
                             {"rail_pairing_gaps_mm", pairing_gaps},
                             {"advisory_reverse_order_chain1_indices", advisory},
                             {"geometry_created", false}});
    }

    const auto perimeter = mechdog::wireframe_math::validate_perimeter(rails[0], rails[1], tol_mm);
    if (!perimeter.passed)
        task21_reject_chain(label, perimeter.code, perimeter.message,
                            {{"chain_precheck", chain_reports_json},
                             {"perimeter", task21_chain_json(perimeter)},
                             {"geometry_created", false}});

#if defined(PRO_E_BNBLN_CURVES) && defined(PRO_E_BNBLN_1DIR) && defined(PRO_E_BNBLN_DIR_CURVES) && \
    defined(PRO_E_BNBLN_2DIR)
#ifndef PRO_E_DTM_SRF_TYPE_BND_BLEND
#define PRO_E_DTM_SRF_TYPE_BND_BLEND 11
#endif
    Task21ElementGuard root_guard{node(nullptr, PRO_E_FEATURE_TREE)};
    ProElement root = root_guard.e;
    integer(root, PRO_E_FEATURE_TYPE, PRO_FEAT_DATUM_SURF);
    integer(root, PRO_E_FEATURE_FORM, PRO_USE_SURFS);
    integer(root, PRO_E_DTM_SRF_TYPE, PRO_E_DTM_SRF_TYPE_BND_BLEND);
    text(root, PRO_E_STD_FEATURE_NAME, wide(label).c_str());
    ProElement curves = node(root, PRO_E_BNBLN_CURVES);
    // A->...->B->C and A->D->...->C. A single direction with shared ends
    // triggered a Creo 10 traceback. Separate opposite sides into two directions.
    J ab = member_refs_json[0], dc = member_refs_json[1];
    const J bc = ab.back(), ad = dc.front();
    ab.erase(ab.end() - 1);
    dc.erase(dc.begin());
    auto add_pair = [&](int direction_id, const J &first, const J &second) {
        ProElement direction = node(curves, direction_id);
        ProElement holders = node(direction, PRO_E_BNBLN_DIR_CURVES);
        for (const J *members : {&first, &second}) {
            ProElement holder = node(holders, PRO_E_STD_CHAIN_HOLDER);
            task21_side_collection(node(holder, PRO_E_STD_CURVE_COLLECTION_APPL), *members);
        }
    };
    add_pair(PRO_E_BNBLN_1DIR, ab, dc);
    add_pair(PRO_E_BNBLN_2DIR, J::array({ad}), J::array({bc}));
    log("TASK21_TWO_DIR sections=%s,%s guides=%s,%s\n", ab.dump().c_str(), dc.dump().c_str(),
        ad.dump().c_str(), bc.dump().c_str());

    const J release = task21_release_numeric_json();
    if (release.is_null() || release == 42) {
        task21_reject_chain(
            label, "WIREFRAME_TREE_COMPLETION_UNVERIFIED",
            "The chain selections regenerated, but Creo 10 rejected complete creation and "
            "original-tree completion. Extracted-tree redefinition is unsafe.",
            {{"release_numeric", release},
             {"chain_precheck", chain_reports_json},
             {"perimeter", task21_chain_json(perimeter)},
             {"section_members", J::array({ab, dc})},
             {"guide_members", J::array({ad, bc})},
             {"collection_regenerated", true},
             {"geometry_created", false}});
    }
    // Creo 10 crashed while completing the extracted tree for both layouts.
    // Use only the original creation tree (surface_loft BUG-135). Direct complete
    // creation returned -1 for both collection encodings on this host.
    J completion_diag = J::object();
    ProFeature feat{};
    try {
        ProModelitem solid_item{};
        CK(ProMdlToModelitem(board, &solid_item));
        mechdog::raii::ProSelectionHandle solid_sel;
        CK(ProSelectionAlloc(nullptr, &solid_item, solid_sel.out()));
        mechdog::raii::ProArrayHandle<ProFeatureCreateOptions> create_opts;
        CK(create_opts.allocate(1));
        create_opts[0] = PRO_FEAT_CR_INCOMPLETE_FEAT;
        ProErrorlist create_errors{};
        const ProError create_code = ProFeatureWithoptionsCreate(
            solid_sel.get(), root, create_opts.get(), PRO_REGEN_NO_FLAGS, &feat, &create_errors);
        errors(create_errors);
        completion_diag["create_code"] = (int)create_code;
        completion_diag["create_element_error_count"] = (int)create_errors.error_number;
        completion_diag["completion_path"] = "original_tree";
        log("TASK21_INITIAL_CREATE=%s\n", completion_diag.dump().c_str());
        if (create_code != PRO_TK_NO_ERROR || create_errors.error_number) {
            completion_diag["feature_error"] = feature_error_report(
                "ProFeatureWithoptionsCreate", create_code, "wireframe_chain_loft");
            throw std::runtime_error(
                "WIREFRAME_CHAIN_LOFT_CREATE_FAILED ProFeatureWithoptionsCreate code=" +
                std::to_string((int)create_code));
        }
        ProBoolean pending = PRO_B_FALSE;
        CK(ProFeatureIsIncomplete(&feat, &pending));
        completion_diag["incomplete_at_create"] = pending == PRO_B_TRUE;
        if (pending == PRO_B_TRUE) {
            create_opts[0] = PRO_FEAT_CR_NO_OPTS;
            ProErrorlist re_errors{};
            log("TASK21_COMPLETE_ORIGINAL_TREE feature=%d\n", feat.id);
            const auto rc = ProFeatureWithoptionsRedefine(nullptr, &feat, root, create_opts.get(),
                                                          PRO_REGEN_NO_FLAGS, &re_errors);
            errors(re_errors);
            completion_diag["redefine_code"] = (int)rc;
            completion_diag["redefine_element_error_count"] = (int)re_errors.error_number;
            if (rc != PRO_TK_NO_ERROR || re_errors.error_number) {
                completion_diag["feature_error"] = feature_error_report(
                    "ProFeatureWithoptionsRedefine", rc, "wireframe_chain_loft");
                throw std::runtime_error(
                    "WIREFRAME_CHAIN_LOFT_REDEFINE_FAILED ProFeatureWithoptionsRedefine code=" +
                    std::to_string((int)rc));
            }
        }
        CK(ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS));
    } catch (const std::exception &e) {
        J details = {{"op", "wireframe_chain_loft"},
                     {"label", label},
                     {"code", "WIREFRAME_CHAIN_LOFT_CREATE_OR_COMPLETE_FAILED"},
                     {"chain_precheck", chain_reports_json},
                     {"rail_pairing_gaps_mm", pairing_gaps},
                     {"completion_diag", completion_diag},
                     {"geometry_created", feat.id > 0},
                     {"error", e.what()}};
        stage_operation_result(details);
        throw;
    }

    ProFeatStatus status = PRO_FEAT_INVALID;
    CK(ProFeatureStatusGet(&feat, &status));
    ProBoolean is_incomplete = PRO_B_FALSE;
    CK(ProFeatureIsIncomplete(&feat, &is_incomplete));

    J quilt_ids = J::array();
    CK(ProFeatureGeomitemVisit(&feat, PRO_QUILT, collect_geom_ids, nullptr, &quilt_ids));
    Task21PointOnSurfacesCtx surf_ctx;
    CK(ProFeatureGeomitemVisit(&feat, PRO_SURFACE, task21_collect_surfaces_cb, nullptr, &surf_ctx));

    J quilt_area_mm2 = nullptr;
    J quilt_id = nullptr;
    double area_mm2_sum = 0.0;
    if (quilt_ids.size() == 1 && quilt_ids[0].is_object() && quilt_ids[0].contains("id")) {
        const int qid = quilt_ids[0]["id"].get<int>();
        ProQuilt q = nullptr;
        if (qid >= 0 && ProQuiltInit((ProSolid)board, qid, &q) == PRO_TK_NO_ERROR && q) {
            const auto qa = quilt_area_native(q);
            if (qa.available && std::isfinite(qa.value) && qa.value >= 0.0) {
                area_mm2_sum = qa.value * scale.scale * scale.scale;
                quilt_area_mm2 = area_mm2_sum;
            }
            quilt_id = qid;
        }
    }

    // Post-creation geometric verification: every caller-supplied analytic boundary
    // sample point (mm) must lie on the patch surface within verify_tolerance_mm.
    // Unknown/unmeasured projection stays null and refuses success (never faked 0).
    const bool has_verify_points = op.contains("verify_points_mm") &&
                                   op["verify_points_mm"].is_array() &&
                                   !op["verify_points_mm"].empty();
    J point_deviations_mm = J::array();
    bool verify_ok = true;
    double max_dev_mm = 0.0;
    if (has_verify_points) {
        for (const auto &p : op["verify_points_mm"]) {
            std::array<double, 3> p_mm = {p[0].get<double>(), p[1].get<double>(),
                                          p[2].get<double>()};
            double dev_mm = 0.0;
            if (!task21_point_surface_distance_mm(surf_ctx.surfaces, p_mm, scale.scale, dev_mm)) {
                point_deviations_mm.push_back(nullptr);
                verify_ok = false;
            } else {
                point_deviations_mm.push_back(dev_mm);
                max_dev_mm = std::max(max_dev_mm, dev_mm);
            }
        }
    }
    const bool boundary_verified = has_verify_points && verify_ok && max_dev_mm <= verify_tol_mm;

    const bool single_quilt_ok =
        (quilt_id.is_number_integer() && quilt_area_mm2.is_number() && area_mm2_sum > 0.0);
    const bool healthy = (status == PRO_FEAT_ACTIVE && is_incomplete == PRO_B_FALSE);
    J details = {
        {"op", "wireframe_chain_loft"},
        {"label", label},
        {"section_members", J::array({ab, dc})},
        {"guide_members", J::array({ad, bc})},
        {"route", "paired_rails_2DIR_original_tree"},
        {"feature_id", (int)feat.id},
        {"feature_status", (int)status},
        {"feature_incomplete", is_incomplete == PRO_B_TRUE},
        {"quilt_id", quilt_id},
        {"quilt_ids", quilt_ids},
        {"quilt_count", (int)quilt_ids.size()},
        {"surface_item_count", (int)surf_ctx.surfaces.size()},
        {"surface_area_mm2", quilt_area_mm2},
        {"tolerance_mm", tol_mm},
        {"chain_precheck_passed", true},
        {"perimeter", task21_chain_json(perimeter)},
        {"chain_precheck", chain_reports_json},
        {"rail_pairing_gaps_mm", pairing_gaps},
        {"never_reorders", true},
        {"never_merges", true},
        {"boundary_verification_performed", has_verify_points},
        {"boundary_verified", boundary_verified},
        {"verify_points_mm", has_verify_points ? op["verify_points_mm"] : J(nullptr)},
        {"verify_point_deviations_mm", has_verify_points ? J(point_deviations_mm) : J(nullptr)},
        {"max_boundary_deviation_mm",
         (has_verify_points && verify_ok) ? J(max_dev_mm) : J(nullptr)},
        {"verify_tolerance_mm", has_verify_points ? J(verify_tol_mm) : J(nullptr)},
        {"completion_diag", completion_diag},
        {"release_numeric", task21_release_numeric_json()},
        {"length_scale_to_mm", scale.scale}};
    remember(op, feat, {{"quilt_id", quilt_id}});
    stage_operation_result(details);

    if (!healthy || !single_quilt_ok) {
        log("TASK21_CHAIN_LOFT_VERIFY_REFUSAL=%s\n", details.dump().c_str());
        throw std::runtime_error(
            "WIREFRAME_CHAIN_LOFT_UNHEALTHY_OR_NO_QUILT: status=" + std::to_string((int)status) +
            ", incomplete=" + std::to_string((int)is_incomplete) + ", quilt_count=" +
            std::to_string((int)quilt_ids.size()) + "; refusing INCOMPLETE/unproven patch");
    }
    if (has_verify_points && !verify_ok) {
        log("TASK21_CHAIN_LOFT_VERIFY_REFUSAL=%s\n", details.dump().c_str());
        throw std::runtime_error(
            "WIREFRAME_CHAIN_LOFT_BOUNDARY_UNMEASURED: surface projection failed for at least "
            "one verify_points_mm sample; null deviation is never treated as 0");
    }
    if (has_verify_points && max_dev_mm > verify_tol_mm) {
        log("TASK21_CHAIN_LOFT_VERIFY_REFUSAL=%s\n", details.dump().c_str());
        throw std::runtime_error(
            "WIREFRAME_CHAIN_LOFT_BOUNDARY_MISMATCH: max boundary sample projection deviation " +
            std::to_string(max_dev_mm) + " mm exceeds verify_tolerance_mm " +
            std::to_string(verify_tol_mm) + " mm; rolling back");
    }
#else
    task21_reject_chain(label, "WIREFRAME_LOFT_SDK_UNSUPPORTED",
                        "compiled SDK headers lack BNBLN boundary-blend element IDs",
                        {{"geometry_created", false}});
#endif
}
