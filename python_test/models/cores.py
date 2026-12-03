"""Cycle models follow simultaneous VHDL signal assignments.

All outputs are returned as unsigned port bit patterns. Arithmetic is signed
where the RTL declares signed, with wrapping at every declared register width.
Input/output buffer modes are modelled separately from core registers.
"""

from collections import deque

from .fixed import clamp, field, signed as s, unsigned as u


class Core:
    data_inputs = ()
    outputs = ()
    unbuffered_outputs = ()

    def __init__(self, mode="buf_none"):
        self.mode = mode
        self.input_reg = {k: 0 for k in self.data_inputs}

    def reset_active(self, row):
        return bool(row["rst"])

    def step(self, row):
        reset = self.reset_active(row)
        inp = dict(row)
        for key in self.data_inputs:
            inp[key] = self.input_reg[key] if self.mode in ("buf_for_io", "buf_i_only") else (0 if reset else row[key])
        before = self.comb(inp)
        self.advance(inp, reset)
        if self.mode in ("buf_for_io", "buf_i_only"):
            self.input_reg = {k: 0 if reset else row[k] for k in self.data_inputs}
            inp.update(self.input_reg)
        after = self.comb(inp)
        out = {}
        for key, width in self.outputs:
            val = before[key] if self.mode in ("buf_for_io", "buf_o_only") else after[key]
            out[key] = 0 if reset else u(val, width)
        for key in self.unbuffered_outputs:
            out[key] = after[key]
        return out

    def advance(self, row, reset):
        pass


class Mixer(Core):
    data_inputs = ("sig_a_in", "sig_b_in")
    outputs = (("sig_out", 16),)

    def comb(self, r):
        return {"sig_out": (s(r["sig_a_in"], 16) * s(r["sig_b_in"], 16)) >> 16}


class Linear(Core):
    data_inputs = ("sig_a_in", "sig_b_in")
    outputs = (("sig_a_out", 16), ("sig_b_out", 16))

    def __init__(self, mode="buf_none"):
        super().__init__(mode)
        self.products = [0] * 4

    def comb(self, r):
        return dict(zip(("sig_a_out", "sig_b_out"), [clamp((self.products[i]+self.products[i+1]) >> 15, -32768, 32767) for i in (0, 2)]))

    def advance(self, r, reset):
        self.products = [field(r["param"], i*32, 16, True) * s(r[self.data_inputs[i % 2]], 16) for i in range(4)]


class Scaler(Core):
    data_inputs = ("sig_in",)
    outputs = (("sig_out", 16),)

    def __init__(self, mode="buf_none"):
        super().__init__(mode)
        self.product = self.sum = self.output = 0

    def comb(self, r):
        return {"sig_out": self.output}

    def advance(self, r, reset):
        p = r["param"]
        total = s((self.product >> 12) + ((self.product >> 11) & 1) + (field(p, 32, 16, True) << 4), 28)
        if field(p, 128, 1):
            out = total
        else:
            out = clamp(self.sum, field(p, 96, 16, True) << 4, field(p, 64, 16, True) << 4)
        self.output = s(out >> 4, 16)
        self.product = s(r["sig_in"], 16) * field(p, 0, 24, True)
        self.sum = total


class Accumulator(Core):
    data_inputs = ("error_in", "bias_in")
    outputs = (("acc_out", 16), ("fast_out", 16))

    def __init__(self, mode="buf_none"):
        super().__init__(mode)
        self.acc = self.feedback = self.increment = 0
        self.product_p = self.product_i = self.integral = self.total = 0

    def reset_active(self, r):
        return bool(r["rst"] or (field(r["param"], 224, 1) and r["auto_reset_in"]))

    def comb(self, r):
        d = max(0, field(r["param"], 64, 16).bit_length()-1)
        return {"acc_out": self.acc >> 48, "fast_out": (self.acc >> (48-d)) & 65535}

    def advance(self, r, reset):
        p = r["param"]
        d = max(0, field(p, 64, 16).bit_length()-1)
        limited = clamp(self.integral, -(1 << 47), (1 << 47)-1)
        if reset:
            self.acc = 0
        else:
            if not r["pause_in"]:
                self.acc = u(self.acc + self.increment, 64)
            self.increment = u(field(p, 0, 64) + self.feedback, 64)
            self.feedback = u((s(r["bias_in"], 16) << (48-d)) + (self.total << (15-d)), 64)
        self.total = 0 if reset or r["lf_reset_in"] else s((self.product_p << 8) + limited, 49)
        self.integral = 0 if reset or r["lf_reset_in"] else s(limited+self.product_i, 49)
        self.product_p = field(p, 128, 24, True) * s(r["error_in"], 16)
        self.product_i = field(p, 160, 32, True) * s(r["error_in"], 16)


