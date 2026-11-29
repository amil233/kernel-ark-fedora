# Liuqin driver migration to kernel-ark `fedora-7.3`

This is the working plan for moving the device work of
`linux-sm8450-liuqin` (`liuqin-7.3`, v7.3 mainline + device patches) onto
`kernel-ark` (`fedora-7.3`, 7.3.6 + Fedora patches), branch `liuqin-fedora`.

The old branch is not replayed commit by commit: its history contains upstream
merges and fixups that no longer describe the tree.  What is ported is the
*content* delta against v7.3, split again into logical units that can be
reviewed on their own and applied to the new tree in order.

## Status

Applied on `liuqin-fedora` on top of the config-layer commit, in this order:

- Series A/B/C/D/E/F as below, with the combinations noted in each section.
- Four items turned out to be already in 7.3.6 and are not repeated: the two
  clock fixes, the iris power-off order and the DPU disable order (B7).
- A19 needed no PHY work: the Fedora tree already carries the SM8475 Gen3x1
  PCIe0 config with the same tuning the fork had patched into the shared
  SM8550 tables; the DTS now names that PHY.
- The GPU clock controller was missing from Fedora's arm64 config
  (`SM_GPUCC_8450 is not set`), so the Adreno device could not get its
  clocks.  Enabling `SM_GPUCC_8450` and `SM_VIDEOCC_8450` is its own commit.
- E2 (the AIF MI2S/TDM ranges) was reverted: the AIF port ids are a 7.4
  addition with their own enum and DAI support, and 7.3.6 does not have
  them.  Liuqin uses the legacy TERTIARY_TDM_RX_0 port anyway.
- E1 needs the generic headset jack helpers from 7.4 (`7f8dd07370f8`), so
  that commit is backported ahead of it.
- Two Cc:stable GPU fixes from mainline after 7.4-rc4 are carried while
  waiting for 7.3.7: the GMU shutdown idle check (`575c09d24b6b`) and the
  devfreq idle-time stamp (`393dc23e4104`).
- The first green build exposed two configuration gaps that the layered
  config had hidden: Fedora's aarch64 layers leave the CS35L41 codec off
  (the speakers would never probe) and the module trim dropped zram (no
  swap on the Fedora root).  Both are fixed by their own config commits.
- The first device boot of the Fedora root exposed two more, both inherited
  from the Ubuntu fragment that was dropped with `device/configs`:
  - The stage-1 initramfs has no module tree, so the NCM/ECM rescue gadget
    cannot exist unless its USB stack is built in.  Fedora leaves every
    piece of it modular (`USB_GADGET`, `USB_CONFIGFS`, `USB_DWC3`,
    `USB_DWC3_QCOM`, the SNPS Femto v2 HS PHY, the I2C eUSB2 repeater, and
    the QMP combo PHY that `usb_1` lists as its `usb3-phy`).  `liuqin-rescue`
    then finds no `usb0` and refuses to listen.
  - Fedora builds no extra console font (`CONFIG_FONTS` is off), and the
    earlycon in `drivers/tty/serial/earlycon-simplefb.c` selects
    "TER16x32" by name and silently falls back to the 8x16 VGA glyph.
    At 309 ppi an 8x16 cell is only about 1.3 mm tall, which is what the
    first Fedora boot showed.  Both are restored as config commits, and
    the early boot command line in the integration tree is put back to the
    string the board DTS actually carries (the Fedora image had been
    booting a stripped one that also lost
    `qcom_q6v5_pas.slpi_auto_boot=0`).

A19 is resolved by the DTS PHY compatible, and the panel driver is folded
onto the upstream NT36532 driver (see B13).  What remains is the integration
tree: it now installs the topology on the root filesystem and no longer
carries the Ubuntu-era fragments, both handled in that repository.

## Sources and sizes

    linux-sm8450-liuqin liuqin-7.3 vs v7.3   176 files, +58432 / -313

    63 added, 113 modified

