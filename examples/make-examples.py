#!/usr/bin/env python3
"""Writes the example Touchstone files from simple circuit models (standard library only).
antenna.s1p: a series RLC resonator near 28.42 GHz seen from a 50-ohm port, in dB/angle.
filter.s2p: a two-port with a shunt series-RLC branch (a notch near 2.45 GHz), in real/imag."""
import cmath
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def series_rlc(f, r, l, c):
    w = 2 * math.pi * f
    return complex(r, w * l - 1 / (w * c))


def antenna():
    f0, r, l = 28.42e9, 47.0, 1.2e-9
    c = 1 / ((2 * math.pi * f0) ** 2 * l)
    lines = ["! example antenna: series RLC, R=47 ohm, L=1.2 nH, f0=28.42 GHz", "# GHz S DB R 50"]
    for k in range(1001):
        f = 20e9 + k * 16e6
        z = series_rlc(f, r, l, c)
        g = (z - 50) / (z + 50)
        lines.append(f"{f / 1e9:.6f} {20 * math.log10(abs(g)):.6f} {math.degrees(cmath.phase(g)):.4f}")
    return "\n".join(lines) + "\n"


def notch():
    f0, r, l = 2.45e9, 2.0, 8e-9
    c = 1 / ((2 * math.pi * f0) ** 2 * l)
    lines = ["! example two-port: shunt series RLC to ground, notch at 2.45 GHz", "# MHz S RI R 50"]
    for k in range(401):
        f = 1.5e9 + k * 5e6
        y = 1 / series_rlc(f, r, l, c)
        yn = y * 50
        s11 = -yn / (2 + yn)
        s21 = 2 / (2 + yn)
        # version 1 two-port order: S11 S21 S12 S22
        lines.append(f"{f / 1e6:.3f} {s11.real:.9f} {s11.imag:.9f} {s21.real:.9f} {s21.imag:.9f} "
                     f"{s21.real:.9f} {s21.imag:.9f} {s11.real:.9f} {s11.imag:.9f}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    open(os.path.join(HERE, "antenna.s1p"), "w").write(antenna())
    open(os.path.join(HERE, "filter.s2p"), "w").write(notch())
