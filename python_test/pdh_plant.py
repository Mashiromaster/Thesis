"""Optical-envelope and sampled, code-scaled PDH feedback model.

No board registers are read or written. Results are conditional on model
parameters, not a fixed-point replacement for the FPGA filtering or PID RTL.
"""

from dataclasses import dataclass, field
from math import ceil, exp, pi, sin, sqrt

import numpy as np
from scipy.optimize import brentq
from scipy.special import jv


FPGA_CLOCK_HZ = 250_000_000
CODE_LO, CODE_HI = -32768, 32767
NOMINAL_DAC_LIMIT = 10000


@dataclass(frozen=True)
class Cavity:
    fsr_hz: float = 1.5e9
    hwhm_hz: float = 100_000
    modulation_hz: float = 5_000_000
    modulation_index: float = .25
    incident_watts: float = .001

    @property
    def mirror(self):
        # Symmetric lossless cavity; at HWHM, transmission is half the peak.
        s = sin(pi*self.hwhm_hz/self.fsr_hz)
        return sqrt(1+s*s)-s

    def reflected_tones(self, detuning_hz, order=1, *, local=False):
        n = np.arange(-order, order+1)
        shifts = np.asarray(detuning_hz)[..., None]+self.modulation_hz*n
        r = self.mirror
        if local:
            reflection = r*(1/(1-1j*shifts/self.hwhm_hz)-1)
        else:
            orbit = np.expm1(2j*pi*shifts/self.fsr_hz)
            reflection = r*orbit/(1-r*r-r*r*orbit)
        return jv(n, self.modulation_index)*reflection


def detector_readings(tones, watts, phase_rad):
    """DC and average against cos(Omega*t - phase); unit-amplitude LO."""
    tones = np.asarray(tones)
    dc = watts*np.sum(np.abs(tones)**2, axis=-1)
    upper = watts*np.sum(tones[..., 1:]*np.conj(tones[..., :-1]), axis=-1)
    return dc, np.real(upper*np.exp(1j*phase_rad))


class Detector:
    """Three driven cavity envelopes integrated exactly under held detuning."""

    def __init__(self, cavity, detuning_hz):
        self.cavity = cavity
        self.sidebands = cavity.modulation_hz*np.arange(-1, 2)
        self.kappa = 2*pi*cavity.hwhm_hz
        self.scale = cavity.mirror*jv(np.arange(-1, 2), cavity.modulation_index)
        self.state = self.kappa/self.rates(detuning_hz)

    def rates(self, detuning_hz):
        return self.kappa-2j*pi*(detuning_hz+self.sidebands)

    def advance(self, detuning_hz, dt):
        poles = self.rates(detuning_hz)
        steady = self.kappa/poles
        self.state = steady+(self.state-steady)*np.exp(-poles*dt)

    def read(self, phase_rad):
        field = self.scale*(self.state-1)
        return detector_readings(field, self.cavity.incident_watts, phase_rad)


@dataclass(frozen=True)
class Parameters:
    cavity: Cavity = field(default_factory=Cavity)
    dt: float = .4e-6
    end_s: float = .004
    control_filter_hz: float = 40_000
    power_filter_hz: float = 25_000
    actuator_pole_hz: float = 6000
    actuator_hz_per_v: float = 1e6
    dac_volts_per_code: float = 50e-6
    baseband_code_per_watt: float = 2e7
    power_zero_watts: float = .0005
    capture_watts: float = .00016
    loss_watts: float = .00055
    enter_cycles: int = 3749
    loss_cycles: int = 14999
    scan_amplitude_code: int = 6000
    scan_period_s: float = .001
    p_word: int = 32768
    i_word: int = 310000
    pi_limit_code: int = 16000
    true_lock_hz: float = 5000
    true_lock_hold_s: float = 60e-6

    @property
    def kp(self):
        return self.p_word/2**16

    @property
    def ki_per_s(self):
        return self.i_word*FPGA_CLOCK_HZ/2**33

    def power_code(self, power_watts):
        return adc16((power_watts-self.power_zero_watts)*self.baseband_code_per_watt)


@dataclass(frozen=True)
class Preset:
    use_pi: bool = True
    phase_deg: float = 90
    delay_s: float = 3.2e-6
    ram_watts: float = 0
    dac_limit_code: int = NOMINAL_DAC_LIMIT
    # Change only the post-sum clamp, leaving the actuator and pending commands intact.
    dac_limit_from_s: float = 0.


