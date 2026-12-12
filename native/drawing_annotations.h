#pragma once

#include "callback_identity.h"
#include <ProDtlsyminst.h>
#include <ProGtolAttach.h>
#include <iomanip>
#include <locale>
#include <sstream>
#include <tuple>
#include <type_traits>

template <typename T, auto Free> struct DrawingHandle {
    T value = nullptr;
    DrawingHandle() = default;
    DrawingHandle(const DrawingHandle &) = delete;
    DrawingHandle &operator=(const DrawingHandle &) = delete;
    ~DrawingHandle() {
        if (value) {
            if constexpr (std::is_invocable_v<decltype(Free), T *>)
                Free(&value);
            else
                Free(value);
        }
    }
};

template <typename T> struct DrawingArray {
    T *value = nullptr;
    DrawingArray() = default;
    DrawingArray(const DrawingArray &) = delete;
    DrawingArray &operator=(const DrawingArray &) = delete;
    ~DrawingArray() {
        if (value)
            ProArrayFree((ProArray *)&value);
    }
    int size() const {
        int size = 0;
        if (value)
            CK(ProArraySizeGet((ProArray)value, &size));
        return size;
    }
};

static ProMdl drawing_import_source(const J &op) {
    const std::wstring filename = wide(op.at("source_path"));
    ProPath source;
    path(source, filename);
    const auto expected_hash = op.at("source_sha256").get<std::string>();
    if (mechdog_callback::sha256(filename) != expected_hash)
        throw std::runtime_error("Source drawing changed before retrieval");
    ProMdl original = nullptr;
    CK(ProMdlFiletypeLoad(source, PRO_MDLFILE_UNUSED, PRO_B_FALSE, &original));
    ProMdlType type;
    CK(ProMdlTypeGet(original, &type));
    if (type != PRO_MDL_DRAWING)
        throw std::runtime_error("Source is not a DRW");
    ProPath origin = {};
    CK(ProMdlOriginGet(original, origin));
    if (_wcsicmp(origin, filename.c_str()) != 0)
        throw std::runtime_error("A resident drawing has the same name but a different origin");
    ProBoolean modified = PRO_B_TRUE;
    CK(ProMdlModificationVerify(original, &modified));
    if (modified != PRO_B_FALSE)
        throw std::runtime_error("Save changes in the source drawing before importing a copy");
    if (mechdog_callback::sha256(filename) != expected_hash)
        throw std::runtime_error("Source drawing changed during retrieval");
    return original;
}

static std::wstring drawing_annotation_number(double number) {
    std::wostringstream text;
    text.imbue(std::locale::classic());
    text << std::fixed << std::setprecision(10) << number;
    std::wstring result = text.str();
    result.erase(result.find_last_not_of(L'0') + 1);
    if (result.back() == L'.')
        result.pop_back();
    return result;
}

static int annotation_sheet(const J &op, ProPoint3d p) {
    int sheet = op.at("sheet");
    int count;
    CK(ProDrawingSheetsCount(drawing(), &count));
    if (sheet < 1 || sheet > count)
        throw std::runtime_error("Annotation sheet does not exist");
    CK(ProDrawingCurrentSheetSet(drawing(), sheet));
    sheet_point(sheet, op.at("position"), p);
    return sheet;
}

static ProView annotation_edge(const J &attachment, int sheet, ProSelection *selection) {
    ProView view = drawing_view(attachment.at("view"));
    int view_sheet;
    CK(ProDrawingViewSheetGet(drawing(), view, &view_sheet));
    if (view_sheet != sheet)
        throw std::runtime_error("Annotation and attachment view are on different sheets");
    ProSolid model;
    CK(ProDrawingViewSolidGet(drawing(), view, &model));
    ProMdlType type;
    CK(ProMdlTypeGet((ProMdl)model, &type));
    if (type != PRO_MDL_PART)
        throw std::runtime_error("Edge leaders require a view of a part");
    const int edge_id = attachment.at("edge_id");
    ProEdge edge;
    CK(ProEdgeInit(model, edge_id, &edge));
    ProPoint3d point;
    CK(ProEdgeXyzdataEval(edge, attachment.at("parameter"), point, nullptr, nullptr, nullptr));
    ProModelitem ref;
    CK(ProModelitemInit((ProMdl)model, edge_id, PRO_EDGE, &ref));
    CK(ProSelectionAlloc(nullptr, &ref, selection));
    CK(ProSelectionViewSet(view, selection));
    CK(ProSelectionPoint3dSet(point, selection));
    return view;
}

