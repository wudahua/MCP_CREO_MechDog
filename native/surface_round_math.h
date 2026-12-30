// FEAT-271 Task 3.3: pure analytic geometry and parameter bounds for Quilt
// surface_round Chordal / Conic / G2 probes and offline checks.
// Zero Creo Toolkit dependencies: safe to compile and assert offline.
#pragma once

#include <array>
#include <cmath>
#include <optional>

namespace mechdog::surface_round_math {

constexpr double kPi = 3.141592653589793238462643383279502884;
constexpr double kDegToRad = kPi / 180.0;

// ProRound.h ProRoundShapeType / ProRoundConicType / ProRoundConicDependent.
constexpr int kShapeConstant = 0;      // PRO_ROUND_TYPE_CONSTANT
constexpr int kShapeChordal = 1 << 18; // PRO_ROUND_TYPE_CHORDAL = 262144
constexpr int kConicEnable = 1;        // PRO_ROUND_CONIC_ENABLE
constexpr int kConicDisable = 2;       // PRO_ROUND_CONIC_DISABLE
constexpr int kCurvContinuous = 3;     // PRO_ROUND_CURV_CONTINUOUS
constexpr int kConicDependent = 0;     // PRO_ROUND_CONIC_DEPENDENT
constexpr int kConicIndependent = 1;   // PRO_ROUND_CONIC_INDEPENDENT
constexpr int kRollingBall = 0;        // PRO_ROUND_ROLLING_BALL
constexpr int kAttachAttached = 0;     // PRO_ROUND_ATTACHED
constexpr int kAttachUnattached = 9;   // PRO_ROUND_UNATTACHED

// ProRound.h PRO_E_RNDCH_CONIC_VALUE documented range: 0.05 to 0.95.
constexpr double kConicRhoMin = 0.05;
constexpr double kConicRhoMax = 0.95;
// Static numeric ceiling (mm) for newly introduced chord/leg dimensions.
constexpr double kChordalLengthMaxMm = 10000.0;
constexpr double kLegMaxMm = 10000.0;

struct Point3 {
    double x = 0.0;
    double y = 0.0;
    double z = 0.0;
};

struct ChordalSolution {
    double chord_mm = 0.0;
    double corner_angle_deg = 0.0;
    double equivalent_radius_mm = 0.0;
    double leg_from_apex_mm = 0.0;
};

inline bool finite(double value) {
    return std::isfinite(value);
}

inline bool is_valid_conic_rho(double rho) {
    return finite(rho) && rho >= kConicRhoMin && rho <= kConicRhoMax;
}

inline bool is_valid_chordal_length_mm(double chord_mm) {
    return finite(chord_mm) && chord_mm > 0.0 && chord_mm <= kChordalLengthMaxMm;
}

inline bool is_valid_leg_mm(double leg_mm) {
    return finite(leg_mm) && leg_mm > 0.0 && leg_mm <= kLegMaxMm;
}

inline bool is_valid_corner_angle_deg(double corner_angle_deg) {
    return finite(corner_angle_deg) && corner_angle_deg > 0.0 && corner_angle_deg < 180.0;
}

inline double dist3(const Point3 &a, const Point3 &b) {
    const double dx = a.x - b.x;
    const double dy = a.y - b.y;
    const double dz = a.z - b.z;
    return std::sqrt(dx * dx + dy * dy + dz * dz);
}

// Chord of the circular cross-section arc for leg angle theta:
// chord = 2 * L * sin(theta/2) = 2 * R * cos(theta/2), where R is radius and
// L = R / tan(theta/2) is leg distance from the sharp-corner apex.
// Returns std::nullopt on non-positive/non-finite radius or degenerate angle.
inline std::optional<double> circular_chord_for_radius(double radius_mm, double corner_angle_deg) {
    if (!(finite(radius_mm) && radius_mm > 0.0) || !is_valid_corner_angle_deg(corner_angle_deg))
        return std::nullopt;
    const double half = 0.5 * corner_angle_deg * kDegToRad;
    return 2.0 * radius_mm * std::cos(half);
}

// Inverse of circular_chord_for_radius: given chord c and leg angle theta,
// R = c / (2*cos(theta/2)) and L = c / (2*sin(theta/2)).
inline std::optional<ChordalSolution> chordal_expected_radius(double chord_mm,
                                                              double corner_angle_deg) {
    if (!is_valid_chordal_length_mm(chord_mm) || !is_valid_corner_angle_deg(corner_angle_deg))
        return std::nullopt;
    const double half = 0.5 * corner_angle_deg * kDegToRad;
    const double coshalf = std::cos(half);
    const double sinhalf = std::sin(half);
    if (coshalf <= 1e-12 || sinhalf <= 1e-12)
        return std::nullopt;
    ChordalSolution out;
    out.chord_mm = chord_mm;
    out.corner_angle_deg = corner_angle_deg;
    out.equivalent_radius_mm = chord_mm / (2.0 * coshalf);
    out.leg_from_apex_mm = chord_mm / (2.0 * sinhalf);
    return out;
}

// Circular fillet expressed as a conic shoulder parameter rho for leg angle theta:
// rho = sin(theta/2) / (1 + sin(theta/2)) (= sqrt(2) - 1 at 90 deg).
inline std::optional<double> conic_rho_for_circular_arc(double corner_angle_deg) {
    if (!is_valid_corner_angle_deg(corner_angle_deg))
        return std::nullopt;
    const double s = std::sin(0.5 * corner_angle_deg * kDegToRad);
    return s / (1.0 + s);
}

// Rational quadratic conic midpoint: S = (1 - rho)*M + rho*C (M = chord midpoint, C = apex).
// Uses pure geometric range 0 < rho < 1 (Creo's ProRound.h range is narrower: [0.05, 0.95]).
inline std::optional<Point3> conic_midpoint_shoulder(const Point3 &apex, const Point3 &a,
                                                     const Point3 &b, double rho) {
    if (!finite(rho) || rho <= 0.0 || rho >= 1.0)
        return std::nullopt;
    const Point3 m{0.5 * (a.x + b.x), 0.5 * (a.y + b.y), 0.5 * (a.z + b.z)};
    return Point3{(1.0 - rho) * m.x + rho * apex.x, (1.0 - rho) * m.y + rho * apex.y,
                  (1.0 - rho) * m.z + rho * apex.z};
}

// Recover rho from shoulder S along median M->C. Returns std::nullopt if S is off
// the median line beyond tol_mm-scaled tolerance or outside (0, 1); never returns 0
// as a fallback for unknown geometry.
inline std::optional<double> rho_from_shoulder_point(const Point3 &apex, const Point3 &a,
                                                     const Point3 &b, const Point3 &shoulder,
                                                     double tol_mm = 1e-5) {
    if (!(finite(tol_mm) && tol_mm > 0.0))
        return std::nullopt;
    const Point3 m{0.5 * (a.x + b.x), 0.5 * (a.y + b.y), 0.5 * (a.z + b.z)};
    const Point3 v{apex.x - m.x, apex.y - m.y, apex.z - m.z};
    const Point3 w{shoulder.x - m.x, shoulder.y - m.y, shoulder.z - m.z};
    const double vv = v.x * v.x + v.y * v.y + v.z * v.z;
    if (vv <= tol_mm * tol_mm)
        return std::nullopt;
    const double t = (w.x * v.x + w.y * v.y + w.z * v.z) / vv;
    if (!(t > 0.0 && t < 1.0))
        return std::nullopt;
    const Point3 off{t * v.x - w.x, t * v.y - w.y, t * v.z - w.z};
    const double off_len = std::sqrt(off.x * off.x + off.y * off.y + off.z * off.z);
    if (off_len > tol_mm * std::fmax(1.0, std::sqrt(vv)))
        return std::nullopt;
    return t;
}

} // namespace mechdog::surface_round_math
