# sysVoid Waterforce Control — desktop preview

The first desktop prototype is a read-only host monitor. It shows live CPU temperature, utilization, clock, RAM and NVIDIA statistics, with a 320-pixel cyan JARVIS design preview. It does not access USB, require root, stop the service, or change the physical LCD. Missing readings display as unavailable.

On Ubuntu with a graphical session, install Tkinter if necessary:

```sh
sudo apt install python3-tk
python3 -m waterforce_linux.desktop
```

Use `--gpu-index N` to select an NVIDIA device. The normal cooler daemon can remain running. The UI has not yet been visually tested on Ubuntu. Applying native presets from the GUI, hardware status, animation export and privilege separation are future work. The desktop preview is not evidence of support for custom live overlays on the LCD.
