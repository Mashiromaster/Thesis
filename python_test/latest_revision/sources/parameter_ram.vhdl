-- ///////////////Documentation////////////////////
-- This entity is used to read/write parameters
-- from/to a processing module. Because a module
-- needs to constantly read parameters from the
-- ram, the memory must be exposed to the module,
-- urging the need for a custom memory interface.
-- This entity provides an io interface to an
-- exposed memory.
-- Bus-handler instructions and reset are registered at
-- the RAM boundary. Address selection is split into two
-- registered decode steps: low bits select within groups,
-- then delayed high bits select the final group.

-- ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓4096 bit size↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mypak.all;

entity parameter_ram_core is
    generic(
        ram_size            : positive := 4096;
        valid_address_width : positive := 7;
        low_address_width   : natural := 4;
        ram_default         : std_logic_vector(ram_size - 1 downto 0) := (others => '0');
        register_output     : boolean := true
    );
    port(
        clk             :   in  std_logic;
        rst             :   in  std_logic;
        wdata_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        waddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        wmask_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        wval_in         :   in  std_logic;
        wen_in          :   in  std_logic;
        rdata_out       :   out std_logic_vector(dbus_w - 1 downto 0);
        raddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        rval_out        :   out std_logic;
        ren_in          :   in  std_logic;
        ram_data_out    :   out std_logic_vector(ram_size - 1 downto 0)
    );
end entity parameter_ram_core;

architecture pipelined of parameter_ram_core is
    constant word_count     : positive := ram_size / dbus_w;
    constant group_size     : positive := 2 ** low_address_width;
    constant group_count    : positive := word_count / group_size;
    constant high_addr_width: positive := valid_address_width - low_address_width;

    type read_group_array is array(0 to group_count - 1) of std_logic_vector(dbus_w - 1 downto 0);

    signal ram_data                 : std_logic_vector(ram_size - 1 downto 0) := ram_default;
    signal ram_buf                  : std_logic_vector(ram_size - 1 downto 0) := ram_default;
    signal ram_buf_next             : std_logic_vector(ram_size - 1 downto 0);
    signal ram_data_1               : std_logic_vector(ram_size - 1 downto 0) := ram_default;

    signal rst_cached               : std_logic := '1';
    signal wdata_cached             : std_logic_vector(dbus_w - 1 downto 0) := (others => '0');
    signal waddr_cached             : std_logic_vector(abus_w - 1 downto 0) := (others => '0');
    signal wmask_cached             : std_logic_vector(dbus_w - 1 downto 0) := (others => '0');
    signal raddr_cached             : std_logic_vector(abus_w - 1 downto 0) := (others => '0');
    signal wen                      : std_logic := '0';
    signal ren                      : std_logic := '0';
    signal wval_stage1              : std_logic := '0';
    signal wval_stage2              : std_logic := '0';

    signal write_low_select_comb    : std_logic_vector(word_count - 1 downto 0);
    signal write_low_select_reg     : std_logic_vector(word_count - 1 downto 0) := (others => '0');
    signal write_select_stage2      : std_logic_vector(word_count - 1 downto 0);
    signal waddr_stage2             : std_logic_vector(abus_w - 1 downto 0) := (others => '0');
    signal wdata_stage2             : std_logic_vector(dbus_w - 1 downto 0) := (others => '0');
    signal wmask_stage2             : std_logic_vector(dbus_w - 1 downto 0) := (others => '0');

    signal read_stage1_comb         : read_group_array;
    signal read_stage1_reg          : read_group_array := (others => (others => '0'));
    signal raddr_stage2             : std_logic_vector(abus_w - 1 downto 0) := (others => '0');
    signal ren_stage2               : std_logic := '0';

    attribute max_fanout            : integer;
    attribute max_fanout of rst_cached : signal is 64;
    attribute max_fanout of wen : signal is 32;
    attribute max_fanout of wval_stage2 : signal is 64;