static J annotation_selection(ProSelection selection) {
    if (!selection)
        return nullptr;
    ProModelitem ref;
    CK(ProSelectionModelitemGet(selection, &ref));
    ProView view = nullptr;
    CK(ProSelectionViewGet(selection, &view));
    int view_id = -1;
    if (view)
        CK(ProDrawingViewIdGet(drawing(), view, &view_id));
    return {{"id", ref.id}, {"type", (int)ref.type}, {"view_id", view_id}};
}

static const std::map<std::string, ProDimToleranceType> drawing_tol_modes = {
    {"symmetric", PRO_TOL_PLUS_MINUS_SYM},
    {"plus_minus", PRO_TOL_PLUS_MINUS},
    {"limits", PRO_TOL_LIMITS},
};

static J drawing_dimension_data(ProDimension &dim) {
    J item = {{"id", dim.id}, {"reference", dim.type == PRO_REF_DIMENSION}};
    double value;
    CK(ProDimensionValueGet(&dim, &value));
    item["value"] = value;
    ProDimensiontype kind;
    if (ProDimensionTypeGet(&dim, &kind) == PRO_TK_NO_ERROR)
        item["dimension_type"] = (int)kind;
    ProLine symbol;
    if (ProDimensionSymbolGet(&dim, symbol) == PRO_TK_NO_ERROR)
        item["symbol"] = utf8(symbol);
    ProView view = nullptr;
    if (ProDrawingDimensionViewGet(drawing(), &dim, &view) == PRO_TK_NO_ERROR && view) {
        int id;
        CK(ProDrawingViewIdGet(drawing(), view, &id));
        item["view_id"] = id;
    }
    ProDimToleranceType mode;
    double upper, lower;
    if (dim.type == PRO_DIMENSION && ProDimensionToltypeGet(&dim, &mode) == PRO_TK_NO_ERROR &&
        ProDimensionToleranceGet(&dim, &upper, &lower) == PRO_TK_NO_ERROR) {
        item["tolerance"] = {{"mode_code", (int)mode}, {"upper", upper}, {"lower", lower}};
        for (const auto &[name, code] : drawing_tol_modes)
            if (mode == code)
                item["tolerance"]["mode"] = name;
        int decimals;
        if (ProDimensionTolerancedecimalsGet(&dim, &decimals) == PRO_TK_NO_ERROR)
            item["tolerance"]["decimals"] = decimals;
    }
    return item;
}

static ProError collect_drawing_dimension(ProDimension *dim, ProError status, ProAppData data) {
    if (status == PRO_TK_NO_ERROR)
        static_cast<std::vector<ProDimension> *>(data)->push_back(*dim);
    return PRO_TK_NO_ERROR;
}

static std::vector<ProDimension> drawing_owned_dimensions() {
    std::vector<ProDimension> result;
    for (ProType type : {PRO_DIMENSION, PRO_REF_DIMENSION}) {
        ProError code =
            ProDrawingDimensionVisit(drawing(), type, collect_drawing_dimension, nullptr, &result);
        if (code != PRO_TK_E_NOT_FOUND)
            check(code, "VisitDrawingDimensions");
    }
    std::sort(result.begin(), result.end(), [](const ProDimension &a, const ProDimension &b) {
        return std::tie(a.type, a.id) < std::tie(b.type, b.id);
    });
    return result;
}

