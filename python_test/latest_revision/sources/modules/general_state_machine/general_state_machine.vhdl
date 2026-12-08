-- Generic, run-time configurable eight-state finite state machine.
--
-- Readback word 0 (READ.BACK, address 0): bits 2 downto 0 carry the state the
-- machine is executing right now; the rest of the word is reserved and reads 0.
--
-- Parameter RAM layout (32-bit words):
--   0       : reset state in bits 2 downto 0
--   1..24   : three output words per state
--              word 0: physical output 1 & physical output 0
--              word 1: physical output 3 & physical output 2
--              word 2: boolean outputs in bits 3 downto 0,
--                      direct-input enables in bits 7 downto 4, and
--                      four 2-bit input selectors in bits 15 downto 8
--   25..31  : packed 7-bit path metadata records
--   32..127 : three 32-bit condition descriptors per path
--
-- Delay quantization has exactly three selectable units: 2^8, 2^16, and
-- 2^24 clocks. Combinational logic is expressed as concurrent data flow and
-- static generate arrays. Only clocked storage uses sequential processes.

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mypak.all;

entity general_state_machine_condition is
    port(
        descriptor    : in  std_logic_vector(31 downto 0);
        inputs        : in  signal_array(3 downto 0);
        elapsed       : in  unsigned(39 downto 0);
        condition_out : out std_logic
    );
end entity general_state_machine_condition;

architecture dataflow of general_state_machine_condition is
    signal lhs_input : std_logic_vector(15 downto 0) := (others => '0');
    signal rhs_input : std_logic_vector(15 downto 0) := (others => '0');

    signal value_greater : std_logic := '0';
    signal value_equal   : std_logic := '0';
    signal value_less    : std_logic := '0';
    signal value_result  : std_logic := '0';

    signal channel_greater : std_logic := '0';
    signal channel_equal   : std_logic := '0';
    signal channel_less    : std_logic := '0';
    signal channel_result  : std_logic := '0';

    signal delay_shift_source : std_logic_vector(63 downto 0) := (others => '0');
    signal delay_base     : std_logic_vector(39 downto 0) := (others => '0');
    signal delay_mask     : std_logic_vector(39 downto 0) := (others => '0');
    signal delay_deadline : unsigned(39 downto 0) := (others => '0');
    signal delay_valid    : std_logic := '0';
    signal delay_result   : std_logic := '0';

    signal raw_result : std_logic := '0';
begin
    with descriptor(26 downto 25) select
        lhs_input <= inputs(0) when "00",
                     inputs(1) when "01",
                     inputs(2) when "10",
                     inputs(3) when others;

    with descriptor(24 downto 23) select
        rhs_input <= inputs(0) when "00",
                     inputs(1) when "01",
                     inputs(2) when "10",
                     inputs(3) when others;

    value_greater <= '1' when signed(lhs_input) >
                              signed(descriptor(15 downto 0)) else '0';
    value_equal <= '1' when lhs_input = descriptor(15 downto 0) else '0';
    value_less <= '1' when signed(lhs_input) <
                           signed(descriptor(15 downto 0)) else '0';

    with descriptor(28 downto 27) select
        value_result <= value_greater when "00",
                        value_equal   when "01",
                        value_less    when "10",
                        '0'           when others;

    channel_greater <= '1' when signed(lhs_input) > signed(rhs_input) else '0';
    channel_equal <= '1' when lhs_input = rhs_input else '0';
    channel_less <= '1' when signed(lhs_input) < signed(rhs_input) else '0';

    with descriptor(28 downto 27) select
        channel_result <= channel_greater when "00",
                          channel_equal   when "01",
                          channel_less    when "10",
                          '0'             when others;

    -- Explicit bit placement for (levels - 1) * 2^exponent.
    -- The 24 leading and trailing zero bits make every supported 40-bit
    -- placement a fixed slice of the same 64-bit wire.
    delay_shift_source <= x"000000" & descriptor(15 downto 0) & x"000000";

    with descriptor(28 downto 24) select
        delay_base <= delay_shift_source(55 downto 16) when "01000", -- 2^8
                      delay_shift_source(47 downto 8)  when "10000", -- 2^16
                      delay_shift_source(39 downto 0)  when "11000", -- 2^24
                      (others => '0')                  when others;

    -- Explicit low-bit field for levels * 2^exponent - 1.
    with descriptor(28 downto 24) select
        delay_mask <= x"00000000FF" when "01000",
                      x"000000FFFF" when "10000",
                      x"0000FFFFFF" when "11000",
                      (others => '0') when others;

    with descriptor(28 downto 24) select
        delay_valid <= '1' when "01000" | "10000" | "11000",
                       '0' when others;

    delay_deadline <= unsigned(delay_base or delay_mask);
    delay_result <= '1' when delay_valid = '1' and
                             elapsed >= delay_deadline else '0';

    with descriptor(30 downto 29) select
        raw_result <= value_result   when "00",
                      channel_result when "01",
                      delay_result   when "10",
                      '1'            when others;

    condition_out <= raw_result xor descriptor(31);
