import math

import numpy as np

from module import ModuleBase


class ModuleGeneralStateMachine(ModuleBase):
    """Low-level host API for the eight-state generic FPGA state machine.

    Signal comparisons are signed 16-bit comparisons.  Transition paths have
    priority 0 (highest) through 3 (lowest), and connectors are evaluated from
    left to right.  Delay conditions count clocks since entry into the current
    state.  Delays use a 16-bit level count and a selectable power-of-two
    quantum selected from 2**8, 2**16, or 2**24 clock cycles.
    """

    STATE_COUNT = 8
    PATH_COUNT = 4
    CONDITION_COUNT = 3
    PHYSICAL_CHANNEL_COUNT = 4
    BOOLEAN_CHANNEL_COUNT = 4
    CLOCK_FREQUENCY = 250_000_000
    DELAY_EXPONENTS = (8, 16, 24)
    MAX_DELAY_LEVELS = 2 ** 16

    OUTPUT_BASE_ADDRESS = 1
    METADATA_BASE_ADDRESS = 25
    CONDITION_BASE_ADDRESS = 32
    WORD_COUNT = 128

    _COMPARISON_CODES = {
        ">": 0, "gt": 0, "greater": 0,
        "=": 1, "==": 1, "eq": 1, "equal": 1,
        "<": 2, "lt": 2, "less": 2,
    }
    _COMPARISON_SYMBOLS = {0: ">", 1: "=", 2: "<"}
    _CONNECTOR_CODES = {
        "and": 0, "&": 0,
        "or": 1, "|": 1,
        "xor": 2, "^": 2,
    }
    _CONNECTOR_NAMES = {0: "and", 1: "or", 2: "xor"}
    parameter_list = {
        0: {"name": "default_state", "width": 3},
    }
    alias_list = {"default_state": 0, "reset_state": 0}

    for _state in range(STATE_COUNT):
        _base = OUTPUT_BASE_ADDRESS + _state * 3
        parameter_list[_base] = {
            "name": "state_{}_physical_01".format(_state), "width": 32
        }
        parameter_list[_base + 1] = {
            "name": "state_{}_physical_23".format(_state), "width": 32
        }
        parameter_list[_base + 2] = {
            "name": "state_{}_output_control".format(_state), "width": 16
        }
        alias_list[parameter_list[_base]["name"]] = _base
        alias_list[parameter_list[_base + 1]["name"]] = _base + 1
        alias_list[parameter_list[_base + 2]["name"]] = _base + 2

    for _address in range(METADATA_BASE_ADDRESS, CONDITION_BASE_ADDRESS):
        parameter_list[_address] = {
            "name": "path_metadata_word_{}".format(
                _address - METADATA_BASE_ADDRESS
            ),
            "width": 32,
        }
        alias_list[parameter_list[_address]["name"]] = _address

    for _state in range(STATE_COUNT):
        for _path in range(PATH_COUNT):
            for _condition in range(CONDITION_COUNT):
                _address = (CONDITION_BASE_ADDRESS +
                            ((_state * PATH_COUNT + _path) * CONDITION_COUNT) +
                            _condition)
                parameter_list[_address] = {
                    "name": "state_{}_path_{}_condition_{}".format(
                        _state, _path, _condition
                    ),
                    "width": 32,
                }
                alias_list[parameter_list[_address]["name"]] = _address

    del _state, _path, _condition, _address, _base

    @staticmethod
    def _checked_integer(name, value, minimum, maximum):
        if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)):
            raise TypeError("{} must be an integer".format(name))
        value = int(value)
        if value < minimum or value > maximum:
            raise ValueError("{} must be in [{}, {}]".format(name, minimum, maximum))
        return value

    @classmethod
    def _checked_state(cls, state):
        return cls._checked_integer("state", state, 0, cls.STATE_COUNT - 1)

    @classmethod
    def _checked_path(cls, path):
        return cls._checked_integer("path", path, 0, cls.PATH_COUNT - 1)

    @classmethod
    def _checked_channel(cls, channel, name="channel"):
        return cls._checked_integer(name, channel, 0, cls.PHYSICAL_CHANNEL_COUNT - 1)

    @classmethod
    def _comparison_code(cls, comparison):
        if not isinstance(comparison, str):
            raise TypeError("comparison must be a string")
        code = cls._COMPARISON_CODES.get(comparison.strip().lower())
        if code is None:
            raise ValueError("comparison must be one of '>', '=', or '<'")
        return code

    @classmethod
    def _connector_code(cls, connector):
        if not isinstance(connector, str):
            raise TypeError("connector must be a string")
        code = cls._CONNECTOR_CODES.get(connector.strip().lower())
        if code is None:
            raise ValueError("connector must be 'and', 'or', or 'xor'")
        return code

    @classmethod
    def input_value_condition(cls, channel, comparison, value, negate=False):
        """Build ``input[channel] comparison signed_constant``."""
        channel = cls._checked_channel(channel)
        cls._comparison_code(comparison)
        value = cls._checked_integer("value", value, -(2 ** 15), 2 ** 15 - 1)
        return {
            "type": "value",
            "channel": channel,
            "comparison": comparison,
            "value": value,
            "negate": bool(negate),
        }

    @classmethod
    def input_channel_condition(cls, channel, comparison, other_channel, negate=False):
        """Build ``input[channel] comparison input[other_channel]``."""
        channel = cls._checked_channel(channel)
        other_channel = cls._checked_channel(other_channel, "other_channel")
        cls._comparison_code(comparison)
        return {
            "type": "channel",
            "channel": channel,
            "comparison": comparison,
            "other_channel": other_channel,
            "negate": bool(negate),
        }

    @classmethod
    def delay_condition(cls, cycles=None, seconds=None, quantum_cycles=None,
                        quantum_exponent=None, negate=False):
        """Build a quantized state-entry delay condition.

        Exactly one of ``cycles`` and ``seconds`` must be supplied.  The delay
        is rounded up to ``levels * quantum_cycles``.  ``quantum_cycles`` must
        be one of 2**8, 2**16, or 2**24; ``quantum_exponent`` equivalently
        selects 8, 16, or 24.  If neither is given, the finest of these three
        quanta that fits the 16-bit level count is selected automatically.
        """
        if (cycles is None) == (seconds is None):
            raise ValueError("specify exactly one of cycles or seconds")
        if quantum_cycles is not None and quantum_exponent is not None:
            raise ValueError(
                "specify at most one of quantum_cycles or quantum_exponent"
            )
        if seconds is not None:
            if isinstance(seconds, (bool, np.bool_)) or not isinstance(
                    seconds, (int, float, np.integer, np.floating)):
                raise TypeError("seconds must be a number")
            if not math.isfinite(float(seconds)) or seconds < 0:
                raise ValueError("seconds must be finite and non-negative")
            cycles = int(math.ceil(float(seconds) * cls.CLOCK_FREQUENCY))
        cycles = cls._checked_integer(
            "cycles", cycles, 0,
            cls.MAX_DELAY_LEVELS * (1 << cls.DELAY_EXPONENTS[-1]),
        )

        if quantum_exponent is not None:
            exponent = cls._checked_integer(
                "quantum_exponent", quantum_exponent,
                cls.DELAY_EXPONENTS[0], cls.DELAY_EXPONENTS[-1],
            )
            if exponent not in cls.DELAY_EXPONENTS:
                raise ValueError("quantum_exponent must be 8, 16, or 24")
        elif quantum_cycles is not None:
            quantum_cycles = cls._checked_integer(
                "quantum_cycles", quantum_cycles,
                1 << cls.DELAY_EXPONENTS[0],
                1 << cls.DELAY_EXPONENTS[-1],
            )
            if quantum_cycles not in tuple(1 << value for value in cls.DELAY_EXPONENTS):
                raise ValueError(
                    "quantum_cycles must be 2**8, 2**16, or 2**24"
                )
            exponent = quantum_cycles.bit_length() - 1
        else:
            for exponent in cls.DELAY_EXPONENTS:
                quantum = 1 << exponent
                if (cycles + quantum - 1) // quantum <= cls.MAX_DELAY_LEVELS:
                    break

        quantum = 1 << exponent
        levels = (cycles + quantum - 1) // quantum
        if levels > cls.MAX_DELAY_LEVELS:
            raise ValueError(
                "delay does not fit 16 bits with the selected quantum"
            )
        actual_cycles = levels * quantum

        return {
            "type": "delay",
            "cycles": cycles,
            "actual_cycles": actual_cycles,
            "actual_seconds": actual_cycles / cls.CLOCK_FREQUENCY,
            "quantum_cycles": quantum,
            "quantum_exponent": exponent,
            "levels": levels,
            "negate": bool(negate),
        }

    @classmethod
    def _encode_condition(cls, condition):
        if not isinstance(condition, dict):
            raise TypeError("each condition must be a condition dictionary")

        kind = str(condition.get("type", condition.get("kind", ""))).strip().lower()
        negate = bool(condition.get("negate", False))
        word = (1 << 31) if negate else 0

        if kind in ("value", "constant", "input_value"):
            channel = cls._checked_channel(condition.get("channel"))
            comparison = cls._comparison_code(
                condition.get("comparison", condition.get("operator"))
            )
            value = cls._checked_integer(
                "value", condition.get("value"), -(2 ** 15), 2 ** 15 - 1
            )
            return word | (comparison << 27) | (channel << 25) | (value & 0xFFFF)

        if kind in ("channel", "input_channel"):
            channel = cls._checked_channel(condition.get("channel"))
            other = cls._checked_channel(
                condition.get("other_channel", condition.get("rhs_channel")),
                "other_channel",
            )
            comparison = cls._comparison_code(
                condition.get("comparison", condition.get("operator"))
            )
            return (word | (1 << 29) | (comparison << 27) |
                    (channel << 25) | (other << 23))

        if kind == "delay":
            delay_arguments = {
                "negate": negate,
            }
            if condition.get("quantum_exponent") is not None:
                delay_arguments["quantum_exponent"] = condition["quantum_exponent"]
            elif condition.get("quantum_cycles") is not None:
                delay_arguments["quantum_cycles"] = condition["quantum_cycles"]
            if "seconds" in condition and "cycles" not in condition:
                delay_arguments["seconds"] = condition["seconds"]
            else:
                delay_arguments["cycles"] = condition.get("cycles")
            normalized = cls.delay_condition(**delay_arguments)
            cycles = normalized["actual_cycles"]
            if cycles == 0:
                return word | (3 << 29)
            return (word | (2 << 29) |
                    (normalized["quantum_exponent"] << 24) |
                    (normalized["levels"] - 1))

        if kind in ("always", "true"):
            return word | (3 << 29)

        raise ValueError("condition type must be value, channel, delay, or always")

    @classmethod
    def _decode_condition(cls, word):
        word = int(word) & 0xFFFFFFFF
        negate = bool((word >> 31) & 1)
        kind = (word >> 29) & 0x3

        if kind == 2:
            exponent = (word >> 24) & 0x1F
            if exponent not in cls.DELAY_EXPONENTS:
                raise ValueError("invalid delay quantum exponent read from FPGA")
            levels = (word & 0xFFFF) + 1
            cycles = levels * (1 << exponent)
            return {
                "type": "delay",
                "cycles": cycles,
                "actual_cycles": cycles,
                "actual_seconds": cycles / cls.CLOCK_FREQUENCY,
                "quantum_cycles": 1 << exponent,
                "quantum_exponent": exponent,
                "levels": levels,
                "negate": negate,
            }
        if kind == 3:
            return {"type": "always", "negate": negate}

        comparison_code = (word >> 27) & 0x3
        comparison = cls._COMPARISON_SYMBOLS.get(comparison_code)
        if comparison is None:
            raise ValueError("reserved comparison code read from FPGA")
        channel = (word >> 25) & 0x3
        if kind == 0:
            value = word & 0xFFFF
            if value & 0x8000:
                value -= 0x10000
            return {
                "type": "value",
                "channel": channel,
                "comparison": comparison,
                "value": value,
                "negate": negate,
            }
        return {
            "type": "channel",
            "channel": channel,
            "comparison": comparison,
            "other_channel": (word >> 23) & 0x3,
            "negate": negate,
        }

    @classmethod
    def _expression_code(cls, condition_count, connectors):
        if condition_count == 1:
            if connectors:
                raise ValueError("one condition does not take a connector")
            return 1
        if len(connectors) != condition_count - 1:
            raise ValueError("connector count must be condition count minus one")
        codes = [cls._connector_code(value) for value in connectors]
        if condition_count == 2:
            return 2 + codes[0]
        return 5 + codes[0] * 3 + codes[1]

    @classmethod
    def _decode_expression(cls, code):
        if code == 0:
            return 0, []
        if code == 1:
            return 1, []
        if 2 <= code <= 4:
            return 2, [cls._CONNECTOR_NAMES[code - 2]]
        if 5 <= code <= 13:
            pair = code - 5
            return 3, [
                cls._CONNECTOR_NAMES[pair // 3],
                cls._CONNECTOR_NAMES[pair % 3],
            ]
        raise ValueError("reserved expression code read from FPGA: {}".format(code))

    @classmethod
    def _metadata_value(cls, target_state, conditions, connectors):
        target_state = cls._checked_state(target_state)
        if not isinstance(conditions, (list, tuple)):
            raise TypeError("conditions must be a list or tuple")
        if len(conditions) < 1 or len(conditions) > cls.CONDITION_COUNT:
            raise ValueError("a path must contain 1 to 3 conditions")
        if not isinstance(connectors, (list, tuple)):
            raise TypeError("connectors must be a list or tuple")
        expression_code = cls._expression_code(len(conditions), connectors)
        return target_state | (expression_code << 3)

    @staticmethod
    def _unsigned_word(raw):
        if isinstance(raw, bytes):
            return int.from_bytes(raw, "big", signed=False)
        return int(raw) & 0xFFFFFFFF

    def _read_word(self, address):
        return self._unsigned_word(self.bus.read(self.name, address))

    def _write_words(self, address_data_pairs, hold=False):
        if not address_data_pairs:
            return None
        for address, data in address_data_pairs[:-1]:
            self.bus.write(self.name, address, int(data) & 0xFFFFFFFF, True)
        address, data = address_data_pairs[-1]
        return self.bus.write(
            self.name, address, int(data) & 0xFFFFFFFF, bool(hold)
        )

    @classmethod
    def _path_linear_index(cls, state, path):
        return cls._checked_state(state) * cls.PATH_COUNT + cls._checked_path(path)

    @classmethod
    def _condition_address(cls, state, path, condition):
        condition = cls._checked_integer(
            "condition", condition, 0, cls.CONDITION_COUNT - 1
        )
        return (cls.CONDITION_BASE_ADDRESS +
                cls._path_linear_index(state, path) * cls.CONDITION_COUNT +
                condition)

    def _read_metadata(self, state, path):
        bit_offset = self._path_linear_index(state, path) * 7
        address = self.METADATA_BASE_ADDRESS + bit_offset // 32
        shift = bit_offset % 32
        value = self._read_word(address) >> shift
        if shift > 25:
            value |= self._read_word(address + 1) << (32 - shift)
        return value & 0x7F

    def _metadata_writes(self, state, path, metadata):
        bit_offset = self._path_linear_index(state, path) * 7
        address = self.METADATA_BASE_ADDRESS + bit_offset // 32
        shift = bit_offset % 32
        metadata = int(metadata) & 0x7F

        low_count = min(7, 32 - shift)
        low_mask = ((1 << low_count) - 1) << shift
        low_word = self._read_word(address)
        writes = [(
            address,
            (low_word & ~low_mask) |
            ((metadata & ((1 << low_count) - 1)) << shift),
        )]
        if low_count < 7:
            high_count = 7 - low_count
            high_mask = (1 << high_count) - 1
            high_word = self._read_word(address + 1)
            writes.append((
                address + 1,
                (high_word & ~high_mask) | (metadata >> low_count),
            ))
        return writes

    @classmethod
    def _encode_output_control(cls, boolean_outputs, passthrough=None,
                               input_select=None, input_routes=None):
        if not isinstance(boolean_outputs, (list, tuple)) or \
                len(boolean_outputs) != cls.BOOLEAN_CHANNEL_COUNT:
            raise ValueError("boolean_outputs must contain four values")

        if input_routes is not None:
            if passthrough is not None or input_select is not None:
                raise ValueError(
                    "input_routes cannot be combined with passthrough or input_select"
                )
            if not isinstance(input_routes, (list, tuple)) or len(input_routes) != 4:
                raise ValueError("input_routes must contain four values")
            passthrough = [route is not None for route in input_routes]
            input_select = [
                0 if route is None else cls._checked_channel(
                    route, "input_routes[{}]".format(index)
                )
                for index, route in enumerate(input_routes)
            ]
        else:
            if passthrough is None:
                passthrough = (False,) * 4
            if input_select is None:
                input_select = (0,) * 4
            if not isinstance(passthrough, (list, tuple)) or len(passthrough) != 4:
                raise ValueError("passthrough must contain four values")
            if not isinstance(input_select, (list, tuple)) or len(input_select) != 4:
                raise ValueError("input_select must contain four values")
            input_select = [
                cls._checked_channel(
                    channel, "input_select[{}]".format(index)
                )
                for index, channel in enumerate(input_select)
            ]

        control_word = 0
        for index, value in enumerate(boolean_outputs):
            if value not in (0, 1, False, True):
                raise ValueError("boolean_outputs must contain only booleans")
            control_word |= int(bool(value)) << index
        for index, value in enumerate(passthrough):
            if value not in (0, 1, False, True):
                raise ValueError("passthrough must contain only booleans")
            control_word |= int(bool(value)) << (4 + index)
            control_word |= input_select[index] << (8 + index * 2)
        return control_word

    def set_default_state(self, state, restart=False):
        """Set the state selected by a core reset without clearing RAM."""
        state = self._checked_state(state)
        result = self.bus.write(self.name, 0, state)
        if restart:
            self.restart()
        return result

    def restart(self):
        """Return to the configured default state while preserving the graph."""
        self.bus.post_string(":BUS_.%s.CTRL.RSTC!" % self.name)
        return self.bus.post_string(":BUS_.%s.CTRL.SETC!" % self.name)

    def read_current_state(self):
        """Return the state the machine is executing right now (0 .. 7).

        Readback word 0 carries the live state number in its low three bits and
        nothing else, so the value is masked instead of being taken raw.
        """
        return self.readbackv(0) & (self.STATE_COUNT - 1)

    def set_state_outputs(self, state, physical_outputs, boolean_outputs,
                          passthrough=None, input_select=None,
                          input_routes=None):
        """Atomically update all outputs and physical-input routing for a state.

        ``input_routes`` is a four-item convenience form: each item is either
        ``None`` for its fixed physical output value, or input channel 0..3.
        The equivalent explicit form uses four ``passthrough`` flags and four
        ``input_select`` channel numbers.
        """
        state = self._checked_state(state)
        if not isinstance(physical_outputs, (list, tuple)) or len(physical_outputs) != 4:
            raise ValueError("physical_outputs must contain four values")
        physical = [
            self._checked_integer(
                "physical_outputs[{}]".format(index), value,
                -(2 ** 15), 2 ** 15 - 1,
            ) & 0xFFFF
            for index, value in enumerate(physical_outputs)
        ]
        control_word = self._encode_output_control(
            boolean_outputs, passthrough, input_select, input_routes
        )

        base = self.OUTPUT_BASE_ADDRESS + state * 3
        return self._write_words([
            (base, physical[0] | (physical[1] << 16)),
            (base + 1, physical[2] | (physical[3] << 16)),
            (base + 2, control_word),
        ])

    def get_state_outputs(self, state):
        state = self._checked_state(state)
        base = self.OUTPUT_BASE_ADDRESS + state * 3
        word_01 = self._read_word(base)
        word_23 = self._read_word(base + 1)
        control_word = self._read_word(base + 2)
        physical = []
        for value in (
                word_01 & 0xFFFF, (word_01 >> 16) & 0xFFFF,
                word_23 & 0xFFFF, (word_23 >> 16) & 0xFFFF):
            physical.append(value - 0x10000 if value & 0x8000 else value)
        passthrough = [bool((control_word >> (4 + index)) & 1)
                       for index in range(4)]
        input_select = [(control_word >> (8 + index * 2)) & 0x3
                        for index in range(4)]
        return {
            "physical_outputs": physical,
            "boolean_outputs": [
                bool((control_word >> index) & 1) for index in range(4)
            ],
            "passthrough": passthrough,
            "input_select": input_select,
            "input_routes": [
                input_select[index] if passthrough[index] else None
                for index in range(4)
            ],
        }

    def set_transition(self, state, path, target_state, conditions, connectors=()):
        """Atomically set one prioritized transition path."""
        state = self._checked_state(state)
        path = self._checked_path(path)
        metadata = self._metadata_value(target_state, conditions, connectors)
        encoded = [self._encode_condition(condition) for condition in conditions]
        encoded.extend([0] * (self.CONDITION_COUNT - len(encoded)))

        writes = [
            (self._condition_address(state, path, index), descriptor)
            for index, descriptor in enumerate(encoded)
        ]
        writes.extend(self._metadata_writes(state, path, metadata))
        return self._write_words(writes)

    def clear_transition(self, state, path):
        """Disable one path and clear its condition descriptors."""
        state = self._checked_state(state)
        path = self._checked_path(path)
        writes = [
            (self._condition_address(state, path, index), 0)
            for index in range(self.CONDITION_COUNT)
        ]
        writes.extend(self._metadata_writes(state, path, 0))
        return self._write_words(writes)

    def get_transition(self, state, path):
        state = self._checked_state(state)
        path = self._checked_path(path)
        metadata = self._read_metadata(state, path)
        expression_code = (metadata >> 3) & 0xF
        condition_count, connectors = self._decode_expression(expression_code)
        if condition_count == 0:
            return None
        conditions = [
            self._decode_condition(
                self._read_word(self._condition_address(state, path, index))
            )
            for index in range(condition_count)
        ]
        return {
            "target_state": metadata & 0x7,
            "conditions": conditions,
            "connectors": connectors,
        }

    @classmethod
    def _build_image(cls, states, default_state=0):
        default_state = cls._checked_state(default_state)
        if isinstance(states, dict):
            state_items = states.items()
        elif isinstance(states, (list, tuple)):
            if len(states) > cls.STATE_COUNT:
                raise ValueError("at most eight state configurations are allowed")
            state_items = enumerate(states)
        else:
            raise TypeError("states must be a mapping or sequence")

        words = [0] * cls.WORD_COUNT
        words[0] = default_state
        metadata_stream = 0

        for raw_state, state_config in state_items:
            state = cls._checked_state(raw_state)
            if state_config is None:
                continue
            if not isinstance(state_config, dict):
                raise TypeError("each state configuration must be a dictionary")

            physical_values = state_config.get(
                "physical_outputs", state_config.get("physical", (0, 0, 0, 0))
            )
            boolean_values = state_config.get(
                "boolean_outputs", state_config.get("boolean", (False,) * 4)
            )
            if not isinstance(physical_values, (list, tuple)) or len(physical_values) != 4:
                raise ValueError("physical_outputs must contain four values")
            physical = [
                cls._checked_integer(
                    "physical_outputs[{}]".format(index), value,
                    -(2 ** 15), 2 ** 15 - 1,
                ) & 0xFFFF
                for index, value in enumerate(physical_values)
            ]
            control_word = cls._encode_output_control(
                boolean_values,
                state_config.get("passthrough"),
                state_config.get("input_select"),
                state_config.get("input_routes"),
            )

            output_base = cls.OUTPUT_BASE_ADDRESS + state * 3
            words[output_base] = physical[0] | (physical[1] << 16)
            words[output_base + 1] = physical[2] | (physical[3] << 16)
            words[output_base + 2] = control_word

            transitions = state_config.get("transitions", ())
            if not isinstance(transitions, (list, tuple)) or len(transitions) > cls.PATH_COUNT:
                raise ValueError("transitions must contain at most four paths")
            for path, transition in enumerate(transitions):
                if transition is None:
                    continue
                if not isinstance(transition, dict):
                    raise TypeError("each transition must be a dictionary")
                conditions = transition.get("conditions")
                connectors = transition.get(
                    "connectors", transition.get("operators", ())
                )
                metadata = cls._metadata_value(
                    transition.get("target_state", transition.get("target")),
                    conditions,
                    connectors,
                )
                linear_path = state * cls.PATH_COUNT + path
                metadata_stream |= metadata << (linear_path * 7)
                for index, condition in enumerate(conditions):
                    address = (cls.CONDITION_BASE_ADDRESS +
                               linear_path * cls.CONDITION_COUNT + index)
                    words[address] = cls._encode_condition(condition)

        for index in range(7):
            words[cls.METADATA_BASE_ADDRESS + index] = (
                metadata_stream >> (index * 32)
            ) & 0xFFFFFFFF
        return words

    def configure(self, states, default_state=0, restart=True):
        """Atomically replace the complete state graph.

        ``states`` is either a mapping keyed by state number or a sequence.
        Each state dictionary accepts ``physical_outputs``, ``boolean_outputs``,
        optional ``input_routes`` (or ``passthrough`` plus ``input_select``),
        and up to four ``transitions``.  A transition contains ``target_state``,
        ``conditions`` and ``connectors``.
        """
        words = self._build_image(states, default_state)
        result = self._write_words(list(enumerate(words)))
        if restart:
            self.restart()
        return result

    def read_configuration(self):
        """Read a graph suitable for reloading with ``configure(**graph)``.

        Keep the explicit routing fields, including selectors for disabled
        routes, so all defined output-control bits survive a round trip.
        """
        states = []
        for state in range(self.STATE_COUNT):
            state_config = self.get_state_outputs(state)
            del state_config["input_routes"]
            state_config["transitions"] = [
                self.get_transition(state, path)
                for path in range(self.PATH_COUNT)
            ]
            states.append(state_config)
        return {
            "default_state": self._read_word(0) & 0x7,
            "states": states,
        }
