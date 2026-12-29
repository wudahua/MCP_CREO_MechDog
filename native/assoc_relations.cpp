#include "pch.h"
#include "generic_api.h"

// FEAT-270: relation-backed associativity helpers shared by two adapter routes.
//
//  * mvp_08 sheet metal: a flange lowered with bend_position=offset_bend_apex has
//    a literal offset dimension. A material-outside flange offsets the bend apex
//    by exactly one sheet thickness, so that dimension is bound to the part
//    parameter SMT_THICKNESS and follows wall thickness edits.
//  * mvp_09 open surface offset: Toolkit documents only a PRO_THIN solid thicken
//    for a quilt offset (ProThicken.h), which would close the sheet. The open
//    offset sheet is therefore a fill whose boundary sketch is slaved dimension
//    by dimension to the source sketch with part relations.
//
// Both write plain Creo relations, so the link survives save, reload and a
// stateless second edit in a fresh session.

#include <algorithm>
#include <cmath>

namespace {

struct DimRec {
    std::string symbol;
    int id = -1;
    double value = 0.0;
    bool rel_driven = false;
};

ProError collect_dims_cb(ProDimension *dim, ProError status, ProAppData data) {
    if (status != PRO_TK_NO_ERROR || !dim || !data)
        return PRO_TK_NO_ERROR;
    if (dim->type != PRO_DIMENSION)
        return PRO_TK_NO_ERROR;
    ProName sym = {};
    double val = 0.0;
    if (ProDimensionSymbolGet(dim, sym) != PRO_TK_NO_ERROR)
        return PRO_TK_NO_ERROR;
    if (ProDimensionValueGet(dim, &val) != PRO_TK_NO_ERROR || !std::isfinite(val))
        return PRO_TK_NO_ERROR;
    ProBoolean driven = PRO_B_FALSE;
    ProDimensionIsReldriven(dim, &driven);
    DimRec rec;
    rec.symbol = utf8(sym);
    rec.id = dim->id;
    rec.value = val;
    rec.rel_driven = driven == PRO_B_TRUE;
    static_cast<std::vector<DimRec> *>(data)->push_back(rec);
    return PRO_TK_NO_ERROR;
}

std::vector<DimRec> feature_dims(ProFeature &f) {
    std::vector<DimRec> dims;
    ProFeatureDimensionVisit(&f, collect_dims_cb, nullptr, &dims);
    std::sort(dims.begin(), dims.end(),
              [](const DimRec &a, const DimRec &b) { return a.id < b.id; });
    return dims;
}

} // namespace

// Bind the flange's offset dimension (created with a sentinel value so it is the
// only dimension carrying that number) to SMT_THICKNESS, then verify the
// regenerated value equals expected_mm. Throws instead of leaving a literal.
J bind_flange_offset_to_thickness(ProFeature &f, double sentinel_mm, double expected_mm) {
    std::vector<DimRec> dims = feature_dims(f);
    std::vector<DimRec> hits;
    for (const auto &d : dims)
        if (std::fabs(d.value - sentinel_mm) <= 1e-6 && !d.rel_driven)
            hits.push_back(d);
    if (hits.size() != 1)
        throw std::runtime_error(
            "FLANGE_OFFSET_BIND_AMBIGUOUS: expected exactly one flange dimension carrying the "
            "offset marker, found " +
            std::to_string(hits.size()) + "; the offset was not bound to SMT_THICKNESS");
    const DimRec target = hits.front();
    std::vector<std::string> lines = {target.symbol + " = SMT_THICKNESS"};
    std::vector<std::string> accepted;
    append_part_relations(lines, accepted);
    if (accepted.size() != 1)
        throw std::runtime_error("FLANGE_OFFSET_BIND_REJECTED: Creo refused the relation '" +
                                 lines.front() + "'");
    CK(ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS));
    double value_after = std::nan("");
    for (const auto &d : feature_dims(f))
        if (d.id == target.id)
            value_after = d.value;
    if (!std::isfinite(value_after) || std::fabs(value_after - expected_mm) > 1e-6)
        throw std::runtime_error("FLANGE_OFFSET_BIND_VALUE_MISMATCH: " + target.symbol +
                                 " regenerated to " + std::to_string(value_after) +
                                 " mm, expected the sheet thickness " +
                                 std::to_string(expected_mm) + " mm");
    log("FLANGE_OFFSET_BOUND relation=%s value_mm=%.9f\n", lines.front().c_str(), value_after);
    return {{"relation", lines.front()},
            {"dimension", target.symbol},
            {"dimension_id", target.id},
            {"driver", "SMT_THICKNESS"},
            {"value_mm", value_after}};
}

// Slave every non-zero dimension of the target sketch to the matching dimension
// of the source sketch (paired by creation order). The two sketches must have
// the same dimension count and values, because the target was built as a
// translated copy of the source; any divergence is an error, not a skip.
J bind_sketch_section_dimensions(int target_fid, int source_fid) {
    ProFeature tf = {}, sf = {};
    CK(ProFeatureInit((ProSolid)board, target_fid, &tf));
    CK(ProFeatureInit((ProSolid)board, source_fid, &sf));
    std::vector<DimRec> tdims = feature_dims(tf);
    std::vector<DimRec> sdims = feature_dims(sf);
    if (tdims.empty() || tdims.size() != sdims.size())
        throw std::runtime_error("SECTION_LINK_SHAPE_MISMATCH: target sketch has " +
                                 std::to_string(tdims.size()) + " dimensions, source sketch has " +
                                 std::to_string(sdims.size()) +
                                 "; the offset boundary cannot be slaved to the source sketch");
    std::vector<std::string> lines;
    J pairs = J::array();
    for (size_t i = 0; i < tdims.size(); ++i) {
        const DimRec &t = tdims[i];
        const DimRec &s = sdims[i];
        if (std::fabs(t.value) < 1e-9 && std::fabs(s.value) < 1e-9)
            continue;
        if (std::fabs(t.value - s.value) > 1e-4)
            throw std::runtime_error("SECTION_LINK_VALUE_MISMATCH: " + t.symbol + "=" +
                                     std::to_string(t.value) + " vs source " + s.symbol + "=" +
                                     std::to_string(s.value));
        if (t.rel_driven)
            throw std::runtime_error("SECTION_LINK_ALREADY_DRIVEN: " + t.symbol);
        lines.push_back(t.symbol + " = " + s.symbol);
        pairs.push_back({{"target", t.symbol}, {"source", s.symbol}, {"value_mm", s.value}});
    }
    if (lines.empty())
        throw std::runtime_error("SECTION_LINK_NO_DIMENSIONS: nothing to bind");
    std::vector<std::string> accepted;
    append_part_relations(lines, accepted);
    if (accepted.empty())
        throw std::runtime_error(
            "SECTION_LINK_REJECTED: Creo accepted 0 of " + std::to_string(lines.size()) +
            " relations; the offset boundary could not be slaved to the source sketch");
    J accepted_pairs = J::array();
    J skipped = J::array();
    for (size_t i = 0; i < lines.size(); ++i) {
        if (std::find(accepted.begin(), accepted.end(), lines[i]) != accepted.end())
            accepted_pairs.push_back(pairs[i]);
        else
            skipped.push_back(lines[i]);
    }
    CK(ProSolidRegenerate((ProSolid)board, PRO_REGEN_NO_FLAGS));
    return {{"relations", accepted},
            {"skipped_relations", skipped},
            {"accepted_count", (int)accepted.size()},
            {"candidate_count", (int)lines.size()},
            {"pairs", accepted_pairs},
            {"source_feature_id", source_fid},
            {"target_feature_id", target_fid}};
}
