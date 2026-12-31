""" Tests for the shared bookkeeping that turns counters into new errors. """
import json

import pytest

import ModemCheck


@pytest.fixture(autouse=True)
def fresh_globals():
    ModemCheck.prev_run = 0
    ModemCheck.prev_boot = 0
    ModemCheck.prev_uptime = 0
    ModemCheck.running_data = {}
    yield


def chan(corr, uncorr, snr=38.0, power=1.0):
    return {'Channel ID': 1, 'Power': power, 'SNR': snr,
            'Correctable Err': corr, 'Uncorrectable Err': uncorr}


def test_first_run_records_nothing(tmp_path):
    data = tmp_path / 'data.json'
    new = ModemCheck.update_stats({'477000000 Hz': chan(10, 2)},
                                  1000, 500, str(data))
    assert new == {}
    prev_run, running, boot, uptime = json.loads(data.read_text())
    assert prev_run['477000000 Hz']['Correctable Err'] == 10
    assert running == {}
    assert boot == 500 and uptime == 500


def test_new_errors_are_differences(tmp_path):
    data = str(tmp_path / 'data.json')
    ModemCheck.update_stats({'477000000 Hz': chan(10, 2)}, 1000, 500, data)
    new = ModemCheck.update_stats({'477000000 Hz': chan(15, 2)},
                                  1300, 800, data)
    assert new == {'477000000 Hz': (5, 0)}
    assert ModemCheck.running_data == {'1300': {'477000000 Hz': (5, 0)}}


def test_state_is_reloaded_from_the_data_file(tmp_path):
    data = str(tmp_path / 'data.json')
    ModemCheck.update_stats({'477000000 Hz': chan(10, 2)}, 1000, 500, data)
    ModemCheck.prev_run = 0  # as if the script restarted
    new = ModemCheck.update_stats({'477000000 Hz': chan(11, 3)},
                                  1300, 800, data)
    assert new == {'477000000 Hz': (1, 1)}


def test_reboot_counts_errors_since_boot(tmp_path):
    data = str(tmp_path / 'data.json')
    ModemCheck.update_stats({'477000000 Hz': chan(100, 20)}, 1000, 500, data)
    # Uptime went from 500 to 60: the modem rebooted at 1240
    new = ModemCheck.update_stats({'477000000 Hz': chan(4, 1)},
                                  1300, 60, data)
    assert new == {'477000000 Hz': (4, 1)}


def test_no_uptime_reset_detected_by_counters(tmp_path):
    data = str(tmp_path / 'data.json')
    ModemCheck.update_stats({'477000000 Hz': chan(100, 20)}, 1000, None, data)
    new = ModemCheck.update_stats({'477000000 Hz': chan(4, 1)},
                                  1300, None, data)
    assert new == {'477000000 Hz': (4, 1)}


def test_32_bit_wrap(tmp_path):
    data = str(tmp_path / 'data.json')
    wrap = ModemCheck.XFINITY_COUNTER_WRAP
    ModemCheck.update_stats({'693000000 Hz': chan(wrap - 10, 5)},
                            1000, None, data, wrap)
    new = ModemCheck.update_stats({'693000000 Hz': chan(30, 5)},
                                  1300, None, data, wrap)
    assert new == {'693000000 Hz': (40, 0)}


def test_new_and_vanished_channels(tmp_path):
    data = str(tmp_path / 'data.json')
    ModemCheck.update_stats({'477000000 Hz': chan(10, 2)}, 1000, 500, data)
    new = ModemCheck.update_stats({'483000000 Hz': chan(50, 9)},
                                  1300, 800, data)
    # The old channel is reported as gone; the new one is only baselined
    assert new == {'477000000 Hz': (0, 0)}
    new = ModemCheck.update_stats({'483000000 Hz': chan(52, 9)},
                                  1600, 1100, data)
    assert new == {'483000000 Hz': (2, 0)}


def test_previous_run_is_not_changed_by_later_edits(tmp_path):
    data = str(tmp_path / 'data.json')
    freqs = {'477000000 Hz': chan(10, 2)}
    ModemCheck.update_stats(freqs, 1000, 500, data)
    freqs['477000000 Hz']['Correctable Err'] = 999
    assert ModemCheck.prev_run['477000000 Hz']['Correctable Err'] == 10
