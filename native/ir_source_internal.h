// ir_source_internal.h - shared helpers for C3 read-only export_ir_source TUs (MIT).
#pragma once

#include "worker_core.h"
#include "generic_api.h"
#include <Pro2dEntdef.h>
#include <ProAxis.h>
#include <ProChamfer.h>
#include <ProCollect.h>
#include <ProContour.h>
#include <ProCrvcollection.h>
#include <ProDraft.h>
#include <ProEdge.h>
#include <ProElemId.h>
#include <ProElement.h>
#include <ProExtrude.h>
#include <ProFeatType.h>
#include <ProFeature.h>
#include <ProGeomitem.h>
#include <ProGeomitemdata.h>
#include <ProHole.h>
#include <ProMirror.h>
#include <ProPattern.h>
#include <ProReference.h>
#include <ProRevolve.h>
#include <ProRound.h>
#include <ProSecConstr.h>
#include <ProSecdim.h>
#include <ProSecdimType.h>
#include <ProSection.h>
#include <ProSelection.h>
#include <ProShell.h>
#include <ProSolid.h>
#include <ProSrfcollection.h>
#include <ProSurface.h>
#include <array>
#include <string>
#include <vector>

namespace irsrc {

constexpr double kPi = 3.14159265358979323846;

using Vec3 = std::array<double, 3>;

inline Vec3 v_sub(const Vec3 &a, const Vec3 &b) {
    return {a[0] - b[0], a[1] - b[1], a[2] - b[2]};
}
inline Vec3 v_scale(const Vec3 &a, double s) {
    return {a[0] * s, a[1] * s, a[2] * s};
}
inline double v_dot(const Vec3 &a, const Vec3 &b) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}
inline Vec3 v_cross(const Vec3 &a, const Vec3 &b) {
    return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]};
}
bool v_normalize(const Vec3 &a, Vec3 &out);
J vec3_json(const Vec3 &v);
std::string feat_type_name(ProFeattype t);
std::string feat_name_utf8(ProFeature *f);
std::string srf_type_name(ProSrftype t);
std::string pattern_type_name(int genpat_type);

ProError elem_child(ProElement parent, ProElemId id, ProElement *out);
ProError elem_path(ProElement root, const std::vector<ProElemId> &ids, ProElement *out);
bool elem_int(ProElement root, const std::vector<ProElemId> &ids, int &out);
bool elem_double(ProElement root, const std::vector<ProElemId> &ids, double &out);
std::string elem_wstring(ProElement root, const std::vector<ProElemId> &ids);

J dump_section(ProSection section, double scale_mm, bool include_constraints);
J sample_edge(ProEdge edge, int edge_id, double scale_mm);
J sample_surface(ProSurface surface, int surface_id, double scale_mm);
J sample_reference_selection(ProSelection sel, double scale_mm);
J sample_element_reference(ProElement root, const std::vector<ProElemId> &ids, double scale_mm);
J ir_source_export_assembly(double scale_mm, bool include_suppressed);

} // namespace irsrc