begin
    -- Cache the bus-handler interface.  The cached reset removes the last
    -- direct high-fanout bus-handler connection to the RAM registers.
    process(clk)
    begin
        if rising_edge(clk) then
            rst_cached <= rst;
            wdata_cached <= wdata_in;
            waddr_cached <= waddr_in;
            wmask_cached <= wmask_in;
            raddr_cached <= raddr_in;
            wen <= wen_in;
            ren <= ren_in;
            wval_stage1 <= wval_in;
        end if;
    end process;

    -- First write-decode step: decode only the low address portion in every
    -- group.  The high group selection is deliberately left for stage two.
    write_low_decode : for word_i in 0 to word_count - 1 generate
        decode_with_low_bits : if low_address_width > 0 generate
            write_low_select_comb(word_i) <= '1' when
                wen = '1' and
                unsigned(waddr_cached(low_address_width - 1 downto 0)) =
                    to_unsigned(word_i mod group_size, low_address_width)
                else '0';
        end generate decode_with_low_bits;

        decode_without_low_bits : if low_address_width = 0 generate
            write_low_select_comb(word_i) <= wen;
        end generate decode_without_low_bits;
    end generate write_low_decode;

    -- Register the first decode result and the data/control required by the
    -- second step.  No reset or enable is used on these pipeline registers.
    process(clk)
    begin
        if rising_edge(clk) then
            write_low_select_reg <= write_low_select_comb;
            waddr_stage2 <= waddr_cached;
            wdata_stage2 <= wdata_cached;
            wmask_stage2 <= wmask_cached;
            wval_stage2 <= wval_stage1;
        end if;
    end process;

    -- Second write-decode step: select one group using the delayed high
    -- address bits, then perform the local 32-bit word update.
    write_high_decode : for word_i in 0 to word_count - 1 generate
        write_select_stage2(word_i) <= '1' when
            write_low_select_reg(word_i) = '1' and
            unsigned(waddr_stage2(valid_address_width - 1 downto low_address_width)) =
                to_unsigned(word_i / group_size, high_addr_width)
            else '0';

        ram_buf_next(word_i * dbus_w + dbus_w - 1 downto word_i * dbus_w) <=
            (wmask_stage2 and wdata_stage2) or
            ((not wmask_stage2) and ram_buf(word_i * dbus_w + dbus_w - 1 downto word_i * dbus_w))
            when write_select_stage2(word_i) = '1' else
            ram_buf(word_i * dbus_w + dbus_w - 1 downto word_i * dbus_w);
    end generate write_high_decode;

    process(clk)
    begin
        if rising_edge(clk) then
            if rst_cached = '1' then
                ram_data <= ram_default;
                ram_buf <= ram_default;
            else
                ram_buf <= ram_buf_next;
                if wval_stage2 = '1' then
                    ram_data <= ram_buf;
                end if;
            end if;
        end if;
    end process;

    -- First read-decode step: select one word inside every group in parallel.
    read_groups : for group_i in 0 to group_count - 1 generate
        read_with_low_bits : if low_address_width > 0 generate
            read_stage1_comb(group_i) <= ram_data(
                (group_i * group_size + to_integer(unsigned(raddr_cached(low_address_width - 1 downto 0)))) * dbus_w + dbus_w - 1
                downto
                (group_i * group_size + to_integer(unsigned(raddr_cached(low_address_width - 1 downto 0)))) * dbus_w
            );
        end generate read_with_low_bits;

        read_without_low_bits : if low_address_width = 0 generate
            read_stage1_comb(group_i) <= ram_data(
                group_i * dbus_w + dbus_w - 1 downto group_i * dbus_w
            );
        end generate read_without_low_bits;
    end generate read_groups;

    process(clk)
    begin
        if rising_edge(clk) then
            read_stage1_reg <= read_stage1_comb;
            raddr_stage2 <= raddr_cached;
            ren_stage2 <= ren;
        end if;
    end process;

    -- Second read-decode step: select one registered group result using the
    -- delayed high address bits.
    process(clk)
    begin
        if rising_edge(clk) then
            if rst_cached = '1' then
                rval_out <= '0';
            else
                rval_out <= ren_stage2;
                if ren_stage2 = '1' then
                    rdata_out <= read_stage1_reg(
                        to_integer(unsigned(raddr_stage2(valid_address_width - 1 downto low_address_width)))
                    );
                end if;
            end if;
        end if;
    end process;

    registered_ram_output : if register_output generate
        process(clk)
        begin
            if rising_edge(clk) then
                if rst_cached = '1' then
                    ram_data_1 <= ram_default;
                else
                    ram_data_1 <= ram_data;
                end if;
            end if;
        end process;

        ram_data_out <= ram_data_1;
    end generate registered_ram_output;

    direct_ram_output : if not register_output generate
        ram_data_out <= ram_data;
    end generate direct_ram_output;