Against `kernel-ark` `fedora-7.3` at the time of writing (7.3.6 base):

| state | count | meaning |
|---|---|---|
| already present | 5 | `.gitignore` and `sm8450.dtsi` are ours; 2 clock fixes and the iris fix are Fedora/stable |
| applies cleanly | 101 | includes files that 7.3.6 changed elsewhere |
| conflicts | 7 | 2 are ours; 5 need a 3-way merge |
| absent (new file) | 60 | apply as-is, except the ones listed under "Not carried" |

Checked with, for every modified file:

    git diff v7.3 liuqin-7.3 -- <path> |
        git -C kernel-ark apply --check [-R]

A patch that reverse-applies is already in the tree and is dropped from the
series; a patch that applies forward is clean even when the file itself was
changed by 7.3.6.

The two clock fixes are Fedora's own commits on top of 7.3.6:

- `drivers/clk/qcom/clk-alpha-pll.c` (`ff94db2cd6c9`)
- `drivers/clk/qcom/dispcc-sm8450.c` (`59af935a1de0`)

The Fedora changes to `phy-qcom-qmp-pcie.c` are a SM8475 Gen3x1 PCIe0 PHY
(`9e953732c3ed`) and a revert of the stable `skip_reset` change
(`eb1479a287ce`); see A19.

The iris power-off ordering (`44be305f0718` in the device tree) and the DPU
"disable the slave encoder before the master" change (B7) are also already in
7.3.6; only the array sizing and plane split of that DPU patch remain.

## How to decide whether a change still has to be written

`liuqin-fedora` is an orphan, but it is a snapshot of `fedora-7.3` and the
repository keeps that history on `origin/fedora-7.3`.  The mainline history
lives in `linux-sm8450-liuqin` (`linux/master` is v7.4-rc4).  Before porting
anything:

    # is it already in Fedora's tree, and why?
    git -C kernel-ark log --oneline origin/fedora-7.3 -- <path>
    # did mainline move, and is the device patch (or a better version) there?
    git -C linux-sm8450-liuqin log --oneline v7.3..linux/master -- <path>
    # can the upstream commit be backported as-is?
    git -C linux-sm8450-liuqin diff <sha>^ <sha> |
        git -C kernel-ark apply --check

Rules that follow from this:

- A change Fedora already has is dropped from the series (the two clocks) or
  worked around (the PCIe revert), never re-applied.
- A change mainline merged after 7.3 is backported from the upstream commit,
  not carried over from the device fork.  Upstream is the reference for
  implementation style, and a backport that applies cleanly is also the
  cheapest review.
- Only the part that is genuinely device-specific stays a liuqin commit, and
  it is written in the style of the driver it sits in.
- A patch from the device fork that contradicts the driver's own design is
  not ported; it is either reimplemented or left out with a note.  The list of
  known ones is at the end of this file.

## Already in the branch (no commit in this series)

- `arch/arm64/boot/dts/qcom/sm8475.dtsi`
- `arch/arm64/boot/dts/qcom/sm8450.dtsi` additions the device needs
- `arch/arm64/boot/dts/qcom/sm8475-xiaomi-liuqin.dts`
- `arch/arm64/boot/dts/qcom/Makefile` entry
- the UFS/pinctrl/gcc/icc built-in release and `RPMB=n`
- the CI workflow and the module trim

## Configuration: Fedora's layers, never a `.config` edit

All device configuration goes through `redhat/configs`, the same mechanism a
Fedora kernel build uses.  Nothing in CI concatenates a fragment into
`.config` any more:

    redhat/configs/build_configs.sh kernel fedora
    cp kernel-aarch64-fedora.config $out/.config
    make olddefconfig

`build_configs.sh` merges the layers named by `priority.fedora`
(`common fedora pending-fedora custom-overrides`).  Local policy lives in the
last one, `redhat/configs/custom-overrides/generic/arm/aarch64/`, one file per
symbol, named after the symbol and containing its value:

    CONFIG_PINCTRL_SM8475   ->  CONFIG_PINCTRL_SM8475=y
    CONFIG_HID_NANOSIC      ->  CONFIG_HID_NANOSIC=m

