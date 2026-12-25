// Native drawing database operations. All public positions and sizes use mm.
#include "pch.h"
#include "toolkit_raii.h"
#include "worker_core.h"
#include "worker_result_delivery.h"
#include "generic_internal.h"
#include "preview.h"
#include "operation_guard.h"
#include <ProDrawing.h>
#include <ProDrawingView.h>
#include <ProDtlnote.h>
#include <ProDtlattach.h>
#include <ProDwgtable.h>
#include <ProPDF.h>
#include <ProAnnotation.h>
#include <ProLayer.h>
#include <ProXsec.h>
#include <ProGeomitemdata.h>

static ProDrawing drawing() {
    return (ProDrawing)board;
}
static void drawing_display() {
    CK(ProMdlDisplay(board));
    CK(ProMdlWindowGet(board, &win));
    CK(ProWindowCurrentSet(win));
}
static void drawing_regenerate() {
    int count, current;
    CK(ProDrawingSheetsCount(drawing(), &count));
    CK(ProDrawingCurrentSheetGet(drawing(), &current));
    for (int sheet = 1; sheet <= count; sheet++) {
        CK(ProDrawingCurrentSheetSet(drawing(), sheet));
        CK(ProDwgSheetRegenerate(drawing(), sheet));
    }
    CK(ProDrawingCurrentSheetSet(drawing(), current));
}
static double drawing_sheet_transform(int sheet, ProMatrix tr) {
    ProName name;
    CK(ProDrawingSheetTrfGet(drawing(), sheet, name, tr));
    ProUnititem unit;
    CK(ProDrawingSheetUnitsGet(drawing(), sheet, &unit));
    if (!wcscmp(unit.name, L"mm"))
        return 1;
    if (!wcscmp(unit.name, L"inch") || !wcscmp(unit.name, L"in"))
        return 25.4;
    throw std::runtime_error("Unsupported drawing sheet units: " + utf8(unit.name));
}
static void sheet_point(int sheet, const J &xy, ProPoint3d result, bool vector = false) {
    ProMatrix tr;
    double mm = drawing_sheet_transform(sheet, tr);
    // Creo drawing sheets use a uniform axis-aligned scale and translation.
    for (int i = 0; i < 3; i++)
        for (int j = 0; j < 3; j++)
            if (i != j && fabs(tr[i][j]) > 1e-10)
                throw std::runtime_error("Unexpected drawing sheet transform");
    for (int i = 0; i < 3; i++) {
        if (fabs(tr[i][i]) < 1e-12)
            throw std::runtime_error("Singular drawing sheet transform");
        double value = i < 2 ? xy[i].get<double>() / mm : 0;
        result[i] = (value - (vector ? 0 : tr[3][i])) / tr[i][i];
    }
}
static J point_on_sheet(int sheet, const double *p) {
    ProMatrix tr;
    double mm = drawing_sheet_transform(sheet, tr);
    ProPoint3d converted;
    CK(ProPntTrfEval(const_cast<double *>(p), tr, converted));
    return J::array({converted[0] * mm, converted[1] * mm});
}
static ProError choose_other_drawing_window(int window, ProAppData data) {
    auto &windows = *static_cast<std::pair<int, int> *>(data);
    if (windows.first != window && windows.second < 0) {
        ProMdl owner = nullptr;
        if (ProWindowMdlGet(window, &owner) == PRO_TK_NO_ERROR && owner != nullptr &&
            owner != board)
            windows.second = window;
    }
    return PRO_TK_NO_ERROR;
}

static void detach_managed_drawing_window() {
    int target;
    if (ProMdlWindowGet(board, &target) != PRO_TK_NO_ERROR)
        return;
    ProMdl owner = nullptr;
    CK(ProWindowMdlGet(target, &owner));
    if (owner != board)
        throw std::runtime_error("Drawing window no longer belongs to the managed drawing");
    std::pair<int, int> windows{target, -1};
    CK(ProWindowsVisit(choose_other_drawing_window, &windows));
    if (windows.second < 0) {
        // Drawings sometimes occupy the only window. Create or find a window
        // for an already-resident dependency so only the drawing is detached.
        ProSolid *solids = nullptr;
        const ProError collected = ProDrawingSolidsCollect(drawing(), &solids);
        if (collected != PRO_TK_E_NOT_FOUND)
            check(collected, "FindDrawingDependencyWindow");
        if (solids) {
            ProMdl model = (ProMdl)solids[0];
            ProArrayFree((ProArray *)&solids);
            ProMdlName name;
            ProMdlType type;
            CK(ProMdlMdlnameGet(model, name));
            CK(ProMdlTypeGet(model, &type));
            CK(ProObjectwindowMdlnameCreate(
                name, type == PRO_MDL_ASSEMBLY ? PRO_ASSEMBLY : PRO_PART, &windows.second));
            CK(ProMdlDisplay(model));
        }
    }
    if (windows.second >= 0 && windows.second != target) {
        CK(ProWindowCurrentSet(windows.second));
        CK(ProWindowDelete(target));
    }
}

static void reload_drawing_checkpoint(const std::wstring &file, ProProcessHandle &process,
                                      bool &connected) {
    if (board) {
        const std::string session = recovery_session_fingerprint();
        if (session.empty())
            throw std::runtime_error("Cannot verify the Creo session for drawing reload");
        detach_managed_drawing_window();
        CK(ProMdlErase(board));
        board = nullptr;
        const ProError disconnected = ProEngineerDisconnect(&process, 15);
        connected = false;
        check(disconnected, "ReleaseCreoForDrawingErase");
        process = {};
        CK(connect_creo(&process));
        connected = true;
        if (recovery_session_fingerprint() != session) {
            ProEngineerDisconnect(&process, 15);
            connected = false;
            throw std::runtime_error("Creo changed sessions during drawing reload");
        }
    }
    reload_managed_checkpoint(file, PRO_MDL_DRAWING, false);
    drawing_display();
    drawing_regenerate();
}

static int drawing_id(const J &target, const char *type) {
    if (target.is_number_integer())
        return target.get<int>();
    std::string label = target;
    if (!aliases.contains(label) || aliases[label].value("kind", "") != type)
        throw std::runtime_error("Unknown drawing " + std::string(type) + " label: " + label);
    return aliases[label].at("id");
}
static ProView drawing_view(const J &target) {
    ProView v;
    CK(ProDrawingViewInit(drawing(), drawing_id(target, "view"), &v));
    return v;
}
static ProDwgtable drawing_table(const J &target) {
    int id = drawing_id(target, "table");
    ProDwgtable *tables = nullptr;
    CK(ProDrawingTablesCollect(drawing(), &tables));
    int count;
    CK(ProArraySizeGet((ProArray)tables, &count));
    ProDwgtable result = {};
    bool found = false;
    for (int i = 0; i < count; i++)
        if (tables[i].id == id) {
            result = tables[i];
            found = true;
        }
    ProArrayFree((ProArray *)&tables);
    if (!found)
        throw std::runtime_error("Drawing table not found");
    return result;
}
static void remember_drawing(const J &op, const char *type, int id, J more = J::object()) {
    more.update({{"kind", type}, {"id", id}, {"op", op["op"]}});
    aliases[op["label"].get<std::string>()] = more;
}
#include "drawing_annotations.h"

