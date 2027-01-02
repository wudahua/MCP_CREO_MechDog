// generic_inspection.cpp - DEV-004 P3: one domain of the generic job.
// The split of generic.cpp; shared symbols live in generic_internal.h.
#include "pch.h"
#include "generic_api.h"
#include "generic_internal.h"
#include <ProHole.h>
#include <ProThread.h>
#include "lump_connectivity.h"

static ProError dimension_cb(ProDimension *dim, ProError status, ProAppData data) {
    if (status)
        return PRO_TK_NO_ERROR;
    J *list = (J *)data;
    double value;
    ProName symbol = L"";
    ProDimensiontype type;
    ProError e = ProDimensionValueGet(dim, &value);
    if (!e) {
        ProDimensionSymbolGet(dim, symbol);
        ProDimensionTypeGet(dim, &type);
        ProBoolean relation_driven = PRO_B_FALSE;
        ProError relation_code = ProDimensionIsReldriven(dim, &relation_driven);
        // FEAT-004: report the owning feature so a guard can pin the owner, and
        // derive editability from the relation state instead of guessing. Both
        // stay null when the query fails.
        ProFeature owner = {};
        ProError owner_code = ProDimensionOwnerfeatureGet(dim, &owner);
        ProName owner_name = L"";
        if (owner_code == PRO_TK_NO_ERROR)
            ProModelitemNameGet(&owner, owner_name);
        list->push_back(
            {{"id", dim->id},
             {"value", value},
             {"symbol", utf8(symbol)},
             {"type", (int)type},
             {"relation_query_code", relation_code},
             {"relation_driven",
              relation_code == PRO_TK_NO_ERROR ? J(relation_driven == PRO_B_TRUE) : J(nullptr)},
             {"owner_feature_id", owner_code == PRO_TK_NO_ERROR ? J(owner.id) : J(nullptr)},
             {"owner_feature_name",
              owner_code == PRO_TK_NO_ERROR ? J(utf8(owner_name)) : J(nullptr)},
             {"owner_query_code", owner_code},
             {"editable",
              relation_code == PRO_TK_NO_ERROR ? J(relation_driven != PRO_B_TRUE) : J(nullptr)}});
    }
    return PRO_TK_NO_ERROR;
}
// FEAT-004 dimension guards. The tolerance and the refusal contract mirror
// src/creo_mechdog/dimension_guards.py; both sides must agree.
static const double kDimensionGuardAbsolute = 1e-8;
static const double kDimensionGuardRelative = 1e-8;

static std::string guard_number(double value) {
    char buffer[64] = {};
    std::snprintf(buffer, sizeof(buffer), "%.10g", value);
    return buffer;
}

static double guard_tolerance(double expected) {
    double relative = std::fabs(expected) * kDimensionGuardRelative;
    return relative > kDimensionGuardAbsolute ? relative : kDimensionGuardAbsolute;
}

struct DimensionSymbolScan {
    std::string symbol;
    std::vector<int> ids;
};
static ProError dimension_symbol_visit(ProDimension *dimension, ProError status, ProAppData data) {
    if (status)
        return PRO_TK_NO_ERROR;
    auto *scan = (DimensionSymbolScan *)data;
    ProName symbol = L"";
    if (ProDimensionSymbolGet(dimension, symbol) != PRO_TK_NO_ERROR)
        return PRO_TK_NO_ERROR;
    if (utf8(symbol) == scan->symbol)
        scan->ids.push_back(dimension->id);
    return PRO_TK_NO_ERROR;
}
// DEV-089 T4: resolve a dimension by owner feature + Creo symbol. Only the
// feature's own dimensions are searched, and exactly one symbol match is
// required: the first D2 in the whole model is never picked.
static int dimension_id_by_symbol(const J &value) {
    const std::string symbol = value.at("symbol").get<std::string>();
    ProFeature owner = feature(value.at("feature"));
    DimensionSymbolScan scan;
    scan.symbol = symbol;
    CK(ProFeatureDimensionVisit(&owner, dimension_symbol_visit, nullptr, &scan));
    if (scan.ids.size() == 1)
        return scan.ids[0];
    if (scan.ids.empty())
        throw std::runtime_error(
            "Dimension symbol '" + symbol + "' matched no dimension owned by feature id " +
            std::to_string(owner.id) +
            "; read the dimension symbol from creo_inspect_model or pass {id:N}");
    std::string ids;
    for (int id : scan.ids)
        ids += (ids.empty() ? "" : ", ") + std::to_string(id);
    throw std::runtime_error(
        "Dimension symbol '" + symbol + "' matched " + std::to_string(scan.ids.size()) +
        " dimensions owned by feature id " + std::to_string(owner.id) + " (ids " + ids +
        "); the symbol is not unique inside that feature, pass an explicit id");
}

DimensionTarget read_dimension_target(ProMdl board, const J &value) {
    DimensionTarget target = {};
    target.id = value.contains("id") && !value["id"].is_null() ? value["id"].get<int>()
                                                               : dimension_id_by_symbol(value);
    target.requested = value["value"].get<double>();
    CK(ProModelitemInit(board, target.id, PRO_DIMENSION, &target.dim));
    ProBoolean relation_driven = PRO_B_FALSE;
    CK(ProDimensionIsReldriven(&target.dim, &relation_driven));
    target.relation_driven = relation_driven == PRO_B_TRUE;
    CK(ProDimensionValueGet(&target.dim, &target.current));
    ProName symbol = L"";
    target.symbol_known = ProDimensionSymbolGet(&target.dim, symbol) == PRO_TK_NO_ERROR;
    if (target.symbol_known)
        target.symbol = utf8(symbol);
    ProFeature owner = {};
    target.owner_known = ProDimensionOwnerfeatureGet(&target.dim, &owner) == PRO_TK_NO_ERROR;
    if (target.owner_known) {
        target.owner_id = owner.id;
        ProName owner_name = L"";
        ProModelitemNameGet(&owner, owner_name);
        target.owner_name = utf8(owner_name);
    }
    return target;
}

static std::string guard_owner_text(const DimensionTarget &target) {
    if (!target.owner_known)
        return "unknown";
    return target.owner_name + " (id " + std::to_string(target.owner_id) + ")";
}

// Reads every target before the caller writes the first value, so a mismatch
// leaves the model untouched instead of half-applied.
void check_dimension_targets(const std::vector<DimensionTarget> &targets, const J &values) {
    for (size_t index = 0; index < targets.size(); ++index) {
        const DimensionTarget &target = targets[index];
        const J &value = values[index];
        if (target.relation_driven)
            throw std::runtime_error(
                "Dimension " + std::to_string(target.id) +
                " is controlled by relations; edit its driving parameter or relation instead");
        const J *expected_value =
            value.contains("expected_value") && !value["expected_value"].is_null()
                ? &value["expected_value"]
                : nullptr;
        if (expected_value) {
            double expected = expected_value->get<double>();
            if (std::fabs(expected - target.current) > guard_tolerance(expected))
                throw std::runtime_error(
                    "Dimension " + std::to_string(target.id) + " guard failed on value: expected " +
                    guard_number(expected) + ", current " + guard_number(target.current) +
                    ", owner " + guard_owner_text(target) +
                    "; re-read the model and resubmit with the current value");
        }
        const J *expected_symbol =
            value.contains("expected_symbol") && !value["expected_symbol"].is_null()
                ? &value["expected_symbol"]
                : nullptr;
        if (expected_symbol) {
            std::string expected = expected_symbol->get<std::string>();
            if (!target.symbol_known)
                throw std::runtime_error(
                    "Dimension " + std::to_string(target.id) +
                    " guard failed on symbol: expected \"" + expected +
                    "\" but the dimension symbol is unknown, owner " + guard_owner_text(target) +
                    "; re-read the model and resubmit with the current symbol");
            if (expected != target.symbol)
                throw std::runtime_error(
                    "Dimension " + std::to_string(target.id) +
                    " guard failed on symbol: expected \"" + expected + "\", current \"" +
                    target.symbol + "\", owner " + guard_owner_text(target) +
                    "; re-read the model and resubmit with the current symbol");
        }
        const J *expected_owner =
            value.contains("expected_owner") && !value["expected_owner"].is_null()
                ? &value["expected_owner"]
                : nullptr;
        if (expected_owner) {
            if (!target.owner_known)
                throw std::runtime_error("Dimension " + std::to_string(target.id) +
                                         " guard failed on owner: the owning feature is unknown; "
                                         "re-read the model and resubmit with the current owner");
            if (expected_owner->is_number_integer()) {
                int expected = expected_owner->get<int>();
                if (expected != target.owner_id)
                    throw std::runtime_error(
                        "Dimension " + std::to_string(target.id) +
                        " guard failed on owner: expected feature id " + std::to_string(expected) +
                        ", current " + guard_owner_text(target) +
                        "; re-read the model and resubmit with the current owner");
            } else {
                std::string expected = expected_owner->get<std::string>();
                if (expected != target.owner_name)
                    throw std::runtime_error(
                        "Dimension " + std::to_string(target.id) +
                        " guard failed on owner: expected \"" + expected + "\", current " +
                        guard_owner_text(target) +
                        "; re-read the model and resubmit with the current owner");
            }
        }
    }
}

ProError collect_geom_ids(ProGeomitem *item, ProError status, ProAppData data) {
    if (!status)
        ((J *)data)->push_back({{"id", item->id}, {"type", (int)item->type}});
    return PRO_TK_NO_ERROR;
}
static ProError inspect_axis(ProGeomitem *item, ProError status, ProAppData data) {
    J record = {{"id", item->id},
                {"feature_id", *(int *)data},
                {"visit_query_code", status},
                {"origin", nullptr},
                {"direction", nullptr},
                {"geometry_known", false},
                {"data_query_code", nullptr},
                {"line_query_code", nullptr},
                {"free_query_code", nullptr}};
    if (!status) {
        AxisGeometry geometry = inspect_axis_geometry(item);
        record["data_query_code"] = geometry.data_code;
        record["line_query_code"] = geometry.line_code ? J(*geometry.line_code) : J(nullptr);
        record["free_query_code"] = geometry.free_code ? J(*geometry.free_code) : J(nullptr);
        record["geometry_known"] = geometry.known;
        if (geometry.known) {
            record["origin"] = geometry.origin;
            record["direction"] = geometry.direction;
        }
    }
    datum_axes.push_back(record);
    return PRO_TK_NO_ERROR;
}
J feature_axes(ProFeature *feature) {
    datum_axes = J::array();
    ProError code = ProFeatureGeomitemVisit(feature, PRO_AXIS, inspect_axis, nullptr, &feature->id);
    return {{"datum_axes", datum_axes}, {"axes_query_code", code}};
}
// BUG-172: silent error check for hot inspection loops (logs and throws only on
// failure, avoiding tens of thousands of per-edge fflush() syscalls), plus
// periodic progress logging and safety caps so any true traversal stall names
// the last feature/surface ID instead of hanging silently.
static constexpr int INSPECT_MAX_FEATURES = 200000;
static constexpr int INSPECT_MAX_SURFACES = 500000;
static constexpr int INSPECT_MAX_HALF_EDGES = 5000000;
static constexpr int INSPECT_PROGRESS_STRIDE = 100;
static constexpr int NEAR_CURVE_SEGMENTS = 64;
static constexpr int NEAR_CURVE_EDGE_BUDGET = 1024;
static int near_curve_edges_sampled = 0;
static J edge_near_polylines = J::object();
static std::chrono::steady_clock::time_point inspect_started_at = std::chrono::steady_clock::now();
static int inspect_features_seen = 0;
static int inspect_surfaces_seen = 0;
static int inspect_half_edges_seen = 0;
static int inspect_last_feature_id = -1;
static int inspect_last_surface_id = -1;
double inspect_mm_scale = 1.0;
static bool inspect_mm_scale_known = false;

static void check_quiet(ProError e, const char *op, int item_id = -1) {
    if (e != PRO_TK_NO_ERROR) {
        log("%s=%d item_id=%d\n", op, (int)e, item_id);
        last_toolkit_error = op;
        throw e;
    }
}

// FEAT-299 Phase 2B: read-only relation & sketch-constraint summary helpers.
static std::string trim_ascii_ws(const std::string &s) {
    size_t a = 0;
    while (a < s.size() && (s[a] == ' ' || s[a] == '\t' || s[a] == '\r' || s[a] == '\n'))
        a++;
    size_t b = s.size();
    while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t' || s[b - 1] == '\r' || s[b - 1] == '\n'))
        b--;
    return s.substr(a, b - a);
}

