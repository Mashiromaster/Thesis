-- ============================================================
-- dds_sine.vhd  —  DDS (Direct Digital Synthesis) 正弦波发生器
-- ============================================================
-- 架构:
--   Phase Accumulator (32-bit) + phase_offset → 取高8位 → 256-entry LUT → 16-bit sine
--   频率分辨率: f_clk / 2^32
--   频率输出:   f_out = (freq_word * f_clk) / 2^32
-- ============================================================

library IEEE;
use IEEE.STD_LOGIC_1164.ALL;
use IEEE.NUMERIC_STD.ALL;
use IEEE.MATH_REAL.ALL;

entity dds_sine is
    generic (
        PHASE_WIDTH  : integer := 32;
        LUT_DEPTH    : integer := 256;
        OUTPUT_WIDTH : integer := 16
    );
    port (
        clk          : in  std_logic;
        rst_n        : in  std_logic;
        freq_word    : in  std_logic_vector(PHASE_WIDTH-1 downto 0);
        phase_offset : in  std_logic_vector(PHASE_WIDTH-1 downto 0) := (others => '0');
        sine_out     : out std_logic_vector(OUTPUT_WIDTH-1 downto 0);
        dout_valid   : out std_logic
    );
end entity dds_sine;

architecture rtl of dds_sine is

    signal phase_acc : unsigned(PHASE_WIDTH-1 downto 0) := (others => '0');
    constant LUT_ADDR_WIDTH : integer := 8;
    signal lookup_phase : unsigned(PHASE_WIDTH-1 downto 0);
    signal lut_addr : unsigned(LUT_ADDR_WIDTH-1 downto 0);

    type sine_lut_t is array (0 to LUT_DEPTH-1) of
        signed(OUTPUT_WIDTH-1 downto 0);

    function init_sine_lut return sine_lut_t is
        variable lut : sine_lut_t;
        variable angle : real;
        variable sin_val : real;
    begin
        for i in 0 to LUT_DEPTH-1 loop
            angle := 2.0 * MATH_PI * real(i) / real(LUT_DEPTH);
            sin_val := sin(angle);
            lut(i) := to_signed(integer(round(sin_val * 32767.0)), OUTPUT_WIDTH);
        end loop;
        return lut;
    end function;

    constant SINE_LUT : sine_lut_t := init_sine_lut;
    signal sine_reg : signed(OUTPUT_WIDTH-1 downto 0) := (others => '0');
    signal valid_d1 : std_logic := '0';
    signal valid_d2 : std_logic := '0';

begin

    assert LUT_DEPTH = 2**LUT_ADDR_WIDTH and OUTPUT_WIDTH = 16 and PHASE_WIDTH >= LUT_ADDR_WIDTH
        report "This core requires a 256-entry, 16-bit LUT and at least eight phase bits"
        severity failure;

    p_phase_acc : process(clk)
    begin
        if rising_edge(clk) then
            if rst_n = '0' then
                phase_acc <= (others => '0');
            else
                phase_acc <= phase_acc + unsigned(freq_word);
            end if;
        end if;
    end process;

    -- Apply the offset to the current address only. Preserve the accumulated phase.
    lookup_phase <= phase_acc + unsigned(phase_offset);
    lut_addr <= lookup_phase(PHASE_WIDTH-1 downto PHASE_WIDTH - LUT_ADDR_WIDTH);

    p_lut_out : process(clk)
    begin
        if rising_edge(clk) then
            if rst_n = '0' then
                sine_reg <= (others => '0');
            else
                sine_reg <= SINE_LUT(to_integer(lut_addr));
            end if;
        end if;
    end process;

    p_valid : process(clk)
    begin
        if rising_edge(clk) then
            if rst_n = '0' then
                valid_d1 <= '0';
                valid_d2 <= '0';
            else
                valid_d1 <= '1';
                valid_d2 <= valid_d1;
            end if;
        end if;
    end process;

    sine_out   <= std_logic_vector(sine_reg);
    dout_valid <= valid_d2;

end architecture rtl;