DEFAULTS = Parameters()
PRESETS = {
    "nominal": Preset(),
    "open_loop": Preset(use_pi=False),
    "wrong_phase": Preset(phase_deg=270),
    "long_delay": Preset(delay_s=250e-6),
    "ram_bias": Preset(ram_watts=45e-6),
    "range_limit": Preset(dac_limit_code=550),
    "range_limit_after_capture": Preset(dac_limit_code=550, dac_limit_from_s=.001),
}
STEP_S = .00125
TAIL_START_S = .0024
TRACE_FIELDS = ("time_s", "detuning_hz", "free_hz", "power_w", "power_code", "error_w",
                "err_code", "scan_code", "pi_code", "dac_code", "actuator_hz",
                "controller_enable", "dac_clipped")


def adc16(raw_code):
    return max(CODE_LO, min(CODE_HI, round(raw_code)))


def alpha(pole_hz, dt):
    return exp(-2*pi*pole_hz*dt)


def slope_w_per_hz(cavity, *, order=1, local=False, phase=pi/2):
    # Centered difference in Hz, using the full sideband response for the
    # chosen phase, rather than substituting the far-detuned approximation.
    fields = cavity.reflected_tones(np.array([-1., 1.]), order, local=local)
    _, error = detector_readings(fields, cavity.incident_watts, phase)
    return float((error[1]-error[0])*.5)


def characterize_optics(params):
    c = params.cavity
    x = np.linspace(-3*c.hwhm_hz, 3*c.hwhm_hz, 241)
    full = c.reflected_tones(x)
    local = c.reflected_tones(x, local=True)
    phase_grid = 2*pi*np.arange(64)/64
    beat = full@np.exp(1j*np.arange(-1, 2)[:, None]*phase_grid)
    rf_p = c.incident_watts*np.abs(beat)**2
    mix = np.mean(rf_p*np.sin(phase_grid), axis=-1)
    dc, e = detector_readings(full, c.incident_watts, pi/2)
    slope = slope_w_per_hz(c)
    broad = slope_w_per_hz(c, order=6)
    x_lin = np.linspace(0, c.hwhm_hz, 1001)[1:]
    _, y_lin = detector_readings(c.reflected_tones(x_lin), c.incident_watts, pi/2)
    departure = np.abs(y_lin/(slope*x_lin)-1)
    first_bad = np.flatnonzero(departure > .05)[0]
    return {
        "max_field_difference_local_vs_roundtrip": float(np.max(np.abs(local-full))),
        "max_rf_demodulation_difference_w": float(np.max(np.abs(e-mix))),
        "max_rf_dc_difference_w": float(np.max(np.abs(dc-rf_p.mean(axis=-1)))),
        "three_tone_slope_error_percent": float(100*(slope/broad-1)),
        "discriminator_w_per_hz": slope,
        "discriminator_code_per_hz": slope*params.baseband_code_per_watt,
        "local_discriminator_code_per_hz": slope_w_per_hz(c, local=True)*params.baseband_code_per_watt,
        "symmetric_linear_range_hz_at_5_percent": float(x_lin[first_bad-1]),
    }