static std::string strip_c_comments(const std::string &s) {
    std::string out;
    out.reserve(s.size());
    size_t i = 0;
    while (i < s.size()) {
        if (i + 1 < s.size() && s[i] == '/' && s[i + 1] == '*') {
            i += 2;
            while (i + 1 < s.size() && !(s[i] == '*' && s[i + 1] == '/'))
                i++;
            i = (i + 1 < s.size()) ? i + 2 : s.size();
        } else {
            out.push_back(s[i++]);
        }
    }
    return out;
}

static std::string extract_driven_symbol(const std::string &raw_line) {
    std::string cleaned = trim_ascii_ws(strip_c_comments(raw_line));
    if (cleaned.empty())
        return "";
    // Find a standalone assignment '=' (exclude ==, !=, <=, >=).
    size_t eq_pos = std::string::npos;
    for (size_t i = 0; i < cleaned.size(); ++i) {
        if (cleaned[i] == '=') {
            char prev = (i > 0) ? cleaned[i - 1] : '\0';
            char next = (i + 1 < cleaned.size()) ? cleaned[i + 1] : '\0';
            if (prev == '!' || prev == '<' || prev == '>' || prev == '=' || next == '=')
                continue;
            eq_pos = i;
            break;
        }
    }
    if (eq_pos == std::string::npos || eq_pos == 0)
        return "";
    std::string lhs = trim_ascii_ws(cleaned.substr(0, eq_pos));
    if (lhs.empty())
        return "";
    // Validate simple Creo symbol identifier [A-Za-z_][A-Za-z0-9_:]*
    auto is_ident_start = [](unsigned char c) {
        return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || c == '_';
    };
    auto is_ident_char = [&](unsigned char c) {
        return is_ident_start(c) || (c >= '0' && c <= '9') || c == ':';
    };
    if (!is_ident_start((unsigned char)lhs[0]))
        return "";
    for (char ch : lhs)
        if (!is_ident_char((unsigned char)ch))
            return "";
    return lhs;
}

static J collect_relset_json(ProModelitem *owner) {
    J lines_json = J::array();
    J driven_json = J::array();
    ProRelset rel = {};
    ProError e = ProModelitemToRelset(owner, &rel);
    if (e == PRO_TK_E_NOT_FOUND)
        return {{"query_code", 0}, {"lines", lines_json}, {"driven_symbols", driven_json}};
    if (e != PRO_TK_NO_ERROR)
        return {{"query_code", (int)e}, {"lines", lines_json}, {"driven_symbols", driven_json}};

    // ProRelSet.h requires p_line_array to be pre-allocated with ProArrayAlloc
    // and freed with ProWstringproarrayFree (passing nullptr faults inside Creo 10).
    ProWstring *raw_lines = nullptr;
    ProError alloc_e = ProArrayAlloc(0, sizeof(ProWstring), 1, (ProArray *)&raw_lines);
    if (alloc_e != PRO_TK_NO_ERROR || !raw_lines)
        return {
            {"query_code", (int)alloc_e}, {"lines", lines_json}, {"driven_symbols", driven_json}};

    ProError ge = ProRelsetRelationsGet(&rel, &raw_lines);
    if (ge == PRO_TK_NO_ERROR && raw_lines) {
        int n_lines = 0;
        if (ProArraySizeGet(raw_lines, &n_lines) == PRO_TK_NO_ERROR) {
            for (int i = 0; i < n_lines; ++i) {
                if (!raw_lines[i])
                    continue;
                std::string text = utf8(raw_lines[i]);
                lines_json.push_back(text);
                std::string sym = extract_driven_symbol(text);
                if (!sym.empty())
                    driven_json.push_back(sym);
            }
        }
        ProWstringproarrayFree(raw_lines);
        return {{"query_code", 0}, {"lines", lines_json}, {"driven_symbols", driven_json}};
    }
    if (raw_lines)
        ProArrayFree((ProArray *)&raw_lines);
    int reported_code = (ge == PRO_TK_E_NOT_FOUND) ? 0 : (int)ge;
    return {{"query_code", reported_code}, {"lines", lines_json}, {"driven_symbols", driven_json}};
}

static std::string inspect_constr_type_name(ProConstraintType t) {
    switch (t) {
    case PRO_CONSTRAINT_SAME_POINT:
        return "SAME_POINT";
    case PRO_CONSTRAINT_HORIZONTAL_ENT:
        return "HORIZONTAL_ENT";
    case PRO_CONSTRAINT_VERTICAL_ENT:
        return "VERTICAL_ENT";
    case PRO_CONSTRAINT_PNT_ON_ENT:
        return "PNT_ON_ENT";
    case PRO_CONSTRAINT_TANGENT_ENTS:
        return "TANGENT_ENTS";
    case PRO_CONSTRAINT_ORTHOG_ENTS:
        return "ORTHOG_ENTS";
    case PRO_CONSTRAINT_EQUAL_RADII:
        return "EQUAL_RADII";
    case PRO_CONSTRAINT_PARALLEL_ENTS:
        return "PARALLEL_ENTS";
    case PRO_CONSTRAINT_EQUAL_SEGMENTS:
        return "EQUAL_SEGMENTS";
    case PRO_CONSTRAINT_COLLINEAR_LINES:
        return "COLLINEAR_LINES";
    case PRO_CONSTRAINT_SYMMETRY:
        return "SYMMETRY";
    case PRO_CONSTRAINT_SAME_COORD:
        return "SAME_COORD";
    case PRO_CONSTRAINT_SAME_Y_COORD:
        return "SAME_Y_COORD";
    case PRO_CONSTRAINT_SAME_X_COORD:
        return "SAME_X_COORD";
    case PRO_CONSTRAINT_MIDDLE_POINT:
        return "MIDDLE_POINT";
    case PRO_CONSTRAINT_EQUAL_CURVATURE:
        return "EQUAL_CURVATURE";
    default:
        return "UNKNOWN_" + std::to_string((int)t);
    }
}

static std::string inspect_constr_status_name(ProConstraintStatus s) {
    switch (s) {
    case PRO_TK_CONSTRAINT_ENABLED:
        return "ENABLED";
    case PRO_TK_CONSTRAINT_DENIED:
        return "DENIED";
    default:
        return "UNKNOWN_" + std::to_string((int)s);
    }
}

static bool feature_may_have_section(ProFeattype t) {
    return t == PRO_FEAT_CURVE || t == PRO_FEAT_PROTRUSION || t == PRO_FEAT_CUT ||
           t == PRO_FEAT_HOLE;
}