Rules for this branch:

- A commit that adds a driver also adds its `CONFIG_*` file in that
  directory.  Configuration is reviewed with the code it belongs to.
- Only values that differ from Fedora's are written.  If Fedora already sets
  `DRM_MSM=m`, there is no file for it.
- Boot-critical pieces stay built in; see the table below.  Everything the
  persistent root can load as a module stays `=m`.
- The module trim is a normal layer too: 3536 `# CONFIG_X is not set` files
  under the same directory, generated by `redhat/configs/liuqin-trim.py`.
  It is applied by `build_configs.sh`, not by a second merge step.
- The trim leaves Fedora's own facilities alone where the root needs them.
  `CONFIG_ZRAM=m` is kept because the Fedora root runs `zram-generator` for
  swap; disabling it with the unused driver modules would leave the desktop
  without swap.  It is listed in the generator's keep set, not restored by
  hand.
- `arch/arm64/configs/sm8450.config` from the old kernel tree is not carried:
  it is not referenced by any old build and conflicts with the Fedora base.

Boot-critical (`=y`) symbols after the migration:

    SCSI_UFSHCD, SCSI_UFSHCD_PLATFORM, SCSI_UFS_QCOM,
    PHY_QCOM_QMP, PHY_QCOM_QMP_UFS, SM_GCC_8450,
    INTERCONNECT_QCOM_SM8450, PINCTRL_SM8450, PINCTRL_SM8475,
    SERIAL_EARLYCON_SIMPLEFB                (only for early console debugging)

`RPMB=n` stays: `SCSI_UFSHCD` depends on `RPMB || !RPMB`, and a modular RPMB
caps UFS at `=m`, which the stage-1 initramfs cannot load.

## Series A - platform and boot path

| # | commit | files | config |
|---|---|---|---|
| A1 | `pinctrl: qcom: add the SM8475 TLMM driver` | `pinctrl-sm8475.c`, `Kconfig.msm`, `Makefile`, `qcom,sm8450-tlmm.yaml` | `PINCTRL_SM8475=y` [boot] |
| A2 | `soc: qcom: pd_mapper: add SM8475 and cape domains` | `qcom_pd_mapper.c`, `pdr_internal.h` | - |
| A3 | `soc: qcom: ubwc: recognise the cape machine` | `ubwc_config.c` | - |
| A4 | `cpufreq: blocklist SM8475 on cpufreq-dt` | `cpufreq-dt-platdev.c` | - |
| A5 | `serial: qcom-geni: keep the IRQ masked across suspend` | `qcom_geni_serial.c` | - |
| A6 | `serial: add an early console on simple-framebuffer` | `earlycon-simplefb.c`, `serial/Kconfig`, `serial/Makefile` | `SERIAL_EARLYCON_SIMPLEFB=y` |
| A7 | `i2c: qcom-geni: attach both serial-engine power domains` | `i2c-qcom-geni.c` | - |
| A8 | `ufs: qcom: support the 850 MHz unipro core clock` | `ufs-qcom.c`, `ufs-qcom.h` | - |
| A9 | `rpmsg: glink: hold messages that arrive before the endpoint` | `qcom_glink_native.c` | - |
| A10 | `remoteproc: qcom: let userspace own SLPI startup` | `qcom_q6v5_pas.c` | - |
| A11 | `soc: qcom: pmic_glink: work without a PDR state` | `pmic_glink.c` | - |
| A12 | `soc: qcom: pmic_glink: add optional USBC tracing` | `pmic_glink.c` | - |
| A13 | `usb: typec: ucsi: stop hammering PPM_RESET` | `ucsi.c` | - |
| A14 | `usb: typec: ucsi: glink: keep failed registrations unregistered` | `ucsi_glink.c` | - |
| A15 | `usb: dwc3: allow userspace control of the role switch` | `drd.c` | - |
| A16 | `phy: qcom: qmp-combo: bring the DP PHY up before AUX works` | `phy-qcom-qmp-combo.c`, `phy-qcom-qmp-common.h` | - |
| A19 | `arm64: dts: qcom: sm8475: use the SM8475 Gen3x1 PCIe0 PHY` | `sm8475.dtsi` | - |
| A20 | `phy: qcom: add the I2C eUSB2 repeater` | `phy-qcom-i2c-eusb2-repeater.c`, `Kconfig`, `Makefile`, `nxp,ptn3222.yaml` | `PHY_QCOM_I2C_EUSB2_REPEATER=m` |
| A21 | `power: reset: qcom-pon: warm PS_HOLD reset for bootloader/recovery` | `qcom-pon.c` | - |
| A22 | `power: reset: msm-poweroff: write the restart reason to IMEM` | `msm-poweroff.c` | - |
| A23 | `power: supply: qcom_battmgr: support the liuqin battery and charger` | `qcom_battmgr.c` | - |
| A27 | `of: platform: only probe reserved-memory carveouts there` | `of/platform.c` | - |
| A28 | `net: rtnetlink: survive an unnamed parent device` | `net/core/rtnetlink.c` | - |
| A29 | `Bluetooth: hci_qca: reset the IBS state on power off` | `hci_qca.c` | - |
| A30 | `usb: typec: mux: fsa4480: trace the switch state` | `fsa4480.c` | - |

