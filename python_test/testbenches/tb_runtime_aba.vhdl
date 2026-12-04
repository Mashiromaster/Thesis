-- Fixed hardware: two filters, one PID, one router and one parameter RAM.
-- A -> B -> A is performed only by parameter writes; no re-elaboration.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use ieee.std_logic_textio.all;
use std.textio.all;
use std.env.all;
use work.mypak.all;

entity tb_runtime_aba is
  generic(INPUT_FILE : string := "stimulus.txt";
          PARAM_FILE : string := "parameters.txt";
          OUTPUT_FILE : string := "rtl.csv");
end entity;

architecture test of tb_runtime_aba is
  signal clk, rst, wen, wval, rval : std_logic := '0';
  signal source, fir_out, iir_out, pid_out : std_logic_vector(15 downto 0);
  signal wdata, rdata : std_logic_vector(31 downto 0);
  signal waddr, raddr : std_logic_vector(6 downto 0);
  signal exposed, iir_param : std_logic_vector(1023 downto 0);
  signal fir_param : std_logic_vector(4095 downto 0);
  signal pid_param : std_logic_vector(255 downto 0);
  signal bank_in, bank_out : signal_array(63 downto 0);
  signal ctrl_out : std_logic_vector(63 downto 0);
begin
  bank_in(0) <= source;
  bank_in(1) <= fir_out;
  bank_in(2) <= iir_out;
  bank_in(3) <= pid_out;
  other_sources: for i in 4 to 63 generate
    bank_in(i) <= (others => '0');
  end generate;
  ram: entity work.parameter_ram_1024
    port map(clk => clk, rst => rst, wdata_in => wdata, waddr_in => waddr,
      wmask_in => x"FFFFFFFF", wen_in => wen, wval_in => wval,
      raddr_in => raddr, ren_in => '1', rdata_out => rdata,
      rval_out => rval, ram_data_out => exposed);
  router: entity work.signal_router generic map(io_buf => buf_none)
    port map(clk => clk, rst => rst, core_param_in => exposed,
      sig_in => bank_in, sig_out => bank_out,
      ctrl_in => x"0000000000000004", ctrl_out => ctrl_out);
  fir: entity work.fir_filter generic map(io_buf => buf_none)
    port map(clk => clk, rst => rst, core_param_in => fir_param,
      sig_in => bank_out(0), sig_out => fir_out);
  iir: entity work.iir_filter generic map(io_buf => buf_none)
    port map(clk => clk, rst => rst, core_param_in => iir_param,
      sig_in => bank_out(1), sig_out => iir_out);
  pid: entity work.pid_controller generic map(io_buf => buf_none)
    port map(clk => clk, rst => rst, core_param_in => pid_param,
      error_in => bank_out(2), auto_reset_in => '0', feedback_out => pid_out);
  stimulus: process
    file inputs : text open read_mode is INPUT_FILE;
    file parameters : text open read_mode is PARAM_FILE;
    file outputs : text open write_mode is OUTPUT_FILE;
    variable l, o : line;
    variable n : natural := 0;
    variable v_rst, v_wen, v_wval : std_logic_vector(0 downto 0);
    variable v_source : std_logic_vector(15 downto 0);
    variable v_data : std_logic_vector(31 downto 0);
    variable v_address, v_read : std_logic_vector(6 downto 0);
    variable fp : std_logic_vector(4095 downto 0);
    variable ip : std_logic_vector(1023 downto 0);
    variable pp : std_logic_vector(255 downto 0);
  begin
    readline(parameters, l); hread(l, fp); hread(l, ip); hread(l, pp);
    fir_param <= fp; iir_param <= ip; pid_param <= pp;
    while not endfile(inputs) loop
      readline(inputs, l);
      hread(l, v_rst); hread(l, v_source); hread(l, v_data);
      hread(l, v_address); hread(l, v_wen); hread(l, v_wval); hread(l, v_read);
      rst <= v_rst(0); source <= v_source; wdata <= v_data;
      waddr <= v_address; wen <= v_wen(0); wval <= v_wval(0); raddr <= v_read;
      wait for 2 ns; clk <= '1';
      wait for 1 ns;
      write(o, n);
      write(o, string'(",")); hwrite(o, fir_out);
      write(o, string'(",")); hwrite(o, iir_out);
      write(o, string'(",")); hwrite(o, pid_out);
      write(o, string'(",")); hwrite(o, bank_out(2));
      write(o, string'(",")); hwrite(o, bank_out(3));
      write(o, string'(",")); hwrite(o, exposed(31 downto 0));
      write(o, string'(",")); hwrite(o, exposed(543 downto 512));
      write(o, string'(",")); hwrite(o, rdata);
      write(o, string'(",")); hwrite(o, std_logic_vector'(0 => rval));
      write(o, string'(",")); hwrite(o, std_logic_vector'(0 => ctrl_out(0)));
      writeline(outputs, o);
      wait for 1 ns; clk <= '0'; n := n + 1;
    end loop;
    stop;
    wait;
  end process;
end architecture;