static ProError inspect_feature(ProFeature *f, ProError status, ProAppData) {
    if (status)
        return PRO_TK_NO_ERROR;
    inspect_features_seen++;
    inspect_last_feature_id = f->id;
    if (inspect_features_seen > INSPECT_MAX_FEATURES) {
        log("INSPECT_LIMIT_EXCEEDED phase=features count=%d last_id=%d\n", inspect_features_seen,
            inspect_last_feature_id);
        throw std::runtime_error("Model inspection exceeded feature traversal limit at feature " +
                                 std::to_string(inspect_last_feature_id));
    }
    ProFeattype t;
    ProFeatStatus state;
    ProName name = L"";
    ProBoolean incomplete = PRO_B_FALSE;
    check_quiet(ProFeatureTypeGet(f, &t), "ProFeatureTypeGet(f, &t)", f->id);
    check_quiet(ProFeatureStatusGet(f, &state), "ProFeatureStatusGet(f, &state)", f->id);
    check_quiet(ProFeatureIsIncomplete(f, &incomplete), "ProFeatureIsIncomplete(f, &incomplete)",
                f->id);
    ProModelitemNameGet(f, name);
    J item = {{"id", f->id},
              {"type", (int)t},
              {"type_name", type_name(t)},
              {"status", (int)state},
              {"incomplete", incomplete == PRO_B_TRUE},
              {"name", utf8(name)}};
    J dims = J::array();
    ProFeatureDimensionVisit(f, dimension_cb, nullptr, &dims);
    item["dimensions"] = dims;
    if (feature_may_have_section(t)) {
        ProSection section = nullptr;
        if (ProFeatureSectionCopy(f, 0, &section) == PRO_TK_NO_ERROR && section) {
            int dim_count = 0;
            ProIntlist ids = nullptr;
            int count = 0;
            if (!ProSecdimIdsGet(section, &ids, &count)) {
                dim_count = count;
                if (t == PRO_FEAT_CURVE) {
                    J sd = J::array();
                    for (int i = 0; i < count; i++) {
                        double v;
                        ProSecdimType dt;
                        if (!ProSecdimValueGet(section, ids[i], &v)) {
                            ProSecdimTypeGet(section, ids[i], &dt);
                            sd.push_back({{"id", ids[i]}, {"value", v}, {"type", (int)dt}});
                        }
                    }
                    item["sketch_dimensions"] = sd;
                }
                ProArrayFree((ProArray *)&ids);
            }
            int entity_count = 0;
            ProIntlist ent_list = nullptr;
            int ne = 0;
            if (ProSectionEntityIdsGet(section, &ent_list, &ne) == PRO_TK_NO_ERROR) {
                entity_count = ne;
                if (ent_list)
                    ProArrayFree((ProArray *)&ent_list);
            }
            ProIntlist cs = nullptr;
            int nc = 0;
            if (!ProSectionConstraintsIdsGet(section, &cs, &nc)) {
                if (t == PRO_FEAT_CURVE)
                    item["sketch_constraint_count"] = nc;
                J by_type = J::object();
                int enabled_count = 0;
                int denied_count = 0;
                for (int i = 0; i < nc; i++) {
                    ProConstraintType ctype = PRO_CONSTRAINT_TYPE_UNKNOWN;
                    ProConstraintStatus cstatus = PRO_TK_CONSTRAINT_ENABLED;
                    int nrefs = 0;
                    int *c_ent_ids = nullptr;
                    ProSectionPointType *c_senses = nullptr;
                    if (ProSectionConstraintsGet(section, cs[i], &ctype, &cstatus, &nrefs,
                                                 &c_ent_ids, &c_senses) == PRO_TK_NO_ERROR) {
                        std::string cname = inspect_constr_type_name(ctype);
                        by_type[cname] = by_type.value(cname, 0) + 1;
                        if (inspect_constr_status_name(cstatus) == "DENIED")
                            denied_count++;
                        else
                            enabled_count++;
                    }
                    if (c_ent_ids)
                        ProArrayFree((ProArray *)&c_ent_ids);
                    if (c_senses)
                        ProArrayFree((ProArray *)&c_senses);
                }
                item["sketch_constraints_summary"] = {{"query_code", 0},
                                                      {"total_constraints", nc},
                                                      {"enabled_count", enabled_count},
                                                      {"denied_count", denied_count},
                                                      {"dimension_count", dim_count},
                                                      {"entity_count", entity_count},
                                                      {"by_type", by_type}};
                if (cs)
                    ProArrayFree((ProArray *)&cs);
            }
            ProSectionFree(&section);
        }
    }
    // FEAT-299 Phase 2B: feature-level relations (only stored when non-empty).
    J feat_rel = collect_relset_json((ProModelitem *)f);
    if (feat_rel["query_code"].get<int>() == 0 && !feat_rel["lines"].empty())
        item["relations"] = feat_rel;
    if (t == PRO_FEAT_HOLE) {
        ProElement tree = nullptr;
        if (ProFeatureElemtreeExtract(f, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &tree) ==
                PRO_TK_NO_ERROR &&
            tree) {
            ProError c = PRO_TK_NO_ERROR;
            ProElement add_th = get_optional(tree, {PRO_E_HLE_COM, PRO_E_HLE_ADD_THREAD}, &c);
            int add_val = 0;
            if (c == PRO_TK_NO_ERROR && add_th &&
                ProElementIntegerGet(add_th, nullptr, &add_val) == PRO_TK_NO_ERROR &&
                add_val == PRO_HLE_ADD_THREAD) {
                J ti = {{"add_thread", true}};
                ProElement td = get_optional(tree, {PRO_E_HLE_COM, PRO_E_HLE_THRDDEPTH}, &c);
                double td_val = 0.0;
                if (c == PRO_TK_NO_ERROR && td &&
                    ProElementDoubleGet(td, nullptr, &td_val) == PRO_TK_NO_ERROR)
                    ti["thread_depth_mm"] = td_val;
                ProElement hd = get_optional(tree, {PRO_E_HLE_COM, PRO_E_HLE_HOLEDIAM}, &c);
                double hd_val = 0.0;
                if (c == PRO_TK_NO_ERROR && hd &&
                    ProElementDoubleGet(hd, nullptr, &hd_val) == PRO_TK_NO_ERROR)
                    ti["tap_drill_mm"] = hd_val;
                wchar_t *sname = nullptr;
                if (ProElementHoleThreadSeriesGet(tree, (ProMdl)board, &sname) == PRO_TK_NO_ERROR &&
                    sname) {
                    ti["thread_series"] = utf8(sname);
                    ProWstringFree(sname);
                }
                wchar_t *szname = nullptr;
                if (ProElementHoleScrewSizeGet(tree, (ProMdl)board, &szname) == PRO_TK_NO_ERROR &&
                    szname) {
                    ti["screw_size"] = utf8(szname);
                    ProWstringFree(szname);
                }
                item["thread_info"] = ti;
            }
            ProFeatureElemtreeFree(f, tree);
        }
    } else if (t == PRO_FEAT_THREAD) {
        ProElement tree = nullptr;
        if (ProFeatureElemtreeExtract(f, nullptr, PRO_FEAT_EXTRACT_NO_OPTS, &tree) ==
                PRO_TK_NO_ERROR &&
            tree) {
            J cti = J::object();
            ProError c = PRO_TK_NO_ERROR;
            ProElement dm = get_optional(tree, {PRO_E_THRD_DIAM_NEW}, &c);
            double dm_val = 0.0;
            if (c == PRO_TK_NO_ERROR && dm &&
                ProElementDoubleGet(dm, nullptr, &dm_val) == PRO_TK_NO_ERROR)
                cti["thread_diameter_mm"] = dm_val;
            ProElement dp =
                get_optional(tree, {PRO_E_THRD_DEP_COMP_NEW, PRO_E_THRD_DEP_VAL_NEW}, &c);
            double dp_val = 0.0;
            if (c == PRO_TK_NO_ERROR && dp &&
                ProElementDoubleGet(dp, nullptr, &dp_val) == PRO_TK_NO_ERROR)
                cti["depth_mm"] = dp_val;
            item["cosmetic_thread_info"] = cti;
            ProFeatureElemtreeFree(f, tree);
        }
    }
    J geometry = J::array();
    ProFeatureGeomitemVisit(f, PRO_TYPE_UNUSED, collect_geom_ids, nullptr, &geometry);
    // FEAT-039/S04: a datum curve feature (intersect, projection) reports its
    // PRO_CURVE items only through a typed visit; PRO_TYPE_UNUSED answers an
    // empty list for it (live 2026-11-04: feature 120 owned curves 122/123 but
    // inspection showed zero items, so no client could reference the curve).
    // Merge the curve visit by id instead of replacing the generic list.
    J curves = J::array();
    if (!ProFeatureGeomitemVisit(f, PRO_CURVE, collect_geom_ids, nullptr, &curves))
        for (auto &entry : curves) {
            bool seen = false;
            for (auto &known : geometry)
                if (known.at("id") == entry.at("id")) {
                    seen = true;
                    break;
                }
            if (!seen)
                geometry.push_back(entry);
        }
    item["geometry_items"] = geometry;
    // T08 dependency evidence: parent/child feature IDs come from the live
    // model, never from a guess based on feature order. Group, pattern and
    // embedded state decide which targets may be operated on individually.
    int *parents = nullptr;
    int parent_count = 0;
    ProError parents_code = ProFeatureParentsGet(f, &parents, &parent_count);
    J parent_ids = J::array();
    if (!parents_code) {
        for (int i = 0; i < parent_count; i++)
            parent_ids.push_back(parents[i]);
        ProArrayFree((ProArray *)&parents);
    }
    item["parent_ids"] = parent_ids;
    item["parents_query_code"] = parents_code;
    int *children = nullptr;
    int child_count = 0;
    ProError children_code = ProFeatureChildrenGet(f, &children, &child_count);
    J child_ids = J::array();
    if (!children_code) {
        for (int i = 0; i < child_count; i++)
            child_ids.push_back(children[i]);
        ProArrayFree((ProArray *)&children);
    }
    item["child_ids"] = child_ids;
    item["children_query_code"] = children_code;
    ProGroupStatus group_status = PRO_GROUP_NONE;
    ProError group_code = ProFeatureGroupStatusGet(f, &group_status);
    item["group_status"] = group_code ? J(nullptr) : J((int)group_status);
    item["group_query_code"] = group_code;
    ProPatternStatus pattern_status = PRO_PATTERN_NONE;
    ProError pattern_code = ProFeaturePatternStatusGet(f, &pattern_status);
    item["pattern_status"] = pattern_code ? J(nullptr) : J((int)pattern_status);
    item["pattern_query_code"] = pattern_code;
    ProGrppatternStatus grppattern_status = PRO_GRP_PATTERN_NONE;
    ProError grppattern_code = ProFeatureGrppatternStatusGet(f, &grppattern_status);
    item["grppattern_status"] = grppattern_code ? J(nullptr) : J((int)grppattern_status);
    item["grppattern_query_code"] = grppattern_code;
    ProBoolean embedded = PRO_B_FALSE;
    ProError embedded_code = ProFeatureIsEmbedded(f, &embedded);
    item["embedded"] = embedded_code ? J(nullptr) : J(embedded == PRO_B_TRUE);
    item["embedded_query_code"] = embedded_code;
    if (t == PRO_FEAT_DATUM_AXIS) {
        J axes = feature_axes(f);
        item["axes_query_code"] = axes["axes_query_code"];
        item["datum_axes"] = axes["datum_axes"];
    }
    gfeatures.push_back(item);
    if (inspect_features_seen % INSPECT_PROGRESS_STRIDE == 0)
        log("INSPECT_PROGRESS phase=features count=%d last_id=%d elapsed_ms=%lld\n",
            inspect_features_seen, f->id, milliseconds_between(inspect_started_at));
    return PRO_TK_NO_ERROR;
}
static const char *edge_type_name(ProEnttype t) {
    switch (t) {
    case PRO_ENT_POINT:
        return "point";
    case PRO_ENT_LINE:
        return "line";
    case PRO_ENT_ARC:
        return "arc";
    case PRO_ENT_CIRCLE:
        return "circle";
    case PRO_ENT_SPLINE:
        return "spline";
    case PRO_ENT_B_SPLINE:
        return "b_spline";
    case PRO_ENT_ELLIPSE:
        return "ellipse";
    case PRO_ENT_POLYGON:
        return "polygon";
    case PRO_ENT_CMP_CRV:
        return "composite_curve";
    case PRO_ENT_SRF_CRV:
        return "surface_curve";
    case PRO_ENT_PARAM_CRV:
        return "param_curve";
    default:
        return "other";
    }
}
static ProError inspect_edge(ProEdge edge, ProError status, ProAppData) {
    if (status)
        return PRO_TK_NO_ERROR;
    inspect_half_edges_seen++;
    if (inspect_half_edges_seen > INSPECT_MAX_HALF_EDGES) {
        log("INSPECT_LIMIT_EXCEEDED phase=edges half_edges=%d last_surface_id=%d\n",
            inspect_half_edges_seen, inspect_last_surface_id);
        throw std::runtime_error("Model inspection exceeded edge traversal limit at surface " +
                                 std::to_string(inspect_last_surface_id));
    }
    int id;
    check_quiet(ProEdgeIdGet(edge, &id), "ProEdgeIdGet(edge, &id)", inspect_last_surface_id);
    if (!visited_edges.insert(id).second)
        return PRO_TK_NO_ERROR;
    J item = {{"id", id}};
    ProGeomitemdata *data = nullptr;
    ProEnttype curve_type;
    ProEdgeTypeGet(edge, &curve_type);
    item["type"] = (int)curve_type;
    item["type_name"] = edge_type_name(curve_type);
    if (!ProEdgeDataGet(edge, &data) && data) {
        auto c = data->data.p_curve_data;
        if (c) {
            Pro3dPnt a, b;
            if (!ProLinedataGet(c, a, b)) {
                item["start"] = xyz(a);
                item["end"] = xyz(b);
            } else {
                // FEAT-068 A0: a circular edge is named by its own measured
                // centre/radius, never by pretending a centre point lies on the
                // edge. Raw arc frame vectors stay visible so the selector's
                // optional axis has a measured basis instead of a guess.
                ProVector arc_v1, arc_v2, arc_origin;
                double arc_start = 0, arc_end = 0, arc_radius = 0;
                if (!ProArcdataGet(c, arc_v1, arc_v2, arc_origin, &arc_start, &arc_end,
                                   &arc_radius))
                    item["arc"] = {{"origin", xyz(arc_origin)}, {"radius", arc_radius},
                                   {"start_angle", arc_start},  {"end_angle", arc_end},
                                   {"v1", xyz(arc_v1)},         {"v2", xyz(arc_v2)}};
            }
        }
        ProGeomitemdataFree(&data);
    }
    // BUG-266: measured edge size in millimetres, using the same convention as
    // the edge_filter selector (selector_edge_length in geometry_selectors.cpp):
    // straight edges report the scaled endpoint distance, circular edges the
    // radius*sweep arc length. Both keys stay absent when the model length unit
    // is unknown, and curve_radius_mm only exists on circular edges.
    if (inspect_mm_scale_known) {
        if (item.contains("start") && item.contains("end")) {
            const J &a = item["start"];
            const J &b = item["end"];
            const double dx = (b[0].get<double>() - a[0].get<double>()) * inspect_mm_scale;
            const double dy = (b[1].get<double>() - a[1].get<double>()) * inspect_mm_scale;
            const double dz = (b[2].get<double>() - a[2].get<double>()) * inspect_mm_scale;
            item["length_mm"] = std::sqrt(dx * dx + dy * dy + dz * dz);
        } else if (item.contains("arc")) {
            const J &arc = item["arc"];
            const double radius_mm = arc.at("radius").get<double>() * inspect_mm_scale;
            const double sweep_rad =
                std::fabs(arc.at("end_angle").get<double>() - arc.at("start_angle").get<double>());
            item["curve_radius_mm"] = radius_mm;
            item["length_mm"] = radius_mm * sweep_rad;
        } else {
            double edge_len = 0.0;
            if (ProEdgeLengthEval(edge, &edge_len) == PRO_TK_NO_ERROR && std::isfinite(edge_len) &&
                edge_len >= 0.0)
                item["length_mm"] = edge_len * inspect_mm_scale;
        }
    }
    // The index contains complete finite polylines only. Keep it separate from
    // edge topology so older checkpoints remain comparable during recovery.
    if (inspect_mm_scale_known && !item.contains("start") && !item.contains("arc")) {
        if (near_curve_edges_sampled < NEAR_CURVE_EDGE_BUDGET) {
            ++near_curve_edges_sampled;
            J points = J::array();
            for (int i = 0; i <= NEAR_CURVE_SEGMENTS; ++i) {
                ProVector point = {};
                const double parameter = static_cast<double>(i) / NEAR_CURVE_SEGMENTS;
                if (ProEdgeXyzdataEval(edge, parameter, point, nullptr, nullptr, nullptr) !=
                    PRO_TK_NO_ERROR)
                    break;
                if (!std::all_of(std::begin(point), std::end(point),
                                 [](double value) { return std::isfinite(value); }))
                    break;
                points.push_back(xyz(point));
            }
            if (points.size() == NEAR_CURVE_SEGMENTS + 1) {
                item["curve_start"] = points.front();
                item["curve_midpoint"] = points[NEAR_CURVE_SEGMENTS / 2];
                item["curve_end"] = points.back();
                edge_near_polylines[std::to_string(id)] = std::move(points);
            }
        } else {
            ProVector p0 = {}, pm = {}, p1 = {};
            if (ProEdgeXyzdataEval(edge, 0.0, p0, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR &&
                ProEdgeXyzdataEval(edge, 0.5, pm, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR &&
                ProEdgeXyzdataEval(edge, 1.0, p1, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR) {
                item["curve_start"] = xyz(p0);
                item["curve_midpoint"] = xyz(pm);
                item["curve_end"] = xyz(p1);
            }
        }
    }
    // FEAT-163 (B-8): unified endpoints_mm [[x0,y0,z0],[x1,y1,z1]] across straight,
    // circular-arc and spline/intersection edges (existing start/end/curve_start/arc
    // fields remain unchanged for backward compatibility).
    if (inspect_mm_scale_known) {
        auto scale_pt = [&](const J &pt) -> J {
            return J::array({pt[0].get<double>() * inspect_mm_scale,
                             pt[1].get<double>() * inspect_mm_scale,
                             pt[2].get<double>() * inspect_mm_scale});
        };
        if (item.contains("start") && item.contains("end")) {
            item["endpoints_mm"] = J::array({scale_pt(item["start"]), scale_pt(item["end"])});
        } else if (item.contains("curve_start") && item.contains("curve_end")) {
            item["endpoints_mm"] =
                J::array({scale_pt(item["curve_start"]), scale_pt(item["curve_end"])});
        } else {
            ProVector ep0 = {}, ep1 = {};
            if (ProEdgeXyzdataEval(edge, 0.0, ep0, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR &&
                ProEdgeXyzdataEval(edge, 1.0, ep1, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR &&
                std::all_of(std::begin(ep0), std::end(ep0),
                            [](double v) { return std::isfinite(v); }) &&
                std::all_of(std::begin(ep1), std::end(ep1),
                            [](double v) { return std::isfinite(v); })) {
                item["endpoints_mm"] = J::array({
                    J::array({ep0[0] * inspect_mm_scale, ep0[1] * inspect_mm_scale,
                              ep0[2] * inspect_mm_scale}),
                    J::array({ep1[0] * inspect_mm_scale, ep1[1] * inspect_mm_scale,
                              ep1[2] * inspect_mm_scale}),
                });
            }
        }
        // FEAT-189: unified midpoint_mm across straight, arc, spline, and general edges.
        if (item.contains("start") && item.contains("end")) {
            const J &a = item["start"], &b = item["end"];
            item["midpoint_mm"] =
                J::array({0.5 * (a[0].get<double>() + b[0].get<double>()) * inspect_mm_scale,
                          0.5 * (a[1].get<double>() + b[1].get<double>()) * inspect_mm_scale,
                          0.5 * (a[2].get<double>() + b[2].get<double>()) * inspect_mm_scale});
        } else if (item.contains("arc")) {
            const J &arc = item["arc"];
            const double mid_a =
                0.5 * (arc.at("start_angle").get<double>() + arc.at("end_angle").get<double>());
            const double r = arc.at("radius").get<double>();
            const double ca = std::cos(mid_a), sa = std::sin(mid_a);
            const J &org = arc.at("origin"), &v1 = arc.at("v1"), &v2 = arc.at("v2");
            item["midpoint_mm"] =
                J::array({(org[0].get<double>() +
                           r * (ca * v1[0].get<double>() + sa * v2[0].get<double>())) *
                              inspect_mm_scale,
                          (org[1].get<double>() +
                           r * (ca * v1[1].get<double>() + sa * v2[1].get<double>())) *
                              inspect_mm_scale,
                          (org[2].get<double>() +
                           r * (ca * v1[2].get<double>() + sa * v2[2].get<double>())) *
                              inspect_mm_scale});
        } else if (item.contains("curve_midpoint")) {
            item["midpoint_mm"] = scale_pt(item["curve_midpoint"]);
        } else {
            ProVector pm = {};
            if (ProEdgeXyzdataEval(edge, 0.5, pm, nullptr, nullptr, nullptr) == PRO_TK_NO_ERROR &&
                std::all_of(std::begin(pm), std::end(pm),
                            [](double v) { return std::isfinite(v); })) {
                item["midpoint_mm"] = J::array(
                    {pm[0] * inspect_mm_scale, pm[1] * inspect_mm_scale, pm[2] * inspect_mm_scale});
            }
        }
    }
    ProEdge ea = nullptr, eb = nullptr;
    ProSurface sa = nullptr, sb = nullptr;
    if (ProEdgeNeighborsGet(edge, &ea, &eb, &sa, &sb) == PRO_TK_NO_ERROR) {
        J adjacent = J::array();
        for (ProSurface surface : {sa, sb}) {
            int face_id = -1;
            if (surface && ProSurfaceIdGet(surface, &face_id) == PRO_TK_NO_ERROR && face_id >= 0)
                adjacent.push_back(face_id);
        }
        item["adjacent_surfaces"] = std::move(adjacent);
    }
    // P08/FEAT-014 candidate-edge discovery: one read-only contour query per
    // edge on sheetmetal parts. PRO_TK_NO_ERROR means the edge lies on a
    // green/white wall contour, PRO_TK_BAD_CONTEXT means it does not; any
    // other code stays unknown and keeps its real value. Budget-skipped edges
    // simply carry no record here (never a fabricated one).
    if (wall_contour_query_enabled) {
        if (wall_contour_checked >= WALL_CONTOUR_EDGE_BUDGET)
            wall_contour_bounded = true;
        else {
            ProEdge *contour = nullptr;
            ProError code = ProSmtedgeContourGet((ProPart)board, edge, &contour);
            if (contour)
                ProArrayFree((ProArray *)&contour);
            wall_contour_edges.push_back({{"edge_id", id}, {"wall_contour_query_code", code}});
            wall_contour_checked++;
        }
    }
    gedges.push_back(item);
    return PRO_TK_NO_ERROR;
}
static ProError inspect_contour(ProContour contour, ProError status, ProAppData data) {
    if (status)
        return PRO_TK_NO_ERROR;
    return ProContourEdgeVisit((ProSurface)data, contour, inspect_edge, nullptr, nullptr);
}
static ProError inspect_surface(ProSurface surface, ProError status, ProAppData body_id) {
    if (status)
        return PRO_TK_NO_ERROR;
    inspect_surfaces_seen++;
    ProGeomitemdata *data = nullptr;
    check_quiet(ProSurfaceDataGet(surface, &data), "ProSurfaceDataGet(surface, &data)",
                inspect_last_surface_id);
    auto p = data->data.p_surface_data;
    int id;
    check_quiet(ProSurfaceIdGet(surface, &id), "ProSurfaceIdGet(surface, &id)",
                inspect_last_surface_id);
    inspect_last_surface_id = id;
    if (inspect_surfaces_seen > INSPECT_MAX_SURFACES) {
        ProGeomitemdataFree(&data);
        log("INSPECT_LIMIT_EXCEEDED phase=surfaces count=%d last_id=%d\n", inspect_surfaces_seen,
            inspect_last_surface_id);
        throw std::runtime_error("Model inspection exceeded surface traversal limit at surface " +
                                 std::to_string(inspect_last_surface_id));
    }
    J item = {{"id", id}, {"body_id", (int)(intptr_t)body_id}};
    if (p) {
        item["type"] = (int)p->type;
        item["bbox"] = J::array({xyz(p->xyz_min), xyz(p->xyz_max)});
        if (p->type == PRO_SRF_PLANE) {
            item["normal"] = xyz(p->srf_shape.plane.e3);
            item["origin"] = xyz(p->srf_shape.plane.origin);
        }
        if (p->type == PRO_SRF_CYL) {
            item["radius"] = p->srf_shape.cylinder.radius;
            item["origin"] = xyz(p->srf_shape.cylinder.origin);
            item["axis"] = xyz(p->srf_shape.cylinder.e3);
            item["axis_origin_kind"] = "surface_frame";
            const V cyl_o = {p->srf_shape.cylinder.origin[0], p->srf_shape.cylinder.origin[1],
                             p->srf_shape.cylinder.origin[2]};
            const V cyl_a = normalized({p->srf_shape.cylinder.e3[0], p->srf_shape.cylinder.e3[1],
                                        p->srf_shape.cylinder.e3[2]});
            double t_min = std::numeric_limits<double>::infinity();
            double t_max = -std::numeric_limits<double>::infinity();
            const double u_vals[2] = {p->uv_min[0], p->uv_max[0]};
            const double v_vals[2] = {p->uv_min[1], p->uv_max[1]};
            for (double u_val : u_vals) {
                for (double v_val : v_vals) {
                    ProUvParam uv = {u_val, v_val};
                    Pro3dPnt pt;
                    ProVector d1[2], d2[3], nrm;
                    if (ProSurfaceXyzdataEval(surface, uv, pt, d1, d2, nrm) == PRO_TK_NO_ERROR) {
                        const double t = (pt[0] - cyl_o[0]) * cyl_a[0] +
                                         (pt[1] - cyl_o[1]) * cyl_a[1] +
                                         (pt[2] - cyl_o[2]) * cyl_a[2];
                        if (std::isfinite(t)) {
                            t_min = std::min(t_min, t);
                            t_max = std::max(t_max, t);
                        }
                    }
                }
            }
            if (!(std::isfinite(t_min) && std::isfinite(t_max) && t_max >= t_min)) {
                for (int mask = 0; mask < 8; ++mask) {
                    const double px = (mask & 1) ? p->xyz_max[0] : p->xyz_min[0];
                    const double py = (mask & 2) ? p->xyz_max[1] : p->xyz_min[1];
                    const double pz = (mask & 4) ? p->xyz_max[2] : p->xyz_min[2];
                    const double t = (px - cyl_o[0]) * cyl_a[0] + (py - cyl_o[1]) * cyl_a[1] +
                                     (pz - cyl_o[2]) * cyl_a[2];
                    if (std::isfinite(t)) {
                        t_min = std::min(t_min, t);
                        t_max = std::max(t_max, t);
                    }
                }
            }
            if (std::isfinite(t_min) && std::isfinite(t_max) && t_max >= t_min) {
                const double scale_mm = inspect_mm_scale_known ? inspect_mm_scale : 1.0;
                const V p_start = add(cyl_o, scale(cyl_a, t_min));
                const V p_end = add(cyl_o, scale(cyl_a, t_max));
                const V p_mid = add(cyl_o, scale(cyl_a, 0.5 * (t_min + t_max)));
                item["axis_start_mm"] =
                    J::array({p_start[0] * scale_mm, p_start[1] * scale_mm, p_start[2] * scale_mm});
                item["axis_end_mm"] =
                    J::array({p_end[0] * scale_mm, p_end[1] * scale_mm, p_end[2] * scale_mm});
                item["axis_midpoint_mm"] =
                    J::array({p_mid[0] * scale_mm, p_mid[1] * scale_mm, p_mid[2] * scale_mm});
                item["axis_span_mm"] = (t_max - t_min) * scale_mm;
            }
        }
    }
    ProSmtSurfType st;
    if (!ProSmtSurfaceTypeGet((ProPart)board, surface, &st))
        item["sheetmetal_type"] = (int)st;
    // FEAT-078: evaluate each surface's area in mm^2 when the model length unit
    // is known; leave null on unknown unit or kernel eval error.
    double surface_area_raw = 0.0;
    if (inspect_mm_scale_known &&
        ProSurfaceAreaEval(surface, &surface_area_raw) == PRO_TK_NO_ERROR &&
        std::isfinite(surface_area_raw) && surface_area_raw >= 0.0) {
        item["area_mm2"] = surface_area_raw * inspect_mm_scale * inspect_mm_scale;
    } else {
        item["area_mm2"] = nullptr;
    }
    gsurfaces.push_back(item);
    ProGeomitemdataFree(&data);
    check_quiet(ProSurfaceContourVisit(surface, inspect_contour, nullptr, surface),
                "ProSurfaceContourVisit(surface, inspect_contour, nullptr, surface)", id);
    if (inspect_surfaces_seen % INSPECT_PROGRESS_STRIDE == 0)
        log("INSPECT_PROGRESS phase=surfaces count=%d last_id=%d unique_edges=%d half_edges=%d "
            "elapsed_ms=%lld\n",
            inspect_surfaces_seen, id, (int)visited_edges.size(), inspect_half_edges_seen,
            milliseconds_between(inspect_started_at));
    return PRO_TK_NO_ERROR;
}
static ProError parameter_cb(ProParameter *param, ProError status, ProAppData data) {
    if (status)
        return PRO_TK_NO_ERROR;
    ProParamvalue value;
    ProUnititem unit;
    J *params = (J *)data;
    if (!ProParameterValueWithUnitsGet(param, &value, &unit)) {
        J v;
        if (value.type == PRO_PARAM_DOUBLE)
            v = value.value.d_val;
        else if (value.type == PRO_PARAM_INTEGER)
            v = value.value.i_val;
        else if (value.type == PRO_PARAM_BOOLEAN)
            v = value.value.l_val != 0;
        else if (value.type == PRO_PARAM_STRING)
            v = utf8(value.value.s_val);
        else
            return PRO_TK_NO_ERROR;
        (*params)[utf8(param->id)] = {{"value", v}, {"type", (int)value.type}};
    }
    return PRO_TK_NO_ERROR;
}
// assembly_inspection() is defined in assembly_constraints.cpp; generic_api.h declares it.
void verify_saved(const J &before, const J &after, bool feature_state_commit);
bool assembly_model() {
    ProMdlType t;
    CK(ProMdlTypeGet(board, &t));
    return t == PRO_MDL_ASSEMBLY;
}
// FEAT-057/T08: real mass properties from the model itself. Volume, surface
// area and the geometric centroid come from a unit-density calculation. Mass
// prefers the density Creo reports for the assigned material, then the density
// the caller supplies as an explicit what-if input; with neither, mass stays
// null and the receipt says why instead of inventing a material.
//
// An assembly is measured by the same native call, but its total only counts
// when every active occurrence contributed. A component whose part has no
// material, whose model did not resolve, or a truncated scan would silently
// understate the sum, so the read-only scan below proves the tree per
// occurrence first. Suppressed occurrences are skipped exactly as the kernel
// skips them; nothing is loaded, activated, regenerated or saved.
struct AssemblyMassScan {
    static constexpr int max_occurrences = 4096;
    static constexpr int max_depth = 32;
    //: Feedback 2026-12-04 5.9: one record per active occurrence so an
    //: assembly-level material_query_failed can name the components and the
    //: density the kernel actually reports for them.
    static constexpr int max_component_records = 256;
    int occurrences = 0;
    int suppressed = 0;
    int missing_material = 0;
    int unresolved = 0;
    int with_material = 0;
    bool truncated = false;
    bool component_records_truncated = false;
    J without_material = J::array();
    J missing_material_items = J::array();
    J components = J::array();
    J unresolved_items = J::array();
    J visit_codes = J::array();

    bool complete() const {
        return !truncated && missing_material == 0 && unresolved == 0 && visit_codes.empty();
    }
};

static J mass_occurrence_json(const std::vector<int> &path) {
    J out = J::array();
    for (int id : path)
        out.push_back(id);
    return out;
}

struct MaterialScanContext {
    AssemblyMassScan *scan = nullptr;
    std::vector<int> path;
    int depth = 0;
};

static void scan_assembly_materials(ProSolid owner, const std::vector<int> &path, int depth,
                                    AssemblyMassScan &scan);

// Feedback 2026-12-04 5.9: a part's assigned material as the kernel reports it.
// "has a material" was not checkable before - the receipt only carried a boolean
// - and a mass_query_failed could not name the density it tried to read. The
// name and the model-unit density make both verifiable, and density_g_cm3 is
// filled only when the length and mass units are both known.
static J material_record(ProSolid solid) {
    ProMaterial material = {};
    const ProError material_code = ProMaterialCurrentGet(solid, &material);
    J record = {{"material_code", (int)material_code},
                {"name", nullptr},
                {"density_mass", nullptr},
                {"density_g_cm3", nullptr},
                {"density_query_code", nullptr},
                {"length_unit", nullptr},
                {"mass_unit", nullptr}};
    if (material_code != PRO_TK_NO_ERROR)
        return record;
    record["name"] = preview_utf8(std::wstring(material.matl_name));
    ProMaterialProps props = {};
    const ProError density_code = ProMaterialDataGet(&material, &props);
    record["density_query_code"] = (int)density_code;
    if (density_code != PRO_TK_NO_ERROR)
        return record;
    record["density_mass"] = props.mass_density;
    const auto length_unit = inspect_length_units(solid);
    const auto mass_unit = inspect_mass_unit(solid);
    record["length_unit"] = preview_utf8(std::wstring(length_unit.length.name));
    record["mass_unit"] = preview_utf8(std::wstring(mass_unit.unit.name));
    const auto grams_per_unit = grams_per_mass_unit(mass_unit.unit.name);
    const auto scale = length_scale_to_mm((ProMdl)solid, length_unit);
    if (grams_per_unit && scale.known && std::isfinite(props.mass_density) &&
        props.mass_density > 0.0)
        record["density_g_cm3"] = props.mass_density * *grams_per_unit * 1000.0 /
                                  (scale.scale * scale.scale * scale.scale);
    return record;
}

static ProError material_scan_callback(ProFeature *feature, ProError status, ProAppData data) {
    auto *context = static_cast<MaterialScanContext *>(data);
    AssemblyMassScan &scan = *context->scan;
    if (status)
        return status;
    if (scan.truncated)
        return PRO_TK_NO_ERROR;
    // The candidate path always ends at this feature: a failed type query may
    // hide a component, and an empty path could not name what is unaccounted for.
    std::vector<int> occurrence = context->path;
    occurrence.push_back(feature->id);
    ProFeattype type = PRO_FEAT_COMPONENT;
    ProError type_code = ProFeatureTypeGet(feature, &type);
    if (type_code) {
        scan.unresolved++;
        scan.unresolved_items.push_back(
            {{"occurrence_path", mass_occurrence_json(occurrence)}, {"code", (int)type_code}});
        return PRO_TK_NO_ERROR;
    }
    if (type != PRO_FEAT_COMPONENT)
        return PRO_TK_NO_ERROR;
    ProFeatStatus feature_status = PRO_FEAT_ACTIVE;
    ProError status_code = ProFeatureStatusGet(feature, &feature_status);
    if (status_code) {
        scan.unresolved++;
        scan.unresolved_items.push_back(
            {{"occurrence_path", mass_occurrence_json(occurrence)}, {"code", (int)status_code}});
        return PRO_TK_NO_ERROR;
    }
    if (feature_status == PRO_FEAT_SUPPRESSED || feature_status == PRO_FEAT_FAMTAB_SUPPRESSED ||
        feature_status == PRO_FEAT_SIMP_REP_SUPPRESSED ||
        feature_status == PRO_FEAT_PROG_SUPPRESSED) {
        scan.suppressed++;
        return PRO_TK_NO_ERROR;
    }
    if (scan.occurrences >= AssemblyMassScan::max_occurrences) {
        scan.truncated = true;
        return PRO_TK_NO_ERROR;
    }
    scan.occurrences++;
    ProMdl child = nullptr;
    ProError model_code = ProAsmcompMdlGet((ProAsmcomp *)feature, &child);
    if (model_code || !child) {
        scan.unresolved++;
        scan.unresolved_items.push_back(
            {{"occurrence_path", mass_occurrence_json(occurrence)}, {"code", (int)model_code}});
        return PRO_TK_NO_ERROR;
    }
    ProMdlType kind = PRO_MDL_PART;
    ProError kind_code = ProMdlTypeGet(child, &kind);
    if (kind_code) {
        scan.unresolved++;
        scan.unresolved_items.push_back(
            {{"occurrence_path", mass_occurrence_json(occurrence)}, {"code", (int)kind_code}});
        return PRO_TK_NO_ERROR;
    }
    if (kind == PRO_MDL_ASSEMBLY) {
        if (context->depth + 1 > AssemblyMassScan::max_depth) {
            scan.truncated = true;
            return PRO_TK_NO_ERROR;
        }
        scan_assembly_materials((ProSolid)child, occurrence, context->depth + 1, scan);
        return PRO_TK_NO_ERROR;
    }
    J material = material_record((ProSolid)child);
    J component = {{"occurrence_path", mass_occurrence_json(occurrence)},
                   {"material", material},
                   {"model_name", nullptr}};
    ProName child_name = L"";
    if (ProMdlNameGet(child, child_name) == PRO_TK_NO_ERROR)
        component["model_name"] = preview_utf8(std::wstring(child_name));
    if (material.value("material_code", -1) != PRO_TK_NO_ERROR) {
        scan.missing_material++;
        scan.without_material.push_back(mass_occurrence_json(occurrence));
        component["state"] = "material_unassigned";
        scan.missing_material_items.push_back(component);
    } else {
        scan.with_material++;
        component["state"] = "material";
        if (scan.components.size() < (size_t)AssemblyMassScan::max_component_records)
            scan.components.push_back(component);
        else
            scan.component_records_truncated = true;
    }
    return PRO_TK_NO_ERROR;
}

static void scan_assembly_materials(ProSolid owner, const std::vector<int> &path, int depth,
                                    AssemblyMassScan &scan) {
    MaterialScanContext context;
    context.scan = &scan;
    context.path = path;
    context.depth = depth;
    ProError visit_code =
        ProSolidFeatVisit(owner, material_scan_callback, nullptr, (ProAppData)&context);
    if (visit_code)
        scan.visit_codes.push_back((int)visit_code);
}

static J build_inertia_json(const ProMassProperty &mp, double scale, const char *unit,
                            const char *source) {
    if (!std::isfinite(scale) || scale <= 0.0)
        return nullptr;
    auto finite_tensor = [](const double t[3][3]) -> bool {
        for (int r = 0; r < 3; ++r)
            for (int c = 0; c < 3; ++c)
                if (!std::isfinite(t[r][c]))
                    return false;
        return true;
    };
    if (!finite_tensor(mp.cg_inertia_tensor) || !finite_tensor(mp.coor_sys_inertia_tensor) ||
        !finite_tensor(mp.principal_axes))
        return nullptr;
    for (int i = 0; i < 3; ++i)
        if (!std::isfinite(mp.principal_moments[i]))
            return nullptr;
    auto tensor_block = [&](const double t[3][3]) -> J {
        return {
            {"ixx", t[0][0] * scale},
            {"iyy", t[1][1] * scale},
            {"izz", t[2][2] * scale},
            {"ixy", t[0][1] * scale},
            {"ixz", t[0][2] * scale},
            {"iyz", t[1][2] * scale},
            {"tensor", J::array({J::array({t[0][0] * scale, t[0][1] * scale, t[0][2] * scale}),
                                 J::array({t[1][0] * scale, t[1][1] * scale, t[1][2] * scale}),
                                 J::array({t[2][0] * scale, t[2][1] * scale, t[2][2] * scale})})}};
    };
    return {
        {"unit", unit},
        {"source", source},
        {"about_cg", tensor_block(mp.cg_inertia_tensor)},
        {"about_csys", tensor_block(mp.coor_sys_inertia_tensor)},
        {"principal_moments",
         J::array({mp.principal_moments[0] * scale, mp.principal_moments[1] * scale,
                   mp.principal_moments[2] * scale})},
        {"principal_axes",
         J::array(
             {J::array({mp.principal_axes[0][0], mp.principal_axes[0][1], mp.principal_axes[0][2]}),
              J::array({mp.principal_axes[1][0], mp.principal_axes[1][1], mp.principal_axes[1][2]}),
              J::array(
                  {mp.principal_axes[2][0], mp.principal_axes[2][1], mp.principal_axes[2][2]})})}};
}

J mass_properties_json(const J &op) {
    const bool assembly = assembly_model();
    J out = {{"volume_mm3", nullptr},
             {"surface_area_mm2", nullptr},
             {"mass_g", nullptr},
             {"density_g_cm3", nullptr},
             {"density_model_units", nullptr},
             {"mass_model_units", nullptr},
             {"center_of_mass_mm", nullptr},
             {"center_of_mass_model_units", nullptr},
             {"center_of_volume_mm", nullptr},
             {"material_assigned", false},
             {"mass_unit", nullptr},
             {"native_mass_unit", nullptr},
             {"mass_value_unit", "g"},
             {"mass_source", "none"},
             {"volume_query_code", nullptr},
             {"mass_query_code", nullptr},
             {"units_query_code", nullptr},
             {"density_source", "none"},
             {"density_is_effective_average", false},
             {"mass_unavailable_reason", nullptr},
             {"hint", nullptr},
             {"model_type", assembly ? "assembly" : "part"},
             {"material", nullptr},
             {"component_scan", nullptr},
             {"source", "ProSolidMassPropertyWithDensityGet"}};
    auto length_units = inspect_length_units(board);
    out["length_unit"] = preview_utf8(std::wstring(length_units.length.name));
    auto length_scale = length_scale_to_mm(board, length_units);
    auto set_centroid = [&](const char *mm_key, const char *native_key, const ProMassProperty &mp) {
        out[native_key] = xyz(mp.center_of_gravity);
        if (length_scale.known)
            out[mm_key] = J::array({mp.center_of_gravity[0] * length_scale.scale,
                                    mp.center_of_gravity[1] * length_scale.scale,
                                    mp.center_of_gravity[2] * length_scale.scale});
    };
    ProMassProperty unit_density{};
    ProError volume_code = PRO_TK_NO_ERROR;
    volume_code = ProSolidMassPropertyWithDensityGet((ProSolid)board, nullptr,
                                                     PRO_MP_DENS_USE_ALWAYS, 1.0, &unit_density);
    out["volume_query_code"] = (int)volume_code;
    double volume_mm3 = 0.0;
    if (!volume_code) {
        // Unit density weights every point by volume, so this centroid is the
        // geometric centre: with mixed component densities it stays distinct
        // from the mass centroid reported further down.
        set_centroid("center_of_mass_mm", "center_of_mass_model_units", unit_density);
        if (length_scale.known) {
            out["center_of_volume_mm"] = out["center_of_mass_mm"];
            out["inertia"] = build_inertia_json(unit_density, std::pow(length_scale.scale, 5),
                                                "mm^5", "unit_density_geometric");
        }
        if (auto mm3 = length_units.volume_mm3(unit_density.volume)) {
            volume_mm3 = *mm3;
            out["volume_mm3"] = volume_mm3;
        }
        if (auto mm2 = length_units.area_mm2(unit_density.surface_area))
            out["surface_area_mm2"] = *mm2;
    }
    // What Creo's own assembly query sums is only trustworthy when every active
    // occurrence had a material: an unmaterialed component otherwise weighs zero.
    AssemblyMassScan scan;
    if (assembly) {
        scan_assembly_materials((ProSolid)board, std::vector<int>(), 0, scan);
        out["component_scan"] = {{"occurrences", scan.occurrences},
                                 {"suppressed", scan.suppressed},
                                 {"with_material", scan.with_material},
                                 {"without_material", scan.without_material},
                                 {"missing_material", scan.missing_material_items},
                                 {"components", scan.components},
                                 {"components_truncated", scan.component_records_truncated},
                                 {"unresolved", scan.unresolved_items},
                                 {"truncated", scan.truncated},
                                 {"visit_codes", scan.visit_codes},
                                 {"complete", scan.complete()}};
    }
    // The model's own material first: it is the only density that describes the
    // model rather than a hypothesis about it.
    ProMaterial material = {};
    ProError material_code = ProMaterialCurrentGet((ProSolid)board, &material);
    // Feedback 2026-12-04 5.9: a part publishes its own material name and
    // density. An assembly's own material is a different object from its
    // components', so only the per-component records describe an assembly.
    if (!assembly)
        out["material"] = material_record((ProSolid)board);
    if (assembly) {
        out["material_assigned"] = scan.complete() && scan.occurrences > 0;
        if (!scan.complete()) {
            if (scan.missing_material > 0) {
                out["mass_unavailable_reason"] = "component_material_missing";
                out["hint"] = "At least one active component has no material; assign a material "
                              "to every component, or pass density_g_cm3 for a uniform what-if";
            } else if (scan.unresolved > 0) {
                out["mass_unavailable_reason"] = "component_unavailable";
                out["hint"] = "At least one active component model did not resolve; mass is not "
                              "summed from an incomplete tree";
            } else {
                out["mass_unavailable_reason"] = "component_scan_incomplete";
                out["hint"] = "The component scan was truncated or a component visit failed; "
                              "mass is not summed from an unproven tree";
            }
        } else if (scan.occurrences == 0) {
            out["mass_unavailable_reason"] = "no_components";
            out["hint"] = "The assembly has no active components; there is no geometry to weigh";
        }
    } else {
        out["material_assigned"] = material_code == PRO_TK_NO_ERROR;
    }
    const bool material_path =
        assembly ? scan.complete() && scan.occurrences > 0 : material_code == PRO_TK_NO_ERROR;
    if (material_path) {
        ProMassProperty material_density{};
        ProError mass_code = ProSolidMassPropertyWithDensityGet(
            (ProSolid)board, nullptr, PRO_MP_DENS_DEFAULT, 0.0, &material_density);
        if (mass_code != PRO_TK_NO_ERROR) {
            // Feedback 2026-12-03 Item 3: on Creo 10, ProSolidMassPropertyWithDensityGet
            // with PRO_MP_DENS_DEFAULT + 0.0 can return PRO_TK_GENERAL_ERROR (-1); fall
            // back to ProSolidMassPropertyGet which uses the model's assigned material.
            ProMassProperty fallback_mp{};
            ProError fallback_code =
                ProSolidMassPropertyGet((ProSolid)board, nullptr, &fallback_mp);
            if (fallback_code == PRO_TK_NO_ERROR && fallback_mp.mass > 0.0 &&
                fallback_mp.density > 0.0) {
                material_density = fallback_mp;
                mass_code = PRO_TK_NO_ERROR;
            }
        }
        out["mass_query_code"] = (int)mass_code;
        auto mass_unit = inspect_mass_unit(board);
        out["units_query_code"] = (int)mass_unit.code;
        out["mass_unit"] = preview_utf8(std::wstring(mass_unit.unit.name));
        out["native_mass_unit"] = out["mass_unit"];
        auto grams_per_unit = grams_per_mass_unit(mass_unit.unit.name);
        if (!mass_code && grams_per_unit) {
            double grams = material_density.mass * *grams_per_unit;
            double density = volume_mm3 > 0.0 ? grams / volume_mm3 * 1000.0 : 0.0;
            if (grams > 0.0 && density > 0.0) {
                out["mass_g"] = grams;
                out["density_g_cm3"] = density;
                out["mass_model_units"] = material_density.mass;
                if (!assembly)
                    out["density_model_units"] = material_density.density;
                out["density_source"] = "model_material";
                out["mass_source"] = "native";
                // A mixed-density assembly has no single material density; the
                // reported one is total mass over total volume and is labelled
                // as such instead of passing for a component material.
                out["density_is_effective_average"] = assembly;
                set_centroid("center_of_mass_mm", "center_of_mass_model_units", material_density);
                if (length_scale.known) {
                    out["inertia"] = build_inertia_json(material_density,
                                                        (*grams_per_unit) * length_scale.scale *
                                                            length_scale.scale,
                                                        "g*mm^2", "native");
                }
                return out;
            }
        }
        // FEAT-057: a material exists but the mass still failed, so the receipt
        // must say which link broke instead of repeating "assign a material".
        if (mass_code != PRO_TK_NO_ERROR) {
            // Feedback 2026-12-04 5.9: the 0.58.0 TXT assembly reported
            // material_query_failed while every component carried
            // PTC_SYSTEM_MTRL_PROPS with density 0, and nothing in the receipt
            // said so. A zero/absent density is a different fix from a failed
            // kernel query, so it gets its own reason.
            bool zero_density = false;
            std::string material_name;
            if (assembly) {
                zero_density = scan.with_material > 0 && scan.missing_material == 0 &&
                               !scan.component_records_truncated;
                for (auto &component : scan.components) {
                    J material = component.value("material", J::object());
                    zero_density = zero_density && !(material.value("density_mass", 0.0) > 0.0);
                }
            } else {
                const J &material = out["material"];
                zero_density = material.is_object() &&
                               material.value("material_code", -1) == PRO_TK_NO_ERROR &&
                               !(material.value("density_mass", 0.0) > 0.0);
                if (material.contains("name") && material["name"].is_string())
                    material_name = material["name"].get<std::string>();
            }
            if (zero_density) {
                out["mass_unavailable_reason"] = "material_density_unavailable";
                out["hint"] =
                    assembly
                        ? "Every component carries a material whose density is zero or "
                          "unreadable (for example the PTC_SYSTEM_MTRL_PROPS placeholder); "
                          "assign materials with a real density or pass density_g_cm3 for a "
                          "uniform what-if"
                        : "The assigned material" +
                              (material_name.empty() ? std::string() : " '" + material_name + "'") +
                              " reports zero or unreadable density; assign a material with a "
                              "real density or pass density_g_cm3 for an explicit what-if";
            } else {
                out["mass_unavailable_reason"] = "material_query_failed";
                out["hint"] = assembly
                                  ? "Creo's assembly mass query failed; check every component "
                                    "material and its density"
                                  : "The model material could not be measured; mass is unavailable";
            }
        } else if (!grams_per_unit) {
            out["mass_unavailable_reason"] = "unsupported_mass_unit";
            out["hint"] = "The model mass unit is not g, kg or tonne; mass is not converted";
        } else if (volume_mm3 <= 0.0) {
            out["mass_unavailable_reason"] = "volume_unavailable";
            out["hint"] = "Volume is unknown, so the native mass cannot be normalized to grams";
        } else {
            out["mass_unavailable_reason"] = "material_density_unavailable";
            out["hint"] = assembly ? "A component material reports no usable density"
                                   : "The model material reports no usable density";
        }
    }
    // Caller-supplied density: geometry stays measured, the density is labelled
    // as a request so nobody mistakes a what-if for the part's material.
    if (op.contains("density_g_cm3") && op["density_g_cm3"].is_number() &&
        op["density_g_cm3"].get<double>() > 0.0) {
        double density = op["density_g_cm3"].get<double>();
        if (volume_mm3 > 0.0) {
            out["mass_g"] = volume_mm3 * density / 1000.0;
            out["density_g_cm3"] = density;
            out["density_source"] = "request";
            out["mass_source"] = "computed_from_density";
            out["mass_unavailable_reason"] = nullptr;
            out["hint"] = nullptr;
            if (!volume_code && length_scale.known) {
                out["inertia"] = build_inertia_json(
                    unit_density, std::pow(length_scale.scale, 5) * (density / 1000.0), "g*mm^2",
                    "computed_from_density");
            }
            return out;
        }
        out["mass_unavailable_reason"] = "volume_unavailable";
        out["hint"] = "Volume is unknown, so a supplied density cannot yield a mass";
        return out;
    }
    if (!out["mass_unavailable_reason"].is_null())
        return out;
    out["mass_unavailable_reason"] = "no_density";
    out["hint"] = "Assign a material with a density, or pass density_g_cm3, to get mass";
    return out;
}
// Body state names as declared in ProSolidBody.h; the numeric value is kept
// beside the name so a consumer never has to map the magic number itself
// (BUG-040). An unlisted value is reported as "unknown", never guessed.
static const char *body_state_name(ProSolidBodyState state) {
    switch (state) {
    case PRO_BODY_STATE_ACTIVE:
        return "active";
    case PRO_BODY_STATE_NO_GEOMETRY:
        return "no_geometry";
    case PRO_BODY_STATE_NO_CONTR_FEAT:
        return "no_contributing_feature";
    case PRO_BODY_STATE_CONSUMED:
        return "consumed";
    case PRO_BODY_STATE_MISSING:
        return "missing";
    case PRO_BODY_STATE_NONE:
        return "none";
    }
    return "unknown";
}

// FEAT-039/S01: quilt enumeration, shared measurements and quilt reference
// resolution live in quilt_query.h; this is the only include point.
#include "quilt_query.h"
#include "endpoint_weld.h"

// BUG-172: quiet datum-plane collection (same Plane records as datum_cb/geom_cb
// without emitting one fflush()'d line per datum plane).
static ProError geom_cb_quiet(ProGeomitem *gi, ProError status, ProAppData data) {
    if (status)
        return PRO_TK_NO_ERROR;
    ProGeomitemdata *d = nullptr;
    if (ProGeomitemdataGet(gi, &d) == PRO_TK_NO_ERROR && d) {
        if (d->obj_type == PRO_SURFACE && d->data.p_surface_data &&
            d->data.p_surface_data->type == PRO_SRF_PLANE) {
            const ProPlanedata &p = d->data.p_surface_data->srf_shape.plane;
            Plane q = {};
            q.id = gi->id;
            if (auto *meta = static_cast<const DatumPlaneMeta *>(data)) {
                q.feature_id = meta->feature_id;
                q.name = meta->name;
            }
            memcpy(q.n, p.e3, sizeof(q.n));
            memcpy(q.o, p.origin, sizeof(q.o));
            planes.push_back(q);
        }
        ProGeomitemdataFree(&d);
    }
    return PRO_TK_NO_ERROR;
}
static ProError datum_cb_quiet(ProFeature *f, ProError status, ProAppData) {
    ProFeattype type;
    if (!status && ProFeatureTypeGet(f, &type) == PRO_TK_NO_ERROR && type == PRO_FEAT_DATUM) {
        DatumPlaneMeta meta = {f->id, ""};
        ProName wname = L"";
        if (ProModelitemNameGet(f, wname) == PRO_TK_NO_ERROR && wname[0])
            meta.name = utf8(wname);
        ProFeatureGeomitemVisit(f, PRO_SURFACE, geom_cb_quiet, nullptr, &meta);
    }
    return PRO_TK_NO_ERROR;
}
void collect_datum_planes_quiet() {
    planes.clear();
    CK(ProSolidFeatVisit((ProSolid)board, datum_cb_quiet, nullptr, nullptr));
}

// BUG-218: allow {kind:'datum_feature',label:'RIGHT'|'TOP'|'FRONT'} to resolve
// built-in default datum planes without requiring an explicit alias or inspect_model.
int find_default_datum_plane_surface_id(const std::string &label) {
    std::string upper = label;
    for (char &ch : upper)
        ch = (char)std::toupper((unsigned char)ch);
    if (upper != "RIGHT" && upper != "TOP" && upper != "FRONT")
        return -1;
    collect_datum_planes_quiet();
    for (const auto &p : planes) {
        std::string pname = p.name;
        for (char &ch : pname)
            ch = (char)std::toupper((unsigned char)ch);
        if (pname == upper)
            return p.id;
    }
    return -1;
}

static ProError find_csys_geom_cb(ProGeomitem *gi, ProError status, ProAppData data) {
    if (status || !gi)
        return PRO_TK_NO_ERROR;
    if (gi->type == PRO_CSYS) {
        *(int *)data = gi->id;
        return PRO_TK_E_FOUND;
    }
    return PRO_TK_NO_ERROR;
}
static ProError find_default_csys_feat_cb(ProFeature *f, ProError status, ProAppData data) {
    if (status || !f)
        return PRO_TK_NO_ERROR;
    ProFeattype type;
    if (ProFeatureTypeGet(f, &type) == PRO_TK_NO_ERROR && type == PRO_FEAT_CSYS) {
        int csys_id = -1;
        ProFeatureGeomitemVisit(f, PRO_CSYS, find_csys_geom_cb, nullptr, &csys_id);
        if (csys_id >= 0) {
            *(int *)data = csys_id;
            return PRO_TK_E_FOUND;
        }
    }
    return PRO_TK_NO_ERROR;
}
int find_default_csys_id() {
    int csys_id = -1;
    ProError visit =
        ProSolidFeatVisit((ProSolid)board, find_default_csys_feat_cb, nullptr, &csys_id);
    if (visit != PRO_TK_NO_ERROR && visit != PRO_TK_E_FOUND)
        check(visit, "FindDefaultCsys");
    if (csys_id < 0)
        throw std::runtime_error("No default coordinate system found");
    return csys_id;
}

static ProError any_surface_cb(ProSurface, ProError status, ProAppData data) {
    if (status)
        return PRO_TK_NO_ERROR;
    *(bool *)data = true;
    return PRO_TK_E_FOUND;
}
static ProError any_component_cb(ProFeature *f, ProError status, ProAppData data) {
    if (status || !f)
        return PRO_TK_NO_ERROR;
    ProFeattype type;
    if (ProFeatureTypeGet(f, &type) == PRO_TK_NO_ERROR && type == PRO_FEAT_COMPONENT) {
        *(bool *)data = true;
        return PRO_TK_E_FOUND;
    }
    return PRO_TK_NO_ERROR;
}
bool model_has_solid() {
    if (assembly_model()) {
        bool has_component = false;
        ProError visit =
            ProSolidFeatVisit((ProSolid)board, any_component_cb, nullptr, &has_component);
        if (visit != PRO_TK_NO_ERROR && visit != PRO_TK_E_FOUND)
            check(visit, "CheckAssemblyHasComponent");
        return has_component;
    }
    ProSolidBody *list = nullptr;
    int n = 0;
    CK(ProSolidBodiesCollect((ProSolid)board, &list));
    bool solid = false;
    try {
        CK(ProArraySizeGet((ProArray)list, &n));
        for (int i = 0; i < n && !solid; i++) {
            ProSolidBodyState state;
            CK(ProSolidBodyStateGet(&list[i], &state));
            if (state != PRO_BODY_STATE_ACTIVE)
                continue;
            bool has_surface = false;
            ProError visit = ProSolidBodySurfaceVisit(&list[i], any_surface_cb, &has_surface);
            if (visit != PRO_TK_NO_ERROR && visit != PRO_TK_E_FOUND)
                check(visit, "CheckBodyHasSurface");
            if (has_surface)
                solid = true;
        }
    } catch (...) {
        if (list)
            ProArrayFree((ProArray *)&list);
        throw;
    }
    if (list)
        ProArrayFree((ProArray *)&list);
    return solid;
}

int count_solid_lumps_quick(bool *disconnected_out) {
    if (disconnected_out)
        *disconnected_out = false;
    if (assembly_model())
        return -1;
    return count_solid_lumps_from_board(board, disconnected_out);
}

int active_body_count() {
    if (assembly_model())
        return 0;
    ProSolidBody *list = nullptr;
    int n = 0;
    CK(ProSolidBodiesCollect((ProSolid)board, &list));
    int active = 0;
    try {
        CK(ProArraySizeGet((ProArray)list, &n));
        for (int i = 0; i < n; i++) {
            ProSolidBodyState state;
            CK(ProSolidBodyStateGet(&list[i], &state));
            if (state == PRO_BODY_STATE_ACTIVE)
                active++;
        }
    } catch (...) {
        if (list)
            ProArrayFree((ProArray *)&list);
        throw;
    }
    if (list)
        ProArrayFree((ProArray *)&list);
    return active;
}

struct LightHealthState {
    bool healthy = true;
    std::set<int> suppressed_seen;
};
static ProError check_feature_health_cb(ProFeature *f, ProError status, ProAppData data) {
    if (status || !f)
        return PRO_TK_NO_ERROR;
    auto *health = (LightHealthState *)data;
    ProFeatStatus state;
    ProBoolean incomplete = PRO_B_FALSE;
    check_quiet(ProFeatureStatusGet(f, &state), "ProFeatureStatusGet(f, &state)", f->id);
    check_quiet(ProFeatureIsIncomplete(f, &incomplete), "ProFeatureIsIncomplete(f, &incomplete)",
                f->id);
    if (state == PRO_FEAT_SUPPRESSED)
        health->suppressed_seen.insert(f->id);
    if (incomplete == PRO_B_TRUE) {
        health->healthy = false;
        return PRO_TK_NO_ERROR;
    }
    if (state != PRO_FEAT_ACTIVE && recorded_suppressed.count(f->id) == 0 &&
        f->id != temporarily_suppressed_loft) {
        health->healthy = false;
    }
    return PRO_TK_NO_ERROR;
}

J inspection(bool require_healthy);

// BUG-172: lightweight per-operation health gate. Verifies every feature's
// status/incomplete flag and recorded_suppressed registry in O(features) without
// copying sections or traversing surfaces/edges/quilts/mass properties. Only on
// an actual unhealthy model does it fall back to full inspection(true) so the
// failure receipt still publishes the complete failed_features snapshot.
void check_model_health() {
    LightHealthState health;
    CK(ProSolidFeatVisit((ProSolid)board, check_feature_health_cb, nullptr, &health));
    if (health.healthy) {
        for (int id : recorded_suppressed) {
            if (health.suppressed_seen.count(id) == 0) {
                health.healthy = false;
                break;
            }
        }
    }
    if (!health.healthy)
        inspection(true);
}

J inspection(bool require_healthy) {
    inspect_started_at = std::chrono::steady_clock::now();
    inspect_features_seen = 0;
    inspect_surfaces_seen = 0;
    inspect_half_edges_seen = 0;
    near_curve_edges_sampled = 0;
    edge_near_polylines = J::object();
    inspect_last_feature_id = -1;
    inspect_last_surface_id = -1;
    {
        auto scale_info = length_scale_to_mm((ProMdl)board, inspect_length_units(board));
        inspect_mm_scale_known = scale_info.known;
        inspect_mm_scale = scale_info.known ? scale_info.scale : 1.0;
    }
    gfeatures = J::array();
    gsurfaces = J::array();
    gedges = J::array();
    failed_features = J::array();
    visited_edges.clear();
    // P08/FEAT-014: the bounded wall-contour query is a sheetmetal-related
    // check only. A plain part or an assembly never pays for it.
    wall_contour_query_enabled = false;
    wall_contour_checked = 0;
    wall_contour_bounded = false;
    wall_contour_edges = J::array();
    if (!assembly_model()) {
        ProMdlsubtype subtype;
        if (!ProMdlSubtypeGet(board, &subtype) && subtype == PROMDLSTYPE_PART_SHEETMETAL)
            wall_contour_query_enabled = true;
    }
    CK(ProSolidFeatVisit((ProSolid)board, inspect_feature, nullptr, nullptr));
    // System-required objects: the model's default coordinate system and the
    // template datum planes. A template datum is a parentless, non-embedded
    // datum from the model's initial block: sketch/extrude companions created
    // later by this service are also parentless, so only datums preceding the
    // first non-datum, non-csys feature count as template geometry.
    int default_csys_id = -1;
    int first_feature_id = -1;
    for (auto &f : gfeatures) {
        if (f["type"].get<int>() == PRO_FEAT_CSYS && default_csys_id < 0) {
            default_csys_id = f["id"].get<int>();
            continue;
        }
        int type = f["type"].get<int>();
        if (first_feature_id < 0 && type != PRO_FEAT_CSYS && type != PRO_FEAT_DATUM)
            first_feature_id = f["id"].get<int>();
    }
    for (auto &f : gfeatures) {
        int id = f["id"].get<int>();
        bool system = id == default_csys_id;
        if (!system && f["type"].get<int>() == PRO_FEAT_DATUM &&
            (f["embedded"].is_boolean() && !f["embedded"].get<bool>()) &&
            f["parents_query_code"] == 0 && f["parent_ids"].empty() &&
            (first_feature_id < 0 || id < first_feature_id))
            system = true;
        f["system_required"] = system;
    }
    // Suppression is only healthy when the model's recorded intentional set
    // says so. A recorded entry that is missing or no longer suppressed marks
    // the model unhealthy instead of silently widening the accepted state.
    auto accepted_state = [](const J &f) {
        if (f["incomplete"].get<bool>())
            return false;
        int status = f["status"].get<int>();
        if (status == PRO_FEAT_ACTIVE)
            return true;
        int id = f["id"].get<int>();
        return recorded_suppressed.count(id) > 0 || id == temporarily_suppressed_loft;
    };
    bool healthy = true;
    for (auto &f : gfeatures)
        if (!accepted_state(f))
            healthy = false;
    for (int id : recorded_suppressed) {
        bool found = false, suppressed = false;
        for (auto &f : gfeatures)
            if (f["id"].get<int>() == id) {
                found = true;
                suppressed = f["status"].get<int>() == PRO_FEAT_SUPPRESSED;
                break;
            }
        if (!found || !suppressed) {
            healthy = false;
            log("SUPPRESSION_REGISTRY_MISMATCH={\"feature_id\":%d,\"found\":%s,\"suppressed\":%s}"
                "\n",
                id, found ? "true" : "false", suppressed ? "true" : "false");
        }
    }
    if (require_healthy && !healthy) {
        // Preserve the offending features (id/name/type/type_name/status/
        // incomplete/geometry_items) before unwinding so the failure
        // response can publish them (BUG-082 H4, feedback 2026-12-03 S2).
        for (const auto &f : gfeatures)
            if (!accepted_state(f))
                failed_features.push_back(f);
        log("UNHEALTHY_FEATURES=%s\n", gfeatures.dump().c_str());
        std::string detail;
        for (size_t i = 0; i < failed_features.size() && i < 5; i++) {
            const auto &ff = failed_features[i];
            if (i > 0)
                detail += "; ";
            std::string fname = ff.value("name", "");
            std::string ftype = ff.value("type_name", "feature");
            int fid = ff.value("id", -1);
            int st = ff.value("status", -1);
            bool inc = ff.value("incomplete", false);
            std::string reason = inc                            ? "incomplete"
                                 : st == PRO_FEAT_INVALID       ? "failed_regeneration"
                                 : st == PRO_FEAT_SUPPRESSED    ? "suppressed"
                                 : st == PRO_FEAT_UNREGENERATED ? "unregenerated"
                                                                : ("status=" + std::to_string(st));
            detail += (fname.empty() ? ("#" + std::to_string(fid))
                                     : (fname + " (#" + std::to_string(fid) + ")")) +
                      " [" + ftype + ": " + reason + "]";
        }
        if (failed_features.size() > 5)
            detail += " (+" + std::to_string(failed_features.size() - 5) + " more)";
        if (detail.empty())
            throw std::runtime_error(
                "Regeneration produced a failed, suppressed or incomplete feature");
        throw std::runtime_error(
            "Regeneration produced a failed, suppressed or incomplete feature: " + detail);
    }
    J bodies = J::array();
    bool isasm = assembly_model(), solid = false;
    ProSolidBody *list = nullptr;
    int n = 0;
    if (!isasm) {
        CK(ProSolidBodiesCollect((ProSolid)board, &list));
        CK(ProArraySizeGet((ProArray)list, &n));
    }
    std::map<int, std::string> feat_id_to_alias;
    for (auto it = aliases.begin(); it != aliases.end(); ++it) {
        if (it.value().is_object() && it.value().contains("feature_id") &&
            it.value()["feature_id"].is_number_integer()) {
            feat_id_to_alias[it.value()["feature_id"].get<int>()] = it.key();
        }
    }
    int active_bodies = 0, material_bodies = 0;
    for (int i = 0; i < n; i++) {
        ProSolidBodyState state;
        CK(ProSolidBodyStateGet(&list[i], &state));
        J b = {{"id", list[i].id}, {"state", (int)state}, {"state_name", body_state_name(state)}};
        if (state == PRO_BODY_STATE_ACTIVE) {
            active_bodies++;
            ProFeature *bfeats = nullptr;
            J flabels = J::array();
            int created_fid = -1;
            std::string body_label;
            if (ProSolidBodyFeaturesGet(&list[i], &bfeats) == PRO_TK_NO_ERROR && bfeats) {
                int fcount = 0;
                ProArraySizeGet((ProArray)bfeats, &fcount);
                std::set<std::string> seen_lbls;
                for (int k = 0; k < fcount; k++) {
                    if (created_fid < 0)
                        created_fid = bfeats[k].id;
                    auto fit = feat_id_to_alias.find(bfeats[k].id);
                    if (fit != feat_id_to_alias.end()) {
                        if (body_label.empty()) {
                            body_label = fit->second;
                            created_fid = bfeats[k].id;
                        }
                        if (seen_lbls.insert(fit->second).second && flabels.size() < 16)
                            flabels.push_back(fit->second);
                    }
                }
                ProArrayFree((ProArray *)&bfeats);
            }
            b["label"] = body_label.empty() ? J(nullptr) : J(body_label);
            b["created_by_feature_id"] = created_fid >= 0 ? J(created_fid) : J(nullptr);
            b["feature_labels"] = flabels;
            size_t previous_surfaces = gsurfaces.size();
            CK(ProSolidBodySurfaceVisit(&list[i], inspect_surface,
                                        (ProAppData)(intptr_t)list[i].id));
            size_t surfaces = gsurfaces.size() - previous_surfaces;
            b["surface_count"] = surfaces;
            b["has_geometry"] = surfaces > 0;
            // Material membership is defined, not guessed: only an active body
            // that contributed at least one surface carries material.
            b["material"] = surfaces > 0;
            if (surfaces > 0) {
                solid = true;
                material_bodies++;
                Pro3dPnt bounds[2];
                CK(ProSolidBodyOutlineGet(&list[i], bounds));
                b["bbox"] = J::array({xyz(bounds[0]), xyz(bounds[1])});
                // BUG-345: label the basis explicitly; ProSolidBodyOutlineGet
                // is a conservative regeneration outline, not a tight AABB.
                b["conservative_bbox_mm"] = b["bbox"];
                b["bbox_basis"] = "ProSolidBodyOutlineGet_conservative_regeneration_outline";
                b["bbox_query_code"] = PRO_TK_NO_ERROR;
            } else {
                b["bbox"] = nullptr;
                b["bbox_query_code"] = nullptr;
            }
        } else {
            // Non-active records keep their object and ID but hold no material.
            // Their geometry is not visited, so presence stays unknown (null)
            // instead of being reported as measured empty (BUG-040).
            b["has_geometry"] = nullptr;
            b["material"] = false;
        }
        bodies.push_back(b);
    }
    if (list)
        ProArrayFree((ProArray *)&list);
    if (isasm)
        for (auto f : gfeatures)
            if (f["type"].get<int>() == PRO_FEAT_COMPONENT)
                solid = true;
    auto length_units = inspect_length_units(board);
    auto length_scale = length_scale_to_mm(board, length_units);
    J length_unit = length_unit_json(length_units, length_scale);
    // FEAT-055/S01: quilts are enumerated per part with their own statuses.
    // Assemblies keep null — quilt records are part-level geometry.
    J quilts = nullptr, quilts_visit = nullptr;
    if (!isasm) {
        J collected = collect_model_quilts((ProSolid)board, length_units, length_scale);
        quilts = collected["records"];
        // FEAT-282: bound the additional tessellation and edge sampling to small sheet parts.
        if (!solid && quilts.size() <= 4) {
            for (auto &record : quilts) {
                const int id = record.at("quilt_id").get<int>();
                ProQuilt quilt = nullptr;
                const auto code = ProQuiltInit((ProSolid)board, id, &quilt);
                record["region_init_code"] = (int)code;
                if (code != PRO_TK_NO_ERROR)
                    continue;
                auto geometry = quilt_region_geometry(quilt);
                record["region_status"] = region_status_json(geometry, length_units, length_scale);
                if (!geometry.available || geometry.incomplete_tessellation || !geometry.planar)
                    continue;
                record["area_centroid_mm"] = region_centroid_json(geometry, length_scale);
                record["tight_bbox_mm"] = region_bbox_json(geometry, length_scale);
                record["tessellation_normal"] = region_direction_json(geometry);
                record["normal_deviation_deg"] = geometry.max_normal_deviation_deg;
                try {
                    auto group = surface_group_receipt({id}, 0.01, 1.0, true).at("group");
                    record["open_edge_records"] = group.at("open_edge_records");
                    record["open_edge_records_status"] = group.at("open_edge_records_status");
                    record["open_edge_records_total"] = group.at("open_edge_records_total");
                } catch (const std::exception &error) {
                    record["boundary_error"] = error.what();
                }
            }
        }
        collected.erase("records");
        quilts_visit = collected;
    }
    // Coordinates/dimensions retain model units. Do not label native in^3 as mm^3.
    J units = length_units.code || !length_units.length.name[0] ? J(nullptr)
                                                                : J(utf8(length_units.length.name));
    BodyConnectivitySummary conn_summary;
    if (!isasm && !gsurfaces.empty())
        conn_summary = analyze_body_connectivity(gsurfaces, gedges, bodies);
    const int total_connected_lumps = conn_summary.total_connected_lumps;
    const int total_connected_shells = conn_summary.total_connected_shells;
    const bool disconnected_lump_detected = conn_summary.disconnected_lump_detected;
    // Two different counts, kept apart (BUG-040): `bodies` / `counts.bodies` is
    // the number of enumerated body objects, including non-active records that
    // hold no material; `body_counts` separates objects, active bodies and the
    // ones that actually carry material. Assemblies have no part bodies, so the
    // block is null instead of a zero that would look like an empty solid.
    J body_counts = nullptr;
    if (!isasm) {
        body_counts = {{"objects", n},
                       {"records", (int)bodies.size()},
                       {"active", active_bodies},
                       {"with_material", material_bodies},
                       {"without_material", (int)bodies.size() - material_bodies},
                       {"connected_lumps", total_connected_lumps},
                       {"connected_shells", total_connected_shells},
                       {"disconnected_lump_detected", disconnected_lump_detected},
                       {"counts_meaning",
                        {{"bodies", "body_objects"},
                         {"with_material", "active_bodies_with_surfaces"},
                         {"connected_lumps", "independent_outer_solid_shells_via_shared_edges"}}}};
    }
    J result = {{"features", gfeatures},
                {"surfaces", gsurfaces},
                {"edges", gedges},
                {"quilts", quilts},
                {"quilts_visit", quilts_visit},
                {"bodies", bodies},
                {"body_counts", body_counts},
                {"healthy", healthy},
                {"units", units},
                {"units_query_code", length_units.code},
                {"length_unit", length_unit},
                {"has_solid", solid},
                {"center_of_gravity", nullptr},
                {"inertia", nullptr},
                {"volume_query_code", nullptr},
                {"volume_mm3", nullptr},
                {"total_surface_area_mm2", nullptr},
                {"bounding_box_mm", nullptr}};
    if (!edge_near_polylines.empty())
        result["edge_near_polylines"] = std::move(edge_near_polylines);
    J axes = J::array();
    for (const auto &f : gfeatures)
        if (f.contains("datum_axes")) {
            for (const auto &axis : f["datum_axes"])
                axes.push_back(axis);
        }
    result["datum_axes"] = axes;
    result["model_type"] = isasm ? "assembly" : "part";
    // P08/FEAT-014 candidate-edge discovery result. The per-edge records carry
    // only the real query code here; the eligible|ineligible|unknown status is
    // projected from that code by the Python side (creo_mechdog.sheetmetal),
    // alongside the model revision this check was observed at.
    if (wall_contour_query_enabled)
        log("WALL_CONTOUR_QUERY checked=%d bounded=%d\n", wall_contour_checked,
            wall_contour_bounded ? 1 : 0);
    result["wall_contour_check"] = {
        {"query", "ProSmtedgeContourGet"},       {"enabled", wall_contour_query_enabled},
        {"bounded", wall_contour_bounded},       {"budget", WALL_CONTOUR_EDGE_BUDGET},
        {"checked_edges", wall_contour_checked}, {"edges", wall_contour_edges}};
    if (isasm)
        result["components"] = assembly_inspection();
    else {
        ProMdlsubtype subtype;
        if (!ProMdlSubtypeGet(board, &subtype) && subtype == PROMDLSTYPE_PART_SHEETMETAL)
            result["model_type"] = "sheetmetal";
    }
    if (solid) {
        ProMassProperty mp;
        ProError e = ProSolidMassPropertyWithDensityGet((ProSolid)board, nullptr,
                                                        PRO_MP_DENS_USE_ALWAYS, 1, &mp);
        result["volume_query_code"] = e;
        if (!e) {
            bool finite = true;
            for (double value : mp.center_of_gravity)
                finite = finite && std::isfinite(value);
            if (finite)
                result["center_of_gravity"] = xyz(mp.center_of_gravity);
            auto volume = length_units.volume_mm3(mp.volume);
            if (volume)
                result["volume_mm3"] = *volume;
            auto surface_area = length_units.area_mm2(mp.surface_area);
            if (surface_area && std::isfinite(*surface_area) && *surface_area >= 0.0)
                result["total_surface_area_mm2"] = *surface_area;
            if (length_scale.known) {
                J in = build_inertia_json(mp, std::pow(length_scale.scale, 5), "mm^5",
                                          "unit_density_geometric");
                if (!in.is_null())
                    result["inertia"] = std::move(in);
            }
        }
    }
    solid_bounds::inspect((ProSolid)board, isasm, length_scale, result);
    collect_datum_planes_quiet();
    J ds = J::array();
    for (const auto &p : planes)
        ds.push_back({{"id", p.id},
                      {"feature_id", p.feature_id},
                      {"name", p.name},
                      {"normal", xyz(p.n)},
                      {"origin", xyz(p.o)}});
    result["datum_planes"] = ds;
    ProModelitem owner;
    CK(ProMdlToModelitem(board, &owner));
    J params = J::object();
    ProParameterVisit(&owner, nullptr, parameter_cb, &params);
    result["parameters"] = params;
    // FEAT-299 Phase 2B: aggregate model-level and feature-level relations.
    J model_rel = collect_relset_json(&owner);
    J feat_rels = J::array();
    std::set<std::string> driven_set;
    for (const auto &sym : model_rel["driven_symbols"])
        driven_set.insert(sym.get<std::string>());
    for (const auto &f : gfeatures) {
        if (f.contains("relations") && f["relations"].is_object()) {
            const auto &fr = f["relations"];
            feat_rels.push_back({{"feature_id", f["id"]},
                                 {"feature_name", f["name"]},
                                 {"lines", fr["lines"]},
                                 {"driven_symbols", fr["driven_symbols"]}});
            for (const auto &sym : fr["driven_symbols"])
                driven_set.insert(sym.get<std::string>());
        }
    }
    J driven_all = J::array();
    for (const auto &sym : driven_set)
        driven_all.push_back(sym);
    result["relations"] = {{"query_code", model_rel["query_code"]},
                           {"model_lines", model_rel["lines"]},
                           {"feature_relations", feat_rels},
                           {"driven_symbols", driven_all}};
    log("INSPECT_SUMMARY features=%d surfaces=%d edges=%d half_edges=%d elapsed_ms=%lld\n",
        (int)gfeatures.size(), (int)gsurfaces.size(), (int)gedges.size(), inspect_half_edges_seen,
        milliseconds_between(inspect_started_at));
    return result;
}

// DEV-089 T1: set only while resolving the assembly side of a constraint that
// names a placed component. The moving component is never described here: it has
// no solved pose yet, so an assembly-space selector on it is refused rather than
// resolved against a guessed position.
bool occurrence_placement_available = false;
ProMatrix occurrence_placement = {};

// BUG-231: cache one non-mutating inspection(false) across a batch of
// geometry_selector resolutions (e.g. multi-reference round) so resolving N
// selectors does not re-traverse the entire solid N times.
const J *selector_inspection_cache = nullptr;