The four battmgr changes (identity, cooling levels, charger authentication,
no wakeup source) are one commit: they are hunks of the same file with no
boundary worth splitting in review.

A19 needed no PHY change.  Fedora already carries the SM8475 Gen3x1 PCIe0
config (`9e953732c3ed`), which is tested with the WCN6856 WLAN card and is
exactly the one-lane tuning the device fork had patched into the shared
SM8550 tables (same serdes SSC/lock values, `lanes = 1`).  The fix is to
point the DTS at `qcom,sm8475-qmp-gen3x1-pcie-phy`; the shared SM8550 tables
stay untouched, and the fork's commented-out EQ registers and `pr_debug`
additions are not carried.

## Series B - display

| # | commit | files | config |
|---|---|---|---|
| B1 | `drm/msm/a6xx: clear only the CM3 fault in the HFI handler` | `a6xx_gmu.c` | - |
| B2 | `drm/msm/a6xx: force a cold boot when recovering from a hang` | `a6xx_gmu.c` | - |
| B3 | `drm/msm/a6xx: fix the secondary rail and CX dependency votes` | `a6xx_gmu.c`, `a6xx_gmu.h`, `a6xx_hfi.c`, `opp-v2-qcom-adreno.yaml` | - |
| B4 | `drm/msm: expose gpu_busy_percent to userspace` | `msm_gpu.c`, `msm_gpu.h`, `msm_gpu_devfreq.c` | - |
| B5 | `drm/msm: fall back to vmalloc for large submits` | `msm_gem_submit.c` | - |
| B6 | `drm/msm/dpu: size for four mixers and split per mixer` | `dpu_crtc.c`, `dpu_crtc.h`, `dpu_encoder_phys.h`, `dpu_hw_catalog.h`, `dpu_hw_mdss.h`, `dpu_plane.c`, `dpu_encoder.c` (part) | - |
| B7 | *dropped*: the disable-order change is already in 7.3.6 | - | - |
| B8 | `drm/msm/dpu: restore the core clock OPP vote on resume` | `dpu_kms.c` | - |
| B9 | `drm/msm/dsi: describe DSC slices per packet and fix the tx buffer lifetime` | `dsi_host.c`, `include/drm/drm_mipi_dsi.h` | - |
| B11 | `drm/msm/dsi: fix the 7nm PHY init in bonded mode` | `dsi_phy_7nm.c`, `dsi_phy.h` | - |
| B12 | `drm/msm/dp: bring the PHY up before AUX and retry DPCD` | `dp_aux.c`, `dp_ctrl.c`, `dp_ctrl.h`, `dp_display.c` | - |
| B13 | `drm/panel: fold the liuqin panels onto the upstream NT36532 driver` | `panel-novatek-nt36532.c` | `DRM_PANEL_NOVATEK_NT36532=m` |
| B14 | `backlight: ktz8866: drive the two-chip backlight pair` | `ktz8866.c` | `BACKLIGHT_KTZ8866=m` |