static ProDimension create_drawing_edge_dimension(const J &op) {
    ProPoint3d point;
    const int sheet = annotation_sheet(op, point);
    DrawingHandle<ProSelection, ProSelectionFree> selection;
    ProView view = annotation_edge(op.at("attachment"), sheet, &selection.value);
    DrawingArray<ProDimAttachment> refs;
    DrawingArray<ProDimSense> senses;
    CK(ProArrayAlloc(1, sizeof(ProDimAttachment), 1, (ProArray *)&refs.value));
    CK(ProArrayAlloc(1, sizeof(ProDimSense), 1, (ProArray *)&senses.value));
    refs.value[0][0] = selection.value;
    refs.value[0][1] = nullptr;
    senses.value[0] = {};
    ProName option = L"create_drawing_dims_only";
    ProPath previous, yes = L"yes";
    CK(ProConfigoptionGet(option, previous));
    const bool restore = _wcsicmp(previous, yes) != 0;
    if (restore)
        CK(ProConfigoptSet(option, yes));
    ProDimension dim;
    const ProError created = ProDrawingDimensionCreate(drawing(), refs.value, senses.value,
                                                       PRO_DIM_ORNT_NONE, point, PRO_B_FALSE, &dim);
    if (restore)
        CK(ProConfigoptSet(option, previous));
    check(created, "CreateDrawingOwnedDimension");
    if (dim.owner != board || dim.type != PRO_DIMENSION)
        throw std::runtime_error("Creo did not create an editable drawing-owned dimension");
    const ProError shown = ProAnnotationShow(&dim, nullptr, view);
    if (shown != PRO_TK_NO_CHANGE)
        check(shown, "ShowCreatedDrawingDimension");
    return dim;
}

static ProDimension drawing_dimension_for_tolerance(const J &op) {
    if (!op.contains("dimension_id"))
        return create_drawing_edge_dimension(op);
    const int id = op.at("dimension_id");
    auto dimensions = drawing_owned_dimensions();
    const auto found = std::find_if(dimensions.begin(), dimensions.end(), [id](const auto &dim) {
        return dim.id == id && dim.type == PRO_DIMENSION && dim.owner == board;
    });
    if (found == dimensions.end())
        throw std::runtime_error(
            "Dimension is not a drawing-owned editable dimension; to add tolerance without "
            "modifying the referenced part, omit dimension_id and pass attachment + position to "
            "create a drawing-owned dimension");
    return *found;
}

static std::string drawing_tolerance_display() {
    ProName option = L"tol_display";
    ProLine value = {};
    CK(ProDrawingSetupOptionGet(drawing(), option, value));
    std::wstring text(value);
    const size_t end = text.find_last_not_of(L" \t\r\n");
    text.resize(end == std::wstring::npos ? 0 : end + 1);
    return utf8(text.c_str());
}

static J set_drawing_dimension_tolerance(const J &op) {
    ProDimension dim = drawing_dimension_for_tolerance(op);
    const auto mode = drawing_tol_modes.at(op.at("mode"));
    const double upper = op.at("upper"), lower = op.at("lower");
    CK(ProDimensionToltypeSet(&dim, mode));
    CK(ProDimensionToleranceSet(&dim, upper, lower));
    if (op.contains("decimals"))
        CK(ProDimensionTolerancedecimalsSet(&dim, op.at("decimals")));
    const bool enable_display = op.value("enable_tol_display", true);
    const auto before_display = drawing_tolerance_display();
    bool display_changed = false;
    if (enable_display) {
        if (_stricmp(before_display.c_str(), "yes") != 0) {
            ProName option = L"tol_display";
            ProLine yes = L"yes";
            CK(ProDrawingSetupOptionSet(drawing(), option, yes));
            const auto displayed = drawing_tolerance_display();
            if (_stricmp(displayed.c_str(), "yes") != 0)
                throw std::runtime_error("Drawing tolerance display was not enabled: " + displayed);
            display_changed = true;
        }
    }
    J result = drawing_dimension_data(dim);
    result["tolerance_display"] = drawing_tolerance_display();
    result["tolerance_display_changed"] = display_changed;
    const J &actual = result.at("tolerance");
    if (actual.at("mode") != op.at("mode") ||
        fabs(actual.at("upper").get<double>() - upper) > 1e-9 ||
        fabs(actual.at("lower").get<double>() - lower) > 1e-9 ||
        (op.contains("decimals") && actual.at("decimals") != op.at("decimals")))
        throw std::runtime_error("Creo tolerance readback differs from requested deviations: " +
                                 actual.dump());
    if (op.contains("label") && !op.at("label").is_null()) {
        remember_drawing(op, "drawing_dimension", dim.id,
                         {{"view_id", result.value("view_id", -1)}});
        result["label"] = op.at("label");
    }
    return result;
}