end architecture pipelined;

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mypak.all;

entity parameter_ram_4096 is
    generic(
        ram_default     :   std_logic_vector(4095 downto 0) := (others => '0');
        register_output :   boolean := true
    );
    port(
        clk             :   in  std_logic;
        rst             :   in  std_logic;
        wdata_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        waddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        wmask_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        wval_in         :   in  std_logic;
        wen_in          :   in  std_logic;
        rdata_out       :   out std_logic_vector(dbus_w - 1 downto 0);
        raddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        rval_out        :   out std_logic;
        ren_in          :   in  std_logic;
        ram_data_out    :   out std_logic_vector(4095 downto 0)
    );
end entity parameter_ram_4096;

architecture behavioral of parameter_ram_4096 is
begin
    core : entity work.parameter_ram_core(pipelined)
        generic map(
            ram_size            => 4096,
            valid_address_width => 7,
            low_address_width   => 4,
            ram_default         => ram_default,
            register_output     => register_output
        )
        port map(
            clk          => clk,
            rst          => rst,
            wdata_in     => wdata_in,
            waddr_in     => waddr_in,
            wmask_in     => wmask_in,
            wval_in      => wval_in,
            wen_in       => wen_in,
            rdata_out    => rdata_out,
            raddr_in     => raddr_in,
            rval_out     => rval_out,
            ren_in       => ren_in,
            ram_data_out => ram_data_out
        );
end architecture behavioral;

-- ↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑4096 bit size↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑

-- ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓2048 bit size↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mypak.all;

entity parameter_ram_2048 is
    generic(
        ram_default     :   std_logic_vector(2047 downto 0) := (others => '0')
    );
    port(
        clk             :   in  std_logic;
        rst             :   in  std_logic;
        wdata_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        waddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        wmask_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        wval_in         :   in  std_logic;
        wen_in          :   in  std_logic;
        rdata_out       :   out std_logic_vector(dbus_w - 1 downto 0);
        raddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        rval_out        :   out std_logic;
        ren_in          :   in  std_logic;
        ram_data_out    :   out std_logic_vector(2047 downto 0)
    );
end entity parameter_ram_2048;

architecture behavioral of parameter_ram_2048 is
begin
    core : entity work.parameter_ram_core(pipelined)
        generic map(
            ram_size            => 2048,
            valid_address_width => 6,
            low_address_width   => 3,
            ram_default         => ram_default,
            register_output     => true
        )
        port map(
            clk          => clk,
            rst          => rst,
            wdata_in     => wdata_in,
            waddr_in     => waddr_in,
            wmask_in     => wmask_in,
            wval_in      => wval_in,
            wen_in       => wen_in,
            rdata_out    => rdata_out,
            raddr_in     => raddr_in,
            rval_out     => rval_out,
            ren_in       => ren_in,
            ram_data_out => ram_data_out
        );
end architecture behavioral;

-- ↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑2048 bit size↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑

-- ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓1024 bit size↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mypak.all;