B6 and B7 touch `dpu_encoder.c`.  B7 is already in 7.3.6, so B6 applies the
rest of that file's patch: the channel/mixer array sizes and the reset-mixers
arrays.

B13 starts from mainline's NT36532 driver (`47b823940e38`) and adds this
device's two panel descriptions, so there is one driver for both the upstream
`csot,ppc100hb1-1` panel and the liuqin Tianma/CSOT modules.

## Series C - input

| # | commit | files | config |
|---|---|---|---|
| C1 | `input: touchscreen: add the Novatek NT36523 driver` | `nt36523/*`, `touchscreen/Kconfig`, `touchscreen/Makefile` | `TOUCHSCREEN_NT36523_SPI=y` |
| C2 | `HID: add the Nanosic WN8030 keyboard bridge` | `hid-nanosic.c`, `hid/Kconfig`, `hid/Makefile`, binding, selftest, `MAINTAINERS`, `vendor-prefixes.yaml` | `HID_NANOSIC=m` |
| C3 | `misc: add the FPC1264 fingerprint control interface` | `fpc1264_spi_diag.c`, `misc/Kconfig`, `misc/Makefile`, binding, `vendor-prefixes.yaml` | `SENSORS_FPC1020_SPI=m` |

The old fragments built these in because the Ubuntu root carried no module
tree.  The Fedora root has one, so these are modules except the touch
driver: it reads saved_command_line to pick the firmware for the fitted
panel module, and that symbol is not exported to modules.  The old tree
built it in for the same reason, and the touch firmware is in the initramfs.
The DTS default for `firmware-name` names the Tianma file because that is
the module this board has; the command line still selects the CSOT file on
a unit that reports m81_42_02_0b.

## Series D - TEE / QSEECOM

| # | commit | files | config |
|---|---|---|---|
| D1 | `firmware: qcom: scm: add QSEECOM app loading and listeners` | `qcom_scm.c`, `include/.../qcom_scm.h` | - |
| D2 | `soc: qcom: mdt_loader: assemble a split image into one blob` | `mdt_loader.c`, `include/.../mdt_loader.h` | - |
| D3 | `tee: add the Qualcomm QSEECOM TEE driver` | `tee/qseecom/*`, `tee/Kconfig`, `tee/Makefile`, `tee_core.h`, `tee.h`, `Documentation/tee/*` | `TEE_QSEECOM=m`, `QCOM_QSEECOM=y` |
| D4 | `docs: document QSEECOM support` | `Documentation/tee/qseecom.rst`, `index.rst` | - |

D3 depends on D1 and D2.  `include/linux/tee_core.h` adds the `close_context`
operation the driver needs; it is a v6.18 TEE core backport.

## Series E - audio

Most of the machine-driver work the device fork carries was merged in 7.4 and
applies to 7.3.6 as-is.  Backport those commits first; only the parts marked
liuqin stay a device commit.