static const std::map<std::string, ProGtolType> gtol_characteristics = {
    {"straightness", PROGTOLTYPE_STRAIGHTNESS},
    {"flatness", PROGTOLTYPE_FLATNESS},
    {"circularity", PROGTOLTYPE_CIRCULAR},
    {"cylindricity", PROGTOLTYPE_CYLINDRICAL},
    {"profile_line", PROGTOLTYPE_LINE},
    {"profile_surface", PROGTOLTYPE_SURFACE},
    {"angularity", PROGTOLTYPE_ANGULAR},
    {"perpendicularity", PROGTOLTYPE_PERPENDICULAR},
    {"parallelism", PROGTOLTYPE_PARALLEL},
    {"position", PROGTOLTYPE_POSITION},
    {"concentricity", PROGTOLTYPE_CONCENTRICITY},
    {"symmetry", PROGTOLTYPE_SYMMETRY},
    {"circular_runout", PROGTOLTYPE_CIRCULAR_RUNOUT},
    {"total_runout", PROGTOLTYPE_TOTAL_RUNOUT},
};

static J drawing_gtol_data(int id, int sheet) {
    ProGtol frame;
    CK(ProModelitemInit(board, id, PRO_GTOL, &frame));
    ProGtolType type;
    CK(ProGtolTypeGet(&frame, &type));
    DrawingHandle<wchar_t *, ProWstringFree> value, primary, secondary, tertiary;
    CK(ProGtolValueStringGet(&frame, &value.value));
    CK(ProGtolDatumReferencesGet(&frame, &primary.value, &secondary.value, &tertiary.value));
    J datums = J::array();
    for (const auto *datum : {primary.value, secondary.value, tertiary.value})
        if (datum && *datum)
            datums.push_back(utf8(datum));
    J result = {{"id", id},
                {"sheet", sheet},
                {"type_code", (int)type},
                {"value", utf8(value.value)},
                {"datums", datums}};
    for (const auto &[name, code] : gtol_characteristics)
        if (type == code)
            result["characteristic"] = name;
    DrawingHandle<ProGtolAttach, ProGtolAttachFree> attachment;
    CK(ProGtolAttachGet(&frame, &attachment.value));
    ProGtolAttachType attach_type;
    CK(ProGtolAttachTypeGet(attachment.value, &attach_type));
    ProAnnotationPlane plane = {};
    ProPoint3d point;
    if (attach_type == PRO_GTOL_ATTACH_FREE) {
        CK(ProGtolAttachFreeGet(attachment.value, &plane, point));
        result["attachment"] = nullptr;
    } else if (attach_type == PRO_GTOL_ATTACH_LEADERS) {
        ProGtolLeaderAttachType leader_type;
        DrawingHandle<ProGtolleader *, ProGtolleadersFree> leaders;
        CK(ProGtolAttachLeadersGet(attachment.value, &plane, &leader_type, &leaders.value, point));
        int count;
        CK(ProArraySizeGet((ProArray)leaders.value, &count));
        if (count != 1)
            throw std::runtime_error("Expected exactly one geometric tolerance leader");
        ProLeaderType style;
        ProSelection selection;
        CK(ProGtolleaderGet(leaders.value[0], &style, &selection));
        result["attachment"] = annotation_selection(selection);
    } else
        throw std::runtime_error("Unsupported geometric tolerance attachment returned by Creo");
    result["position_mm"] = point_on_sheet(sheet, point);
    return result;
}