entity parameter_ram_1024 is
    generic(
        ram_default     :   std_logic_vector(1023 downto 0) := (others => '0')
    );
    port(
        clk             :   in  std_logic;
        rst             :   in  std_logic;
        wdata_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        waddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        wmask_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        wval_in         :   in  std_logic;
        wen_in          :   in  std_logic;
        rdata_out       :   out std_logic_vector(dbus_w - 1 downto 0);
        raddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        rval_out        :   out std_logic;
        ren_in          :   in  std_logic;
        ram_data_out    :   out std_logic_vector(1023 downto 0)
    );
end entity parameter_ram_1024;

architecture behavioral of parameter_ram_1024 is
begin
    core : entity work.parameter_ram_core(pipelined)
        generic map(
            ram_size            => 1024,
            valid_address_width => 5,
            low_address_width   => 3,
            ram_default         => ram_default,
            register_output     => true
        )
        port map(
            clk          => clk,
            rst          => rst,
            wdata_in     => wdata_in,
            waddr_in     => waddr_in,
            wmask_in     => wmask_in,
            wval_in      => wval_in,
            wen_in       => wen_in,
            rdata_out    => rdata_out,
            raddr_in     => raddr_in,
            rval_out     => rval_out,
            ren_in       => ren_in,
            ram_data_out => ram_data_out
        );
end architecture behavioral;

-- ↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑1024 bit size↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑

-- ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓512 bit size↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mypak.all;

entity parameter_ram_512 is
    generic(
        ram_default     :   std_logic_vector(511 downto 0) := (others => '0')
    );
    port(
        clk             :   in  std_logic;
        rst             :   in  std_logic;
        wdata_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        waddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        wmask_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        wval_in         :   in  std_logic;
        wen_in          :   in  std_logic;
        rdata_out       :   out std_logic_vector(dbus_w - 1 downto 0);
        raddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        rval_out        :   out std_logic;
        ren_in          :   in  std_logic;
        ram_data_out    :   out std_logic_vector(511 downto 0)
    );
end entity parameter_ram_512;

architecture behavioral of parameter_ram_512 is
begin
    core : entity work.parameter_ram_core(pipelined)
        generic map(
            ram_size            => 512,
            valid_address_width => 4,
            low_address_width   => 2,
            ram_default         => ram_default,
            register_output     => true
        )
        port map(
            clk          => clk,
            rst          => rst,
            wdata_in     => wdata_in,
            waddr_in     => waddr_in,
            wmask_in     => wmask_in,
            wval_in      => wval_in,
            wen_in       => wen_in,
            rdata_out    => rdata_out,
            raddr_in     => raddr_in,
            rval_out     => rval_out,
            ren_in       => ren_in,
            ram_data_out => ram_data_out
        );
end architecture behavioral;

-- ↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑512 bit size↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑

-- ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓256 bit size↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mypak.all;

entity parameter_ram_256 is
    generic(
        ram_default     :   std_logic_vector(255 downto 0) := (others => '0')
    );
    port(
        clk             :   in  std_logic;
        rst             :   in  std_logic;
        wdata_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        waddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        wmask_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        wval_in         :   in  std_logic;
        wen_in          :   in  std_logic;
        rdata_out       :   out std_logic_vector(dbus_w - 1 downto 0);
        raddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        rval_out        :   out std_logic;
        ren_in          :   in  std_logic;
        ram_data_out    :   out std_logic_vector(255 downto 0)
    );
end entity parameter_ram_256;

architecture behavioral of parameter_ram_256 is
begin
    core : entity work.parameter_ram_core(pipelined)
        generic map(
            ram_size            => 256,
            valid_address_width => 3,
            low_address_width   => 2,
            ram_default         => ram_default,
            register_output     => true
        )
        port map(
            clk          => clk,
            rst          => rst,
            wdata_in     => wdata_in,
            waddr_in     => waddr_in,
            wmask_in     => wmask_in,
            wval_in      => wval_in,
            wen_in       => wen_in,
            rdata_out    => rdata_out,
            raddr_in     => raddr_in,
            rval_out     => rval_out,
            ren_in       => ren_in,
            ram_data_out => ram_data_out
        );
