from contextlib import nullcontext, redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import Mock, patch
from waterforce_linux import media
from waterforce_linux.device import CHUNK


class FakeCooler:
    def __init__(self):
        self.sent = []
        self.names = ['original.mkv']
        self.pending = None
        self.free = 40000
        self.position = 0
        self.interval = 10
        self.mode = 1
        self.saved = False
        self.commit = True
    def send(self, p):
        self.sent.append(p)
        if p[:2] == b'\xf1\x01': self.pending = p[7:].decode()
        if p[:2] == b'\xf1\x02' and self.commit: self.names.append(self.pending)
        if p[:2] == b'\xf6\x07': self.position = p[3]
        if p[0] == 0xe7: self.mode = p[1]
    def query(self, p, match=1):
        if p[0] == 0xf4: return b'\x99\xf4\x02' + bytes([len(self.names)])
        if p[0] == 0xf5: return b'\x99' + p + bytes(2) + self.names[p[2]].encode() + bytes(1)
        if p[0] == 0xfd: return bytes([0x99, 0xfd, 7, self.interval, self.position, 0])
        raise AssertionError(p)
    def storage_free_kb(self): return self.free
    def screen_mode(self): return self.mode
    def save(self): self.saved = True


@patch('waterforce_linux.media.time.sleep')
class MediaTests(unittest.TestCase):
    def test_chunks_and_existing_media_preserved(self, sleep):
        for n in (1, CHUNK, CHUNK + 1, CHUNK * 2):
            c = FakeCooler()
            media.upload(c, b'x' * n, 'new.mkv')
            packets = [p for p in c.sent if p[0] == 0xf2]
            self.assertEqual(b''.join(p[2:] for p in packets), b'x' * n)
            self.assertEqual(len(packets), (n + CHUNK - 1)//CHUNK)
            self.assertEqual(packets[-1][1], 0xfd if n % CHUNK == 0 else (n % CHUNK) & 255)
            self.assertIn(b'\xf1\x02' + n.to_bytes(4, 'big'), c.sent)
            self.assertEqual(c.names, ['original.mkv', 'new.mkv'])
            self.assertEqual(c.mode, 1)
    def test_refuse_overwrite_and_low_space(self, sleep):
        for name, free in [('ORIGINAL.mkv', 40000), ('new.mkv', 0)]:
            c = FakeCooler(); c.free = free
            with self.assertRaises(ValueError): media.upload(c, b'x', name)
            self.assertFalse(any(p[0] in (0xf1, 0xf2) for p in c.sent))
    def test_invalid_names_never_access_device(self, sleep):
        for name in ('../x.mkv', 'x\n.mkv', 'B:x.mkv', 'x.gif', 'a'*65+'.mkv'):
            c = FakeCooler()
            with self.assertRaises(ValueError): media.upload(c, b'x', name)
            self.assertEqual(c.sent, [])
    def test_failed_transfer_never_commits(self, sleep):
        c = FakeCooler(); original = c.send
        def fail(p):
            if p[0] == 0xf2: raise IOError('write failed')
            original(p)
        c.send = fail
        with self.assertRaises(IOError): media.upload(c, b'x', 'new.mkv')
        self.assertFalse(any(p[:2] == b'\xf1\x02' for p in c.sent))
    def test_unconfirmed_upload_times_out(self, sleep):
        c = FakeCooler(); c.commit = False
        with self.assertRaises(TimeoutError): media.upload(c, b'x', 'new.mkv', timeout=0)
        self.assertEqual(c.mode, 1)
    def test_play_uses_position_without_reorder_or_delete(self, sleep):
        c = FakeCooler(); c.names.append('new.mkv')
        media.play(c, 'new.mkv')
        self.assertEqual(c.position, 2)
        self.assertTrue(c.saved)
        self.assertFalse(any(p[0] in (0xf0, 0xfe) for p in c.sent))
    def test_activate_custom_mode_before_selecting_in_its_order(self, sleep):
        c = FakeCooler()
        with patch.object(media, 'list_media', side_effect=[
                ['original.mkv', 'new.mkv'], ['new.mkv', 'original.mkv'],
                ['new.mkv', 'original.mkv']]):
            media.play(c, 'new.mkv')
        self.assertEqual(c.sent, [b'\xfb\x0a\x07', b'\xe7\x07\x00',
                                  b'\xf6\x07\x0a\x01'])

    def test_read_only_status_maps_positions_and_reports_unknown_slots(self, sleep):
        c = FakeCooler()
        c.mode = 7
        c.position = 1
        status = media.playback_status(c)
        self.assertEqual(status['selected_files'], ['original.mkv'])
        self.assertFalse(status['visible_playback_verified'])
        c.position = 3
        self.assertEqual(media.playback_status(c)['selected_files'], [None])
        self.assertEqual(c.sent, [b'\xf3\x02'] * 2)
        self.assertFalse(c.saved)

    def test_single_clip_accepts_device_reported_interval(self, sleep):
        c = FakeCooler()
        c.interval = 5
        with patch.object(c, 'save', wraps=c.save) as save:
            status = media.play(c, 'original.mkv')
        self.assertEqual(status['interval_seconds'], 5)
        self.assertEqual(status['selected_files'], ['original.mkv'])
        save.assert_called_once()

    def test_status_command_includes_device_identity_without_saving(self, sleep):
        c = FakeCooler()
        c.mode = 7
        c.position = 1
        with patch.object(media, 'idle_device', return_value=nullcontext(c)), \
                patch.object(c, 'model', create=True, return_value='WATERFORCE X II 360I'), \
                patch.object(c, 'firmware', create=True, return_value='2.0'), \
                redirect_stdout(StringIO()) as out:
            media.main(['playback-status'])
        status = json.loads(out.getvalue())
        self.assertEqual(status['model'], 'WATERFORCE X II 360I')
        self.assertEqual(status['firmware'], '2.0')
        self.assertEqual(status['selected_files'], ['original.mkv'])
        self.assertEqual(c.sent, [b'\xf3\x02'])
        self.assertFalse(c.saved)

    def test_overlay_reads_vendor_flags_and_four_display_zones(self, sleep):
        c = Mock()
        flags = bytes([0, 0, 0, 1] + [0] * 48)
        c.query.side_effect = [b'\x99\xdf' + flags, b'\x99\xc1\x00\x01\x01']
        result = media.overlay_status(c, 7, '2.0')
        self.assertEqual(result['show_cpu_info'], 1)
        self.assertEqual(result['show_aorus_logo'], 1)
        self.assertEqual(result['display_zones'][0][3], 1)
        self.assertEqual([len(zone) for zone in result['display_zones']], [13] * 4)
        self.assertEqual([call.args[0] for call in c.query.call_args_list], [b'\xdf', b'\xc1'])
        c.send.assert_not_called()
        c.save.assert_not_called()

    def test_overlay_skips_queries_outside_f2_custom_mode(self, sleep):
        c = Mock()
        self.assertIsNone(media.overlay_status(c, 2, '2.0'))
        self.assertIsNone(media.overlay_status(c, 7, '1.2'))
        c.query.assert_not_called()

    def test_cpu_overlay_toggle_changes_only_cpu_flag_and_skips_noop(self, sleep):
        c = Mock()
        c.screen_mode.return_value = 7
        c.firmware.return_value = '2.0'
        hidden = b'\x99\xc1\x01\x00\x00'
        shown = b'\x99\xc1\x01\x00\x01'
        c.query.side_effect = [hidden, shown, shown, shown, hidden]
        self.assertTrue(media.set_cpu_overlay(c, True)['changed'])
        self.assertFalse(media.set_cpu_overlay(c, True)['changed'])
        self.assertTrue(media.set_cpu_overlay(c, False)['changed'])
        self.assertEqual([call.args[0] for call in c.send.call_args_list],
                         [b'\xc0\x01\x00\x01', b'\xc0\x01\x00\x00'])
        c.save.assert_not_called()

    def test_cpu_overlay_toggle_restores_original_on_bad_readback(self, sleep):
        c = Mock()
        c.screen_mode.return_value = 7
        c.firmware.return_value = '2.0'
        original = b'\x99\xc1\x00\x01\x01'
        c.query.side_effect = [original, original, original]
        with self.assertRaisesRegex(RuntimeError, 'did not read back'):
            media.set_cpu_overlay(c, False)
        c.send.assert_called_with(b'\xc0\x00\x01\x01')
        c.save.assert_not_called()

    def test_overlay_probe_preserves_other_flags_and_restores(self, sleep):
        c = Mock()
        c.screen_mode.return_value = 7
        c.firmware.return_value = '2.0'
        original = b'\x99\xc1\x00\x01\x01'
        hidden = b'\x99\xc1\x00\x01\x00'
        c.query.side_effect = [original, hidden, original]
        result = media.test_cpu_overlay(c)
        self.assertTrue(result['original_flags_restored'])
        self.assertEqual([call.args[0] for call in c.send.call_args_list],
                         [b'\xc0\x00\x01\x00', b'\xc0\x00\x01\x01'])
        c.save.assert_not_called()

    def test_overlay_probe_restores_after_interrupt_or_readback_mismatch(self, sleep):
        original = b'\x99\xc1\x00\x01\x01'
        for failure in (KeyboardInterrupt(), original):
            with self.subTest(failure=failure):
                c = Mock()
                c.screen_mode.return_value = 7
                c.firmware.return_value = '2.0'
                c.query.side_effect = [original, failure, original]
                expected = KeyboardInterrupt if isinstance(failure, KeyboardInterrupt) else RuntimeError
                with self.assertRaises(expected):
                    media.test_cpu_overlay(c)
                c.send.assert_called_with(b'\xc0\x00\x01\x01')
                c.save.assert_not_called()

    def test_zone_probe_preserves_other_zones_and_restores_after_interrupt(self, sleep):
        c = Mock()
        c.screen_mode.return_value = 7
        c.firmware.return_value = '2.0'
        c.model.return_value = 'GP-AORUS WATERFORCE X II 360I'
        original = bytearray(52)
        original[3] = original[30] = 1
        requested = original.copy()
        requested[3], requested[16] = 0, 1
        c.query.side_effect = [b'\x99\xc1\x00\x01\x01', b'\x99\xdf' + original,
                               b'\x99\xdf' + requested, b'\x99\xdf' + original]
        sleep.side_effect = [.2, KeyboardInterrupt(), .2]
        with self.assertRaises(KeyboardInterrupt):
            media.test_cpu_overlay_zone(c)
        self.assertEqual([call.args[0] for call in c.send.call_args_list],
                         [b'\xe2' + requested, b'\xe2' + original])
        c.save.assert_not_called()

    def test_gpu_probe_sends_actual_temperatures_and_restores_only_zones(self, sleep):
        c = Mock()
        original = bytes(52)
        requested = bytearray(original)
        requested[22] = 1
        c.query.side_effect = [b'\x99\xdf' + requested, b'\x99\xdf' + original]
        with patch.object(media, 'read_test_zones', return_value=original), \
                patch('waterforce_linux.sensors.CpuSensors') as sensors, \
                patch('waterforce_linux.monitor.read_temperature', return_value=27), \
                patch('waterforce_linux.telemetry.nvidia_metrics', return_value={'gpu_temp': 35}) as gpu:
            sensors.return_value.load.return_value = 10
            sensors.return_value.freq_mhz.return_value = 1500
            result = media.test_gpu_overlay(c, 2)
        self.assertEqual(result['gpu_temp_c'], 35)
        gpu.assert_called_with(2)
        sent = [call.args[0] for call in c.send.call_args_list]
        self.assertEqual([p for p in sent if p[0] == 0xe2],
                         [b'\xe2' + requested, b'\xe2' + original])
        self.assertEqual([(p[3], p[14]) for p in sent if p[0] == 0xe0], [(27, 35)] * 4)
        c.save.assert_not_called()

    def test_gpu_probe_missing_sensor_does_not_write(self, sleep):
        c = Mock()
        with patch.object(media, 'read_test_zones', return_value=bytes(52)), \
                patch('waterforce_linux.sensors.CpuSensors'), \
                patch('waterforce_linux.monitor.read_temperature', return_value=27), \
                patch('waterforce_linux.telemetry.nvidia_metrics', return_value={}):
            with self.assertRaisesRegex(RuntimeError, 'temperature unavailable'):
                media.test_gpu_overlay(c, 0)
        c.send.assert_not_called()
        c.save.assert_not_called()

    def test_post_save_mismatch_never_retries_save(self, sleep):
        c = FakeCooler()
        with patch.object(c, 'save', wraps=c.save) as save, patch.object(
                c, 'screen_mode', side_effect=[7, 1]):
            with self.assertRaisesRegex(RuntimeError, 'after Apply/Save'):
                media.play(c, 'original.mkv')
        save.assert_called_once()

    def test_readback_failure_does_not_save(self, sleep):
        c = FakeCooler()
        with patch.object(c, 'screen_mode', return_value=1):
            with self.assertRaises(RuntimeError): media.play(c, 'original.mkv')
        self.assertFalse(c.saved)


class ServiceTests(unittest.TestCase):
    def test_service_restored_if_device_open_fails(self):
        with patch.object(media.os, 'geteuid', return_value=0), patch.object(media, 'require_idle'), \
             patch.object(media, 'Cooler', side_effect=IOError('USB')), \
             patch.object(media.subprocess, 'run') as run:
            run.return_value.returncode = 0
            with self.assertRaises(IOError):
                with media.idle_device(True): pass
            calls = [c.args[0] for c in run.call_args_list]
            for name in ('waterforce-monitor', 'waterforce-linux'):
                self.assertIn(['systemctl', 'start', name], calls)