static J add_drawing_gtol(const J &op) {
    ProPoint3d text;
    const int sheet = annotation_sheet(op, text);
    DrawingHandle<ProSelection, ProSelectionFree> selection;
    DrawingArray<ProGtolleader> leaders;
    DrawingHandle<ProGtolleader, ProGtolleaderFree> leader;
    DrawingHandle<ProGtolAttach, ProGtolAttachFree> attachment;
    CK(ProGtolAttachAlloc(board, &attachment.value));
    if (op.contains("attachment")) {
        annotation_edge(op.at("attachment"), sheet, &selection.value);
        CK(ProGtolleaderAlloc(PROLEADERTYPE_ARROWHEAD, selection.value, &leader.value));
        CK(ProArrayAlloc(1, sizeof(ProGtolleader), 1, (ProArray *)&leaders.value));
        leaders.value[0] = leader.value;
        CK(ProGtolAttachLeadersSet(attachment.value, nullptr, PRO_GTOL_LEADER, leaders.value,
                                   text));
    } else
        CK(ProGtolAttachFreeSet(attachment.value, nullptr, text));

    std::wstring value = drawing_annotation_number(op.at("tolerance"));
    if (op.at("diameter").get<bool>()) {
        DrawingHandle<wchar_t *, ProWstringFree> symbol;
        CK(ProGtolSymbolStringGet(PRO_GTOL_SYMBOL_DIAMETER, PRO_FONT_ISO, &symbol.value));
        value.insert(0, symbol.value);
    }
    ProGtol frame;
    CK(ProMdlGtolCreate(board, gtol_characteristics.at(op.at("characteristic")), attachment.value,
                        value.data(), &frame));
    std::wstring datums[3];
    for (size_t i = 0; i < op.at("datums").size(); ++i)
        datums[i] = wide(op.at("datums")[i]);
    if (!datums[0].empty())
        CK(ProGtolDatumReferencesSet(&frame, datums[0].data(),
                                     datums[1].empty() ? nullptr : datums[1].data(),
                                     datums[2].empty() ? nullptr : datums[2].data()));

    J actual = drawing_gtol_data(frame.id, sheet);
    if (actual.at("characteristic") != op.at("characteristic") ||
        actual.at("value") != utf8(value) || actual.at("datums") != op.at("datums") ||
        actual.at("attachment") != annotation_selection(selection.value))
        throw std::runtime_error("Creo geometric tolerance readback differs: " + actual.dump());
    remember_drawing(op, "gtol", frame.id, {{"sheet", sheet}});
    return actual;
}

static std::string drawing_symbol_name(ProDtlsymdef &definition) {
    DrawingHandle<ProDtlsymdefdata, ProDtlsymdefdataFree> data;
    CK(ProDtlsymdefDataGet(&definition, &data.value));
    ProName name;
    CK(ProDtlsymdefdataNameGet(data.value, name));
    return utf8(name);
}

static J drawing_roughness_data(int id, int sheet) {
    ProDtlsyminst symbol;
    CK(ProModelitemInit(board, id, PRO_SYMBOL_INSTANCE, &symbol));
    DrawingHandle<ProDtlsyminstdata, ProDtlsyminstdataFree> data;
    CK(ProDtlsyminstDataGet(&symbol, PRODISPMODE_NUMERIC, &data.value));
    DrawingArray<ProDtlvartext> values;
    CK(ProDtlsyminstdataVartextsCollect(data.value, &values.value));
    J result = {{"id", id}, {"sheet", sheet}, {"attachment", nullptr}};
    for (int i = 0; i < values.size(); ++i) {
        ProLine prompt, text;
        CK(ProDtlvartextDataGet(values.value[i], prompt, text));
        if (wcscmp(prompt, L"roughness_height") == 0)
            result["ra_text"] = utf8(text);
    }
    ProDtlsymdef definition;
    CK(ProDtlsyminstdataDefGet(data.value, &definition));
    result["definition"] = drawing_symbol_name(definition);
    DrawingHandle<ProDtlattach, ProDtlattachFree> origin;
    CK(ProDtlsyminstdataAttachmentGet(data.value, &origin.value));
    ProDtlattachType type;
    ProVector point;
    ProView view;
    DrawingHandle<ProSelection, ProSelectionFree> reference;
    CK(ProDtlattachGet(origin.value, &type, &view, point, &reference.value));
    result["position_mm"] = point_on_sheet(sheet, point);
    DrawingArray<ProDtlattach> leaders;
    const ProError code = ProDtlsyminstdataLeadersCollect(data.value, &leaders.value);
    if (code != PRO_TK_E_NOT_FOUND)
        check(code, "CollectSurfaceRoughnessLeaders");
    if (leaders.size() == 1) {
        DrawingHandle<ProSelection, ProSelectionFree> selection;
        CK(ProDtlattachGet(leaders.value[0], &type, &view, point, &selection.value));
        result["attachment"] = annotation_selection(selection.value);
    }
    return result;
}

