#!/usr/bin/env python3
"""Offline Butterworth coefficient candidate and numerical screen for the existing IIR RTL."""

import argparse
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import runpy
import sys

import numpy as np
from scipy import signal

from models.fixed import registers

ROOT = Path(__file__).resolve().parent
PINNED = ROOT / "latest_revision"
SOURCE_COMMIT = "f2116d4d99a91e940784ed300508ca394c7a79ab"
FS = 250_000_000
FRAC_B, FRAC_A = 24, 25
COEFF_MIN, COEFF_MAX = -(1 << 26), (1 << 26) - 1
FLOAT_COMPLEX_BUDGET = 2e-6
PASSBAND_DB_BUDGET = 0.10
METHODS = ("archived", "zpk")


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_pinned(paths):
    manifest = json.loads((PINNED / "source_manifest.json").read_text())
    if manifest["source_commit"] != SOURCE_COMMIT:
        raise ValueError("Wrong DClocking source revision")
    hashes = {entry["path"]: entry["sha256"] for entry in manifest["files"]}
    for path in paths:
        if sha256(PINNED / "sources" / path) != hashes[path]:
            raise ValueError(f"Pinned source hash differs: {path}")
    return {p: hashes[p] for p in paths}


@lru_cache(maxsize=1)
def archived_generator():
    paths = ["python control/IIR.py", "python control/fixed.py"]
    check_pinned(paths)
    source = PINNED / "sources" / paths[0]
    sys.path.insert(0, str(source.parent))
    try:
        return runpy.run_path(str(source))["get_IIR_parameters"]
    finally:
        sys.path.pop(0)


@dataclass(frozen=True)
class Branch:
    # Real b0 ... b8 and signed coefficients A4, A8, as used by the RTL adder.
    b: tuple[float, ...]
    a: tuple[float, float]

    @property
    def denominator(self):
        return (1., 0., 0., 0., -self.a[0], 0., 0., 0., -self.a[1])


@dataclass(frozen=True)
class Design:
    target: np.ndarray
    floating: tuple[Branch, Branch]
    quantized: tuple[Branch, Branch] | None
    packed: int | None
    export_words: list[dict] | None
    summary: dict


def quantize(values, fractional_bits):
    with np.errstate(over="ignore", invalid="ignore"):
        codes = np.rint(np.ldexp(np.asarray(values, dtype=float), fractional_bits))
    if not np.all(np.isfinite(codes)) or np.any((codes < COEFF_MIN) | (codes > COEFF_MAX)):
        raise ValueError("Coefficients cannot be represented as signed 27-bit values")
    return tuple(int(v) for v in codes)


def pole_screen(q4, q8):
    # Jury inequalities for v² - A4*v - A8, v=z⁴, multiplied by 2²⁵.
    scale = 1 << FRAC_A
    inequalities = [scale-q4-q8, scale+q4-q8, scale+q8]
    radii = np.abs(np.roots([1., -q4/scale, -q8/scale]))**.25
    return {"jury_numerators": inequalities, "strictly_stable": min(inequalities) > 0,
            "max_pole_radius": float(np.max(radii))}


def zpk_branches(z, p, k):
    # H(q) = d + Σ r/(1-p*q), q=z^-1. Work from distinct prototype poles,
    # so closely spaced poles never go through polynomial root recovery/grouping.
    positive = sorted((v for v in p if v.imag > 0), key=abs)
    if len(positive) != 2 or len(set(p)) != 4 or np.any(p == 0):
        raise ValueError("Two distinct conjugate prototype pole pairs are required")
    weights = np.array([1-abs(v) for v in positive])
    if np.any(weights <= 0):
        raise ValueError("Prototype pole radius is not representable inside the unit circle")
    direct = float((k*np.prod(z)/np.prod(p)).real)
    branches = []
    for pole, share in zip(positive, weights/weights.sum(), strict=True):
        others = p[p != pole]
        residue = k*np.prod(1-z/pole)/np.prod(1-others/pole)
        den = np.array([1., -2*pole.real, abs(pole)**2])
        num = np.array([2*residue.real, -2*(residue*pole.conjugate()).real, 0.])
        num += direct*share*den
        # (1-p*q) Σ(p*q)^j = 1-(p*q)^4. Use the conjugate product
        # rather than discarding non-zero feedback taps from an approximation.
        poly = pole**np.arange(4)
        multiplier = np.convolve(poly, np.conjugate(poly)).real
        branches.append(Branch(tuple(np.convolve(num, multiplier)),
                               (float(2*(pole**4).real), float(-abs(pole)**8))))
    return tuple(branches)


def frequency_grid(fc, fs):
    return np.r_[np.linspace(0, fc, 513), np.geomspace(fc, fs/2, 513)[1:]]


