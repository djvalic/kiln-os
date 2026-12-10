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
    if (p_.Kb > 0) {
        const double Tb = p_.Kb * (x.th - x.thL) + p_.Cb * (x.w - x.wL);
        dx.w = (T - Tb) / p_.Jm;
        dx.thL = x.wL;
        dx.wL = (Tb - p_.B * x.wL - p_.Tc * soft_sign(x.wL, 0.05) - p_.T_load) / (p_.J - p_.Jm);
        return;
    }
    dx.thL = dx.th;
    dx.wL = 0;
    dx.w = (T - p_.B * x.w - p_.Tc * soft_sign(x.w, 0.05) - p_.T_load) / p_.J;
}

void HybridStepper::step(double va, double vb, double dt, int n)
{
    const double h = dt / n;
    for (int i = 0; i < n; i++) {
        HybridStepperState k1, k2, k3, k4;
        auto at = [&](const HybridStepperState &k, double f) {
            HybridStepperState t = s;
            t.ia += f * k.ia; t.ib += f * k.ib; t.th += f * k.th; t.w += f * k.w;
            t.thL += f * k.thL; t.wL += f * k.wL;
            return t;
        };
        if (p_.Kb <= 0) { // rigid: the load is the rotor
            s.thL = s.th;
            s.wL = s.w;
        }
        deriv(s, va, vb, k1);
        deriv(at(k1, 0.5 * h), va, vb, k2);
        deriv(at(k2, 0.5 * h), va, vb, k3);
        deriv(at(k3, h), va, vb, k4);
        s.ia += h / 6 * (k1.ia + 2 * k2.ia + 2 * k3.ia + k4.ia);
        s.ib += h / 6 * (k1.ib + 2 * k2.ib + 2 * k3.ib + k4.ib);
        s.th += h / 6 * (k1.th + 2 * k2.th + 2 * k3.th + k4.th);
        s.w += h / 6 * (k1.w + 2 * k2.w + 2 * k3.w + k4.w);
        s.thL += h / 6 * (k1.thL + 2 * k2.thL + 2 * k3.thL + k4.thL);
        s.wL += h / 6 * (k1.wL + 2 * k2.wL + 2 * k3.wL + k4.wL);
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