static J note_lines(ProDtlnotedata data) {
    J result = J::array();
    ProDtlnoteline *lines = nullptr;
    CK(ProDtlnotedataLinesCollect(data, &lines));
    int count;
    CK(ProArraySizeGet((ProArray)lines, &count));
    for (int i = 0; i < count; i++) {
        ProDtlnotetext *texts = nullptr;
        CK(ProDtlnotelineTextsCollect(lines[i], &texts));
        int n;
        CK(ProArraySizeGet((ProArray)texts, &n));
        std::string line;
        for (int j = 0; j < n; j++) {
            ProLine value;
            CK(ProDtlnotetextStringGet(texts[j], value));
            line += utf8(value);
        }
        result.push_back(line);
        ProArrayFree((ProArray *)&texts);
    }
    ProArrayFree((ProArray *)&lines);
    return result;
}
static J drawing_inspection() {
    J state = {{"model_type", "drawing"}, {"units", "mm"},
               {"sheets", J::array()},    {"views", J::array()},
               {"notes", J::array()},     {"tables", J::array()},
               {"models", J::array()},    {"shown_dimensions", J::array()}};
    int count;
    CK(ProDrawingSheetsCount(drawing(), &count));
    for (int sheet = 1; sheet <= count; sheet++) {
        ProPlotPaperSize size;
        double w, h;
        CK(ProDrawingSheetSizeGet(drawing(), sheet, &size, &w, &h));
        ProMatrix tr;
        double mm = drawing_sheet_transform(sheet, tr);
        ProName name;
        CK(ProDrawingSheetNameGet(drawing(), sheet, name));
        state["sheets"].push_back(
            {{"sheet", sheet}, {"name", utf8(name)}, {"width_mm", w * mm}, {"height_mm", h * mm}});
        ProDtlnote *notes = nullptr;
        ProError e = ProDrawingDtlnotesCollect(drawing(), nullptr, sheet, &notes);
        if (e == PRO_TK_E_NOT_FOUND)
            continue;
        check(e, "CollectDrawingNotes");
        int n;
        CK(ProArraySizeGet((ProArray)notes, &n));
        for (int i = 0; i < n; i++) {
            ProDtlnotedata data;
            CK(ProDtlnoteDataGet(&notes[i], nullptr, PRODISPMODE_NUMERIC, &data));
            J note = {{"id", notes[i].id}, {"sheet", sheet}, {"lines", note_lines(data)}};
            ProDtlattach attach;
            CK(ProDtlnotedataAttachmentGet(data, &attach));
            ProDtlattachType type;
            ProView view;
            ProVector p;
            ProSelection ref;
            CK(ProDtlattachGet(attach, &type, &view, p, &ref));
            note["position_mm"] = point_on_sheet(sheet, p);
            ProDtlattachFree(attach);
            ProTextStyle style;
            if (!ProDtlnotedataTextStyleGet(data, &style)) {
                double height;
                if (!ProTextStyleHeightGet(style, &height))
                    note["text_height"] = height;
                ProTextStyleFree(&style);
            }
            ProDtlnotedataFree(data);
            state["notes"].push_back(note);
        }
        ProArrayFree((ProArray *)&notes);
    }
    ProView *views = nullptr;
    ProError e = ProDrawingViewsCollect(drawing(), &views);
    if (e != PRO_TK_E_NOT_FOUND) {
        check(e, "CollectDrawingViews");
        CK(ProArraySizeGet((ProArray)views, &count));
        for (int i = 0; i < count; i++) {
            ProView v = views[i];
            int id, sheet;
            CK(ProDrawingViewIdGet(drawing(), v, &id));
            CK(ProDrawingViewSheetGet(drawing(), v, &sheet));
            ProName name;
            CK(ProDrawingViewNameGet(drawing(), v, name));
            double scale;
            CK(ProDrawingViewScaleGet(drawing(), v, &scale));
            ProPoint3d box[2];
            CK(ProDrawingViewOutlineGet(drawing(), v, box));
            ProDrawingViewDisplay display;
            CK(ProDrawingViewDisplayGet(drawing(), v, &display));
            ProMatrix transform;
            CK(ProDrawingViewTransformGet(drawing(), v, PRO_B_FALSE, transform));
            J rows = J::array();
            for (auto &row : transform)
                rows.push_back(J::array({row[0], row[1], row[2], row[3]}));
            state["views"].push_back({{"id", id},
                                      {"name", utf8(name)},
                                      {"sheet", sheet},
                                      {"scale", scale},
                                      {"display", (int)display.style},
                                      {"transform", rows},
                                      {"outline_mm", J::array({point_on_sheet(sheet, box[0]),
                                                               point_on_sheet(sheet, box[1])})}});
        }
        ProArrayFree((ProArray *)&views);
    }
    ProDwgtable *tables = nullptr;
    e = ProDrawingTablesCollect(drawing(), &tables);
    if (e != PRO_TK_E_NOT_FOUND) {
        check(e, "CollectDrawingTables");
        CK(ProArraySizeGet((ProArray)tables, &count));
        for (int i = 0; i < count; i++) {
            int nr, nc;
            CK(ProDwgtableRowsCount(&tables[i], &nr));
            CK(ProDwgtableColumnsCount(&tables[i], &nc));
            J rows = J::array();
            for (int r = 1; r <= nr; r++) {
                J row = J::array();
                for (int c = 1; c <= nc; c++) {
                    ProWstring *lines = nullptr;
                    ProError code =
                        ProDwgtableCelltextGet(&tables[i], c, r, PRODWGTABLE_NORMAL, &lines);
                    std::string text;
                    if (code != PRO_TK_E_NOT_FOUND && code != PRO_TK_GENERAL_ERROR) {
                        check(code, "GetTableCell");
                        int n;
                        CK(ProArraySizeGet((ProArray)lines, &n));
                        for (int l = 0; l < n; l++) {
                            if (l)
                                text += '\n';
                            text += utf8(lines[l]);
                        }
                        ProWstringproarrayFree(lines);
                    }
                    row.push_back(text);
                }
                rows.push_back(row);
            }
            state["tables"].push_back({{"id", tables[i].id}, {"cells", rows}});
        }
        ProArrayFree((ProArray *)&tables);
    }
    ProSolid *solids = nullptr;
    e = ProDrawingSolidsCollect(drawing(), &solids);
    if (e != PRO_TK_E_NOT_FOUND) {
        check(e, "CollectDrawingModels");
        CK(ProArraySizeGet((ProArray)solids, &count));
        for (int i = 0; i < count; i++) {
            ProName name;
            CK(ProMdlNameGet((ProMdl)solids[i], name));
            ProMdl owner = board;
            board = (ProMdl)solids[i];
            J solid;
            try {
                solid = inspection();
            } catch (...) {
                board = owner;
                throw;
            }
            board = owner;
            state["models"].push_back({{"name", utf8(name)}, {"inspection", solid}});
        }
        ProArrayFree((ProArray *)&solids);
    }
    for (auto alias : aliases)
        if (alias.value("kind", "") == "dimension") {
            ProView view = drawing_view(alias["view_id"]);
            ProSolid solid;
            CK(ProDrawingViewSolidGet(drawing(), view, &solid));
            ProDimension dim;
            CK(ProModelitemInit((ProMdl)solid, alias["id"], PRO_DIMENSION, &dim));
            ProView actual;
            CK(ProDrawingDimensionViewGet(drawing(), &dim, &actual));
            int id;
            CK(ProDrawingViewIdGet(drawing(), actual, &id));
            double value;
            CK(ProDimensionValueGet(&dim, &value));
            state["shown_dimensions"].push_back(
                {{"id", dim.id}, {"view_id", id}, {"value", value}});
        }
    inspect_drawing_annotations(state);
    return state;
}
static bool drawing_equal(const J &a, const J &b) {
    if (a.is_number() && b.is_number())
        return fabs(a.get<double>() - b.get<double>()) <=
               1e-6 * std::max(1.0, std::max(fabs(a.get<double>()), fabs(b.get<double>())));
    if (a.type() != b.type() || a.size() != b.size())
        return false;
    if (a.is_object()) {
        for (auto it = a.begin(); it != a.end(); ++it)
            if (!b.contains(it.key()) || !drawing_equal(it.value(), b[it.key()]))
                return false;
        return true;
    }
    if (a.is_array()) {
        for (size_t i = 0; i < a.size(); i++)
            if (!drawing_equal(a[i], b[i]))
                return false;
        return true;
    }
    return a == b;
}
static void verify_drawing(const J &a, const J &b) {
    if (!drawing_equal(a, b))
        throw std::runtime_error(
            "Drawing contents changed after reload, or live drawing differs from saved baseline");
}
static ProError drawing_hide_datum(ProFeature *f, ProError status, ProAppData) {
    if (status)
        return PRO_TK_NO_ERROR;
    ProFeattype type;
    CK(ProFeatureTypeGet(f, &type));
    if (type == PRO_FEAT_CSYS || type == PRO_FEAT_DATUM || type == PRO_FEAT_DATUM_POINT ||
        type == PRO_FEAT_DATUM_AXIS) {
        ProError e = ProModelitemHide(f);
        if (e != PRO_TK_NO_CHANGE)
            check(e, "HideDrawingSnapshotDatum");
    }
    return PRO_TK_NO_ERROR;
}
static void drawing_model_add(const J &op) {
    J source = component_sources.at(op["source_model_id"].get<std::string>());
    ProPath file;
    path(file, wide(source["part_file"]));
    ProMdl original;
    CK(ProMdlFiletypeLoad(file, PRO_MDLFILE_UNUSED, PRO_B_FALSE, &original));
    ProMdl owner = board;
    board = original;
    try {
        verify_saved(source["inspection"], inspection());
    } catch (...) {
        board = owner;
        throw;
    }
    board = owner;
    ProMdlType type;
    CK(ProMdlTypeGet(original, &type));
    if (type != PRO_MDL_PART && type != PRO_MDL_ASSEMBLY)
        throw std::runtime_error(
            "Drawing source snapshots require part, sheetmetal, or assembly models");
    ProMdl target_mdl = original;
    ProMdlName name = {};
    if (type == PRO_MDL_PART) {
        std::wstring token = std::filesystem::path(generic_job).filename().wstring();
        swprintf_s(name, L"d_%s_%u", token.substr(0, 16).c_str(),
                   (unsigned)generated_identity_index());
        CK(ProMdlnameCopy(original, name, &target_mdl));
        CK(ProSolidFeatVisit((ProSolid)target_mdl, drawing_hide_datum, nullptr, nullptr));
    } else {
        CK(ProMdlMdlnameGet(original, name));
    }
    CK(ProDrawingSolidAdd(drawing(), (ProSolid)target_mdl));
    aliases[op["label"].get<std::string>()] = {
        {"kind", "model"},
        {"name", utf8(name)},
        {"model_type", type == PRO_MDL_ASSEMBLY ? "assembly" : "part"},
        {"source_model_id", source["model_id"]},
        {"source_revision", source["revision"]},
        {"source_snapshot", true}};
}

