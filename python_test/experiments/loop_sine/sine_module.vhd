-- One independently addressed DDS instance. The top level supplies bus_en_in.
library ieee;
use ieee.std_logic_1164.all;
use work.mypak.all;

entity sine_module is
    port (
        clk, rst, bus_en_in : in std_logic;
        dbus_in : in std_logic_vector(dbus_w-1 downto 0);
        abus_in : in std_logic_vector(abus_w-1 downto 0);
        cbus_in : in std_logic_vector(cbus_w-1 downto 0);
        rsp_data_out : out std_logic_vector(rdbus_w-1 downto 0);
        rsp_stat_out : out std_logic_vector(rsbus_w-1 downto 0);
        sig_out : out std_logic_vector(15 downto 0);
        valid_out : out std_logic
    );
end entity;

architecture rtl of sine_module is
    signal wd, mask, rd, live_data : std_logic_vector(dbus_w-1 downto 0);
    signal wa, ra : std_logic_vector(abus_w-1 downto 0);
    signal we, commit, re, rv, live_en, live_valid, ram_rst, core_rst : std_logic;
    signal params : std_logic_vector(63 downto 0);
begin
    interface_unit : entity work.bus_handler
        port map (
            clk => clk, rst => rst, bus_en_in => bus_en_in,
            dbus_in => dbus_in, abus_in => abus_in, cbus_in => cbus_in,
            rsp_data_out => rsp_data_out, rsp_stat_out => rsp_stat_out,
            wdata_out => wd, waddr_out => wa, wmask_out => mask,
            wval_out => commit, wen_out => we, raddr_out => ra,
            ren_out => re, rval_in => rv, rdata_in => rd,
            rbren_out => live_en, rbval_in => live_valid, rbdata_in => live_data,
            ram_rst_out => ram_rst, core_rst_out => core_rst
        );

    settings : entity work.parameter_ram_64
        port map (
            clk => clk, rst => rst or ram_rst,
            wdata_in => wd, waddr_in => wa, wmask_in => mask,
            wval_in => commit, wen_in => we,
            raddr_in => ra, ren_in => re, rval_out => rv, rdata_out => rd,
            ram_data_out => params
        );

    core : entity work.dds_sine
        port map (
            clk => clk, rst_n => not (rst or core_rst),
            freq_word => params(31 downto 0), phase_offset => params(63 downto 32),
            sine_out => sig_out, dout_valid => valid_out
        );

    monitor : entity work.readback_ram
        generic map (ram_size => 17)
        port map (
            clk => clk, rst => rst, ram_data_in => valid_out & sig_out,
            raddr_in => ra, ren_in => live_en, rval_out => live_valid,
            rdata_out => live_data
        );
end architecture;