| # | commit | files | config |
|---|---|---|---|
| E1 | `ASoC: qcom: sc8280xp: add per-DAI board configuration` | backport `ea6e98472c65` | - |
| E2 | `ASoC: qcom: sc8280xp: handle the AIF MI2S and TDM interfaces` | backport `654d53e6901f` | - |
| E3 | `ASoC: qcom: audioreach: use a 32-bit container for S24_LE` | backport `feb416ba626e` | - |
| E4 | `ASoC: qcom: audioreach: only disconnect the owned route` | backport `562b2cc2aa88` | - |
| E5 | `ASoC: qcom: q6dsp-lpass-clocks: set driver data before registering` | backport `bd6e011c8121` | - |
| E6 | `ASoC: qcom: q6apm: reset the hw pointer with the fragment queue` | backport `0337b8129cf6` (conflicts, adapt) | - |
| E7 | `ASoC: qcom: q6apm: guard callbacks until probe data is ready` | backport `ef7062864c05` (conflicts, adapt) | - |
| E8 | `ASoC: sc8280xp: describe the liuqin TDM policy as board data` | `sc8280xp.c`, `common.c` | - |
| E9 | `ASoC: audioreach: support the legacy TDM sink the SM8450 firmware has` | `audioreach.c`, `audioreach.h`, `qdsp6/topology.c` | - |
| E10 | `ASoC: lpass: preserve macro clock ordering with PM clocks` | `lpass-macro-common.c/.h`, `lpass-{rx,tx,va}-macro.c` | - |
| E11 | `ASoC: cs35l41: program the ASP RX slots from the TDM mask` | `cs35l41.c`, `cs35l41.h` (part) | `SND_SOC_CS35L41_I2C=m` |
| E12 | `ASoC: cs35l41: load the liuqin speaker calibration` | `cs35l41.c/.h` (rest), `wm_adsp.c/.h`, `cirrus/cs_dsp.c` | (same) |
| E13 | `ASoC: wcd938x: handle RX interrupts without a local regmap` | `wcd-common.c` | - |

E1-E5 were checked with `git apply --check` against the current tree and apply
cleanly; E6 and E7 conflict and need adaptation or can wait until the upstream
versions can be taken whole.

E8 is the only machine-driver part that is liuqin's: the card data for the
four CS35L41 amplifiers on TDM, and the `-ENOTSUPP` tolerance for codecs that
do not accept the shared slot mask.  Prefer describing the per-codec slots in
the DTS and implementing `set_tdm_slot` in CS35L41 (E11); the fork's extra
`codec_component_sysclk`, `codec_dai_fmt` and `codec_tdm_slot_each` knobs
should only stay if the DT route does not work.

E9 is the part upstream does not have and 7.4 did not add: the SM8450 ADSP
firmware in this device exposes the legacy TDM endpoint (`0x0700100e`), not
the newer Audio-IF module (`0x0700117c`).  Upstream 7.4 supports the Audio-IF
path only, so the legacy sink stays a liuqin commit.  See "Audio topology"
below.

The four speaker amplifiers are CS35L41s on I2C.  Fedora's generic layer
turns `SND_SOC_CS35L41_I2C` off for aarch64 (only the x86 laptops enable it),
so porting E11/E12 without a config file left the codec unbuilt and the
speakers silent.  The override turns it back on as a module; the old fragment
had it `=y` because that root carried no module tree.  Being a module also
means it has to import the `FW_CS_DSP` namespace: the calibration code calls
`cs_dsp_get_ctl()` and the coefficient helpers directly, and a built-in object
never needed the declaration.

## Series F - camera (optional, not boot-critical)

| # | commit | files | config |
|---|---|---|---|
| F1 | `clk: qcom: camcc-sm8450: support the SM8475 power domains` | `camcc-sm8450.c` | - |
| F2 | `media: qcom: camss: add the SM8475 capture path` | `camss/*`, `qcom,sm8475-camss.yaml`, `samsung,s5kjn1.yaml` | `VIDEO_QCOM_CAMSS=m` |
| F3 | *dropped*: the power-off order is already fixed in 7.3.6 | - | - |

## Audio topology: what it is and what 7.3.6 and Fedora provide

