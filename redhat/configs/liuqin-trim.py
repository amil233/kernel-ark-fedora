#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Generate redhat/configs/liuqin-trim.config from a Fedora config.

The liuqin device only needs a small part of Fedora's driver set.  This script
takes the Fedora aarch64 configuration produced by redhat/configs and the
.config of a known-good mainline liuqin kernel, then emits "# CONFIG_X is not
set" for every driver module that the reference kernel does not enable.  The
result is merged by .github/workflows/liuqin.yml after build_configs.sh.

Only modules (=m) are trimmed.  Disabling Fedora's built-in (=y) drivers would
hit arch/core options: the reference is an arm64 defconfig, not a machine
defconfig, and many of its built-ins are generic platform code.

Usage (from the kernel tree root):

    redhat/configs/build_configs.sh (via make or directly)
    python3 redhat/configs/liuqin-trim.py \
        --fedora-config redhat/configs/kernel-aarch64-fedora.config \
        --reference /path/to/known-good-liuqin/.config

See rebase-notes.txt for when to regenerate.
"""

import argparse
import pathlib
import re

# Drivers a Fedora user space is expected to use even though the reference
# kernel may not have enabled them: container/virtual networking, USB gadget
# and serial, HIDRAW/uinput, USB audio, device-mapper targets and software RAID.
USERSPACE_KEEP = {
    'IPVLAN', 'VXLAN', 'DUMMY', 'IFB', 'BONDING', 'NET_TEAM', 'OPENVSWITCH',
    'MACVLAN', 'WIREGUARD', 'TUN', 'VETH', 'HIDRAW', 'UINPUT', 'USB_HIDDEV',
    'SND_USB_AUDIO', 'USB_GADGET', 'USB_CONFIGFS', 'USB_CONFIGFS_NCM',
    'USB_CONFIGFS_ECM', 'USB_CONFIGFS_F_FS', 'USB_F_FS', 'USB_LIBCOMPOSITE',
    'USB_DWC3', 'USB_DWC3_QCOM', 'USB_STORAGE', 'USB_UAS', 'USB_SERIAL',
    'USB_ACM', 'USB_NET_CDCETHER', 'USB_NET_RNDIS_HOST',
    'DM_CRYPT', 'DM_VERITY', 'DM_SNAPSHOT', 'DM_MIRROR',
    'DM_THIN_PROVISIONING', 'DM_CACHE', 'DM_WRITECACHE', 'DM_CLONE',
    'DM_ZERO', 'DM_MULTIPATH', 'DM_DELAY', 'DM_FLAKEY', 'DM_LOG_WRITES',
    'MD_RAID456', 'MD_RAID0', 'MD_RAID1', 'MD_RAID10', 'MD_LINEAR',
    'MD_MULTIPATH',
}

# Qualcomm/SM8450 blocks, including names that did not exist when the reference
# config was made.  Losing a new block would be a silent hardware regression.
HARDWARE_KEYWORDS = (
    'QCOM', 'SM8450', 'SM8475', 'PM8350', 'PM8450', 'PMK8350', 'PMR735A',
    'WCN6855', 'ATH11K', 'FASTRPC', 'GLINK', 'QRTR', 'MHI', 'RPMSG',
    'REMOTEPROC', 'SOUNDWIRE', 'SLIMBUS', 'LPASS', 'WCD', 'CS35L41',
    'NT36', 'NANOSIC', 'KTZ8866', 'ADRENO', 'MSM', 'DISPCC', 'GPUCC',
    'CAMCC', 'TLMM', 'UFS', 'DWC3', 'TYPEC', 'UCSI', 'SPMI', 'RPMH', 'PM8',
    'PON', 'PWRKEY', 'BATTMGR', 'TEE', 'QSEECOM', 'QMP', 'EUSB2',
)


def read_config(path):
    values = {}
    for line in pathlib.Path(path).read_text().splitlines():
        match = re.match(r'^(CONFIG_[A-Za-z0-9_]+)=(.*)$', line)
        if match:
            values[match.group(1)] = match.group(2)
            continue
        match = re.match(r'^# (CONFIG_[A-Za-z0-9_]+) is not set$', line)
        if match:
            values[match.group(1)] = 'n'
    return values


def symbol_paths(tree):
    paths = {}
    for kconfig in pathlib.Path(tree).rglob('Kconfig*'):
        if '.git' in kconfig.parts:
            continue
        try:
            text = kconfig.read_text(errors='replace')
        except OSError:
            continue
        for match in re.finditer(
                r'^\s*(?:menu)?config\s+([A-Za-z0-9_]+)\s*$', text, re.M):
            paths.setdefault(match.group(1), str(kconfig.relative_to(tree)))
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fedora-config', required=True, type=pathlib.Path)
    parser.add_argument('--reference', required=True, type=pathlib.Path)
    parser.add_argument('--output', required=True, type=pathlib.Path)
    parser.add_argument('--tree', default='.', type=pathlib.Path)
    args = parser.parse_args()

    fedora = read_config(args.fedora_config)
    reference = read_config(args.reference)
    paths = symbol_paths(args.tree)

    trimmed = []
    kept = []
    for symbol, value in fedora.items():
        if value != 'm':
            continue
        source = paths.get(symbol[7:], '')
        if not (source.startswith('drivers/') or source.startswith('sound/')):
            continue
        name = symbol[7:]
        if reference.get(symbol) in ('y', 'm'):
            continue
        if (name in USERSPACE_KEEP or
                any(keyword in name for keyword in HARDWARE_KEYWORDS) or
                '/qcom/' in source or '/qualcomm/' in source):
            kept.append(symbol)
            continue
        trimmed.append(symbol)

    header = """# Liuqin device trim fragment, merged after redhat/configs produced the
# Fedora aarch64 configuration.
#
# Rule: a driver module that the known-good mainline liuqin kernel
# (linux-sm8450-liuqin, liuqin-7.3-fedora) does not enable is not needed on
# this device, so it is turned off here.  Drivers that the reference kernel
# enabled as =y or =m keep Fedora's own value, as do the virtual, storage and
# networking drivers a Fedora user space is expected to use and the
# Qualcomm/SM8450 blocks (including names that did not exist when the
# reference config was made).
#
# Built-in (=y) Fedora drivers are not touched.  The reference is an arm64
# defconfig, not a machine defconfig, so blindly disabling its built-ins would
# hit arch/core options.  The module set is what makes the build and the
# artifact large.
#
# Regenerate after a rebase with redhat/configs/liuqin-trim.py; see
# rebase-notes.txt.
"""
    lines = [header]
    lines += [f'# {symbol} is not set' for symbol in sorted(trimmed)]
    args.output.write_text('\n'.join(lines) + '\n')
    print(f'trimmed modules: {len(trimmed)}')
    print(f'kept Qualcomm/user-space modules: {len(kept)}')
    print(f'wrote {args.output}')


if __name__ == '__main__':
    main()
