# Generic state machine

`general_state_machine` implements eight run-time configurable states. Each
state drives four signed 16-bit physical outputs and four boolean outputs. Each
physical output can independently use its fixed state value or directly route
one of the four inputs. Every state has four prioritized transition paths. A
path combines one to three conditions strictly from left to right with AND,
OR, or XOR. Every condition may be negated.

Input comparisons are signed. Paths are checked from path 0 to path 3 and the
first true path wins. A transition to the current state does not reset the
state-entry timer. Condition results and their path metadata are captured at
the midpoint of the transition logic. The registered snapshot is decoded on
the following clock, adding one clock of state-switch latency. A state tag
rejects the stale snapshot captured while a transition is being applied. The
state-entry timer is cleared on the clock that applies the new state.

## Register map

All 128 available 32-bit parameter words are used:

| Address | Contents |
| --- | --- |
| 0 | Reset/default state in bits 2:0 |
| 1–24 | Three words per state: physical 1/0, physical 3/2, then output control |
| 25–31 | 32 packed seven-bit path records |
| 32–127 | Three condition descriptors for each of 32 paths |

Each state's third output word stores boolean values in bits 3:0, four
direct-input enables in bits 7:4, and four two-bit input selectors in bits
15:8. The fixed physical value remains stored even while direct routing is
enabled, so switching back does not require rewriting it.

A path record stores the target in bits 2:0 and a four-bit expression code in
bits 6:3. Code 0 disables the path; code 1 selects one condition; codes 2–4
select AND/OR/XOR for two conditions; codes 5–13 encode the ordered pair of
operators for three conditions.

Every condition is one self-contained 32-bit descriptor. Bit 31 negates it and
bits 30:29 select constant comparison, channel comparison, delay, or always.
Comparison descriptors store the relation and channel selectors in their
upper payload bits. Delay descriptors store a 16-bit `levels - 1` value and a
five-bit quantum selector. The only supported quanta are 2^8, 2^16, and 2^24
clocks. The host rounds requested delays upward and automatically chooses the
finest of these three quanta that fits unless one is explicitly selected. A
40-bit saturating state timer covers the full 2^16 × 2^24-clock range.

The Python entry point is `ModuleGeneralStateMachine` in
`python control/module_general_state_machine.py`.
Use its condition constructors with `configure()` for an atomic full-graph
upload, or use `set_state_outputs()` and `set_transition()` for atomic local
updates. `restart()` returns the machine to its configured default state without
clearing parameter RAM.

For this module the 4096-bit parameter RAM's output register is retained as a
physical boundary between the bus-side parameter storage and the state
machine's wide selection network. It registers every configuration bit consumed
by the core and adds one clock of configuration propagation; synthesis may
prune unused and reserved bits. This gives placement freedom to keep the core
away from the router's congested region. The core also retains local input and
output registers, adding 132 flip-flops and one clock in each signal direction
so its timing paths terminate within the module instead of at the shared
router. Only the current state's twelve condition slots are selected for
parallel evaluation. The transition pipeline is placed between the condition
evaluators and the path-expression/priority logic; it captures twelve condition
bits, four seven-bit path records, and a three-bit state tag. This cuts the
configuration-selection and comparator cone away from the final expression and
state-selection cone while preserving one clock of state-switch latency. The
condition and expression networks use concurrent data-flow assignments and
static `generate` arrays; sequential statements are confined to the input,
output, pipeline, state, and elapsed-time registers.
Delay scaling uses explicitly enumerated fixed bit slices and masks for the
three exponents 8, 16, and 24; it does not use `shift_left`, `shift_right`, or
`resize`.

## Host API example

```python
from module_general_state_machine import ModuleGeneralStateMachine

fsm = ModuleGeneralStateMachine(bus_inst, "GFSM")

signal_high = fsm.input_value_condition(0, ">", 12000)
input_order = fsm.input_channel_condition(1, "<", 2, negate=True)
settled = fsm.delay_condition(seconds=0.001)

fsm.configure(
    default_state=0,
    states={
        0: {
            "physical_outputs": [0, 1000, -1000, 0],
            "boolean_outputs": [False, True, False, False],
            # output 1 follows input 3; the other outputs use fixed values
            "input_routes": [None, 3, None, None],
            "transitions": [{
                "target_state": 1,
                "conditions": [signal_high, input_order, settled],
                # Evaluated as: (signal_high AND input_order) XOR settled.
                "connectors": ["and", "xor"],
            }],
        },
        1: {
            "physical_outputs": [100, 200, 300, 400],
            "boolean_outputs": [True, False, False, False],
        },
    },
)
```
