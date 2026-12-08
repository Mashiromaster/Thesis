-- Core-owned live readback memory. No bus write port, no storage of its own:
-- ram_size is a bit count fed straight from the core, partial words and unused
-- addresses read zero. Instantiated next to parameter_ram in every module with
-- the same read address; only the read enable differs.
-- Registered read: ren_in is sampled on clk and the selected word appears on
-- rdata_out one cycle later with rval_out high, exactly like parameter_ram.
-- Cores therefore only have to keep the vector live in the bus clock domain.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use ieee.math_real.all;
use work.mypak.all;

entity readback_ram is
    generic(ram_size : positive := 64);
    port(
        clk          : in  std_logic;
        rst          : in  std_logic;
        ram_data_in  : in  std_logic_vector(ram_size - 1 downto 0);
        raddr_in     : in  std_logic_vector(abus_w - 1 downto 0);
        ren_in       : in  std_logic;
        rdata_out    : out std_logic_vector(dbus_w - 1 downto 0);
        rval_out     : out std_logic
    );
end entity;

architecture registered_read of readback_ram is
    constant word_count : positive := (ram_size + dbus_w - 1) / dbus_w;
    constant address_width : natural := integer(ceil(log2(real(word_count))));
    constant address_count : positive := 2 ** address_width;
    type word_array is array(0 to address_count - 1) of std_logic_vector(dbus_w - 1 downto 0);
    signal words : word_array;
    signal padded_data : std_logic_vector(address_count * dbus_w - 1 downto 0);
    signal muxed : std_logic_vector(dbus_w - 1 downto 0);
begin
    assert address_width <= abus_w report "readback RAM exceeds address bus" severity failure;
    padded_data(ram_size - 1 downto 0) <= ram_data_in(ram_size - 1 downto 0);
    padding : if ram_size < address_count * dbus_w generate
        padded_data(address_count * dbus_w - 1 downto ram_size) <= (others => '0');
    end generate;
    unpack_words : for i in 0 to address_count - 1 generate
        words(i)(dbus_w - 1 downto 0) <= padded_data((i + 1) * dbus_w - 1 downto i * dbus_w);
    end generate;
    single_word : if address_width = 0 generate
        muxed(dbus_w - 1 downto 0) <= words(0)(dbus_w - 1 downto 0);
    end generate;
    multiple_words : if address_width > 0 generate
        muxed(dbus_w - 1 downto 0) <= words(to_integer(unsigned(raddr_in(address_width - 1 downto 0))))(dbus_w - 1 downto 0);
    end generate;

    -- one registered read stage, the same one-cycle latency as parameter_ram
    read_stage : process(clk)
    begin
        if rising_edge(clk) then
            if rst = '1' then
                rdata_out <= (others => '0');
                rval_out <= '0';
            else
                rdata_out <= muxed;
                rval_out <= ren_in;
            end if;
        end if;
    end process;
end architecture;
