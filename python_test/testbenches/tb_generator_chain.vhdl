-- Actual project cores connected as a DDS and a scanning-wave generator.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use ieee.std_logic_textio.all;
use std.textio.all;
use std.env.all;
use work.mypak.all;
entity tb_generator_chain is
  generic(INPUT_FILE:string:="stimulus.txt"; OUTPUT_FILE:string:="rtl.csv";
          BUFFER_MODE:buf_type:=buf_none);
end entity;
architecture test of tb_generator_chain is
  signal clk,rst,pause_in : std_logic:='0';
  signal param:std_logic_vector(511 downto 0):=(others=>'0');
  signal phase,fast_phase,sine,cosine,saw:std_logic_vector(15 downto 0);
begin
  acc:entity work.accumulator generic map(io_buf=>buf_none)
    port map(clk=>clk,rst=>rst,core_param_in=>param(255 downto 0),
      error_in=>x"0000",bias_in=>x"0000",pause_in=>pause_in,
      lf_reset_in=>'0',auto_reset_in=>'0',acc_out=>phase,fast_out=>fast_phase);
  trig:entity work.trigonometric generic map(io_buf=>buf_none)
    port map(clk=>clk,rst=>rst,phase_in=>phase,sin_out=>sine,cos_out=>cosine);
  scan:entity work.scaler generic map(io_buf=>buf_none)
    port map(clk=>clk,rst=>rst,core_param_in=>param(511 downto 256),sig_in=>fast_phase,sig_out=>saw);
  stimulus:process
    file inputs:text open read_mode is INPUT_FILE;
    file outputs:text open write_mode is OUTPUT_FILE;
    variable l,o:line;
    variable bitval:std_logic_vector(0 downto 0);
    variable parameters:std_logic_vector(511 downto 0);
    variable n:natural:=0;
  begin
    while not endfile(inputs) loop
      readline(inputs,l);
      hread(l,bitval);rst<=bitval(0);
      hread(l,parameters);param<=parameters;
      hread(l,bitval);pause_in<=bitval(0);
      wait for 2 ns;clk<='1';wait for 1 ns;
      write(o,n);write(o,string'(","));hwrite(o,phase);
      write(o,string'(","));hwrite(o,fast_phase);
      write(o,string'(","));hwrite(o,sine);
      write(o,string'(","));hwrite(o,cosine);
      write(o,string'(","));hwrite(o,saw);
      writeline(outputs,o);
      wait for 1 ns;clk<='0';n:=n+1;
    end loop;
    stop;wait;
  end process;
end architecture;