end architecture dataflow;


library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mypak.all;

entity general_state_machine is
    generic(
        io_buf : buf_type := buf_for_io
    );
    port(
        core_readback_out : out std_logic_vector(63 downto 0) := (others => '0');
        clk           : in  std_logic;
        rst           : in  std_logic;
        core_param_in : in  std_logic_vector(4095 downto 0);
        sig_in        : in  signal_array(3 downto 0);
        sig_out       : out signal_array(3 downto 0);
        ctrl_out      : out std_logic_vector(3 downto 0)
    );
end entity general_state_machine;

architecture rtl of general_state_machine is
    constant OUTPUT_BASE_BIT          : natural := 1 * dbus_w;
    constant METADATA_BASE_BIT        : natural := 25 * dbus_w;
    constant CONDITION_BASE_BIT       : natural := 32 * dbus_w;
    constant PATH_COUNT_C             : natural := 4;
    constant CONDITION_COUNT_C        : natural := 3;
    constant SELECTED_CONDITION_COUNT : natural :=
        PATH_COUNT_C * CONDITION_COUNT_C;

    subtype state_type is unsigned(2 downto 0);
    subtype timer_type is unsigned(39 downto 0);

    type descriptor_array_type is array(0 to SELECTED_CONDITION_COUNT - 1) of
        std_logic_vector(31 downto 0);
    type metadata_array_type is array(0 to PATH_COUNT_C - 1) of
        std_logic_vector(6 downto 0);
    type selector_array_type is array(0 to 3) of std_logic_vector(1 downto 0);

    signal current_state   : state_type := (others => '0');
    signal evaluated_state : state_type := (others => '0');
    signal evaluated_next_state : state_type := (others => '0');
    signal next_state      : state_type := (others => '0');
    signal state_index   : natural range 0 to 7;
    signal state_elapsed : timer_type := (others => '0');
    signal transition_request        : std_logic := '0';
    signal transition_pipeline_valid : std_logic := '0';

    signal sig_in_buf    : signal_array(3 downto 0) :=
        (others => (others => '0'));
    signal fixed_sig_out : signal_array(3 downto 0) :=
        (others => (others => '0'));
    signal sig_out_buf   : signal_array(3 downto 0) :=
        (others => (others => '0'));
    signal ctrl_out_buf  : std_logic_vector(3 downto 0) := (others => '0');
    signal passthrough_enable : std_logic_vector(3 downto 0) := (others => '0');
    signal input_selector : selector_array_type := (others => (others => '0'));

    signal selected_descriptor : descriptor_array_type :=
        (others => (others => '0'));
    signal path_metadata : metadata_array_type :=
        (others => (others => '0'));
    signal condition_value : std_logic_vector(SELECTED_CONDITION_COUNT - 1 downto 0)
        := (others => '0');
    signal path_metadata_reg : metadata_array_type :=
        (others => (others => '0'));
    signal condition_value_reg :
        std_logic_vector(SELECTED_CONDITION_COUNT - 1 downto 0) :=
        (others => '0');
    signal path_value : std_logic_vector(PATH_COUNT_C - 1 downto 0)
        := (others => '0');