static J add_drawing_roughness(const J &op) {
    ProPoint3d point;
    const int sheet = annotation_sheet(op, point);
    const std::filesystem::path symbol_file(wide(op.at("symbol_file")));
    ProPath directory;
    path(directory, symbol_file.parent_path().wstring());
    ProName name;
    wcscpy_s(name, symbol_file.stem().c_str());
    ProDtlsymdef definition;
    const ProError retrieved = ProDrawingDtlsymdefRetrieve(board, directory, name, PRO_VALUE_UNUSED,
                                                           PRO_B_FALSE, &definition);
    if (retrieved == PRO_TK_E_FOUND) {
        DrawingArray<ProDtlsymdef> definitions;
        CK(ProDrawingDtlsymdefsCollect(drawing(), &definitions.value));
        bool found = false;
        for (int i = 0; i < definitions.size(); ++i)
            if (_stricmp(drawing_symbol_name(definitions.value[i]).c_str(), utf8(name).c_str()) ==
                0) {
                definition = definitions.value[i];
                found = true;
                break;
            }
        if (!found)
            throw std::runtime_error(
                "Creo did not return the existing roughness symbol definition");
    } else
        check(retrieved, "RetrieveCreoRoughnessSymbol");

    DrawingHandle<ProDtlsyminstdata, ProDtlsyminstdataFree> data;
    CK(ProDtlsyminstdataAlloc(board, &data.value));
    CK(ProDtlsyminstdataDefSet(data.value, &definition));
    CK(ProDtlsyminstdataGroupoptionsSet(data.value, PRO_DTLSYMINST_GROUP_NONE, nullptr));
    DrawingHandle<ProDtlattach, ProDtlattachFree> origin;
    CK(ProDtlattachAlloc(PRO_DTLATTACHTYPE_FREE, nullptr, point, nullptr, &origin.value));
    CK(ProDtlsyminstdataAttachmentSet(data.value, origin.value));
    DrawingHandle<ProSelection, ProSelectionFree> selection;
    if (op.contains("attachment")) {
        annotation_edge(op.at("attachment"), sheet, &selection.value);
        DrawingHandle<ProDtlattach, ProDtlattachFree> leader;
        CK(ProDtlattachAlloc(PRO_DTLATTACHTYPE_PARAMETRIC, nullptr, nullptr, selection.value,
                             &leader.value));
        CK(ProDtlattachArrowtypeSet(leader.value, PROLEADERTYPE_ARROWHEAD));
        CK(ProDtlsyminstdataLeaderAdd(data.value, leader.value));
    }
    const std::wstring value = drawing_annotation_number(op.at("ra_um"));
    ProLine prompt = L"roughness_height", text;
    wcscpy_s(text, value.c_str());
    DrawingHandle<ProDtlvartext, ProDtlvartextFree> field;
    CK(ProDtlvartextAlloc(prompt, text, &field.value));
    CK(ProDtlsyminstdataVartextAdd(data.value, field.value));
    CK(ProDtlsyminstdataDisplayedSet(data.value, PRO_B_TRUE));
    ProDtlsyminst symbol;
    CK(ProDtlsyminstCreate(board, data.value, &symbol));
    J actual = drawing_roughness_data(symbol.id, sheet);
    std::string actual_ra = actual.value("ra_text", "");
    std::replace(actual_ra.begin(), actual_ra.end(), ',', '.');
    if (actual_ra != utf8(value) ||
        actual.at("attachment") != annotation_selection(selection.value))
        throw std::runtime_error("Creo roughness symbol readback differs: " + actual.dump());
    remember_drawing(op, "roughness", symbol.id, {{"sheet", sheet}});
    return actual;
}

static void inspect_drawing_annotations(J &state) {
    state["drawing_dimensions"] = J::array();
    state["geometric_tolerances"] = J::array();
    state["surface_roughness"] = J::array();
    state["tolerance_display"] = drawing_tolerance_display();
    for (auto dim : drawing_owned_dimensions())
        state["drawing_dimensions"].push_back(drawing_dimension_data(dim));
    for (const auto &alias : aliases) {
        const std::string kind = alias.value("kind", "");
        if (kind == "gtol")
            state["geometric_tolerances"].push_back(
                drawing_gtol_data(alias.at("id"), alias.at("sheet")));
        if (kind == "roughness")
            state["surface_roughness"].push_back(
                drawing_roughness_data(alias.at("id"), alias.at("sheet")));
    }
}

// Old registry receipts predate these inspection sections. Compare the complete
// historic receipt without making a fresh measurement a legacy precondition.
static J drawing_baseline_projection(J current, const J &baseline) {
    for (const char *key :
         {"drawing_dimensions", "geometric_tolerances", "surface_roughness", "tolerance_display"})
        if (!baseline.contains(key))
            current.erase(key);
    return current;
}
