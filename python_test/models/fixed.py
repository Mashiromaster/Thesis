"""VHDL numeric_std operations; Python integers never overflow implicitly."""


def unsigned(value, bits):
    return int(value) & ((1 << bits) - 1)


def signed(value, bits):
    value = unsigned(value, bits)
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


def field(value, offset, bits, is_signed=False):
    out = (int(value) >> offset) & ((1 << bits) - 1)
    return signed(out, bits) if is_signed else out


def clamp(value, lower, upper):
    return min(max(int(value), int(lower)), int(upper))


def registers(words):
    """Pack 32-bit parameter words in the same order as core_param_in."""
    return sum(unsigned(value, 32) << (32 * address) for address, value in words.items())
