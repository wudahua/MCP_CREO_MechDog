// ir_source_assembly.cpp - C3 read-only recursive assembly & constraint export (MIT).
// Strictly read-only: NEVER calls ProMdlSave on the assembly or any child model.
#include "pch.h"
#include "generic_internal.h"
#include "ir_source_internal.h"
#include <ProAsmcomp.h>
#include <ProAsmcomppath.h>
#include <vector>

namespace irsrc {

namespace {

static ProError collect_asm_feats_cb(ProFeature *f, ProError, ProAppData data) {
    static_cast<std::vector<ProFeature> *>(data)->push_back(*f);
    return PRO_TK_NO_ERROR;
}

static std::string datum_side_name(ProDatumside side) {
    if (side == PRO_DATUM_SIDE_YELLOW)
        return "yellow";
    if (side == PRO_DATUM_SIDE_RED)
        return "red";
    return "none";
}

static J sample_asm_selection(ProSelection sel, ProSolid asm_solid, double scale_mm) {
    if (!sel)
        return nullptr;
    J info = sample_reference_selection(sel, scale_mm);
    if (info.is_null())
        info = J::object();

    ProAsmcomppath path = {};
    if (ProSelectionAsmcomppathGet(sel, &path) == PRO_TK_NO_ERROR) {
        J id_table = J::array();
        for (int i = 0; i < path.table_num; ++i)
            id_table.push_back(path.comp_id_table[i]);
        info["comp_id_path"] = id_table;
        if (path.table_num >= 1) {
            info["owner_feature_id"] = path.comp_id_table[0];
            // Resolve immediate child model name for auditability
            ProAsmcomp owner_comp = {};
            if (ProModelitemInit(asm_solid, path.comp_id_table[0], PRO_FEATURE, &owner_comp) ==
                PRO_TK_NO_ERROR) {
                ProMdl owner_mdl = nullptr;
                if (ProAsmcompMdlGet(&owner_comp, &owner_mdl) == PRO_TK_NO_ERROR && owner_mdl) {
                    ProMdlName nm = {};
                    if (ProMdlMdlnameGet(owner_mdl, nm) == PRO_TK_NO_ERROR)
                        info["owner_model_name"] = utf8(std::wstring(nm));
                }
            }
        } else {
            info["owner_feature_id"] = -1;
            info["owner_model_name"] = "@assembly";
        }
    }
    return info;
}

static J export_assembly_level(ProSolid asm_solid, double scale_mm, bool include_suppressed,
                               int depth) {
    std::vector<ProFeature> feats;
    ProSolidFeatVisit(asm_solid, collect_asm_feats_cb, nullptr, &feats);

    J components = J::array();
    for (ProFeature &f : feats) {
        ProFeattype ftype = PRO_FEAT_FIRST_FEAT;
        ProFeatStatus fstatus = PRO_FEAT_ACTIVE;
        ProFeatureTypeGet(&f, &ftype);
        if (ftype != PRO_FEAT_COMPONENT)
            continue;
        ProFeatureStatusGet(&f, &fstatus);
        const bool suppressed =
            (fstatus == PRO_FEAT_SUPPRESSED || fstatus == PRO_FEAT_FAMTAB_SUPPRESSED);
        if (suppressed && !include_suppressed)
            continue;

        ProAsmcomp comp = {};
        if (ProModelitemInit(asm_solid, f.id, PRO_FEATURE, &comp) != PRO_TK_NO_ERROR)
            continue;

        J cj = {
            {"feature_id", f.id},
            {"feat_name", feat_name_utf8(&f)},
            {"suppressed", suppressed},
        };
        if (suppressed) {
            components.push_back(std::move(cj));
            continue;
        }

        ProMdl child = nullptr;
        ProError child_err = ProAsmcompMdlGet(&comp, &child);
        if (child_err != PRO_TK_NO_ERROR || !child) {
            cj["missing"] = true;
            cj["model_query_code"] = (int)child_err;
            components.push_back(std::move(cj));
            continue;
        }

        ProMdlType child_type = PRO_MDL_PART;
        ProMdlTypeGet(child, &child_type);
        ProMdlName cname = {};
        std::string model_name_str;
        if (ProMdlMdlnameGet(child, cname) == PRO_TK_NO_ERROR)
            model_name_str = utf8(std::wstring(cname));

        cj["model_name"] = model_name_str;
        cj["model_type"] = (child_type == PRO_MDL_ASSEMBLY) ? "assembly" : "part";

        // Current solved member-to-parent transform (row-vector 4x4 in Creo)
        ProMatrix mat = {};
        ProError trf_err = component_to_assembly_transform(&comp, mat);
        if (trf_err != PRO_TK_NO_ERROR)
            trf_err = ProAsmcompPositionGet(&comp, mat);
        if (trf_err == PRO_TK_NO_ERROR) {
            // Convert row-vector ProMatrix to row-major 3x3 R (P_parent = R * P_local + T)
            // where R[r][c] = mat[c][r] and T = mat[3][0..2] * scale_mm.
            J rot_rm = J::array({
                J::array({mat[0][0], mat[1][0], mat[2][0]}),
                J::array({mat[0][1], mat[1][1], mat[2][1]}),
                J::array({mat[0][2], mat[1][2], mat[2][2]}),
            });
            J trans_mm =
                J::array({mat[3][0] * scale_mm, mat[3][1] * scale_mm, mat[3][2] * scale_mm});
            cj["rotation_matrix_row_major"] = rot_rm;
            cj["translation_mm"] = trans_mm;
            J raw_mat = J::array();
            for (int r = 0; r < 4; ++r)
                raw_mat.push_back(J::array({mat[r][0], mat[r][1], mat[r][2], mat[r][3]}));
            cj["transform_row_vec"] = raw_mat;
        }

        ProBoolean packaged = PRO_B_FALSE, under = PRO_B_FALSE;
        ProAsmcompIsPackaged(&comp, &packaged);
        ProAsmcompIsUnderconstrained(&comp, &under);
        cj["packaged"] = (packaged == PRO_B_TRUE);
        cj["underconstrained"] = (under == PRO_B_TRUE);

        // Constraints with local geometric anchors
        bool is_fixed = (packaged == PRO_B_TRUE);
        J constraints_out = J::array();
        ProAsmcompconstraint *clist = nullptr;
        if (ProAsmcompConstraintsWithDtmOrientGet(&comp, &clist) == PRO_TK_NO_ERROR && clist) {
            int nc = 0;
            ProArraySizeGet((ProArray)clist, &nc);
            for (int i = 0; i < nc; ++i) {
                ProAsmcompConstrType ctype = PRO_ASM_MATE;
                if (ProAsmcompconstraintTypeGet(clist[i], &ctype) != PRO_TK_NO_ERROR)
                    continue;
                const char *tname = assembly_constraint_type_name((int)ctype);
                int attrs = 0;
                bool inactive = false;
                if (ProAsmcompconstraintAttributesGet(clist[i], &attrs) == PRO_TK_NO_ERROR)
                    inactive = (attrs & PRO_ASM_CONSTR_ATTR_INACTIVE) != 0;
                if (!inactive && (ctype == PRO_ASM_FIX || ctype == PRO_ASM_DEF_PLACEMENT))
                    is_fixed = true;
                J item = {
                    {"type", (int)ctype},
                    {"type_name",
                     tname ? std::string(tname) : ("unknown_" + std::to_string((int)ctype))},
                    {"inactive", inactive},
                };
                if (ctype != PRO_ASM_FIX && ctype != PRO_ASM_DEF_PLACEMENT) {
                    double off = 0.0;
                    if (ProAsmcompconstraintOffsetGet(clist[i], &off) == PRO_TK_NO_ERROR) {
                        if (tname && std::string(tname) == "angle")
                            item["angle_deg"] = off;
                        else
                            item["offset_mm"] = off * scale_mm;
                    }
                    ProSelection asel = nullptr;
                    ProDatumside aside = PRO_DATUM_SIDE_NONE;
                    if (ProAsmcompconstraintAsmreferenceGet(clist[i], &asel, &aside) ==
                            PRO_TK_NO_ERROR &&
                        asel) {
                        item["assembly_side"] = datum_side_name(aside);
                        item["assembly_reference"] =
                            sample_asm_selection(asel, asm_solid, scale_mm);
                        ProSelectionFree(&asel);
                    }
                    ProSelection csel = nullptr;
                    ProDatumside cside = PRO_DATUM_SIDE_NONE;
                    if (ProAsmcompconstraintCompreferenceGet(clist[i], &csel, &cside) ==
                            PRO_TK_NO_ERROR &&
                        csel) {
                        item["component_side"] = datum_side_name(cside);
                        item["component_reference"] =
                            sample_asm_selection(csel, asm_solid, scale_mm);
                        ProSelectionFree(&csel);
                    }
                }
                constraints_out.push_back(std::move(item));
            }
            ProAsmcompconstraintArrayFree(clist);
        }
        cj["fixed"] = is_fixed;
        cj["constraints"] = constraints_out;

        // Recursive subassembly export
        if (child_type == PRO_MDL_ASSEMBLY && depth < 6) {
            auto child_lu = inspect_length_units(child);
            auto child_ls = length_scale_to_mm(child, child_lu);
            double child_scale =
                (child_ls.known && child_ls.scale > 0.0) ? child_ls.scale : scale_mm;
            cj["subassembly"] = {
                {"model_name", model_name_str},
                {"components", export_assembly_level((ProSolid)child, child_scale,
                                                     include_suppressed, depth + 1)},
            };
        }
        components.push_back(std::move(cj));
    }
    return components;
}

} // namespace

J ir_source_export_assembly(double scale_mm, bool include_suppressed) {
    J insp = inspection(false);
    J mp = mass_properties_json(J::object());

    J bbox_mm = nullptr;
    if (insp.contains("bounding_box_mm") && insp["bounding_box_mm"].is_object()) {
        const auto &bb = insp["bounding_box_mm"];
        bbox_mm = {
            {"min_mm", bb.value("min", J(nullptr))},
            {"max_mm", bb.value("max", J(nullptr))},
            {"basis", bb.value("basis", std::string("tessellated_solid_union"))},
        };
    }

    J components = export_assembly_level((ProSolid)board, scale_mm, include_suppressed, 0);
    int release_numeric = 0;
    ProError rel_code = ProEngineerReleaseNumericversionGet(&release_numeric);
    auto length_units = inspect_length_units(board);

    J payload = {
        {"exporter", "creo_mechdog.export_ir_source"},
        {"exporter_version", "1.1.0"},
        {"model_type", "assembly"},
        {"source_model_name", utf8(model_name)},
        {"length_unit", preview_utf8(std::wstring(length_units.length.name))},
        {"scale_to_mm", scale_mm},
        {"creo_release_numeric", rel_code == PRO_TK_NO_ERROR ? J(release_numeric) : J(nullptr)},
        {"read_only_export", true},
        {"saved_source_model", false},
        {"baseline",
         {{"volume_mm3", mp.value("volume_mm3", J(nullptr))},
          {"surface_area_mm2", mp.value("surface_area_mm2", J(nullptr))},
          {"center_of_volume_mm", mp.value("center_of_volume_mm", J(nullptr))},
          {"bbox_mm", bbox_mm},
          {"component_count", (int)components.size()}}},
        {"components", components},
    };
    return {{"ir_source", payload}};
}

} // namespace irsrc
