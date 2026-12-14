-- Study fixture only. Both DUTs are taken unmodified from the pinned archive.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use ieee.std_logic_textio.all;
use std.textio.all;
use std.env.all;
use work.mypak.all;

entity tb_scalo_study is
    generic (CONNECT_LO : boolean := false);
end entity;

architecture study of tb_scalo_study is
    -- N = 8; fast phase bits are 60:45. Its nominal step is 4096 codes.
    constant LO_PARAMS : std_logic_vector(255 downto 0) :=
        std_logic_vector(shift_left(to_unsigned(8, 256), 64) or
                         shift_left(to_unsigned(4096, 256), 45));
    signal clk, rst, pid_reset : std_logic := '0';
    signal command : std_logic_vector(63 downto 0) := (others => '0');
    signal stimulus_phase, phase_error, sampled_phase, bias, fast_phase :
        std_logic_vector(15 downto 0) := (others => '0');
begin
    direct: if not CONNECT_LO generate
        phase_error <= stimulus_phase;
        fast_phase <= (others => '0');
    end generate;
    digital_lo: if CONNECT_LO generate
        lo : entity work.accumulator generic map(io_buf => buf_none)
            port map(clk => clk, rst => rst, core_param_in => LO_PARAMS, acc_out => open,
                     fast_out => fast_phase, bias_in => bias, error_in => (others => '0'),
                     pause_in => '0', lf_reset_in => '1', auto_reset_in => '0');
        phase_error <= std_logic_vector(unsigned(fast_phase) - unsigned(stimulus_phase));
    end generate;
    dut : entity work.scalo_state_machine generic map(io_buf => buf_none)
        port map(clk => clk, rst => rst, core_param_in => command, phase_in => phase_error,
                 phase_out => bias, pid_reset_out => pid_reset);

    stimulus: process
        file input_file : text open read_mode is "stimulus.txt";
        variable row : line;
        variable reset_code : std_logic_vector(0 downto 0);
        variable command_code : std_logic_vector(63 downto 0);
        variable phase_code : std_logic_vector(15 downto 0);
    begin
        while not endfile(input_file) loop
            readline(input_file, row);
            hread(row, reset_code);
            hread(row, command_code);
            hread(row, phase_code);
            rst <= reset_code(0);
            command <= command_code;
            stimulus_phase <= phase_code;
            wait for 2 ns;
            sampled_phase <= phase_error; -- Value seen by the DUT at this edge.
            clk <= '1';
            wait for 2 ns;
            clk <= '0';
        end loop;
        stop;
        wait;
    end process;
end architecture;
