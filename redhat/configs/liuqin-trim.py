#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Generate the liuqin module-trim files for the Fedora config layers.

The liuqin device only needs a small part of Fedora's driver set.  This script
takes the Fedora aarch64 configuration produced by redhat/configs and the
.config of a known-good mainline liuqin kernel, then writes
"# CONFIG_X is not set" for every driver module that the reference kernel does
not enable.

The result is not merged into .config by hand: the files are written into
redhat/configs/custom-overrides/generic/arm/aarch64, the last layer of
priority.fedora, so build_configs.sh applies them exactly like any other
Fedora config layer.

Only modules (=m) are trimmed.  Disabling Fedora's built-in (=y) drivers would
hit arch/core options: the reference is an arm64 defconfig, not a machine
defconfig, and many of its built-ins are generic platform code.

Usage (from the kernel tree root):

    (cd redhat/configs && ARCH_MACH=aarch64 RHJOBS=$(nproc) \
        ./build_configs.sh kernel fedora)
    python3 redhat/configs/liuqin-trim.py \
        --fedora-config redhat/configs/kernel-aarch64-fedora.config \
        --reference /path/to/known-good-liuqin/.config \
        --layer-dir redhat/configs/custom-overrides/generic/arm/aarch64 \
        --manifest redhat/configs/liuqin-trim.manifest

See rebase-notes.txt for when to regenerate.
"""

import argparse
import pathlib
import re

# Drivers a Fedora user space is expected to use even though the reference
# kernel may not have enabled them: container/virtual networking, USB gadget
# and serial, HIDRAW/uinput, USB audio, device-mapper targets, software RAID
# and zram (Fedora's root uses it as swap).
USERSPACE_KEEP = {
    'IPVLAN', 'VXLAN', 'DUMMY', 'IFB', 'BONDING', 'NET_TEAM', 'OPENVSWITCH',
    'MACVLAN', 'WIREGUARD', 'TUN', 'VETH', 'ZRAM',
    'HIDRAW', 'UINPUT', 'USB_HIDDEV',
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


def trim_symbols(fedora, reference, paths):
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
    return sorted(trimmed), kept


def read_manifest(path):
    if not path or not path.exists():
        return set()
    return set(line.strip() for line in path.read_text().splitlines() if line.strip())


def write_layer(layer_dir, trimmed, manifest_path, dry_run):
    """Write one CONFIG_ file per trimmed symbol, and drop stale ones.

    Files in layer_dir that are not listed in the manifest belong to another
    override (the boot options, a driver commit); they are never touched.
    """
    owned = read_manifest(manifest_path)
    foreign = set()
    for entry in layer_dir.glob('CONFIG_*'):
        if entry.name not in owned:
            foreign.add(entry.name)

    wanted = set(trimmed)
    conflicts = sorted(wanted & foreign)
    if conflicts:
        raise SystemExit(
            'refusing to overwrite other overrides: ' + ', '.join(conflicts))

    stale = sorted(owned - wanted)
    added = 0
    for symbol in sorted(wanted):
        entry = layer_dir / symbol
        text = f'# {symbol} is not set\n'
        if not entry.exists() or entry.read_text() != text:
            added += 1
            if not dry_run:
                entry.write_text(text)
    for symbol in stale:
        entry = layer_dir / symbol
        if entry.exists() and not dry_run:
            entry.unlink()

    if not dry_run:
        manifest_path.write_text('\n'.join(sorted(wanted)) + '\n')

    return added, len(stale), len(foreign)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fedora-config', required=True, type=pathlib.Path)
    parser.add_argument('--reference', required=True, type=pathlib.Path)
    parser.add_argument('--tree', default='.', type=pathlib.Path)
    parser.add_argument('--output', type=pathlib.Path,
                        help='also write a single flat fragment (legacy)')
    parser.add_argument('--layer-dir', type=pathlib.Path,
                        help='write one CONFIG_* file per symbol here')
    parser.add_argument('--manifest', type=pathlib.Path,
                        help='list of files owned by the trim (with --layer-dir)')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()

    fedora = read_config(args.fedora_config)
    reference = read_config(args.reference)
    paths = symbol_paths(args.tree)

    trimmed, kept = trim_symbols(fedora, reference, paths)

    print(f'trimmed modules: {len(trimmed)}')
    print(f'kept Qualcomm/user-space modules: {len(kept)}')

    if args.output:
        header = """# Liuqin device trim fragment, applied by redhat/configs/build_configs.sh.
#
# Rule: a driver module that the known-good mainline liuqin kernel
# (linux-sm8450-liuqin, liuqin-7.3-fedora) does not enable is not needed on
# this device, so it is turned off here.  Drivers that the reference kernel
# enabled as =y or =m keep Fedora's own value, as do the virtual, storage and
# networking drivers a Fedora user space is expected to use and the
# Qualcomm/SM8450 blocks (including names that did not exist when the
# reference config was made).
#
# Regenerate after a rebase with redhat/configs/liuqin-trim.py; see
# rebase-notes.txt.
"""
        lines = [header]
        lines += [f'# {symbol} is not set' for symbol in trimmed]
        args.output.write_text('\n'.join(lines) + '\n')
        print(f'wrote {args.output}')

    if not args.layer_dir:
        return
    if not args.manifest and not args.dry_run:
        raise SystemExit('--layer-dir needs --manifest')

    added, stale, foreign = write_layer(
        args.layer_dir, trimmed, args.manifest, args.dry_run)
    print(f'layer files added or updated: {added}')
    print(f'layer files dropped: {stale}')
    print(f'kept other overrides: {foreign}')
    if args.dry_run:
        print('dry run: nothing written')


if __name__ == '__main__':
    main()