def responses(design, frequencies, fs):
    frequencies = np.asarray(frequencies)
    _, target = signal.sosfreqz(design.target, worN=frequencies, fs=fs)

    def total(branches):
        return sum(signal.freqz(b.b, b.denominator, worN=frequencies, fs=fs)[1] for b in branches)

    return target, total(design.floating), None if design.quantized is None else total(design.quantized)


def build_design(fc, fs=FS, method="zpk"):
    if not np.isfinite(fc) or not np.isfinite(fs) or fs <= 0 or not 0 < fc < fs / 2:
        raise ValueError("Expected finite rates with 0 < cutoff < sample_rate/2")
    if method not in METHODS:
        raise ValueError(f"Unknown method: {method}")
    z, p, k = signal.butter(4, fc, fs=fs, output="zpk")
    target = signal.zpk2sos(z, p, k)
    distinct = None
    if method == "archived":
        b0, a0, b1, a1 = archived_generator()("butter", fc, fs)
        floating = tuple(Branch(tuple(b), (float(a[4]), float(a[8]))) for b, a in ((b0, a0), (b1, a1)))
        b, a = signal.butter(4, fc, fs=fs)
        _, recovered, _ = signal.residuez(b, a)
        distinct = len(set(recovered.tolist()))
    else:
        floating = zpk_branches(z, p, k)

    blocked, branches, codes = [], [], []
    packed = None
    try:
        code_pairs = [(quantize(b.b, FRAC_B), quantize(b.a, FRAC_A)) for b in floating]
    except ValueError:
        code_pairs = []
        blocked.append("coefficient_range")
    quantized = None
    if code_pairs:
        linear = []
        for qb, qa in code_pairs:
            codes.extend(qb + qa)
            checks = pole_screen(*qa)
            numerator_zero = not any(qb)
            d1 = checks["jury_numerators"][0]
            dc = Fraction(2*sum(qb), d1) if d1 != 0 else None
            branches.append(dict(checks, q_b=list(qb), q_a4_a8=list(qa),
                                 nonzero_feedforward=not numerator_zero,
                                 dc_exact=str(dc) if dc is not None else None))
            linear.append(Branch(tuple(v/2**FRAC_B for v in qb), tuple(v/2**FRAC_A for v in qa)))
        packed = registers(dict(enumerate(codes)))
        if not all(b["strictly_stable"] for b in branches):
            blocked.append("non_strict_poles")
        if not all(b["nonzero_feedforward"] for b in branches):
            blocked.append("zero_feedforward_branch")
        if all(b["strictly_stable"] for b in branches):
            quantized = tuple(linear)
            if sum(Fraction(b["dc_exact"]) for b in branches) <= 0:
                blocked.append("nonpositive_dc_gain")

    freq = frequency_grid(fc, fs)
    design = Design(target, floating, quantized, packed, None, {})
    h0, hf, hq = responses(design, freq, fs)
    drift = float(np.max(np.abs(hf-h0)))
    if not np.isfinite(drift) or drift > FLOAT_COMPLEX_BUDGET:
        blocked.append("floating_prototype_error")
    passband_db = cutoff_db = None
    if hq is not None:
        in_passband = freq <= fc
        base = np.abs(h0[in_passband])
        observed = np.abs(hq[in_passband])
        cutoff_amplitude = abs(hq[np.searchsorted(freq, fc)])
        if cutoff_amplitude > 0:
            cutoff_db = float(20*np.log10(cutoff_amplitude))
        if np.all(observed > 0):
            passband_db = float(np.max(np.abs(20*np.log10(observed/base))))
        if passband_db is None or passband_db > PASSBAND_DB_BUDGET:
            blocked.append("quantized_passband_error")
    summary = {"cutoff_hz": fc, "sample_hz": fs, "method": method, "grid_points": len(freq),
               "archived_distinct_poles": distinct, "float_max_complex_error": drift if np.isfinite(drift) else None,
               "coefficient_max_complex_error": float(np.max(np.abs(hq-hf))) if hq is not None else None,
               "quantized_passband_max_db_error": passband_db,
               "quantized_cutoff_db": cutoff_db,
               "branches": branches, "eligible": not blocked, "blocked_by": blocked}
    words = [{"address": i, "signed_code": v, "low_27_hex": f"{v & ((1<<27)-1):07X}"}
             for i, v in enumerate(codes)] if not blocked else None
    return Design(target, floating, quantized, packed, words, summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cutoff-hz", type=float, required=True)
    parser.add_argument("--sample-hz", type=float, default=FS)
    parser.add_argument("--method", choices=METHODS, default="zpk")
    args = parser.parse_args()
    try:
        design = build_design(args.cutoff_hz, args.sample_hz, args.method)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps({**design.summary, "write_candidate": design.export_words},
                     allow_nan=False, indent=2))
    raise SystemExit(0 if design.summary["eligible"] else 1)


if __name__ == "__main__":
    main()