// FEAT-013: find a datum plane feature id on a solid by name (e.g. FRONT/TOP/RIGHT).
static int find_datum_plane_id_on_solid(ProSolid solid, const std::string &plane_name) {
    struct DatumSearch {
        std::string target_upper;
        int found_id = -1;
    } search;
    for (char c : plane_name)
        search.target_upper.push_back((char)std::toupper((unsigned char)c));
    ProSolidFeatVisit(
        solid,
        [](ProFeature *feat, ProError status, ProAppData data) -> ProError {
            if (status != PRO_TK_NO_ERROR)
                return PRO_TK_NO_ERROR;
            auto *s = static_cast<DatumSearch *>(data);
            ProFeattype ftype = PRO_FEAT_INVALID;
            if (ProFeatureTypeGet(feat, &ftype) != PRO_TK_NO_ERROR || ftype != PRO_FEAT_DATUM)
                return PRO_TK_NO_ERROR;
            ProName fname = {};
            if (ProModelitemNameGet(feat, fname) == PRO_TK_NO_ERROR) {
                std::string u = utf8(fname);
                for (char &c : u)
                    c = (char)std::toupper((unsigned char)c);
                if (u == s->target_upper) {
                    J surfs = J::array();
                    if (ProFeatureGeomitemVisit(feat, PRO_SURFACE, collect_geom_ids, nullptr,
                                                &surfs) == PRO_TK_NO_ERROR &&
                        !surfs.empty() && surfs[0].contains("id") &&
                        surfs[0]["id"].is_number_integer()) {
                        s->found_id = surfs[0]["id"].get<int>();
                    } else {
                        s->found_id = feat->id;
                    }
                    return PRO_TK_E_FOUND;
                }
            }
            return PRO_TK_NO_ERROR;
        },
        nullptr, &search);
    return search.found_id;
}

