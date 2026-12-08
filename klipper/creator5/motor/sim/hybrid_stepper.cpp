// SPDX-License-Identifier: GPL-3.0-or-later
// Two-phase hybrid stepper model (see hybrid_stepper.h).
#include "hybrid_stepper.h"
#include <cmath>

static double soft_sign(double x, double scale) { return std::tanh(x / scale); }

void HybridStepper::deriv(const HybridStepperState &x, double va, double vb,
                          HybridStepperState &dx) const
{
    const double p = p_.pole_pairs, psi = p_.Kt / p;
    const double te = p * x.th, se = std::sin(te), ce = std::cos(te);
    // dead time: the applied voltage lags the command by Vdt against the
    // current's direction
    const double ua = va - p_.Vdt * soft_sign(x.ia, 0.02);
    const double ub = vb - p_.Vdt * soft_sign(x.ib, 0.02);
    dx.ia = (ua - p_.R * x.ia + p * x.w * psi * se) / p_.L;
    dx.ib = (ub - p_.R * x.ib - p * x.w * psi * ce) / p_.L;
    if (p_.locked) {
        dx.th = 0;
        dx.w = 0;
        return;
    }
    const double T = p * psi * (x.ib * ce - x.ia * se) - p_.Td * std::sin(4 * te);
    dx.th = x.w;
    dx.w = (T - p_.B * x.w - p_.Tc * soft_sign(x.w, 0.05) - p_.T_load) / p_.J;
}

void HybridStepper::step(double va, double vb, double dt, int n)
{
    const double h = dt / n;
    for (int i = 0; i < n; i++) {
        HybridStepperState k1, k2, k3, k4, t;
        deriv(s, va, vb, k1);
        t = {s.ia + 0.5 * h * k1.ia, s.ib + 0.5 * h * k1.ib, s.th + 0.5 * h * k1.th, s.w + 0.5 * h * k1.w};
        deriv(t, va, vb, k2);
        t = {s.ia + 0.5 * h * k2.ia, s.ib + 0.5 * h * k2.ib, s.th + 0.5 * h * k2.th, s.w + 0.5 * h * k2.w};
        deriv(t, va, vb, k3);
        t = {s.ia + h * k3.ia, s.ib + h * k3.ib, s.th + h * k3.th, s.w + h * k3.w};
        deriv(t, va, vb, k4);
        s.ia += h / 6 * (k1.ia + 2 * k2.ia + 2 * k3.ia + k4.ia);
        s.ib += h / 6 * (k1.ib + 2 * k2.ib + 2 * k3.ib + k4.ib);
        s.th += h / 6 * (k1.th + 2 * k2.th + 2 * k3.th + k4.th);
        s.w += h / 6 * (k1.w + 2 * k2.w + 2 * k3.w + k4.w);
    }
}

double HybridStepper::torque() const
{
    const double p = p_.pole_pairs, te = p * s.th;
    return p * psi() * (s.ib * std::cos(te) - s.ia * std::sin(te)) - p_.Td * std::sin(4 * te);
}

double HybridStepper::id() const
{
    const double te = th_e();
    return s.ia * std::cos(te) + s.ib * std::sin(te);
}

double HybridStepper::iq() const
{
    const double te = th_e();
    return -s.ia * std::sin(te) + s.ib * std::cos(te);
}
