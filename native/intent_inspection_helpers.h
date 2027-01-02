#pragma once

// FEAT-299 Phase 2B: read-only relation & sketch-constraint summary helpers
// extracted from generic_inspection.cpp to keep the TU under the 2000-line gate.

#include "generic_api.h"

namespace intent_inspect {

inline std::string trim_ascii_ws(const std::string &s) {
    size_t a = 0;
    while (a < s.size() && (s[a] == ' ' || s[a] == '\t' || s[a] == '\r' || s[a] == '\n'))
        a++;
    size_t b = s.size();
    while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t' || s[b - 1] == '\r' || s[b - 1] == '\n'))
        b--;
    return s.substr(a, b - a);
}

inline std::string strip_c_comments(const std::string &s) {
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

inline std::string extract_driven_symbol(const std::string &raw_line) {
    std::string cleaned = trim_ascii_ws(strip_c_comments(raw_line));
    if (cleaned.empty())
        return "";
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

inline J collect_relset_json(ProModelitem *owner) {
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

inline std::string constr_type_name(ProConstraintType t) {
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

inline std::string constr_status_name(ProConstraintStatus s) {
    switch (s) {
    case PRO_TK_CONSTRAINT_ENABLED:
        return "ENABLED";
    case PRO_TK_CONSTRAINT_DENIED:
        return "DENIED";
    default:
        return "UNKNOWN_" + std::to_string((int)s);
    }
}

inline bool feature_may_have_section(ProFeattype t) {
    return t == PRO_FEAT_CURVE || t == PRO_FEAT_PROTRUSION || t == PRO_FEAT_CUT ||
           t == PRO_FEAT_HOLE;
}

inline void populate_section_summary(ProSection section, ProFeattype t, J &item) {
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
            if (ProSectionConstraintsGet(section, cs[i], &ctype, &cstatus, &nrefs, &c_ent_ids,
                                         &c_senses) == PRO_TK_NO_ERROR) {
                std::string cname = constr_type_name(ctype);
                by_type[cname] = by_type.value(cname, 0) + 1;
                if (constr_status_name(cstatus) == "DENIED")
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
}

inline J aggregate_relations_json(ProModelitem *owner, const J &gfeatures) {
    J model_rel = collect_relset_json(owner);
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
    return {{"query_code", model_rel["query_code"]},
            {"model_lines", model_rel["lines"]},
            {"feature_relations", feat_rels},
            {"driven_symbols", driven_all}};
}

} // namespace intent_inspect