// FEAT-013: apply a planar 2D cross section to a drawing view.
static J apply_drawing_view_section(ProView view, const J &sec_spec) {
    ProSolid solid = nullptr;
    CK(ProDrawingViewSolidGet(drawing(), view, &solid));
    std::string sec_name_str = sec_spec.value("name", "SEC_A");
    std::string plane_name = sec_spec.value("plane", "FRONT");
    int plane_id = find_datum_plane_id_on_solid(solid, plane_name);
    if (plane_id <= 0)
        throw std::runtime_error("Section datum plane '" + plane_name + "' not found on model");
    ProModelitem plane_mi = {};
    CK(ProModelitemInit((ProMdl)solid, plane_id, PRO_SURFACE, &plane_mi));
    mechdog::raii::ProSelectionHandle plane_sel;
    CK(ProSelectionAlloc(nullptr, &plane_mi, plane_sel.out()));
    ProMdlName xsec_mdl_name = {};
    wcscpy_s(xsec_mdl_name, wide(sec_name_str).c_str());
    ProSelection *empty_excl = nullptr;
    CK(ProArrayAlloc(0, sizeof(ProSelection), 1, (ProArray *)&empty_excl));
    ProXsecMdlname xsec_hdl = nullptr;
    ProError xerr =
        ProXSectionPlanarCreate(solid, xsec_mdl_name, plane_sel.get(), PRO_XSECTYPE_MODEL, nullptr,
                                0, PRO_XSEC_MODEL_EXCLUDE, empty_excl, nullptr, &xsec_hdl);
    ProArrayFree((ProArray *)&empty_excl);
    if (xerr != PRO_TK_NO_ERROR && xerr != PRO_TK_E_FOUND)
        check(xerr, "ProXSectionPlanarCreate");
    ProName xsec_name = {};
    wcscpy_s(xsec_name, wide(sec_name_str).c_str());
    ProView arrow_view = nullptr;
    if (sec_spec.contains("arrow_view") && !sec_spec["arrow_view"].is_null())
        arrow_view = drawing_view(sec_spec["arrow_view"]);
    CK(ProDrawingView2DSectionSet(drawing(), view, xsec_name, PRO_VIEW_SECTION_AREA_FULL, nullptr,
                                  nullptr, arrow_view));
    return {{"section_name", sec_name_str}, {"plane", plane_name}, {"plane_id", plane_id}};
}
static void drawing_style(ProView view, const std::string &style) {
    std::map<std::string, ProDisplayStyle> values = {
        {"wireframe", PRO_DISPSTYLE_WIREFRAME},
        {"hidden", PRO_DISPSTYLE_HIDDEN_LINE},
        {"no_hidden", PRO_DISPSTYLE_NO_HIDDEN},
        {"shaded", PRO_DISPSTYLE_SHADED},
        {"shaded_edges", PRO_DISPSTYLE_SHADED_WITH_EDGES}};
    ProDrawingViewDisplay display;
    CK(ProDrawingViewDisplayGet(drawing(), view, &display));
    display.style = values.at(style);
    display.tangent_edge_display = PRO_TANEDGE_NONE;
    CK(ProDrawingViewDisplaySet(drawing(), view, &display));
}
static ProDtlnotedata drawing_note_data(const J &op, int sheet) {
    ProDtlnotedata data;
    CK(ProDtlnotedataAlloc(board, &data));
    ProTextStyle style;
    CK(ProTextStyleAlloc(&style));
    CK(ProTextStyleHeightSet(style, op.value("text_height", 3.5)));
    CK(ProDtlnotedataTextStyleSet(data, style));
    ProTextStyleFree(&style);
    for (auto text : op["lines"]) {
        ProDtlnoteline line;
        ProDtlnotetext run;
        CK(ProDtlnotelineAlloc(&line));
        CK(ProDtlnotetextAlloc(&run));
        ProLine value;
        wcscpy_s(value, wide(text).c_str());
        CK(ProDtlnotetextStringSet(run, value));
        CK(ProDtlnotelineTextAdd(line, run));
        CK(ProDtlnotedataLineAdd(data, line));
        ProDtlnotetextFree(run);
        ProDtlnotelineFree(line);
    }
    ProPoint3d pos;
    sheet_point(sheet, op["position"], pos);
    ProDtlattach attach;
    CK(ProDtlattachAlloc(PRO_DTLATTACHTYPE_FREE, nullptr, pos, nullptr, &attach));
    CK(ProDtlnotedataAttachmentSet(data, attach));
    ProDtlattachFree(attach);
    CK(ProDtlnotedataDisplayedSet(data, PRO_B_TRUE));
    return data;
}
static void table_cell(ProDwgtable *table, int row, int column, const std::string &value) {
    int nr, nc;
    CK(ProDwgtableRowsCount(table, &nr));
    CK(ProDwgtableColumnsCount(table, &nc));
    if (row > nr || column > nc)
        throw std::runtime_error("Table cell outside table dimensions");
    std::wstring text = wide(value);
    mechdog::raii::ProArrayHandle<ProWstring> lines;
    CK(lines.allocate(1));
    lines[0] = const_cast<wchar_t *>(text.c_str());
    ProError e = ProDwgtableTextEnter(table, column, row, lines.get());
    check(e, "SetTableCell");
}
static void execute_drawing_operation_body(const J &op) {
    std::string kind = op["op"];
    staged_operation_result = J::object();
    has_staged_operation_result = false;
    log("PHASE=%s\n", kind.c_str());
    if (kind == "drawing_model")
        drawing_model_add(op);
    else if (kind == "drawing_import" || kind == "drawing_dimension_tolerance" ||
             kind == "drawing_gtol" || kind == "drawing_roughness") {
        if (kind == "drawing_import")
            staged_operation_result = {{"source_path", op.at("source_path")},
                                       {"source_sha256", op.at("source_sha256")}};
        else if (kind == "drawing_dimension_tolerance")
            staged_operation_result = set_drawing_dimension_tolerance(op);
        else if (kind == "drawing_gtol")
            staged_operation_result = add_drawing_gtol(op);
        else
            staged_operation_result = add_drawing_roughness(op);
        has_staged_operation_result = true;
    } else if (kind == "drawing_sheet") {
        int sheet = op["sheet"];
        if (op["action"] == "add")
            CK(ProDrawingSheetCreate(drawing(), &sheet));
        CK(ProDrawingCurrentSheetSet(drawing(), sheet));
        CK(ProDrawingFormatSizeSet(drawing(), sheet, VARIABLE_SIZE_IN_MM_PLOT, op["width"],
                                   op["height"]));
        if (op.contains("name")) {
            ProName name;
            wcscpy_s(name, wide(op["name"]).c_str());
            CK(ProDrawingSheetNameSet(drawing(), sheet, name));
        }
        stage_operation_result({{"op", kind}, {"sheet", sheet}});
    } else if (kind == "drawing_view" || kind == "drawing_projection") {
        ProView view;
        int sheet = op.value("sheet", 1);
        ProPoint3d p;
        J extra = J::object();
        if (kind == "drawing_projection") {
            ProView parent = drawing_view(op["parent"]);
            CK(ProDrawingViewSheetGet(drawing(), parent, &sheet));
            sheet_point(sheet, op["position"], p);
            if (op.contains("detail") && op["detail"].is_object()) {
                // FEAT-013: Detail View via ProDrawingViewDetailCreate
                const J &det = op["detail"];
                ProSolid solid = nullptr;
                CK(ProDrawingViewSolidGet(drawing(), parent, &solid));
                ProVector center = {0.0, 0.0, 0.0};
                if (det.contains("center_mm") && det["center_mm"].is_array() &&
                    det["center_mm"].size() == 3) {
                    center[0] = det["center_mm"][0].get<double>();
                    center[1] = det["center_mm"][1].get<double>();
                    center[2] = det["center_mm"][2].get<double>();
                }
                double radius_mm = det.value("radius_mm", 15.0);
                // Pick a real solid PRO_EDGE on the model as ref_point anchor
                // (ProDrawingViewDetailCreate requires a geometric entity on the parent view, not a
                // PRO_FEATURE).
                ProModelitem anchor_mi = {};
                ProVector anchor_pt = {center[0], center[1], center[2]};
                struct EdgePick {
                    ProSolid solid;
                    ProVector target;
                    double best_d2 = 1e30;
                    int best_edge_id = -1;
                    ProVector best_pt = {0.0, 0.0, 0.0};
                } ep = {solid, {center[0], center[1], center[2]}};
                ProSolidFeatVisit(
                    solid,
                    [](ProFeature *feat, ProError status, ProAppData data) -> ProError {
                        if (status != PRO_TK_NO_ERROR)
                            return PRO_TK_NO_ERROR;
                        auto *p = static_cast<EdgePick *>(data);
                        J eids = J::array();
                        if (ProFeatureGeomitemVisit(feat, PRO_EDGE, collect_geom_ids, nullptr,
                                                    &eids) == PRO_TK_NO_ERROR) {
                            for (const auto &item : eids) {
                                int eid = item.value("id", -1);
                                if (eid <= 0)
                                    continue;
                                ProEdge edge = nullptr;
                                if (ProEdgeInit(p->solid, eid, &edge) != PRO_TK_NO_ERROR)
                                    continue;
                                ProVector mid = {0.0, 0.0, 0.0};
                                if (ProEdgeXyzdataEval(edge, 0.5, mid, nullptr, nullptr, nullptr) !=
                                    PRO_TK_NO_ERROR)
                                    continue;
                                double dx = mid[0] - p->target[0], dy = mid[1] - p->target[1],
                                       dz = mid[2] - p->target[2];
                                double d2 = dx * dx + dy * dy + dz * dz;
                                if (d2 < p->best_d2) {
                                    p->best_d2 = d2;
                                    p->best_edge_id = eid;
                                    p->best_pt[0] = mid[0];
                                    p->best_pt[1] = mid[1];
                                    p->best_pt[2] = mid[2];
                                }
                            }
                        }
                        return PRO_TK_NO_ERROR;
                    },
                    nullptr, &ep);
                if (ep.best_edge_id > 0) {
                    CK(ProModelitemInit((ProMdl)solid, ep.best_edge_id, PRO_EDGE, &anchor_mi));
                    anchor_pt[0] = ep.best_pt[0];
                    anchor_pt[1] = ep.best_pt[1];
                    anchor_pt[2] = ep.best_pt[2];
                } else {
                    CK(ProMdlToModelitem((ProMdl)solid, &anchor_mi));
                }
                mechdog::raii::ProSelectionHandle ref_sel;
                CK(ProSelectionAlloc(nullptr, &anchor_mi, ref_sel.out()));
                CK(ProSelectionViewSet(parent, &ref_sel.value));
                CK(ProSelectionPoint3dSet(anchor_pt, &ref_sel.value));

                // Construct closed circular spline curve_data in world (drawing) space around
                // anchor_pt transformed by the parent view's model-to-drawing transform.
                ProMatrix view_trf = {};
                ProPoint3d world_center = {anchor_pt[0], anchor_pt[1], anchor_pt[2]};
                double view_scale = 1.0;
                if (ProDrawingViewTransformGet(drawing(), parent, PRO_B_TRUE, view_trf) ==
                    PRO_TK_NO_ERROR) {
                    ProPntTrfEval(anchor_pt, view_trf, world_center);
                    double sx = std::sqrt(view_trf[0][0] * view_trf[0][0] +
                                          view_trf[0][1] * view_trf[0][1] +
                                          view_trf[0][2] * view_trf[0][2]);
                    if (sx > 1e-9)
                        view_scale = sx;
                }
                double world_r = radius_mm * view_scale;
                const int n_pts = 9;
                double *par_arr = nullptr;
                ProPoint3d *pnt_arr = nullptr;
                ProPoint3d *tan_arr = nullptr;
                CK(ProArrayAlloc(n_pts, sizeof(double), 1, (ProArray *)&par_arr));
                CK(ProArrayAlloc(n_pts, sizeof(ProPoint3d), 1, (ProArray *)&pnt_arr));
                CK(ProArrayAlloc(n_pts, sizeof(ProPoint3d), 1, (ProArray *)&tan_arr));
                const double pi2 = 6.28318530717958647692;
                for (int i = 0; i < n_pts; ++i) {
                    double frac = (double)i / (double)(n_pts - 1);
                    double ang = frac * pi2;
                    par_arr[i] = frac;
                    pnt_arr[i][0] = world_center[0] + world_r * std::cos(ang);
                    pnt_arr[i][1] = world_center[1] + world_r * std::sin(ang);
                    pnt_arr[i][2] = world_center[2];
                    tan_arr[i][0] = -world_r * pi2 * std::sin(ang);
                    tan_arr[i][1] = world_r * pi2 * std::cos(ang);
                    tan_arr[i][2] = 0.0;
                }
                ProCurvedata *cdata = nullptr;
                CK(ProCurvedataAlloc(&cdata));
                CK(ProSplinedataInit(par_arr, pnt_arr, tan_arr, n_pts, cdata));
                ProError derr =
                    ProDrawingViewDetailCreate(drawing(), parent, ref_sel.get(), cdata, p, &view);
                ProCurvedataFree(cdata);
                ProArrayFree((ProArray *)&par_arr);
                ProArrayFree((ProArray *)&pnt_arr);
                ProArrayFree((ProArray *)&tan_arr);
                check(derr, "ProDrawingViewDetailCreate");
                if (det.contains("scale") && det["scale"].is_number())
                    CK(ProDrawingViewScaleSet(drawing(), view, det["scale"].get<double>()));
                extra["detail"] = {{"radius_mm", radius_mm},
                                   {"center_mm", J::array({center[0], center[1], center[2]})}};
            } else {
                CK(ProDrawingProjectedviewCreate(drawing(), parent, PRO_B_FALSE, p, &view));
            }
            extra["parent_id"] = drawing_id(op["parent"], "view");
        } else {
            std::string label = op["model"];
            if (!aliases.contains(label) || aliases[label].value("kind", "") != "model")
                throw std::runtime_error("Unknown drawing source model label");
            ProName name;
            wcscpy_s(name, wide(aliases[label]["name"]).c_str());
            ProMdlType src_type = aliases[label].value("model_type", "part") == "assembly"
                                      ? PRO_MDL_ASSEMBLY
                                      : PRO_MDL_PART;
            ProMdl source;
            CK(ProMdlInit(name, src_type, &source));
            sheet_point(sheet, op["position"], p);
            std::string orient = op["orientation"];
            V right = {1, 0, 0}, up = {0, 0, 1};
            if (orient == "back")
                right = {-1, 0, 0};
            else if (orient == "top")
                up = {0, 1, 0};
            else if (orient == "bottom")
                up = {0, -1, 0};
            else if (orient == "right")
                right = {0, 1, 0};
            else if (orient == "left")
                right = {0, -1, 0};
            else if (orient == "isometric") {
                right = {sqrt(.5), sqrt(.5), 0};
                up = {-sqrt(1.0 / 6), sqrt(1.0 / 6), sqrt(2.0 / 3)};
            }
            V normal = cross(right, up);
            ProMatrix matrix = {};
            for (int i = 0; i < 3; i++) {
                matrix[i][0] = right[i];
                matrix[i][1] = up[i];
                matrix[i][2] = normal[i];
            }
            matrix[3][3] = 1;
            CK(ProDrawingGeneralviewCreate(drawing(), (ProSolid)source, sheet, PRO_B_FALSE, p,
                                           op["scale"], matrix, &view));
            extra["source"] = label;
        }
        int id;
        CK(ProDrawingViewIdGet(drawing(), view, &id));
        ProName name;
        wcscpy_s(name, wide(op["label"]).c_str());
        CK(ProDrawingViewNameSet(drawing(), view, name));
        if (!(kind == "drawing_projection" && op.contains("detail") && op["detail"].is_object()))
            drawing_style(view, op["display"]);
        if (op.contains("section") && op["section"].is_object())
            extra["section"] = apply_drawing_view_section(view, op["section"]);
        extra["sheet"] = sheet;
        remember_drawing(op, "view", id, extra);
    } else if (kind == "drawing_view_update") {
        ProView view = drawing_view(op["view"]);
        int sheet;
        CK(ProDrawingViewSheetGet(drawing(), view, &sheet));
        if (op.contains("scale"))
            CK(ProDrawingViewScaleSet(drawing(), view, op["scale"]));
        if (op.contains("move")) {
            ProVector move;
            sheet_point(sheet, op["move"], move, true);
            CK(ProDrawingViewMove(drawing(), view, move));
        }
        if (op.contains("display"))
            drawing_style(view, op["display"]);
    } else if (kind == "drawing_note") {
        int sheet = op["sheet"];
        CK(ProDrawingCurrentSheetSet(drawing(), sheet));
        ProDtlnotedata data = drawing_note_data(op, sheet);
        ProDtlnote note;
        CK(ProDtlnoteCreate(board, nullptr, data, &note));
        ProDtlnotedataFree(data);
        remember_drawing(op, "note", note.id, {{"sheet", sheet}});
    } else if (kind == "drawing_note_update") {
        int id = drawing_id(op["note"], "note");
        J state = drawing_inspection(), current;
        for (auto note : state["notes"])
            if (note["id"] == id)
                current = note;
        if (current.is_null())
            throw std::runtime_error("Drawing note not found");
        int sheet = current["sheet"];
        CK(ProDrawingCurrentSheetSet(drawing(), sheet));
        J spec = {{"lines", op.value("lines", current["lines"])},
                  {"position", op.value("position", current["position_mm"])},
                  {"text_height", op.value("text_height", current.value("text_height", 3.5))}};
        ProDtlnote note;
        CK(ProModelitemInit(board, id, PRO_NOTE, &note));
        ProDtlnotedata data = drawing_note_data(spec, sheet);
        CK(ProDtlnoteModify(&note, nullptr, data));
        ProDtlnotedataFree(data);
    } else if (kind == "drawing_table") {
        int sheet = op["sheet"];
        CK(ProDrawingCurrentSheetSet(drawing(), sheet));
        ProPoint3d p;
        sheet_point(sheet, op["position"], p);
        J effective_cells =
            op.contains("cells") && op["cells"].is_array() ? op["cells"] : J::array();
        J bom_summary = J::object();
        if (op.contains("bom_model") && op["bom_model"].is_string()) {
            // FEAT-013: auto-generate BOM table rows from assembly/part model
            std::string mlabel = op["bom_model"].get<std::string>();
            if (!aliases.contains(mlabel) || aliases[mlabel].value("kind", "") != "model")
                throw std::runtime_error("Unknown drawing bom_model label: " + mlabel);
            ProName mname = {};
            wcscpy_s(mname, wide(aliases[mlabel]["name"]).c_str());
            ProMdlType mtype = aliases[mlabel].value("model_type", "part") == "assembly"
                                   ? PRO_MDL_ASSEMBLY
                                   : PRO_MDL_PART;
            ProMdl src_mdl = nullptr;
            CK(ProMdlInit(mname, mtype, &src_mdl));
            std::vector<std::string> order;
            std::map<std::string, int> counts;
            if (mtype == PRO_MDL_ASSEMBLY) {
                struct BomWalk {
                    std::vector<std::string> *order;
                    std::map<std::string, int> *counts;
                } bw = {&order, &counts};
                ProSolidFeatVisit(
                    (ProSolid)src_mdl,
                    [](ProFeature *feat, ProError status, ProAppData data) -> ProError {
                        if (status != PRO_TK_NO_ERROR)
                            return PRO_TK_NO_ERROR;
                        auto *w = static_cast<BomWalk *>(data);
                        ProFeattype ft = PRO_FEAT_INVALID;
                        if (ProFeatureTypeGet(feat, &ft) != PRO_TK_NO_ERROR ||
                            ft != PRO_FEAT_COMPONENT)
                            return PRO_TK_NO_ERROR;
                        ProFeatStatus st = PRO_FEAT_INVALID;
                        if (ProFeatureStatusGet(feat, &st) == PRO_TK_NO_ERROR &&
                            st != PRO_FEAT_ACTIVE)
                            return PRO_TK_NO_ERROR;
                        ProMdl cm = nullptr;
                        if (ProAsmcompMdlGet((ProAsmcomp *)feat, &cm) == PRO_TK_NO_ERROR && cm) {
                            ProMdlName cname = {};
                            if (ProMdlMdlnameGet(cm, cname) == PRO_TK_NO_ERROR) {
                                std::string s = utf8(cname);
                                if (!w->counts->count(s))
                                    w->order->push_back(s);
                                (*w->counts)[s]++;
                            }
                        }
                        return PRO_TK_NO_ERROR;
                    },
                    nullptr, &bw);
            } else {
                std::string s = utf8(mname);
                order.push_back(s);
                counts[s] = 1;
            }
            effective_cells = J::array({J::array({"ITEM", "PART NAME", "QTY"})});
            int total_qty = 0;
            for (size_t i = 0; i < order.size(); ++i) {
                int q = counts[order[i]];
                total_qty += q;
                effective_cells.push_back(
                    J::array({std::to_string(i + 1), order[i].substr(0, 79), std::to_string(q)}));
            }
            bom_summary = {{"bom_model", mlabel},
                           {"item_count", (int)order.size()},
                           {"total_qty", total_qty},
                           {"rows", effective_cells}};
        }
        ProDwgtabledata data;
        CK(ProDwgtabledataAlloc(&data));
        CK(ProDwgtabledataOriginSet(data, p));
        CK(ProDwgtabledataSizetypeSet(data, PRODWGTABLESIZE_SCREEN));
        ProMatrix tr;
        double mm = drawing_sheet_transform(sheet, tr), scale = mm;
        std::vector<double> widths;
        for (auto w : op["columns"])
            widths.push_back(w.get<double>() / scale);
        std::vector<ProHorzJust> just(widths.size(), PROHORZJUST_LEFT);
        std::vector<double> heights(effective_cells.size(), op["row_height"].get<double>() / scale);
        CK(ProDwgtabledataColumnsSet(data, (int)widths.size(), widths.data(), just.data()));
        CK(ProDwgtabledataRowsSet(data, (int)heights.size(), heights.data()));
        ProDwgtable table;
        CK(ProDrawingTableCreate(drawing(), data, PRO_B_TRUE, &table));
        for (size_t c = 0; c < widths.size(); c++) {
            double actual;
            CK(ProDwgtableColumnSizeGet(&table, -1, (int)c, &actual));
            if (fabs(actual * mm * tr[0][0] - op["columns"][c].get<double>()) > 1e-6)
                throw std::runtime_error("Table column width differs from requested mm");
        }
        for (size_t r = 0; r < heights.size(); r++) {
            double actual;
            CK(ProDwgtableRowSizeGet(&table, -1, (int)r, &actual));
            if (fabs(actual * mm * tr[1][1] - op["row_height"].get<double>()) > 1e-6)
                throw std::runtime_error("Table row height differs from requested mm");
        }
        for (size_t r = 0; r < effective_cells.size(); r++)
            for (size_t c = 0; c < widths.size(); c++)
                table_cell(&table, (int)r + 1, (int)c + 1, effective_cells[r][c]);
        J tbl_extra = {{"sheet", sheet}};
        if (!bom_summary.empty())
            tbl_extra["bom"] = bom_summary;
        remember_drawing(op, "table", table.id, tbl_extra);
    } else if (kind == "drawing_table_cell") {
        ProDwgtable table = drawing_table(op["table"]);
        table_cell(&table, op["row"], op["column"], op["text"]);
    } else if (kind == "drawing_dimension") {
        ProView view = drawing_view(op["view"]);
        int current_sheet;
        CK(ProDrawingViewSheetGet(drawing(), view, &current_sheet));
        CK(ProDrawingCurrentSheetSet(drawing(), current_sheet));
        ProSolid source;
        CK(ProDrawingViewSolidGet(drawing(), view, &source));
        ProDimension dim;
        CK(ProModelitemInit((ProMdl)source, op["dimension_id"], PRO_DIMENSION, &dim));
        {
            ProError shown = ProAnnotationShow(&dim, nullptr, view);
            if (shown != PRO_TK_NO_CHANGE)
                check(shown, "ShowDrawingDimension");
        }
        if (op.contains("position")) {
            int sheet;
            CK(ProDrawingViewSheetGet(drawing(), view, &sheet));
            ProPoint3d p;
            sheet_point(sheet, op["position"], p);
            CK(ProDrawingDimensionMove(drawing(), &dim, p));
        }
        remember_drawing(op, "dimension", dim.id, {{"view_id", drawing_id(op["view"], "view")}});
    } else if (kind == "drawing_delete") {
        std::string type = op["kind"];
        int id = drawing_id(op["target"], type.c_str());
        if (type == "view") {
            for (auto a : aliases)
                if (a.value("parent_id", -1) == id ||
                    (a.value("kind", "") == "dimension" && a.value("view_id", -1) == id))
                    throw std::runtime_error("Remove dependent projected views/dimensions first");
            ProView view = drawing_view(id);
            CK(ProDrawingViewDelete(drawing(), view, PRO_B_FALSE));
        } else if (type == "note") {
            ProDtlnote note;
            CK(ProModelitemInit(board, id, PRO_NOTE, &note));
            CK(ProDtlnoteDelete(&note, nullptr));
        } else if (type == "dimension") {
            ProView view = drawing_view(aliases[op["target"].get<std::string>()]["view_id"]);
            ProSolid solid;
            CK(ProDrawingViewSolidGet(drawing(), view, &solid));
            ProDimension dim;
            CK(ProModelitemInit((ProMdl)solid, id, PRO_DIMENSION, &dim));
            ProError e = ProDrawingAnnotationErase(drawing(), &dim);
            if (e != PRO_TK_NO_CHANGE)
                check(e, "EraseDrawingDimension");
        } else if (type == "gtol") {
            ProGtol frame;
            CK(ProModelitemInit(board, id, PRO_GTOL, &frame));
            CK(ProGtolDelete(&frame));
        } else if (type == "roughness") {
            ProDtlsyminst symbol;
            CK(ProModelitemInit(board, id, PRO_SYMBOL_INSTANCE, &symbol));
            CK(ProDtlsyminstDelete(&symbol));
        } else {
            ProDwgtable table = drawing_table(id);
            CK(ProDwgtableDelete(&table, PRO_B_TRUE));
        }
        for (auto it = aliases.begin(); it != aliases.end();)
            if (it.value().value("kind", "") == type &&
                (type == "dimension" ? it.key() == op["target"].get<std::string>()
                                     : it.value().value("id", -1) == id))
                it = aliases.erase(it);
            else
                ++it;
    } else if (kind == "export") {
        ProPath output;
        std::string format = op["format"];
        path(output,
             generic_job + L"\\output\\" + model_name + (format == "pdf" ? L".pdf" : L".jpg"));
        // One staged detail per input (T02); the JPEG capture adds its raw codes
        // to this record instead of appending another one.
        J export_detail = {{"op", kind}, {"file", utf8(output)}};
        if (format == "pdf") {
            ProPDFOptions opts;
            CK(ProPDFoptionsAlloc(&opts));
            ProError e = ProPDFExport(board, output, opts);
            ProPDFoptionsFree(opts);
            check(e, "ExportDrawingPDF");
        } else if (format == "jpeg") {
            // Shared capture (T07). A drawing owns its view, so the fixed model
            // view matrix is not applied; the target window, refit/repaint order
            // and raster call are the same ones the job preview uses.
            PreviewStepOutcome preview =
                capture_preview(board, generic_job + L"\\output\\" + model_name + L".jpg", false,
                                12, 8, PRORASTERTYPE_JPEG);
            J preview_json = preview_outcome_json(preview);
            log("PREVIEW=%s\n", preview_json.dump().c_str());
            export_detail["preview_code"] = preview.raster_code;
            export_detail["preview"] = preview_json;
            if (!preview_written(preview)) {
                stage_operation_result(export_detail);
                throw std::runtime_error("Drawing preview capture failed at " +
                                         preview.failed_step + " (code " +
                                         std::to_string(preview.failed_code) + ", raster code " +
                                         std::to_string(preview.raster_code) + ")");
            }
        } else
            throw std::runtime_error("Drawing export supports PDF/JPEG");
        stage_operation_result(export_detail);
    } else if (kind != "save" && kind != "regenerate")
        throw std::runtime_error("Unsupported drawing operation: " + kind);
    if (kind != "export")
        drawing_regenerate();
    // One terminal record per drawing input (T02); effect_status is finalized
    // by the job once the save or rollback outcome is known.
    J result = has_staged_operation_result ? staged_operation_result : J::object();
    result.update({{"op", kind},
                   {"index", operation_position},
                   {"label", op.value("label", "")},
                   {"succeeded", true},
                   {"execution_status", "succeeded"},
                   {"effect_status", "unknown"}});
    append_operation_result(std::move(result));
}
static void execute_drawing_operation(const J &op) {
    try {
        execute_drawing_operation_body(op);
    } catch (...) {
        std::string kind = op["op"];
        J failure = has_staged_operation_result ? staged_operation_result : J::object();
        failure.update({{"op", kind},
                        {"index", operation_position},
                        {"label", op.value("label", "")},
                        {"succeeded", false},
                        {"execution_status", "failed"},
                        {"effect_status", "unknown"}});
        append_operation_result(std::move(failure));
        throw;
    }
}
static std::wstring latest_drawing_file() {
    std::filesystem::path newest;
    int best = -1;
    std::wstring prefix = model_name + L".drw.";
    for (auto entry : std::filesystem::directory_iterator(folder)) {
        std::wstring name = entry.path().filename().wstring();
        if (name.rfind(prefix, 0))
            continue;
        try {
            int v = std::stoi(name.substr(prefix.size()));
            if (v > best) {
                best = v;
                newest = entry.path();
            }
        } catch (...) {
        }
    }
    if (newest.empty())
        throw std::runtime_error("Saved drawing file not found");
    return newest.wstring();
}
int run_drawing(const std::wstring &job) {
    generic_job = job;
    J report = {{"success", false},
                {"saved_file_reloaded_and_verified", false},
                {"rollback_succeeded", false}},
      request;
    ProProcessHandle process = {};
    bool connected = false, mutated = false;
    bool guard_lock_acquired = false, guard_lock_abandoned = false;
    mechdog::guard::GuardSnapshot guard_snapshot;
    std::unique_ptr<mechdog::guard::NativeExecutionMutex> exec_mutex;
    std::wstring checkpoint;
    board_log = _wfsopen((job + L"\\native.log").c_str(), L"w", _SH_DENYNO);
    if (!board_log)
        return 3;
    try {
        std::ifstream input(job + L"\\request.json");
        input >> request;
        exec_mutex = std::make_unique<mechdog::guard::NativeExecutionMutex>(2000);
        guard_lock_acquired = exec_mutex->acquired();
        guard_lock_abandoned = exec_mutex->abandoned_recovered();
        J model = request["model"];
        // Split registry records pass controlled references instead of inline
        // payloads; legacy requests keep the inline dicts (BUG-077).
        aliases = model.contains("aliases_ref") ? read_inspection_ref(model.at("aliases_ref"))
                                                : model["aliases"];
        component_sources = request.value("components", J::object());
        for (auto item = component_sources.begin(); item != component_sources.end(); ++item) {
            if (item.value().contains("aliases_ref"))
                item.value()["aliases"] = read_inspection_ref(item.value().at("aliases_ref"));
            if (item.value().contains("inspection_ref"))
                item.value()["inspection"] = read_inspection_ref(item.value().at("inspection_ref"));
        }
        model_name = wide(model["model_name"]);
        folder = wide(model["output_directory"]);
        if (!model["part_file"].is_null())
            checkpoint = wide(model["part_file"]);
        CK(connect_creo(&process));
        connected = true;
        guard_snapshot = mechdog::guard::check_sketcher_not_active(false);
        ProName name;
        wcscpy_s(name, model_name.c_str());
        ProError found = ProMdlInit(name, PRO_MDL_DRAWING, &board);
        if (request["new"].get<bool>()) {
            if (found == PRO_TK_NO_ERROR)
                throw std::runtime_error("Drawing name already exists in the session");
            if (found != PRO_TK_E_NOT_FOUND)
                check(found, "FindDrawingName");
            const J &first = request.at("operations").at(0);
            const bool import = first.at("op") == "drawing_import";
            ProMdl templ;
            if (import)
                templ = drawing_import_source(first);
            else {
                ProPath file;
                path(file, wide(request["template_file"]));
                CK(ProMdlFiletypeLoad(file, PRO_MDLFILE_UNUSED, PRO_B_FALSE, &templ));
            }
            ProMdlName copy_name;
            wcscpy_s(copy_name, model_name.c_str());
            CK(ProMdlnameCopy(templ, copy_name, &board));
            mutated = true;
            // Template drawings contain graphical view placeholders. Start on a clean
            // sheet so those symbols cannot leak into the user's views or PDF.
            if (!import) {
                drawing_display();
                int original_count, blank;
                CK(ProDrawingSheetsCount(drawing(), &original_count));
                CK(ProDrawingSheetCreate(drawing(), &blank));
                CK(ProDrawingCurrentSheetSet(drawing(), blank));
                for (int i = 0; i < original_count; i++)
                    CK(ProDrawingSheetDelete(drawing(), 1));
                CK(ProDrawingCurrentSheetSet(drawing(), 1));
            }
        } else {
            if (found == PRO_TK_E_NOT_FOUND) {
                ProPath file;
                path(file, checkpoint);
                CK(ProMdlFiletypeLoad(file, PRO_MDLFILE_UNUSED, PRO_B_FALSE, &board));
            } else
                check(found, "FindDrawing");
            ProPath origin;
            CK(ProMdlOriginGet(board, origin));
            std::wstring prefix = folder + L"\\";
            if (_wcsnicmp(origin, prefix.c_str(), prefix.size()))
                throw std::runtime_error("Drawing origin does not match owned model directory");
        }
        drawing_display();
        if (!request["new"].get<bool>() && !request.value("readonly", false)) {
            J baseline = model.contains("inspection_ref")
                             ? read_inspection_ref(model.at("inspection_ref"))
                             : model.at("inspection");
            verify_drawing(baseline, drawing_baseline_projection(drawing_inspection(), baseline));
        }
        int drawing_operation_index = -1;
        for (auto op : request["operations"]) {
            operation_position = ++drawing_operation_index;
            if (!request.value("readonly", false))
                mutated = true;
            mechdog::guard::check_target_model_handle(board, PRO_MDL_DRAWING, mutated);
            execute_drawing_operation(op);
        }
        drawing_regenerate();
        J state = drawing_inspection();
        std::wstring saved = checkpoint;
        if (!request.value("readonly", false)) {
            ProPath destination;
            path(destination, folder);
            CK(ProMdlnameBackup(board, destination));
            saved = latest_drawing_file();
            J before = state;
            reload_drawing_checkpoint(saved, process, connected);
            state = drawing_inspection();
            verify_drawing(before, state);
            report["saved_file_reloaded_and_verified"] = true;
        }
        finalize_operation_results(request, true, false, request.value("readonly", false), false);
        report.update({{"success", true},
                       {"toolkit_code", 0},
                       {"inspection", state},
                       {"aliases", aliases},
                       {"part_file", utf8(saved)},
                       {"operations", operation_results},
                       {"guard", mechdog::guard::build_guard_ok_receipt(
                                     guard_snapshot, guard_lock_acquired, guard_lock_abandoned)}});
    } catch (const mechdog::guard::GuardFailure &error) {
        report["error_code"] = error.code();
        report["code"] = error.code();
        report["toolkit_code"] = PRO_TK_GENERAL_ERROR;
        report["message"] = error.what();
        report["guard"] =
            mechdog::guard::build_guard_receipt(error, guard_lock_acquired, guard_lock_abandoned);
        if (error.pre_flight_rejection())
            report["model_unchanged"] = true;
    } catch (ProError error) {
        report["toolkit_code"] = error;
        report["message"] = "Toolkit drawing operation failed; inspect native.log";
    } catch (std::exception &error) {
        report["toolkit_code"] = PRO_TK_GENERAL_ERROR;
        report["message"] = error.what();
    }
    if (!report["success"].get<bool>() && connected && mutated && !checkpoint.empty()) {
        try {
            reload_drawing_checkpoint(checkpoint, process, connected);
            const J &rollback_model = request["model"];
            aliases = rollback_model.contains("aliases_ref")
                          ? read_inspection_ref(rollback_model.at("aliases_ref"))
                          : rollback_model["aliases"];
            J baseline = rollback_model.contains("inspection_ref")
                             ? read_inspection_ref(rollback_model.at("inspection_ref"))
                             : rollback_model.at("inspection");
            verify_drawing(baseline, drawing_baseline_projection(drawing_inspection(), baseline));
            report["rollback_succeeded"] = true;
        } catch (...) {
            report["rollback_message"] = "Drawing checkpoint could not be restored and verified";
        }
    }
    if (!report["success"].get<bool>()) {
        finalize_operation_results(request, false, report.value("rollback_succeeded", false),
                                   request.is_object() && request.value("readonly", false), false);
        report["operations"] = operation_results;
    }
    log("PHASE=disconnect\n");
    int delivered = deliver_worker_result(job, report, connected, [&]() {
        int code = ProEngineerDisconnect(&process, 15);
        log("DISCONNECT=%d\n", code);
        return code;
    });
    log("PHASE=result_delivery_complete\n");
    fclose(board_log);
    board_log = nullptr;
    return delivered;
}
