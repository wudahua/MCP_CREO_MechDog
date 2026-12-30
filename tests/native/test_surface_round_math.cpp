// FEAT-271 Task 3.3 offline assertions for native/surface_round_math.h.
// Pure C++17, no Creo Toolkit library, no Creo process.
#include "surface_round_math.h"

#include <cmath>
#include <cstdio>

using namespace mechdog::surface_round_math;

static int g_checks = 0;
static int g_failures = 0;

#define CHECK_TRUE(cond)                                                                           \
    do {                                                                                           \
        ++g_checks;                                                                                \
        if (!(cond)) {                                                                             \
            ++g_failures;                                                                          \
            std::printf("FAIL line %d: %s\n", __LINE__, #cond);                                    \
        }                                                                                          \
    } while (0)

static bool near(double a, double b, double tol = 1e-9) {
    return std::fabs(a - b) <= tol;
}

int main() {
    // SDK constants and documented bounds.
    CHECK_TRUE(kShapeConstant == 0);
    CHECK_TRUE(kShapeChordal == 262144);
    CHECK_TRUE(kShapeChordal == (1 << 18));
    CHECK_TRUE(kConicEnable == 1 && kConicDisable == 2 && kCurvContinuous == 3);
    CHECK_TRUE(kConicDependent == 0 && kConicIndependent == 1);
    CHECK_TRUE(kRollingBall == 0 && kAttachAttached == 0 && kAttachUnattached == 9);
    CHECK_TRUE(kConicRhoMin == 0.05 && kConicRhoMax == 0.95);
    CHECK_TRUE(is_valid_conic_rho(0.05));
    CHECK_TRUE(is_valid_conic_rho(0.95));
    CHECK_TRUE(!is_valid_conic_rho(0.049999));
    CHECK_TRUE(!is_valid_conic_rho(0.950001));
    CHECK_TRUE(!is_valid_conic_rho(0.0));
    CHECK_TRUE(!is_valid_conic_rho(1.0));
    CHECK_TRUE(!is_valid_conic_rho(-0.2));
    CHECK_TRUE(!is_valid_conic_rho(std::nan("")));
    CHECK_TRUE(!is_valid_conic_rho(HUGE_VAL));

    CHECK_TRUE(is_valid_chordal_length_mm(0.001));
    CHECK_TRUE(is_valid_chordal_length_mm(10000.0));
    CHECK_TRUE(!is_valid_chordal_length_mm(0.0));
    CHECK_TRUE(!is_valid_chordal_length_mm(-1.0));
    CHECK_TRUE(!is_valid_chordal_length_mm(10000.5));
    CHECK_TRUE(!is_valid_chordal_length_mm(std::nan("")));
    CHECK_TRUE(is_valid_leg_mm(12.5) && !is_valid_leg_mm(0.0) && !is_valid_leg_mm(20000.0));
    CHECK_TRUE(!is_valid_corner_angle_deg(0.0) && !is_valid_corner_angle_deg(180.0) &&
               is_valid_corner_angle_deg(90.0));

    // Chordal chord geometry across angles (90 deg -> sqrt(2)*R, 120 deg -> R).
    for (const double angle : {30.0, 45.0, 60.0, 90.0, 120.0, 150.0}) {
        const auto chord = circular_chord_for_radius(10.0, angle);
        CHECK_TRUE(chord.has_value());
        CHECK_TRUE(angle != 90.0 || near(*chord, 10.0 * std::sqrt(2.0)));
        CHECK_TRUE(angle != 120.0 || near(*chord, 10.0, 1e-12));
        const auto sol = chordal_expected_radius(*chord, angle);
        CHECK_TRUE(sol.has_value());
        CHECK_TRUE(near(sol->equivalent_radius_mm, 10.0, 1e-9));
        CHECK_TRUE(near(circular_chord_for_radius(sol->equivalent_radius_mm, angle).value_or(-1.0),
                        *chord, 1e-9));
        // Chord must equal 2 * leg_from_apex * sin(theta/2).
        const double expected_from_leg =
            2.0 * sol->leg_from_apex_mm * std::sin(0.5 * angle * kDegToRad);
        CHECK_TRUE(near(expected_from_leg, *chord, 1e-9));
    }
    CHECK_TRUE(!circular_chord_for_radius(0.0, 90.0).has_value());
    CHECK_TRUE(!circular_chord_for_radius(-2.0, 90.0).has_value());
    CHECK_TRUE(!circular_chord_for_radius(5.0, 0.0).has_value());
    CHECK_TRUE(!circular_chord_for_radius(5.0, 180.0).has_value());
    CHECK_TRUE(!chordal_expected_radius(0.0, 90.0).has_value());
    CHECK_TRUE(!chordal_expected_radius(20000.0, 90.0).has_value());

    // Conic rho for circular arc and shoulder forward/inverse round trip.
    const auto rho90 = conic_rho_for_circular_arc(90.0);
    CHECK_TRUE(rho90.has_value() && near(*rho90, std::sqrt(2.0) - 1.0, 1e-12));
    CHECK_TRUE(is_valid_conic_rho(*rho90));
    for (const double angle : {30.0, 60.0, 90.0, 120.0, 150.0}) {
        const auto rho = conic_rho_for_circular_arc(angle);
        CHECK_TRUE(rho.has_value() && is_valid_conic_rho(*rho));
        const Point3 apex{0.0, 0.0, 0.0};
        // Legs symmetric about X axis at angle theta around C.
        const double half = 0.5 * angle * kDegToRad;
        const Point3 a{std::cos(half), -std::sin(half), 0.0};
        const Point3 b{std::cos(half), std::sin(half), 0.0};
        const auto shoulder = conic_midpoint_shoulder(apex, a, b, *rho);
        CHECK_TRUE(shoulder.has_value());
        const auto recovered = rho_from_shoulder_point(apex, a, b, *shoulder);
        CHECK_TRUE(recovered.has_value() && near(*recovered, *rho, 1e-9));
    }
    // Off-median and degenerate inputs must return nullopt, never 0.
    const Point3 apex{10.0, 0.0, 0.0}, a{0.0, -5.0, 0.0}, b{0.0, 5.0, 0.0};
    CHECK_TRUE(!rho_from_shoulder_point(apex, a, b, Point3{2.0, 3.0, 0.0}).has_value());
    CHECK_TRUE(!rho_from_shoulder_point(a, a, a, a).has_value());
    CHECK_TRUE(!conic_midpoint_shoulder(apex, a, b, 0.0).has_value());
    CHECK_TRUE(!conic_midpoint_shoulder(apex, a, b, 1.0).has_value());
    CHECK_TRUE(!conic_rho_for_circular_arc(0.0).has_value());

    // Chordal cross-section distance from two 3D tangent points.
    CHECK_TRUE(near(dist3(Point3{1, 2, 3}, Point3{1, 2, 3}), 0.0));
    CHECK_TRUE(near(dist3(Point3{0, 0, 0}, Point3{5.0, 5.0, 0.0}), 5.0 * std::sqrt(2.0), 1e-12));
    CHECK_TRUE(near(dist3(Point3{0, 0, 0}, Point3{3, 4, 12}), 13.0, 1e-12));

    std::printf("surface_round_math checks=%d failures=%d\n", g_checks, g_failures);
    return g_failures == 0 ? 0 : 1;
}
