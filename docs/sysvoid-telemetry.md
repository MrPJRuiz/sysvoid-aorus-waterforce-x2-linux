# Experimental sysVoid telemetry and LCD preset

The JARVIS preset uses native LCD mode 2, cyan text colors, the live label
JARVIS ONLINE, and rotating CPU temperature/frequency. It preserves the
manufacturer artwork; this is not a custom animated live overlay.

From the source checkout, after testing and installing the matching monitor:

    sudo python3 -m waterforce_linux preset --manage-service apply jarvis

Return to an upstream native preset with:

    sudo python3 -m waterforce_linux preset --manage-service apply temperature

Extended telemetry is disabled by default. The experimental monitor option
`--extended` populates documented F2.0 fields for RAM, NVIDIA temperature,
clock, utilization, power and VRAM utilization, using /proc/meminfo and
nvidia-smi. Select the NVIDIA index with `--gpu-index N` (default 0).
Unavailable host readings remain None until packet encoding, where the
existing protocol uses zero; the LCD cannot distinguish unavailable from
actual zero. Do not enable unsupported LCD widgets. AMD GPU collection and
GPU widget selection have not been implemented. The stock service is unchanged.

Do not run a second monitor against an active service. Do not enable extended
telemetry on production cooling hardware until reviewed and tested with an
appropriate service configuration. NVIDIA collection can take up to one
second per sample and increases the normal CPU telemetry interval; decoupling
the sampling loop is required before enabling it by default.

All hardware operations remain subject to the existing checks and safety
behavior. No changes to firmware or cooling curves are included.