def simulate(preset, params=DEFAULTS, *, dt=None):
    dt = params.dt if dt is None else dt
    hw = round(dt*FPGA_CLOCK_HZ)
    if hw < 1 or not np.isclose(hw/FPGA_CLOCK_HZ, dt, atol=1e-14, rtol=0):
        raise ValueError("The model update must span an integer number of FPGA clocks")
    delay_steps = round(preset.delay_s/dt)
    if not np.isclose(delay_steps*dt, preset.delay_s, atol=1e-14, rtol=0):
        raise ValueError("The transport delay must align to the model clock")
    p = params
    times = np.arange(round(p.end_s/dt))*dt
    free = (18000+8000*np.sin(2*pi*200*times)+1500*np.sin(2*pi*1300*times)
            +28000*(times >= STEP_S))
    # Reduced-rate, symmetric sawtooth; its held code remains summed with
    # the controller in both SCANNING and LOCKING as in setup_pdh.
    ramp = np.rint(p.scan_amplitude_code*(2*(times/p.scan_period_s % 1)-1)).astype(int)
    scan = int(ramp[0])
    limit_step = round(preset.dac_limit_from_s/dt)
    if limit_step < 0 or not np.isclose(limit_step*dt, preset.dac_limit_from_s, atol=1e-14, rtol=0):
        raise ValueError("The DAC limit change must align to a nonnegative model step")
    clip = preset.dac_limit_code if limit_step == 0 else NOMINAL_DAC_LIMIT
    start_code = max(-clip, min(clip, round(scan/2)))
    actu = start_code*p.dac_volts_per_code*p.actuator_hz_per_v
    pending = np.full(len(times)+delay_steps, start_code, dtype=int)
    detector = Detector(p.cavity, free[0]+actu)
    phase = preset.phase_deg*pi/180
    dc, error = detector.read(phase)
    ap, ae, aa = (alpha(f, dt) for f in (p.power_filter_hz, p.control_filter_hz, p.actuator_pole_hz))
    enter_code, loss_code = p.power_code(p.capture_watts), p.power_code(p.loss_watts)
    # Clock-count thresholds are in FPGA ticks; a macro sample qualifies the
    # interval only while its sampled value is held. The new gate acts on the
    # next macro boundary, never by looking ahead at the disturbance.
    condition = 0
    state = "scan"
    integ = 0.
    rows = np.empty((len(times), len(TRACE_FIELDS)))
    for n, (t, free_now) in enumerate(zip(times, free, strict=True)):
        detuning = free_now+actu
        power_input, error_input = detector.read(phase)
        dc = ap*dc+(1-ap)*power_input
        error = ae*error+(1-ae)*(error_input+preset.ram_watts)
        power_code = p.power_code(dc)
        error_code = adc16(error*p.baseband_code_per_watt)
        enabled = state == "feedback"
        if state == "scan":
            scan = int(ramp[n])
        if enabled and preset.use_pi:
            lim = p.pi_limit_code
            integ = max(-lim, min(lim, integ+p.ki_per_s*dt*error_code))
            pi_code = max(-lim, min(lim, round(p.kp*error_code+integ)))
        else:
            pi_code = 0
            integ = 0.
        summed = round(.5*scan+.5*pi_code)
        if n == limit_step:
            clip = preset.dac_limit_code
        dac_code = max(-clip, min(clip, summed))
        rows[n] = (t, detuning, free_now, dc, power_code, error, error_code, scan, pi_code,
                   dac_code, actu, enabled, dac_code != summed)
        pending[n+delay_steps] = dac_code
        command_hz = pending[n]*p.dac_volts_per_code*p.actuator_hz_per_v
        detector.advance(detuning, dt)
        actu = aa*actu+(1-aa)*command_hz
        if state == "scan":
            condition = condition+hw if power_code < enter_code else 0
            if condition > p.enter_cycles:
                state, condition = "feedback", 0
        elif enabled:
            condition = condition+hw if power_code > loss_code else 0
            if condition > p.loss_cycles:
                state, condition = "idle", 0  # No automatic restart from a held command.
    return dict(zip(TRACE_FIELDS, rows.T, strict=True))


def first_run_ends(mask, count):
    total = 0
    for n, wanted in enumerate(mask):
        total = total+1 if wanted else 0
        if total == count:
            return n
    return None


def summarize(trace, params=DEFAULTS):
    p = params
    t = trace["time_s"]
    enabled = trace["controller_enable"].astype(bool)
    detuning = trace["detuning_hz"]
    dt = t[1]-t[0]
    n_hold = ceil(p.true_lock_hold_s/dt-1e-9)
    valid = enabled & (np.abs(detuning) <= p.true_lock_hz)
    first = first_run_ends(valid, n_hold)
    recovered = first_run_ends(valid & (t >= STEP_S), n_hold)
    tail = t >= TAIL_START_S-1e-12
    input_step = (t >= STEP_S) & (t < STEP_S+.2e-3)
    rises = np.flatnonzero(enabled & ~np.r_[False, enabled[:-1]])
    drops = np.flatnonzero(~enabled & np.r_[False, enabled[:-1]])
    return {
        "initial_dac_code": int(trace["dac_code"][0]),
        "initial_detuning_hz": float(detuning[0]),
        "first_enable_s": float(t[rises[0]]) if len(rises) else None,
        "scan_code_at_enable": int(trace["scan_code"][rises[0]]) if len(rises) else None,
        "feedback_release_events": t[rises].tolist(),
        "feedback_loss_events": t[drops].tolist(),
        "first_qualified_s": float(t[first]) if first is not None else None,
        "step_to_qualified_s": float(t[recovered]-STEP_S) if recovered is not None else None,
        "step_peak_abs_hz": float(np.max(np.abs(detuning[input_step]))),
        "final_enable": bool(enabled[-1]),
        "qualified_at_end": bool(np.all(valid[-n_hold:])),
        "tail_qualified_fraction": float(np.mean(valid[tail])),
        "tail_mean_hz": float(np.mean(detuning[tail])),
        "tail_rms_hz": float(np.sqrt(np.mean(detuning[tail]**2))),
        "tail_centered_rms_hz": float(np.std(detuning[tail])),
        "tail_mean_err_code": float(np.mean(trace["err_code"][tail])),
        "tail_pi_lower_limit_samples": int(np.count_nonzero(trace["pi_code"][tail] == -p.pi_limit_code)),
        "tail_dac_clipped_fraction": float(np.mean(trace["dac_clipped"][tail])),
    }