ANGLES = [0x200000, 0x12E405, 0x09FB38, 0x051112, 0x028B0D, 0x0145D8, 0x00A2F6, 0x00517C, 0x0028BE, 0x00145F, 0x000A30, 0x000518, 0x00028C, 0x000146, 0x0000A3, 0x000051, 0x000029, 0x000014, 0x00000A]


def cordic_rotate(phase):
    phase = u(phase, 16)
    flip = ((phase >> 15) ^ (phase >> 14)) & 1
    z = s(phase, 15) << 8
    c = 0x475E34
    v = c if z >= 0 else -c
    z = s(z + (-ANGLES[0] if z >= 0 else ANGLES[0]), 24)
    for i in range(1, 19):
        direction = 1 if z >= 0 else -1
        c, v, z = s(c-direction*(v >> i), 24), s(v+direction*(c >> i), 24), s(z-direction*ANGLES[i], 24)
    result = []
    for val in (v, c):
        rounded = (val >> 8) + ((val >> 7) & 1)
        result.append(s(-rounded if flip else rounded, 16))
    return tuple(result)


def cordic_vector(scaled_sin, scaled_cos, zero=False):
    flip = int(scaled_cos < 0)
    c = 0x36F612 if zero else s((-1 if flip else 1) * (scaled_cos >> 8), 24)
    v = s((-1 if flip else 1) * (scaled_sin >> 8), 24)
    direction = 1 if v >= 0 else -1
    c, v, z = s(c+direction*v, 24), s(v-direction*c, 24), direction*ANGLES[0]
    for i in range(1, 19):
        direction = 1 if v >= 0 else -1
        c, v, z = s(c+direction*(v >> i), 24), s(v-direction*(c >> i), 24), s(z+direction*ANGLES[i], 24)
    return s((z >> 8) + ((z >> 7) & 1) + flip*32768, 16)


class Trigonometric(Core):
    data_inputs = ("phase_in",)
    outputs = (("sin_out", 16), ("cos_out", 16))

    def __init__(self, mode="buf_none"):
        super().__init__(mode)
        self.pipe = deque([(0, 0)] * 10)
        self.output = (0, 0)

    def comb(self, r):
        return dict(zip(("sin_out", "cos_out"), self.output))

    def advance(self, r, reset):
        self.pipe.append(cordic_rotate(r["phase_in"]))
        self.output = self.pipe.popleft()


class Inverse(Core):
    data_inputs = ("sin_in", "cos_in")
    outputs = (("phase_out", 16),)

    def __init__(self, mode="buf_none"):
        super().__init__(mode)
        self.scaled = (0, 0)
        self.pipe = deque([0] * 10)
        self.output = 0

    def comb(self, r):
        return {"phase_out": self.output}

    def advance(self, r, reset):
        self.pipe.append(cordic_vector(*self.scaled, zero=(r["sin_in"] == 0 and r["cos_in"] == 0)))
        self.output = self.pipe.popleft()
        self.scaled = (s(r["sin_in"], 16)*0x6DED, s(r["cos_in"], 16)*0x6DED)


class FIR(Core):
    data_inputs = ("sig_in",)
    outputs = (("sig_out", 16),)

    def __init__(self, mode="buf_none"):
        super().__init__(mode)
        self.data = [0]*64
        self.products = [0]*64
        self.sum0 = [0]*16
        self.sum1 = [0]*4
        self.sum2 = self.sumhalf = 0
        self.scaled = [0]*3

    def comb(self, r):
        taps = field(r["param"], 2144, 6)
        index = 0 if taps <= 15 else 1 if taps <= 31 else 2
        return {"sig_out": s(self.scaled[index] >> (22+index), 16)}

    def advance(self, r, reset):
        p = r["param"]
        self.scaled = [0]*3 if reset else [s(self.sum1[0]*field(p, 2112, 18, True), 45), s(self.sumhalf*field(p, 2080, 18, True), 45), s(self.sum2*field(p, 2048, 18, True), 45)]
        self.sum2 = 0 if reset else s(sum(self.sum1), 27)
        self.sumhalf = 0 if reset else s(sum(self.sum1[:2]), 27)
        self.sum1 = [0]*4 if reset else [s(sum(self.sum0[i:i+4]), 27) for i in range(0, 16, 4)]
        self.sum0 = [0]*16 if reset else [s(sum(self.products[i:i+4]), 27) for i in range(0, 64, 4)]
        self.products = [0]*64 if reset else [s((x*field(p, i*32, 24, True)) >> 17, 27) for i, x in enumerate(self.data)]
        self.data = [0]*64 if reset else [s(r["sig_in"], 16)] + self.data[:-1]


