# sysVoid Waterforce Linux — development roadmap

This fork retains upstream GPL-3.0-or-later licensing and NOTICE attribution.
Upstream: https://github.com/kiwi1005/aorus-waterforce-x2-linux

## Branch policy
- main: known-good releases; no experimental hardware changes.
- develop: integration after review and automated tests.
- feature branches: isolated changes and pull requests.

## Milestones
1. Driver foundation: robust HID parsing, sensor errors, tests, diagnostics and reconnect behavior.
2. Telemetry: optional NVIDIA/AMD GPU and memory metrics for verified F2.x packets; distinguish unavailable readings from zero, and test byte layout.
3. LCD Studio: native presets, cyan JARVIS live telemetry layout, offline preview and 320x320 animation generation. Live CPU temperature alongside custom playback was observed on X II 360 ICE F2.0. Verify the field controls and model compatibility before exposing overlay settings.
4. Ubuntu GUI: non-root preview and read-only dashboard first, then a narrowly scoped service interface for hardware operations. Avoid running the GUI as root.
5. Cooling/RGB: read-only RPM and mode reporting first; writes only after hardware validation and explicit user selection. Preserve safety behavior and known-good modes.
6. Packaging: reproducible releases, Ubuntu installer, rollback procedure and documentation.

## Hardware validation gate
Test on a WATERFORCE X II 360 ICE before claiming support:
- record model, firmware and USB ID, without sharing serial numbers or private data;
- confirm baseline LCD, CPU temperature, fan and pump RPM;
- validate telemetry under idle/load, service restart and cold boot;
- validate USB disconnect/reconnect and missing sensor behavior with cooling safety in mind;
- check native preset readback and restore the previous display after testing;
- test custom media separately, without deleting existing media or repeatedly writing flash.

Never flash firmware as part of ordinary installation or testing. Never change
fan/pump modes simply to demonstrate a theme. Existing upstream firmware tools
remain separate and unmodified. Software-only tests are not hardware certification.