The ADSP runs AudioReach, and the graph it should build is not described by
the kernel: `q6apm` asks the firmware loader for
`qcom/<card->driver_name>/<card->name>-tplg.bin` and hands the binary to the
ALSA topology parser (`sound/soc/qcom/qdsp6/topology.c`).  For this device
that is `qcom/sm8450/Xiaomi-Pad-6-Pro-tplg.bin`.  The binary is produced from
m4 sources by [linux-msm/audioreach-topology] with `alsatplg`; the repository
holds the subgraph/module macros and one board file per machine, and the
device fork's `liuqin-speakers.m4` is such a board file.

What the distro provides today:

- `linux-firmware` ships `qcom/sm8450/SM8450-HDK-tplg.bin` only.  There is no
  liuqin (or any phone) topology in it, and the HDK graph does not match this
  board's four CS35L41 amplifiers on TDM.
- `alsa-ucm-conf` has Qualcomm profiles for sc8280xp, sm8250, sm8550,
  x1e80100 and others, but none for sm8450; the integration repo already
  carries its own UCM profile for `sm8450/Xiaomi-Pad-6-Pro` (the card driver
  name is `sm8450` and the long name comes from the DTS `model`).

So the device still needs its own topology and UCM.  The topology itself is
not something the kernel can replace, and 7.3.6 has no generic board
topology that would fit.

Where 7.3.6 and 7.4 differ, and what it means here:

- The SM8450 ADSP firmware in this device implements the legacy TDM endpoint
  module (`0x0700100e`), not the Audio-IF module (`0x0700117c`) that current
  topsologies target.  The integration build already rewrites that one MID
  after `m4` expansion; the kernel has to accept the legacy module, which is
  E9.  7.4 does not have it either (it added the Audio-IF path instead), so
  this stays a liuqin patch.
- Upstream 7.4 did add the TDM machine-driver work and AudioReach fixes
  (E1-E5), and those are the better implementations to carry.

On the integration side the built topology is now packaged into the
`liuqin-device` RPM at `/usr/lib/firmware/qcom/sm8450/`, so it lives on the
persistent root with the rest of the firmware; the stage-1 initramfs no
longer carries it.
- The UCM profile in `device/gnome-overlay` stays; it is the only thing that
  names the card's mixer elements for PipeWire, and it keeps the amplifier
  gains muted until the calibration path works.
- Long term, submit `liuqin-speakers.m4` to audioreach-topology and the
  resulting binary to `linux-firmware`, and the UCM profile to
  `alsa-ucm-conf`; then the device stops carrying its own copy.

[linux-msm/audioreach-topology]: https://github.com/linux-msm/audioreach-topology

## Integration repo changes that follow

The kernel no longer adapts to the integration tree; these are the places
where the integration tree should follow the kernel:

- The audio topology is built by `tools/build-liuqin-audio-topology.sh` and
  installed by `tools/lib/build-initramfs.sh` into the stage-1 initramfs.  That
  was right when the root was the initramfs itself.  With the persistent
  Fedora root the initramfs is discarded at `switch_root`, so the topology has
  to be installed in the rootfs (`/usr/lib/firmware/qcom/sm8450/`), through
  the device RPM or the image build.  The initramfs should only carry what
  stage 1 needs to mount the root.
- `device/configs/` still holds the Ubuntu-era fragments (snap, AppArmor,
  Waydroid, desktop compatibility) and `liuqin-firstboot.config`.  They are
  not used by the Fedora build any more; delete them so the next person does
  not copy them.  The Fedora base already provides SELinux, PSI and nftables,
  and the per-driver options now live in the kernel's config layer.
- `kernel/source.json` correctly points at kernel-ark and no longer lists
  fragments.  The five-minute "Kernel build" job exists only to keep a
  required status check alive; if the check can be renamed or removed, drop
  the job.
- The UCM profile stays where it is; it is the one piece the distro does not
  provide for this card.

## Known device-fork shortcuts to review before porting

These are in the old tree and should not be carried without a decision.  They
exist because the old tree is where the hardware was brought up, not because
they are the right shape:

- `ktz8866`: a file-scope `ktz_b` pointer mirrors every register write to a
  second chip, and probe order is forced with `-EPROBE_DEFER`.  Two chips on
  one bus are a device-tree fact; prefer describing both and making the
  driver instance-safe, or at least document why the mirror is safe.
- `panel-novatek-nt36532`: the `desc_sel`/`force_fps` parameters and the
  debugfs DCS channel are not carried; the driver is now the upstream one
  plus this panel's data (B13).
- `phy-qcom-qmp-pcie`: the fork's table edits of the shared SM8550 Gen3x2
  config and `lanes = 1` are not needed; the DTS now uses the SM8475 Gen3x1
  config that already has those values (A19).
- `nt36523`: bring-up hacks in the old history (diagnostic attributes that
  read hardware, pen scaling, firmware chosen by panel module).  Keep only
  what the device needs, and keep it out of the input core's fast paths.
- `fpc1264_spi_diag`: the name says diagnostic.  Decide whether the desktop
  needs it at all; if yes, it is a normal misc driver, not a debug interface.
- `pmic_glink` and `fsa4480`: `dev_dbg` bring-up traces.  Keep a few, drop
  the rest; they are not worth a patch on their own.
- `remoteproc`: the SLPI `auto_boot` module parameter is a policy knob.  Check
  whether mainline grew a proper way to hand SLPI to userspace before keeping
  a module parameter.

## Not carried

| item | reason |
|---|---|
| `drivers/input/touchscreen/fts_spi/` (30 files) | Focaltech driver from the downstream tree; no liuqin (or sibling) DTS uses its `st,spi` compatible.  Dead weight here. |
| `arch/arm64/configs/sm8450.config` | never referenced by the old build; superseded by the Fedora layer |
| `sm8475-{pong,diting,yudi}.dts`, `sm8450-xiaomi-cupid.dts` | sibling devices.  Their drivers (`nt37705` panels, `l3-42-02-0a`, `tfa9872`, `wcd9385` path) are a separate series if those boards are ever wanted. |
| `github.com/.../liuqin.yml` from the old tree | the kernel-ark workflow replaces it |
| `README.liuqin.md` | replaced by `rebase-notes.txt` and this file |
| Ubuntu-era integration fragments (snap, AppArmor, Waydroid) | Fedora base already provides SELinux, PSI, nftables and the other entries; nothing to port |

## Adaptation notes

The five real conflicts are where 7.3.6 changed the lines the device patch
touches.  Apply with `git apply -3` and resolve by keeping 7.3.6's structure:

    drivers/gpu/drm/msm/adreno/a6xx_gmu.c
    drivers/gpu/drm/msm/disp/dpu1/dpu_encoder.c   (the disable-order hunk is
                                                   already there, B7 is dropped)
    drivers/gpu/drm/msm/dsi/dsi_host.c
    drivers/power/supply/qcom_battmgr.c
    drivers/tty/serial/qcom_geni_serial.c
    sound/soc/qcom/qdsp6/q6apm.c

`.gitignore` and the qcom `Makefile` conflicts are ours and need no action.

For q6apm, upstream 7.4 has newer versions of the same fixes (E6/E7); try
those before adapting the device patch.

## Verification per commit

- `git apply -3` must be clean or resolved; no fuzz.
- Each commit that touches Kconfig adds its config file in the same commit.
- CI builds the branch; the artifact's `.config` is checked for the
  boot-critical symbols and for the expected module count.
- The device test is a boot to the desktop; each series is validated in
  order, A first, because the display and input series need the platform
  pieces.

## Rebase checklist addition

After rebasing onto a new Fedora base:

1. Re-run `redhat/configs/liuqin-trim.py` against the new base config and the
   current device `.config`; it rewrites the trim files and reports stale
   ones.
2. Re-apply this series with `git apply -3`; the conflict list in
   "Adaptation notes" is where conflicts are expected.
3. Check the boot-critical table still holds in the generated
   `kernel-aarch64-fedora.config` before pushing.