class IIR(Core):
    data_inputs = ("sig_in",)
    outputs = (("sig_out", 16),)

    def __init__(self, mode="buf_none"):
        super().__init__(mode)
        self.branches = [{"products": [0]*9, "sumx": [0]*8, "sumy": [0, 0], "feedback": [0, 0], "delay8": [0]*4, "full_products": [0, 0]} for _ in range(2)]

    def comb(self, r):
        total = s(sum(b["sumy"][0] for b in self.branches), 30)
        return {"sig_out": clamp(total >> 11, -32768, 32767)}

    def advance(self, r, reset):
        for branch, b in enumerate(self.branches):
            offset = branch*11
            feedforward = s(b["sumx"][0]+b["products"][0], 30)
            value = b["sumy"][0]
            new = {
                "sumy": [s(b["sumy"][1]+feedforward, 30), s(b["delay8"][-1]+b["feedback"][0], 30)],
                "sumx": [s((b["sumx"][i+1] if i < 7 else 0)+b["products"][i+1], 30) for i in range(8)],
                "delay8": [b["feedback"][1]] + b["delay8"][:-1],
                "feedback": [s(v >> 25, 30) for v in b["full_products"]],
                "full_products": [field(r["param"], (offset+9+i)*32, 27, True)*value for i in range(2)],
                "products": [s((field(r["param"], (offset+i)*32, 27, True)*s(r["sig_in"], 16)) >> 13, 30) for i in range(9)],
            }
            b.update(new)


class PID(Core):
    data_inputs = ("error_in",)
    outputs = (("feedback_out", 16),)

    def __init__(self, mode="buf_none"):
        super().__init__(mode)
        self.error = self.previous = self.difference = 0
        self.p = self.i = self.d = self.integral = self.integral_buf = 0
        self.total = self.output = self.interleave = 0

    def reset_active(self, r):
        return bool(r["rst"] or (field(r["param"], 224, 1) and r["auto_reset_in"]))

    def comb(self, r):
        return {"feedback_out": self.output}

    def advance(self, r, reset):
        param = r["param"]
        limit_i = field(param, 128, 16) << 24
        limit_o = field(param, 160, 16) << 4
        new_integral = 0 if reset else clamp(self.integral_buf, -limit_i, limit_i)
        if self.interleave:
            leak = 0
            for i in range(32):
                if field(param, 192+i, 1):
                    leak |= u(self.integral >> (i+8), 48)
            self.integral_buf = s(self.integral+(self.i >> 8)+((self.i >> 7) & 1)-s(leak, 48), 48)
        self.output = s(clamp(self.total, -limit_o, limit_o) >> 4, 16)
        self.total = s((self.p >> 12)+(self.integral >> 20)+(self.d >> 12), 28)
        self.p = field(param, 0, 24, True)*self.error
        self.i = field(param, 32, 32, True)*self.error
        self.d = field(param, 64, 24, True)*self.difference
        self.error = s(s(r["error_in"], 16)-field(param, 96, 16, True), 16)
        self.difference = s(s(r["error_in"], 16)-self.previous, 16)
        self.previous = s(r["error_in"], 16)
        self.integral = new_integral
        self.interleave ^= 1


class Unwrapper(Core):
    data_inputs = ("sig_in",)
    outputs = (("sig_out", 16),)

    def __init__(self, mode="buf_none"):
        super().__init__(mode)
        self.previous = self.value = 0

    def reset_active(self, r):
        return bool(r["rst"] or (field(r["param"], 32, 1) and r["auto_reset_in"]))

    def comb(self, r):
        difference = s(s(r["sig_in"], 16)-self.previous, 16)
        return {"sig_out": clamp(s(self.value+difference, 17), -32768, 32767)}

    def advance(self, r, reset):
        self.value = 0 if reset else self.comb(r)["sig_out"]
        self.previous = 0 if reset else s(r["sig_in"], 16)


class Router(Core):
    data_inputs = ("sig_in", "ctrl_in")
    outputs = (("sig_out", 1024), ("ctrl_out", 64))

    def __init__(self, mode="buf_none"):
        super().__init__(mode)
        self.control = 0
        self.out = [[0]*64, [0]*64]
        self.hold = [[0]*64, [0]*64]

    def comb(self, r):
        return {"sig_out": sum(u(x, 16) << (i*16) for i, x in enumerate(self.out[0])), "ctrl_out": sum(x << i for i, x in enumerate(self.out[1]))}

    def advance(self, r, reset):
        for bus, width in enumerate((16, 1)):
            for i in range(64):
                ctrl = field(self.control, (bus*64+i)*8, 8)
                oldout = self.out[bus][i]
                self.out[bus][i] = 0 if not ctrl & 64 else (self.hold[bus][i] if ctrl & 128 else field(r[self.data_inputs[bus]], (ctrl & 63)*width, width))
                if not ctrl & 128:
                    self.hold[bus][i] = oldout
        self.control = r["param"]


