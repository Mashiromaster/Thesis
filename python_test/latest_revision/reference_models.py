"""Independent cycle references for the f2116d4 RAM/router pipeline revision.

The archived references remain unchanged.  These models express bus transactions
and selected samples as pipelines rather than reproducing the RTL mux netlist.
"""

from models.cores import Router
from models.fixed import field


class PipelinedParameterRAM:
    def __init__(self, bits, mode="buf_none"):
        self.bits = bits
        self.data = self.shadow = self.read_data = 0
        self.cached = {"rst": 1, "wen_in": 0, "wval_in": 0,
                       "ren_in": 0, "waddr_in": 0, "raddr_in": 0,
                       "wdata_in": 0, "wmask_in": 0}
        self.write = dict(self.cached)
        self.read_sample = self.read_valid = 0

    def step(self, row):
        cached, pending = self.cached, self.write
        old_data, old_shadow = self.data, self.shadow
        exposed = 0 if cached["rst"] else old_data
        valid = 0 if cached["rst"] else self.read_valid
        if not cached["rst"] and self.read_valid:
            self.read_data = self.read_sample
        if cached["rst"]:
            self.data = self.shadow = 0
        else:
            if pending["wen_in"]:
                shift = (pending["waddr_in"] % (self.bits // 32)) * 32
                mask = pending["wmask_in"] << shift
                self.shadow = (old_shadow & ~mask) | ((pending["wdata_in"] << shift) & mask)
            if pending["wval_in"]:
                self.data = old_shadow
        self.read_sample = field(old_data, (cached["raddr_in"] % (self.bits // 32)) * 32, 32)
        self.read_valid = cached["ren_in"]
        self.write = dict(cached)
        self.cached = {key: row[key] for key in self.cached}
        return {"rdata_out": self.read_data, "rval_out": valid,
                "ram_data_out": exposed}


class PipelinedRouter(Router):
    def __init__(self, mode="buf_none"):
        super().__init__(mode)
        self.pending_values = [[0] * 64 for _ in range(2)]
        self.pending_controls = [[0] * 64 for _ in range(2)]

    def advance(self, row, reset):
        values, controls = [], []
        for bus, width in enumerate((16, 1)):
            new_values, new_controls = [], []
            for channel in range(64):
                incoming = field(self.control, (bus * 64 + channel) * 8, 8)
                new_values.append(field(row[self.data_inputs[bus]], (incoming & 63) * width, width))
                new_controls.append(incoming)
                delayed = self.pending_controls[bus][channel]
                old_output = self.out[bus][channel]
                self.out[bus][channel] = (0 if not delayed & 64 else
                    self.hold[bus][channel] if delayed & 128 else
                    self.pending_values[bus][channel])
                if not delayed & 128:
                    self.hold[bus][channel] = old_output
            values.append(new_values)
            controls.append(new_controls)
        self.pending_values, self.pending_controls = values, controls
        self.control = row["param"]


def install(models):
    models["signal_router"] = PipelinedRouter
    for bits in (64, 128, 256, 512, 1024, 2048, 4096):
        models[f"parameter_ram_{bits}"] = lambda mode="buf_none", bits=bits: PipelinedParameterRAM(bits, mode)
