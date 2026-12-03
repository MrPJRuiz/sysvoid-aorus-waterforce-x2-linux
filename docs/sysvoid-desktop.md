# sysVoid Waterforce Control

The desktop shows live host CPU temperature, utilization, clock, RAM and
available NVIDIA statistics. Its cyan JARVIS dial is a desktop design preview.
Missing readings are shown as unavailable. The desktop and LCD Studio can run
alongside the installed cooler monitor without sudo or USB access.

On Ubuntu with a graphical session, install Tkinter and FFmpeg if needed:

```sh
sudo apt install python3-tk ffmpeg
python3 -m waterforce_linux.desktop
```

Use `--gpu-index N` to select an NVIDIA device. Close the window or press Ctrl+C
in the launching terminal. A terminal interrupt exits with status 130.

## LCD Studio

1. Open **LCD Studio**, select **Open media**, and pick a local image, GIF, or video.
   Choose **contain** for black padding or **crop** to fill the square. Enter a
   maximum duration of 1–60 seconds and click **Prepare media**.
2. Click **Play preview** to loop the prepared file in a separate FFplay window.
   Press Q or close the player to return. The preview shows the square video
   frame. The cooler's physical bezel may crop the corners.
3. Click **Export MKV** and choose a new filename. Export copies the exact
   prepared file locally. Existing files are refused.

**Prepare JARVIS loop** produces a four-second cyan dial animation without any
sensor readings. The native `jarvis` preset uses AORUS artwork and real device
telemetry. The protocol documents custom video playback as a separate display
mode, and compositing live telemetry over custom media remains unverified.
Studio has no apply or upload control.

See the [media guide](media.md) for input formats and encoding details.