begin
    -- Live readback word 0: the executing state in bits 2:0, reserved above.
    core_readback_out(2 downto 0) <= std_logic_vector(current_state);
    core_readback_out(31 downto 3) <= (others => '0');
    core_readback_out(63 downto 32) <= (others => '0');
    state_index <= to_integer(current_state);

    buffered_inputs : if io_buf = buf_for_io or io_buf = buf_i_only generate
        input_registers : process(clk)
        begin
            if rising_edge(clk) then
                if rst = '1' then
                    sig_in_buf <= (others => (others => '0'));
                else
                    sig_in_buf <= sig_in;
                end if;
            end if;
        end process input_registers;
    end generate buffered_inputs;

    direct_inputs : if io_buf = buf_o_only or io_buf = buf_none generate
        sig_in_buf <= (others => (others => '0')) when rst = '1' else sig_in;
    end generate direct_inputs;

    buffered_outputs : if io_buf = buf_for_io or io_buf = buf_o_only generate
        output_registers : process(clk)
        begin
            if rising_edge(clk) then
                if rst = '1' then
                    sig_out <= (others => (others => '0'));
                    ctrl_out <= (others => '0');
                else
                    sig_out <= sig_out_buf;
                    ctrl_out <= ctrl_out_buf;
                end if;
            end if;
        end process output_registers;
    end generate buffered_outputs;

    direct_outputs : if io_buf = buf_i_only or io_buf = buf_none generate
        sig_out <= (others => (others => '0')) when rst = '1' else sig_out_buf;
        ctrl_out <= (others => '0') when rst = '1' else ctrl_out_buf;
    end generate direct_outputs;

    fixed_sig_out(0) <= core_param_in(
        OUTPUT_BASE_BIT + state_index * 3 * dbus_w + 15 downto
        OUTPUT_BASE_BIT + state_index * 3 * dbus_w
    );
    fixed_sig_out(1) <= core_param_in(
        OUTPUT_BASE_BIT + state_index * 3 * dbus_w + 31 downto
        OUTPUT_BASE_BIT + state_index * 3 * dbus_w + 16
    );
    fixed_sig_out(2) <= core_param_in(
        OUTPUT_BASE_BIT + state_index * 3 * dbus_w + 47 downto
        OUTPUT_BASE_BIT + state_index * 3 * dbus_w + 32
    );
    fixed_sig_out(3) <= core_param_in(
        OUTPUT_BASE_BIT + state_index * 3 * dbus_w + 63 downto
        OUTPUT_BASE_BIT + state_index * 3 * dbus_w + 48
    );
    ctrl_out_buf <= core_param_in(
        OUTPUT_BASE_BIT + state_index * 3 * dbus_w + 67 downto
        OUTPUT_BASE_BIT + state_index * 3 * dbus_w + 64
    );
    passthrough_enable <= core_param_in(
        OUTPUT_BASE_BIT + state_index * 3 * dbus_w + 71 downto
        OUTPUT_BASE_BIT + state_index * 3 * dbus_w + 68
    );

    physical_output_mux_gen : for output_index in 0 to 3 generate
        signal routed_input : std_logic_vector(15 downto 0);
    begin
        input_selector(output_index) <= core_param_in(
            OUTPUT_BASE_BIT + state_index * 3 * dbus_w + 73 + output_index * 2 downto
            OUTPUT_BASE_BIT + state_index * 3 * dbus_w + 72 + output_index * 2
        );

        with input_selector(output_index) select
            routed_input <= sig_in_buf(0) when "00",
                            sig_in_buf(1) when "01",
                            sig_in_buf(2) when "10",
                            sig_in_buf(3) when others;

        sig_out_buf(output_index) <= routed_input
            when passthrough_enable(output_index) = '1'
            else fixed_sig_out(output_index);
    end generate physical_output_mux_gen;

    current_state_path_gen : for path_index in 0 to PATH_COUNT_C - 1 generate
        path_metadata(path_index) <= core_param_in(
            METADATA_BASE_BIT + (state_index * PATH_COUNT_C + path_index) * 7 + 6
            downto
            METADATA_BASE_BIT + (state_index * PATH_COUNT_C + path_index) * 7
        );

        condition_descriptor_gen : for condition_index in 0 to
            CONDITION_COUNT_C - 1 generate
            selected_descriptor(path_index * CONDITION_COUNT_C + condition_index) <=
                core_param_in(
                    CONDITION_BASE_BIT +
                    ((state_index * PATH_COUNT_C + path_index) * CONDITION_COUNT_C +
                     condition_index + 1) * dbus_w - 1
                    downto
                    CONDITION_BASE_BIT +
                    ((state_index * PATH_COUNT_C + path_index) * CONDITION_COUNT_C +
                     condition_index) * dbus_w
                );
        end generate condition_descriptor_gen;
    end generate current_state_path_gen;

    condition_evaluator_gen : for condition_index in 0 to
        SELECTED_CONDITION_COUNT - 1 generate
        condition_evaluator : entity work.general_state_machine_condition(dataflow)
            port map(
                descriptor    => selected_descriptor(condition_index),
                inputs        => sig_in_buf,
                elapsed       => state_elapsed,
                condition_out => condition_value(condition_index)
            );
    end generate condition_evaluator_gen;

    -- Pipeline the transition cone after descriptor selection and condition
    -- evaluation.  Metadata is captured beside the condition results so the
    -- expression and priority stages use a self-consistent state snapshot.
    transition_pipeline : process(clk)
    begin
        if rising_edge(clk) then
            condition_value_reg <= condition_value;
            path_metadata_reg <= path_metadata;
            evaluated_state <= current_state;
        end if;
    end process transition_pipeline;

    path_expression_gen : for path_index in 0 to PATH_COUNT_C - 1 generate
        signal condition_0 : std_logic;
        signal condition_1 : std_logic;
        signal condition_2 : std_logic;
    begin
        condition_0 <= condition_value_reg(path_index * CONDITION_COUNT_C);
        condition_1 <= condition_value_reg(path_index * CONDITION_COUNT_C + 1);
        condition_2 <= condition_value_reg(path_index * CONDITION_COUNT_C + 2);

        with path_metadata_reg(path_index)(6 downto 3) select
            path_value(path_index) <=
                condition_0                                      when "0001",
                condition_0 and condition_1                      when "0010",
                condition_0 or  condition_1                      when "0011",
                condition_0 xor condition_1                      when "0100",
                (condition_0 and condition_1) and condition_2    when "0101",
                (condition_0 and condition_1) or  condition_2    when "0110",
                (condition_0 and condition_1) xor condition_2    when "0111",
                (condition_0 or  condition_1) and condition_2    when "1000",
                (condition_0 or  condition_1) or  condition_2    when "1001",
                (condition_0 or  condition_1) xor condition_2    when "1010",
                (condition_0 xor condition_1) and condition_2    when "1011",
                (condition_0 xor condition_1) or  condition_2    when "1100",
                (condition_0 xor condition_1) xor condition_2    when "1101",
                '0'                                              when others;
    end generate path_expression_gen;

    evaluated_next_state <= unsigned(path_metadata_reg(0)(2 downto 0))
            when path_value(0) = '1'
        else unsigned(path_metadata_reg(1)(2 downto 0))
            when path_value(1) = '1'
        else unsigned(path_metadata_reg(2)(2 downto 0))
            when path_value(2) = '1'
        else unsigned(path_metadata_reg(3)(2 downto 0))
            when path_value(3) = '1'
        else evaluated_state;

    -- The state tag rejects the stale snapshot captured on the same edge that
    -- applies a transition.  This preserves the single-cycle transition
    -- pipeline without allowing the old state to request a second change.
    transition_request <= '1' when transition_pipeline_valid = '1' and
                                    evaluated_state = current_state and
                                    evaluated_next_state /= current_state
        else '0';
    next_state <= evaluated_next_state when transition_request = '1'
        else current_state;

    state_register : process(clk)
    begin
        if rising_edge(clk) then
            if rst = '1' then
                current_state <= unsigned(core_param_in(2 downto 0));
                transition_pipeline_valid <= '0';
                state_elapsed <= (others => '0');
            else
                current_state <= next_state;
                transition_pipeline_valid <= '1';
                if transition_request = '1' then
                    state_elapsed <= (others => '0');
                elsif state_elapsed /= x"FFFFFFFFFF" then
                    state_elapsed <= state_elapsed + 1;
                end if;
            end if;
        end if;
    end process state_register;
end architecture rtl;