def detector_gain(q, cavity, dt, phase):
    """Linearize the held-detuning envelope update at its on-resonance equilibrium."""
    detector = Detector(cavity, 0)
    rates = detector.rates(0)
    a = np.exp(-rates*dt)
    b = (1-a)*2j*pi*detector.kappa/rates**2
    q = np.asarray(q)[..., None]
    h = b*q/(1-a*q)
    h_conj_path = b.conj()*q/(1-a.conj()*q)
    tones = detector.scale*(detector.state-1)

    def grad(direction):
        df = np.diag(detector.scale*direction)
        dh = np.sum(df[:, 1:]*tones[:-1].conj()+tones[1:]*df[:, :-1].conj(), axis=1)
        return cavity.incident_watts*np.real(dh*np.exp(1j*phase))

    # Detuning is real. The real and imaginary field coordinates have
    # separate z-domain responses, not real(h) and imag(h) at complex z.
    return (h+h_conj_path)/2 @ grad(1) + (h-h_conj_path)/(2j) @ grad(1j)


def loop_gain(freq_hz, preset, params=DEFAULTS, *, single_pole=False):
    """Small-signal sampled transfer after handover, excluding quantization and rails."""
    p = params
    q = np.exp(-2j*pi*np.asarray(freq_hz)*p.dt)

    def pole(hz, sample_delay):
        a = alpha(hz, p.dt)
        return (1-a)*q**sample_delay/(1-a*q)

    phase = preset.phase_deg*pi/180
    optical = (slope_w_per_hz(p.cavity, local=True, phase=phase)*pole(p.cavity.hwhm_hz, 1)
               if single_pole else detector_gain(q, p.cavity, p.dt, phase))
    pi_z = p.kp+p.ki_per_s*p.dt/(1-q)
    return (-p.baseband_code_per_watt*optical*pi_z*pole(p.control_filter_hz, 0)*
            p.actuator_hz_per_v*p.dac_volts_per_code*.5*pole(p.actuator_pole_hz, 1)*
            q**round(preset.delay_s/p.dt))


def linear_metrics(preset, params=DEFAULTS):
    trial = np.geomspace(5., .2/params.dt, 1601)
    gains = np.abs(loop_gain(trial, preset, params))
    crossings = np.flatnonzero((gains[:-1] >= 1) != (gains[1:] >= 1))
    if len(crossings) != 1:
        raise ValueError("The reported margin assumes exactly one unity crossing in the model band")
    idx = crossings[0]
    f = brentq(lambda hz: abs(loop_gain(hz, preset, params))-1, trial[idx], trial[idx+1])
    grid = np.geomspace(5., f, 501)
    phase = float(np.unwrap(np.angle(loop_gain(grid, preset, params)))[-1])
    margin = 180+phase*180/pi
    approx = loop_gain(f, preset, params, single_pole=True)/loop_gain(f, preset, params)
    return {"crossover_hz": f, "phase_margin_deg": margin, "searched_band_hz": trial[[0, -1]].tolist(),
            "single_pole_approx_at_crossover_error_percent": float(100*abs(approx-1)),
            "additional_delay_margin_s": (phase+pi)/(2*pi*f),
            "sensitivity_db_at_200_hz": float(-20*np.log10(abs(1+loop_gain(200., preset, params))))}
