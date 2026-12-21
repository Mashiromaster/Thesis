-- Two independent module buses receive simultaneous commands in this test.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;
use work.mypak.all;
use work.bus_protocol.all;

entity tb_sine_module is end entity;

architecture test of tb_sine_module is
    subtype word is std_logic_vector(dbus_w-1 downto 0);
    type word_pair is array (0 to 1) of word;
    type status_pair is array (0 to 1) of std_logic_vector(rsbus_w-1 downto 0);
    type sample_pair is array (0 to 1) of std_logic_vector(15 downto 0);
    signal clk, en : std_logic := '0';
    signal rst : std_logic := '1';
    signal addr : std_logic_vector(abus_w-1 downto 0) := (others => '0');
    signal cmd : std_logic_vector(cbus_w-1 downto 0) := (others => '0');
    signal data, response : word_pair := (others => (others => '0'));
    signal status : status_pair;
    signal sample : sample_pair;
    signal valid : std_logic_vector(0 to 1);
    constant zeros : word_pair := (others => (others => '0'));
    constant offsets : word_pair := (x"00000000", x"40000000");
    file samples : text open write_mode is "pair.txt";
begin
    clk <= not clk after 2 ns;
    instances : for i in 0 to 1 generate
        dut : entity work.sine_module
            port map(clk, rst, en, data(i), addr, cmd, response(i), status(i), sample(i), valid(i));
    end generate;

    process
        procedure tick(n : positive := 1) is
        begin
            for i in 1 to n loop wait until falling_edge(clk); end loop;
        end;
        procedure transact(op : std_logic_vector(cbus_w-1 downto 0);
                           address : natural := 0; payload : word_pair := zeros) is
        begin
            addr <= std_logic_vector(to_unsigned(address, abus_w));
            cmd <= op;
            data <= payload;
            en <= '1';
            tick;
            en <= '0';
            cmd <= (others => '0');
            for i in 1 to 12 loop
                tick;
                exit when status = (ROGER, ROGER);
            end loop;
            assert status = (ROGER, ROGER) report "Missing bus acknowledgement" severity failure;
            if op(4 downto 3) = READ_HEAD then
                assert response = payload report "Unexpected parameter or status" severity failure;
            end if;
        end;
        procedure run_pair(step : positive; old_step : natural) is
            variable row : line;
            constant k : word := std_logic_vector(to_unsigned(step * 2**24, dbus_w));
            constant previous : word := std_logic_vector(to_unsigned(old_step * 2**24, dbus_w));
        begin
            transact(CONTROL_HEAD & RST_CORE);
            tick(4);
            assert valid = "00" and sample = (x"0000", x"0000") severity failure;
            transact(READ_HEAD & READBACK, 0, zeros);
            transact(WRITE_HEAD & WRITE_HOLD, 0, (k, k));
            tick(6);
            transact(READ_HEAD & work.bus_protocol.READ, 0, (previous, previous));
            transact(WRITE_HEAD & work.bus_protocol.WRITE, 1, offsets);
            tick(6);
            transact(READ_HEAD & work.bus_protocol.READ, 0, (k, k));
            transact(READ_HEAD & work.bus_protocol.READ, 1, offsets);
            transact(CONTROL_HEAD & SET_CORE);
            for i in 1 to 8 loop
                tick;
                exit when valid = "11";
                assert valid = "00" report "One source started early" severity failure;
            end loop;
            for n in 0 to 255 loop
                assert valid = "11" and not is_x(sample(0) & sample(1)) severity failure;
                std.textio.write(row, step);
                std.textio.write(row, string'(" "));
                std.textio.write(row, n);
                for i in 0 to 1 loop
                    std.textio.write(row, string'(" "));
                    std.textio.write(row, to_integer(signed(sample(i))));
                end loop;
                writeline(samples, row);
                tick;
            end loop;
        end;
    begin
        tick(5);
        rst <= '0';
        transact(CONTROL_HEAD & RST_CORE);
        transact(CONTROL_HEAD & RST_RAM);
        tick(4);
        transact(CONTROL_HEAD & SET_RAM);
        tick(4);
        run_pair(1, 0);
        run_pair(2, 1);
        std.env.finish;
    end process;
end architecture;
