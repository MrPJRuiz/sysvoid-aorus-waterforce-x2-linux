# SPDX-License-Identifier: GPL-3.0-or-later
"""Local image/video conversion and X II media transfer (adapted from RigDeck)."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from .device import CHUNK, Cooler, CoolerError
from .firmware import require_idle

MAX_BYTES = 32 * 1024 * 1024
STILL_FORMATS = ('.png', '.jpg', '.jpeg', '.webp', '.bmp')
VIDEO_FORMATS = ('.gif', '.mp4', '.mkv', '.mov', '.webm')


def validate_name(name):
    if (not name or name in ('.', '..') or any(ord(c) < 32 or c in '/\\:' for c in name)
            or len(name.encode('utf-8')) > 64 or not name.lower().endswith('.mkv')):
        raise ValueError('Use a filename ending in .mkv, at most 64 UTF-8 bytes, without paths/control characters')
    return name


def run_media_tool(args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise RuntimeError(result.stderr[-2000:] or 'Media tool failed')
    return result.stdout


def prepare(source, output, duration=10, fit='contain'):
    source = Path(source).expanduser().resolve(strict=True)
    output = Path(output).expanduser().resolve()
    suffix = source.suffix.lower()
    if not source.is_file() or suffix not in STILL_FORMATS + VIDEO_FORMATS:
        raise ValueError('Expected a local PNG/JPEG/WebP/BMP/GIF/MP4/MKV/MOV/WebM file')
    if not 1 <= duration <= 60:
        raise ValueError('Duration must be 1–60 seconds')
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg or not shutil.which('ffprobe'):
        raise RuntimeError('Install ffmpeg (with libx264) and ffprobe and put them on PATH')
    # Local files only. Exclude playlist demuxers and image sequence expansion.
    args = [ffmpeg, '-nostdin', '-v', 'error', '-n', '-protocol_whitelist', 'file,pipe',
            '-format_whitelist', 'image2,gif,mov,matroska']
    if suffix in STILL_FORMATS:
        args += ['-f', 'image2', '-pattern_type', 'none', '-loop', '1']
    if fit == 'contain':
        vf = 'scale=320:320:force_original_aspect_ratio=decrease:out_range=tv,pad=320:320:(ow-iw)/2:(oh-ih)/2:black'
    elif fit == 'crop':
        vf = "crop='min(iw,ih)':'min(iw,ih)',scale=320:320:flags=lanczos:out_range=tv"
    else:
        raise ValueError('fit must be contain or crop')
    args += ['-i', str(source), '-t', str(duration), '-map', '0:v:0', '-vf',
             vf + ',setsar=1,fps=25,format=yuv420p', '-an', '-sn', '-dn', '-map_metadata', '-1',
             '-c:v', 'libx264', '-color_range', 'tv', '-threads', '2', '-profile:v', 'main', '-level', '3.1',
             '-b:v', '1000k', '-bf', '0', '-f', 'matroska', str(output)]
    run_media_tool(args)
    validate_encoded(output)


def validate_encoded(path):
    path = Path(path).resolve(strict=True)
    if not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError('Encoded media must be 1 byte–32 MiB')
    probe = shutil.which('ffprobe')
    if not probe:
        raise RuntimeError('ffprobe is required')
    data = json.loads(run_media_tool([probe, '-v', 'error', '-protocol_whitelist', 'file,pipe',
                                     '-show_streams', '-show_format', '-of', 'json', str(path)]))
    streams = data.get('streams', [])
    if len(streams) != 1:
        raise ValueError('Expected one video stream without audio')
    v = streams[0]
    if (v.get('codec_name') != 'h264' or v.get('width') != 320 or v.get('height') != 320
            or v.get('has_b_frames') != 0 or v.get('pix_fmt') != 'yuv420p'
            or v.get('profile') != 'Main' or v.get('level') != 31
            or v.get('r_frame_rate') != '25/1'
            or 'matroska' not in data.get('format', {}).get('format_name', '')
            or not 0 < float(data.get('format', {}).get('duration', 0)) <= 60.1):
        raise ValueError('Expected 320x320/25fps Main@3.1 H.264 MKV, yuv420p, no B-frames, duration <=60s')
    return path.read_bytes()


def list_media(c):
    c.send(b'\xf3\x02')
    time.sleep(.5)
    count = c.query(b'\xf4\x02', match=2)[3]
    if count > 250:
        raise RuntimeError('Invalid media count')
    return [c.query(bytes([0xf5, 2, i]), match=3)[6:].split(b'\0', 1)[0].decode('utf-8')
            for i in range(count)]


def upload(c, data, name, timeout=30):
    validate_name(name)
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError('Invalid media size')
    before = list_media(c)
    if any(n.casefold() == name.casefold() for n in before):
        raise ValueError('That filename already exists; choose a different name')
    if len(before) >= 250 or len(data) + 65536 > c.storage_free_kb() * 1024:
        raise ValueError('Not enough storage on cooler')
    size = len(data).to_bytes(4, 'big')
    encoded = name.encode('utf-8')
    c.send(b'\xf1\x01' + size + bytes([len(encoded) + 1]) + encoded)
    time.sleep(.01)
    for off in range(0, len(data), CHUNK):
        part = data[off:off+CHUNK]
        c.send(bytes([0xf2, 0xfd if len(part) == CHUNK else len(part) & 255]) + part)
        time.sleep(.003)
    c.send(b'\xf1\x02' + size)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        time.sleep(.5)
        after = list_media(c)
        if name in after:
            if any(n not in after for n in before):
                raise RuntimeError('Existing media list changed unexpectedly')
            return after
    raise TimeoutError('Upload not confirmed in directory; playback was not changed')


def playback_status(c, names=None):
    mode = c.screen_mode()
    names = list_media(c) if names is None else names
    positions = []
    interval = None
    if mode == 7:
        reply = c.query(b'\xfd\x07', match=2)
        interval = reply[3]
        positions = list(reply[4:].split(b'\x00', 1)[0])
    return {
        'mode': mode, 'interval_seconds': interval, 'positions': positions,
        'selected_files': [names[pos - 1] if pos <= len(names) else None for pos in positions],
        'visible_playback_verified': False,
    }


def overlay_status(c, mode, firmware):
    """Report custom-mode flags without changing the display."""
    if mode != 7 or tuple(map(int, firmware.split('.'))) < (2, 0):
        return None
    display = c.query(b'\xdf')[2:54]
    show_text, show_logo, show_cpu_info = c.query(b'\xc1')[2:5]
    return {
        'show_text': show_text,
        'show_aorus_logo': show_logo,
        'show_cpu_info': show_cpu_info,
        'display_zones': [list(display[start:start + 13]) for start in range(0, 52, 13)],
    }


def read_cpu_overlay_flags(c):
    if c.screen_mode() != 7 or tuple(map(int, c.firmware().split('.'))) < (2, 0):
        raise RuntimeError('CPU overlay controls require F2.x or later in custom mode 7')
    flags = c.query(b'\xc1')[2:5]
    if len(flags) != 3 or any(flag not in (0, 1) for flag in flags):
        raise RuntimeError('Unrecognized overlay flags; no settings changed')
    return flags


def write_overlay_flags(c, flags):
    c.send(b'\xc0' + flags)
    time.sleep(.2)
    if c.query(b'\xc1')[2:5] != flags:
        raise RuntimeError(f'Overlay flags did not read back as {list(flags)}')


def restore_overlay_flags(c, flags):
    try:
        write_overlay_flags(c, flags)
    except (OSError, RuntimeError, CoolerError) as exc:
        raise RuntimeError(f'Could not verify restoration of the overlay flags: {exc}') from exc


def set_cpu_overlay(c, visible):
    original = read_cpu_overlay_flags(c)
    requested = original[:2] + bytes([visible])
    changed = requested != original
    if changed:
        try:
            write_overlay_flags(c, requested)
        except (OSError, RuntimeError, CoolerError, KeyboardInterrupt):
            restore_overlay_flags(c, original)
            raise
    return {'show_cpu_info': visible, 'changed': changed, 'saved': False,
            'visible_change_verified': False}


def test_cpu_overlay(c):
    """Hide CPU information for five seconds, then restore the original flags."""
    original = read_cpu_overlay_flags(c)
    if original[2] == 0:
        raise RuntimeError('CPU information is already disabled; no settings changed')
    hidden = original[:2] + b'\x00'

    print('Watch the LCD now. The test will restore the original flags automatically.', file=sys.stderr, flush=True)
    try:
        write_overlay_flags(c, hidden)
        time.sleep(5)
    finally:
        restore_overlay_flags(c, original)
    return {'cpu_info_hidden_readback': True, 'original_flags_restored': True,
            'saved': False, 'visible_change_verified': False}


def read_test_zones(c):
    """Read the verified model and the two zones used by the LCD tests."""
    if not read_cpu_overlay_flags(c)[2]:
        raise RuntimeError('Show the CPU overlay before running the zone test')
    if c.firmware() != '2.0' or c.model() != 'GP-AORUS WATERFORCE X II 360I':
        raise RuntimeError('The zone probe is limited to the X II 360 ICE with firmware 2.0')
    original = c.query(b'\xdf')[2:54]
    if (len(original) != 52 or any(flag not in (0, 1) for flag in original)
            or original[:13] != bytes([0, 0, 0, 1] + [0] * 9) or any(original[13:26])):
        raise RuntimeError('The zone probe requires only temperature in zone 1 and an empty zone 2')
    return original


@contextmanager
def temporary_display_zones(c, original, requested):
    def write_zones(zones):
        c.send(b'\xe2' + zones)
        time.sleep(.2)
        if c.query(b'\xdf')[2:54] != zones:
            raise RuntimeError('Display zones did not match the requested settings')

    try:
        write_zones(requested)
        yield
    finally:
        try:
            write_zones(original)
        except (OSError, RuntimeError, CoolerError) as exc:
            raise RuntimeError(f'Could not verify restoration of the display zones: {exc}') from exc


def test_cpu_overlay_zone(c):
    """Try zone 2 briefly and restore the complete custom-mode zone table."""
    original = read_test_zones(c)
    requested = bytearray(original)
    requested[3], requested[16] = 0, 1
    print('Watch where the temperature appears. The original zones will be restored automatically.',
          file=sys.stderr, flush=True)
    with temporary_display_zones(c, original, requested):
        time.sleep(5)
    return {'requested_zone': 2, 'original_zones_restored': True, 'saved': False,
            'visible_change_verified': False}


def test_gpu_overlay(c, gpu_index):
    """Try real CPU and NVIDIA temperatures in zones 1 and 2."""
    from .monitor import f2_sensor_payload, read_temperature
    from .sensors import CpuSensors
    from .telemetry import nvidia_metrics

    original = read_test_zones(c)
    sensors = CpuSensors()

    def sample():
        cpu = read_temperature(sensors.temp_path)
        gpu = nvidia_metrics(gpu_index).get('gpu_temp')
        if gpu is None:
            raise RuntimeError(f'NVIDIA GPU {gpu_index} temperature unavailable')
        return cpu, gpu, f2_sensor_payload(cpu, sensors.load(), sensors.freq_mhz(),
                                           extra={'gpu_temp': gpu})

    cpu, gpu, packet = sample()
    requested = bytearray(original)
    # GCC's GPUTemperature mask is 512 (bit 9) in the second 13-byte zone.
    requested[13 + 9] = 1
    c.send(packet)
    print('Watch for CPU temperature on the left and GPU temperature on the right.',
          file=sys.stderr, flush=True)
    with temporary_display_zones(c, original, requested):
        for _ in range(3):
            time.sleep(1.5)
            cpu, gpu, packet = sample()
            c.send(packet)
        time.sleep(1.5)
    return {'cpu_temp_c': cpu, 'gpu_temp_c': gpu, 'gpu_index': gpu_index,
            'original_zones_restored': True, 'saved': False, 'visible_change_verified': False}


def play(c, name):
    names = list_media(c)
    if name not in names:
        raise ValueError('Filename not found on cooler')
    # GCC activates the target layout and waits before updating its carousel.
    c.send(b'\xfb\x0a\x07')  # screen-mode loop contains only Custom GIF
    c.send(b'\xe7\x07\x00')
    time.sleep(.2)
    # Resolve the position in the active layout's order without rewriting it.
    names = list_media(c)
    if name not in names:
        raise RuntimeError('Filename disappeared after activating custom mode')
    position = names.index(name) + 1
    c.send(bytes([0xf6, 7, 10, position]))
    time.sleep(.1)

    def check(phase, names=None):
        status = playback_status(c, names)
        # The interval controls switching between clips. A one-clip loop can
        # report a different interval on the 360 ICE without changing selection.
        if (status['mode'] != 7 or status['positions'] != [position]
                or status['selected_files'] != [name]):
            raise RuntimeError(f'Playback selection {phase} did not match {name!r}: {status}')
        return status

    check('before Apply/Save', names)
    # Firmware can echo staged settings before Apply/Save.
    c.save()
    time.sleep(.5)
    return check('after Apply/Save (already sent once)')


@contextmanager
def idle_device(manage_service):
    stopped = []
    try:
        if manage_service:
            if os.geteuid() != 0:
                raise PermissionError('--manage-service requires root')
            for service in ('waterforce-monitor', 'waterforce-linux'):
                if subprocess.run(['systemctl', 'is-active', '--quiet', service]).returncode == 0:
                    # Register first so an interrupted stop also attempts restoration.
                    stopped.append(service)
                    subprocess.run(['systemctl', 'stop', service], check=True, timeout=30)
        require_idle()
        with Cooler() as c:
            yield c
    finally:
        for service in reversed(stopped):
            subprocess.run(['systemctl', 'start', service], check=True, timeout=30)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manage-service', action='store_true', help='root: temporarily stop/resume active temperature service')
    sub = p.add_subparsers(dest='action', required=True)
    sub.add_parser('list')
    status = sub.add_parser('playback-status', help='read media order and selection without changing settings')
    status.add_argument('--overlay', action='store_true', help='read custom-mode display and visibility flags')
    sub.add_parser('test-cpu-overlay', help='hide CPU information briefly, then restore without saving')
    sub.add_parser('test-cpu-overlay-zone', help='try zone 2 briefly, then restore without saving')
    gpu = sub.add_parser('test-gpu-overlay', help='try CPU left and NVIDIA GPU right, then restore')
    gpu.add_argument('--gpu-index', type=int, default=0)
    overlay = sub.add_parser('cpu-overlay', help='show or hide CPU information without saving')
    overlay.add_argument('visibility', choices=('show', 'hide'))
    temp = sub.add_parser('temperature', help='return to live CPU temperature')
    convert = sub.add_parser('prepare', help='offline conversion, no USB access')
    convert.add_argument('source')
    convert.add_argument('output')
    send = sub.add_parser('upload', help='convert and upload, preserving existing files')
    send.add_argument('source')
    send.add_argument('--name', required=True)
    send.add_argument('--encoded', action='store_true', help='already prepared MKV; validate without conversion')
    send.add_argument('--play', action='store_true')
    for cmd in (convert, send):
        cmd.add_argument('--duration', type=float, default=10, help='maximum seconds, default 10, max 60')
        cmd.add_argument('--fit', choices=['contain', 'crop'], default='contain')
    show = sub.add_parser('play')
    show.add_argument('name')
    args = p.parse_args(argv)
    if args.action == 'test-gpu-overlay' and args.gpu_index < 0:
        p.error('--gpu-index must be nonnegative')
    if args.action == 'prepare':
        prepare(args.source, args.output, args.duration, args.fit)
        print(json.dumps({'prepared': str(args.output)}))
        return
    if args.action == 'upload':
        validate_name(args.name)
        # Conversion completes before pausing the temperature service.
        if args.encoded:
            data = validate_encoded(args.source)
        else:
            with tempfile.TemporaryDirectory(prefix='waterforce-media-') as temp:
                output = Path(temp) / 'prepared.mkv'
                prepare(args.source, output, args.duration, args.fit)
                data = validate_encoded(output)
    with idle_device(args.manage_service) as c:
        if args.action == 'list':
            result = {'files': list_media(c), 'free_kb': c.storage_free_kb(), 'mode': c.screen_mode()}
        elif args.action == 'playback-status':
            names = list_media(c)
            result = {'model': c.model(), 'firmware': c.firmware(),
                      'files': names, **playback_status(c, names)}
            if args.overlay:
                result['overlay'] = overlay_status(c, result['mode'], result['firmware'])
        elif args.action == 'test-cpu-overlay':
            result = test_cpu_overlay(c)
        elif args.action == 'test-cpu-overlay-zone':
            result = test_cpu_overlay_zone(c)
        elif args.action == 'test-gpu-overlay':
            result = test_gpu_overlay(c, args.gpu_index)
        elif args.action == 'cpu-overlay':
            result = set_cpu_overlay(c, args.visibility == 'show')
        elif args.action == 'temperature':
            from .__main__ import display_temperature
            result = display_temperature(c, True)
        elif args.action == 'upload':
            files = upload(c, data, args.name)
            result = {'uploaded': args.name, 'bytes': len(data), 'playing': args.play, 'files': files}
            if args.play:
                result['playback'] = play(c, args.name)
        else:
            result = {'playing': args.name, 'saved': True, 'playback': play(c, args.name)}
    print(json.dumps(result, ensure_ascii=False))