class Scalo(Core):
    data_inputs = ("phase_in",)
    outputs = (("phase_out", 16),)
    unbuffered_outputs = ("pid_reset_out",)

    def __init__(self, mode="buf_none"):
        super().__init__(mode)
        self.state = self.counter = self.bias = self.previous = self.difference = self.total = 0
        self.lock1 = self.clear1 = 0
        self.window = [0]*256

    def comb(self, r):
        return {"phase_out": self.bias, "pid_reset_out": int(self.state != 2)}

    def advance(self, r, reset):
        lock, clear = field(r["param"], 0, 1), field(r["param"], 32, 1)
        rising = lock and not self.lock1
        falling = not lock and self.lock1
        state = self.state
        self.state = 0 if reset else (1 if state == 0 and rising else 2 if state == 1 and self.counter == 128 else 0 if state == 2 and falling else state)
        self.counter = 0 if reset or state != 1 else u(self.counter+1, 8)
        self.bias = 0 if reset or (clear and not self.clear1) else s(self.bias+(self.total >> 8), 16) if rising else self.bias
        self.total = 0 if reset else s(self.total-self.window[-1]+self.window[0], 24)
        self.window = [0]*256 if reset else [self.difference]+self.window[:-1]
        self.difference = 0 if reset else s(self.previous-s(r["phase_in"], 16), 16)
        self.previous = 0 if reset else s(r["phase_in"], 16)
        self.lock1, self.clear1 = lock, clear


class PDH(Core):
    data_inputs = ("sig_in",)
    outputs = ()
    unbuffered_outputs = ("pid_enable", "mixer_enable", "sawtooth_enable")

    def __init__(self, mode="buf_none"):
        super().__init__(mode)
        self.state = "IDLE"
        self.time = self.prev_cmd = self.sawprev = self.jump = self.done = 0
        self.minimum, self.maximum = 32767, -32768
        self.diff = self.scaled_scan = self.scaled_lock = self.scan_threshold = self.lock_threshold = 0
        self.scan_time = self.lock_time = 0
        self.control = (1, 1, 1)

    def comb(self, r):
        return dict(zip(self.unbuffered_outputs, self.control))

    def advance(self, r, reset):
        p = r["param"]
        cmd, sig, saw = field(p, 0, 2), s(r["sig_in"], 16), s(r["saw_input"], 16)
        state, count, jump = self.state, self.time, self.jump
        scanth, lockth = self.scan_threshold, self.lock_threshold
        self.scan_threshold = s(self.minimum+s(self.scaled_scan >> 15, 16), 16)
        self.lock_threshold = s(self.minimum+s(self.scaled_lock >> 15, 16), 16)
        self.scaled_scan, self.scaled_lock = self.diff*field(p, 160, 16, True), self.diff*field(p, 192, 16, True)
        self.diff = s(self.maximum-self.minimum, 17)
        self.jump = int(((u(saw,16) >> 15) ^ (u(saw,16) >> 14)) & 1 and ((saw < 0) != (self.sawprev < 0)))
        self.sawprev = saw
        prev = self.prev_cmd
        self.prev_cmd = cmd
        if reset:
            self.state, self.time, self.control = "IDLE", 0, (1, 1, 1)
            self.minimum, self.maximum, self.done, self.scan_time, self.lock_time = 32767, -32768, 0, 0, 0
            return
        self.control = (1, 1, 1) if state == "IDLE" else (1, 1, 0) if state == "AUTO_WAIT" else (0, 0, 1) if state in ("LOCKING", "AUTO_LOCKING") else (1, 0, 0)
        if state == "IDLE":
            if cmd == 1 and prev == 0:
                self.state, self.time = "SCANNING", 0
            elif cmd == 2 and prev == 0:
                self.state = "AUTO_WAIT"
        elif state == "AUTO_WAIT":
            if cmd == 0:
                self.state = "IDLE"
            elif jump:
                self.state, self.minimum, self.maximum = "AUTO_AMP", 32767, -32768
        elif state == "AUTO_AMP":
            self.minimum, self.maximum = min(self.minimum, sig), max(self.maximum, sig)
            if cmd == 0 and prev == 2:
                self.state = "IDLE"
            elif jump:
                self.state, self.time, self.done = "AUTO_TIME", 0, 0
        elif state == "AUTO_TIME":
            if not self.done:
                if sig < scanth:
                    self.time = u(count+1, 32)
                elif count > 500:
                    self.done, self.scan_time, self.lock_time, self.time = 1, count >> 1, u(count << 2, 32), 0
                else:
                    self.time = 0
            if cmd == 0:
                self.state = "IDLE"
            elif jump and self.scan_time > 0:
                self.state, self.time = "AUTO_SCANNING", 0
        elif state in ("SCANNING", "AUTO_SCANNING"):
            th = field(p, 64, 16, True) if state == "SCANNING" else scanth
            duration = field(p, 96, 32) if state == "SCANNING" else self.scan_time
            if sig < th:
                if count < duration:
                    self.time = u(count+1, 32)
                else:
                    self.state, self.time = ("LOCKING" if state == "SCANNING" else "AUTO_LOCKING"), 0
            else:
                self.time = 0
            if cmd == 0 and prev == (1 if state == "SCANNING" else 2):
                self.state = "IDLE"
        elif state in ("LOCKING", "AUTO_LOCKING"):
            th = field(p, 32, 16, True) if state == "LOCKING" else lockth
            duration = field(p, 128, 32) if state == "LOCKING" else self.lock_time
            if cmd == 0 and prev == (1 if state == "LOCKING" else 2):
                self.state, self.time = "IDLE", 0
            elif sig > th:
                if count < duration:
                    self.time = u(count+1, 32)
                elif state == "LOCKING" or cmd == 3:
                    self.state, self.time = "IDLE", 0
            else:
                self.time = 0


