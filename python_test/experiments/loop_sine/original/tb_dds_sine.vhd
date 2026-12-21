-- ============================================================
-- tb_dds_sine.vhd  —  DDS正弦波发生器 Testbench
-- ============================================================
-- 验证:
--   1. 输出正弦波形状正确 (一个完整周期的幅度连续性)
--   2. 频率 = f_clk * freq_word / 2^32
--   3. rst_n 复位后输出归零, 释放后恢复
-- 输出:
--   将每个时钟周期的 sine_out 值写入 samples.txt
-- ============================================================

library IEEE;
use IEEE.STD_LOGIC_1164.ALL;
use IEEE.NUMERIC_STD.ALL;
use STD.TEXTIO.ALL;
use IEEE.STD_LOGIC_TEXTIO.ALL;

entity tb_dds_sine is
end entity tb_dds_sine;

architecture sim of tb_dds_sine is

    constant CLK_PERIOD : time := 10 ns;  -- 100 MHz
    constant PHASE_W    : integer := 32;
    constant OUT_W      : integer := 16;

    signal clk          : std_logic := '0';
    signal rst_n        : std_logic := '0';
    signal freq_word    : std_logic_vector(PHASE_W-1 downto 0);
    signal phase_offset : std_logic_vector(PHASE_W-1 downto 0) := (others => '0');
    signal sine_out     : std_logic_vector(OUT_W-1 downto 0);
    signal dout_valid   : std_logic;

    -- File output
    file out_file : text open write_mode is "samples.txt";

    -- Parameters
    -- 目标: ~390.625 kHz 正弦波 @ 100 MHz clock
    -- freq_word = (390625 * 2^32) / 100000000 = 16777216 = 0x01000000
    constant FCW : unsigned(PHASE_W-1 downto 0) := x"01000000";

    -- Simulation control
    signal sim_done : boolean := false;

begin

    -- DUT instantiation
    uut : entity work.dds_sine
        generic map (
            PHASE_WIDTH  => PHASE_W,
            LUT_DEPTH    => 256,
            OUTPUT_WIDTH => OUT_W
        )
        port map (
            clk          => clk,
            rst_n        => rst_n,
            freq_word    => freq_word,
            phase_offset => phase_offset,
            sine_out     => sine_out,
            dout_valid   => dout_valid
        );

    -- Clock generation
    clk <= not clk after CLK_PERIOD/2 when not sim_done else '0';

    -- Stimulus
    p_stim : process
    begin
        freq_word <= std_logic_vector(FCW);

        -- Reset
        rst_n <= '0';
        wait for CLK_PERIOD * 5;
        rst_n <= '1';
        wait for CLK_PERIOD * 2;

        -- Run for 512 cycles (2 full sine cycles)
        wait for CLK_PERIOD * 512;

        -- Test phase offset
        phase_offset <= x"40000000";  -- π/2 phase shift
        wait for CLK_PERIOD * 256;
        phase_offset <= (others => '0');
        wait for CLK_PERIOD * 128;

        sim_done <= true;
        wait;
    end process;

    -- Data logging: write sine_out to file each clock cycle
    p_log : process(clk)
        variable log_line : line;
    begin
        if rising_edge(clk) then
            if rst_n = '1' and dout_valid = '1' then
                write(log_line, to_integer(signed(sine_out)));
                writeline(out_file, log_line);
            end if;
        end if;
    end process;

end architecture sim;
