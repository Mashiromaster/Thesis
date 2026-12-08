-- ///////////////Documentation////////////////////
-- This design handles all communication between
-- modules and the main control unit.

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mypak.all;

use work.bus_protocol.all;

entity bus_handler is
    port(
        clk             :   in  std_logic;
        rst             :   in  std_logic;
        bus_en_in       :   in  std_logic;
        dbus_in         :   in  std_logic_vector(dbus_w - 1 downto 0);
        abus_in         :   in  std_logic_vector(abus_w - 1 downto 0);
        cbus_in         :   in  std_logic_vector(cbus_w - 1 downto 0);
        rsp_data_out    :   out std_logic_vector(rdbus_w - 1 downto 0);
        rsp_stat_out    :   out std_logic_vector(rsbus_w - 1 downto 0);
        wdata_out       :   out std_logic_vector(dbus_w - 1 downto 0);
        waddr_out       :   out std_logic_vector(abus_w - 1 downto 0);
        wmask_out       :   out std_logic_vector(dbus_w - 1 downto 0);
        wval_out        :   out std_logic;
        wen_out         :   out std_logic;
        rdata_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        raddr_out       :   out std_logic_vector(abus_w - 1 downto 0);
        rval_in         :   in  std_logic;
        ren_out         :   out std_logic;
        rbdata_in       :   in  std_logic_vector(dbus_w - 1 downto 0);
        rbval_in        :   in  std_logic;
        rbren_out       :   out std_logic;
        ram_rst_out     :   out std_logic;
        core_rst_out    :   out std_logic
    );
end entity bus_handler;

architecture behaviorial of bus_handler is
    type state_type is (s_idle, s_handle_command, s_handle_write, s_handle_read, s_wait_response, s_error);
    signal state            :   state_type := s_idle;

    signal cmd_head_buf     :   std_logic_vector(cbus_w - 1 downto cbus_w - 2);
    signal cmd_body_buf     :   std_logic_vector(cbus_w - 3 downto 0);
    signal addr_buf         :   std_logic_vector(abus_w - 1 downto 0);
    signal data_buf         :   std_logic_vector(dbus_w - 1 downto 0);

    signal wval_reg         :   std_logic := '0';
    signal wen              :   std_logic;
    signal core_rst_command :   std_logic;
    signal core_rst_cached  :   std_logic;
    signal read_enable : std_logic := '0';
    signal selected_data : std_logic_vector(dbus_w - 1 downto 0);
    signal selected_valid : std_logic;

begin
    -- The readback memory is a peer of parameter_ram inside the module: it
    -- shares the read address and has its own read enable. Only the memory
    -- selection belongs in the handler.
    rbren_out <= read_enable when cmd_body_buf = READBACK else '0';
    ren_out <= read_enable when cmd_body_buf /= READBACK else '0';
    selected_data(dbus_w - 1 downto 0) <= rbdata_in(dbus_w - 1 downto 0) when cmd_body_buf = READBACK else rdata_in(dbus_w - 1 downto 0);
    selected_valid <= rbval_in when cmd_body_buf = READBACK else rval_in;

    -- FSM
    process(clk, rst)
    begin  
        if rising_edge(clk) then
            if rst = '1' then
                state <= s_idle;
            else
                case state is
                    when s_idle =>
                        if bus_en_in = '1' and (or cbus_in) = '1' then
                            case cbus_in(cbus_w - 1 downto cbus_w - 2) is
                                when CONTROL_HEAD =>
                                    state <= s_handle_command;
                                when WRITE_HEAD =>
                                    state <= s_handle_write;
                                when READ_HEAD =>
                                    state <= s_handle_read;
                                when others =>
                                    state <= s_error;
                            end case;
                        end if;
                    when s_handle_command =>
                        -- All commands that currently exist only take one cycle to complete
                        state <= s_idle;
                    when s_handle_write =>
                        -- All writes that currently exist only take one cycle to complete
                        state <= s_idle;
                    when s_handle_read =>
                        -- Immediately pass the reading request and wait for the response
                        state <= s_wait_response;
                    when s_wait_response =>
                        if selected_valid = '1' then
                            state <= s_idle;
                        end if;
                    when s_error =>
                        state <= s_idle;
                end case;
            end if;
        end if;
    end process;

    process(clk)
    begin
        if rising_edge(clk) then
            if state = s_idle then
                cmd_head_buf <= cbus_in(cbus_w - 1 downto cbus_w - 2);
                cmd_body_buf <= cbus_in(cbus_w - 3 downto 0);
                addr_buf <= abus_in;
                data_buf <= dbus_in;
            end if;
        end if;
    end process;

    -- handle commands
    process(clk)
    begin
        if rising_edge(clk) and state = s_handle_command then
            if cmd_body_buf = SET_CORE then
                core_rst_command <= '0';
            end if;
            if cmd_body_buf = RST_CORE then
                core_rst_command <= '1';
            end if;
            if cmd_body_buf = SET_RAM then
                ram_rst_out <= '0';
            end if;
            if cmd_body_buf = RST_RAM then
                ram_rst_out <= '1';
            end if;
        end if;
    end process;

    -- Isolate the command decoder from the core reset distribution network.
    process(clk)
    begin
        if rising_edge(clk) then
            core_rst_cached <= core_rst_command;
        end if;
    end process;
    core_rst_out <= core_rst_cached;

    -- handle writes
    process(clk)
    begin
        if rising_edge(clk) then
            case state is
                when s_idle =>
                    wen <= '0';
                when s_handle_write =>
                    wdata_out <= data_buf;
                    waddr_out <= addr_buf;
                    if cmd_body_buf = WRITE_MASK or cmd_body_buf = WRITE_MASK_HOLD then
                        wmask_out <= dbus_in;
                    else
                        wmask_out <= (others => '1');
                    end if;
                    if cmd_body_buf = WRITE_HOLD or cmd_body_buf = WRITE_MASK_HOLD then
                        wval_reg <= '0';
                    else
                        wval_reg <= '1';
                    end if;
                    wen <= '1';
                when others =>
            end case;
        end if;
    end process;
    wen_out <= wen;
    wval_out <= wval_reg and not wen; -- Ensure that wval and wen won't be high at the same time
                                          -- This ensures a correct data flow
    
    -- handle reads
    process(clk)
    begin
        if rising_edge(clk) then
            case state is
                when s_idle =>
                    -- init
                    read_enable <= '0';
                when s_handle_read =>
                    raddr_out <= addr_buf;
                    read_enable <= '1';
                when s_wait_response =>
                    read_enable <= '0';
                when others =>
            end case;
        end if;
    end process;

    -- handle replies
    process(clk)
    begin
        if rising_edge(clk) then
            case state is
                when s_idle =>
                    rsp_stat_out <= (others => '0');
                when s_handle_command =>
                    -- All commands that currently exist only take one cycle to complete
                    rsp_stat_out <= ROGER;
                when s_handle_write =>
                    -- All writes that currently exist only take one cycle to complete
                    rsp_stat_out <= ROGER;
                when s_wait_response =>
                    rsp_data_out <= selected_data(rdbus_w - 1 downto 0);
                    if selected_valid = '1' then
                        rsp_stat_out <= ROGER;
                    end if;
                when s_error =>
                    rsp_stat_out <= work.bus_protocol.ERROR;
                    rsp_data_out <= x"4E4D5343"; -- "NMSC" for no miscellaneous commands
                when others =>
            end case;
        end if;
    end process;
end architecture behaviorial;