class GeneratorChain:
    def __init__(self, mode="buf_none"):
        self.accumulator=Accumulator()
        self.trigonometric=Trigonometric()
        self.scaler=Scaler()

    def step(self,r):
        accrow={"rst":r["rst"],"param":u(r["param"],256),"error_in":0,"bias_in":0,"pause_in":r["pause_in"],"auto_reset_in":0,"lf_reset_in":0}
        previous=self.accumulator.comb(accrow)
        previous={k:0 if r["rst"] else u(v,16) for k,v in previous.items()}
        trig=self.trigonometric.step({"rst":r["rst"],"param":0,"phase_in":previous["acc_out"]})
        saw=self.scaler.step({"rst":r["rst"],"param":r["param"] >> 256,"sig_in":previous["fast_out"]})
        acc=self.accumulator.step(accrow)
        return {"phase_out":acc["acc_out"],"fast_phase_out":acc["fast_out"],"sine_out":trig["sin_out"],"cosine_out":trig["cos_out"],"sawtooth_out":saw["sig_out"]}


MODELS = {"mixer": Mixer, "linear_transformer": Linear, "scaler": Scaler, "accumulator": Accumulator, "trigonometric": Trigonometric, "inv_trigonometric": Inverse, "fir_filter": FIR, "iir_filter": IIR, "pid_controller": PID, "unwrapper": Unwrapper, "signal_router": Router, "SCALO_state_machine": Scalo, "pdh_state_machine": PDH,"generator_chain":GeneratorChain}


class ParameterRAM:
    def __init__(self, bits, mode="buf_none"):
        self.bits=bits
        self.buffer=self.data=self.exposed=self.wen=self.wval=self.read_data=0

    def step(self,r):
        if self.bits==0:
            return {"rdata_out":0,"rval_out":0 if r["rst"] else r["ren_in"]}
        old_data=self.data
        exposed=0 if r["rst"] else self.data
        read_data=self.read_data
        if not r["rst"] and r["ren_in"]:
            read_data=field(old_data,(r["raddr_in"] % (self.bits//32))*32,32)
        if r["rst"]:
            self.buffer=self.data=0
        else:
            if self.wval: self.data=self.buffer
            if self.wen:
                offset=(r["waddr_in"] % (self.bits//32))*32
                mask=r["wmask_in"] << offset
                self.buffer=(self.buffer & ~mask) | ((r["wdata_in"] << offset) & mask)
        self.exposed,self.read_data=exposed,read_data
        self.wen,self.wval=r["wen_in"],r["wval_in"]
        return {"rdata_out":read_data,"rval_out":0 if r["rst"] else r["ren_in"],"ram_data_out":exposed}


for _bits in (0,64,128,256,512,1024,2048,4096):
    MODELS[f"parameter_ram_{_bits}"]=lambda mode="buf_none",bits=_bits:ParameterRAM(bits,mode)
