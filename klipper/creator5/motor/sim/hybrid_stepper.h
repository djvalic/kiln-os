// SPDX-License-Identifier: GPL-3.0-or-later
//
// A two-phase hybrid stepper with its load, for the host simulation of
// SimpleFOC on the Creator 5 (docs/creator5/simplefoc.md).
//
// Textbook model: a two-phase permanent magnet synchronous motor with p
// pole pairs (50 for a 1.8 degree hybrid stepper). The phase currents are
// the alpha/beta currents directly. With the electrical angle
// th_e = p * th (th: mechanical angle) and the rotor flux psi on the d axis:
//
//   L dia/dt = va - R ia + p w psi sin(th_e)
//   L dib/dt = vb - R ib - p w psi cos(th_e)
//   T        = p psi (ib cos(th_e) - ia sin(th_e)) - Td sin(4 th_e)
//   J dw/dt  = T - B w - Tc tanh(w / w_c) - T_load
//
// With a belt (Kb > 0) the rotor (Jm) drives the load (J - Jm) through a
// spring Kb (N m/rad at the motor shaft) with damping Cb:
//   Jm dw/dt        = T - Kb (th - thL) - Cb (w - wL)
//   (J - Jm) dwL/dt = Kb (th - thL) + Cb (w - wL) - B wL - Tc tanh(wL / w_c) - T_load
// The error the simulations report stays the rotor's.
//
// Kt = p psi is the torque constant (N m/A, peak phase current), Td the
// detent torque (period: one full step). Constant L (no saliency, no
// saturation). The power stage gives each phase +-Vbus times its duty
// difference, less a dead-time error Vdt sign(i).
#ifndef KILN_SIM_HYBRID_STEPPER_H
#define KILN_SIM_HYBRID_STEPPER_H

struct HybridStepperParams {
    int pole_pairs = 50;
    double R = 1.7;           // ohm, per phase
    double L = 2.6e-3;        // henry, per phase
    double Kt = 0.1729;       // N m / A
    double J = 3.0e-5;        // kg m^2, rotor + load
    double B = 2.0e-5;        // N m s / rad, viscous
    double Tc = 0.02;         // N m, Coulomb friction
    double Td = 0.015;        // N m, detent torque amplitude
    double T_load = 0.0;      // N m, constant load
    double Vbus = 24.0;       // V
    double Vdt = 0.24;        // V, dead-time error per phase
    bool locked = false;      // rotor held (current loop tests)
    double Jm = 0;            // kg m^2, the rotor alone (with Kb > 0)
    double Kb = 0;            // N m/rad, belt stiffness at the shaft (0: rigid)
    double Cb = 0;            // N m s/rad, belt damping
};

struct HybridStepperState {
    double ia = 0, ib = 0;    // A
    double th = 0;            // rad, mechanical, unwrapped
    double w = 0;             // rad/s, mechanical
    double thL = 0, wL = 0;   // the load behind the belt (Kb > 0), at the shaft
};

class HybridStepper {
public:
    explicit HybridStepper(const HybridStepperParams &p) : p_(p) {}
    // Integrate dt seconds with the given phase voltage commands (before
    // the dead-time error), in n RK4 substeps.
    void step(double va, double vb, double dt, int n = 10);
    double psi() const { return p_.Kt / p_.pole_pairs; }
    double th_e() const { return p_.pole_pairs * s.th; }
    double torque() const;
    // d/q currents in the true rotor frame
    double id() const;
    double iq() const;
    HybridStepperParams p_;
    HybridStepperState s;
private:
    void deriv(const HybridStepperState &x, double va, double vb,
               HybridStepperState &dx) const;
};

#endif