end architecture behavioral;

-- ↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑256 bit size↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑

-- ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓128 bit size↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mypak.all;

entity parameter_ram_128 is
    generic(
        ram_default     :   std_logic_vector(127 downto 0) := (others => '0')
    );
    port(
        clk             :   in  std_logic;
        rst             :   in  std_logic;
        wdata_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        waddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        wmask_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        wval_in         :   in  std_logic;
        wen_in          :   in  std_logic;
        rdata_out       :   out std_logic_vector(dbus_w - 1 downto 0);
        raddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        rval_out        :   out std_logic;
        ren_in          :   in  std_logic;
        ram_data_out    :   out std_logic_vector(127 downto 0)
    );
end entity parameter_ram_128;

architecture behavioral of parameter_ram_128 is
begin
    core : entity work.parameter_ram_core(pipelined)
        generic map(
            ram_size            => 128,
            valid_address_width => 2,
            low_address_width   => 1,
            ram_default         => ram_default,
            register_output     => true
        )
        port map(
            clk          => clk,
            rst          => rst,
            wdata_in     => wdata_in,
            waddr_in     => waddr_in,
            wmask_in     => wmask_in,
            wval_in      => wval_in,
            wen_in       => wen_in,
            rdata_out    => rdata_out,
            raddr_in     => raddr_in,
            rval_out     => rval_out,
            ren_in       => ren_in,
            ram_data_out => ram_data_out
        );
end architecture behavioral;

-- ↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑128 bit size↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑

-- ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓64 bit size↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mypak.all;

entity parameter_ram_64 is
    generic(
        ram_default     :   std_logic_vector(63 downto 0) := (others => '0')
    );
    port(
        clk             :   in  std_logic;
        rst             :   in  std_logic;
        wdata_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        waddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        wmask_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        wval_in         :   in  std_logic;
        wen_in          :   in  std_logic;
        rdata_out       :   out std_logic_vector(dbus_w - 1 downto 0);
        raddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        rval_out        :   out std_logic;
        ren_in          :   in  std_logic;
        ram_data_out    :   out std_logic_vector(63 downto 0)
    );
end entity parameter_ram_64;

architecture behavioral of parameter_ram_64 is
begin
    core : entity work.parameter_ram_core(pipelined)
        generic map(
            ram_size            => 64,
            valid_address_width => 1,
            low_address_width   => 0,
            ram_default         => ram_default,
            register_output     => true
        )
        port map(
            clk          => clk,
            rst          => rst,
            wdata_in     => wdata_in,
            waddr_in     => waddr_in,
            wmask_in     => wmask_in,
            wval_in      => wval_in,
            wen_in       => wen_in,
            rdata_out    => rdata_out,
            raddr_in     => raddr_in,
            rval_out     => rval_out,
            ren_in       => ren_in,
            ram_data_out => ram_data_out
        );
end architecture behavioral;

-- ↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑64 bit size↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑

-- ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓placeholder↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mypak.all;

entity parameter_ram_0 is
    port(
        clk             :   in  std_logic;
        rst             :   in  std_logic;
        wdata_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        waddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        wmask_in        :   in  std_logic_vector(dbus_w - 1 downto 0);
        wval_in         :   in  std_logic;
        wen_in          :   in  std_logic;
        rdata_out       :   out std_logic_vector(dbus_w - 1 downto 0);
        raddr_in        :   in  std_logic_vector(abus_w - 1 downto 0);
        rval_out        :   out std_logic;
        ren_in          :   in  std_logic
    );
end entity parameter_ram_0;

architecture behavioral of parameter_ram_0 is
begin
    process(clk, rst)
    begin
        if rising_edge(clk) then
            if rst = '1' then
                rval_out <= '0';
            else
                rval_out <= ren_in;
            end if;
        end if;
    end process;
    
    rdata_out <= (others => '0');
end architecture behavioral;

-- ↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑placeholder↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑
