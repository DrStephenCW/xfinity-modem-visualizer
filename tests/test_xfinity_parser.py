""" Parser tests for the Xfinity gateway's network_setup.jst page.

    The fixture pages are constructed samples, not captures from a real
    gateway, so these tests show the parser does what it was designed to
    do; a capture from a real XB6/XB7/XB8 is still needed to confirm the
    design matches the real page.
"""
import os

import pytest

import ModemCheck

FIXTURES = os.path.join(os.path.dirname(__file__), 'fixtures')


def fixture(name):
    with open(os.path.join(FIXTURES, name), 'rb') as f:
        return f.read()


def test_parses_locked_downstream_channels():
    freqs, uptime = ModemCheck.parse_xfinity_page(
        fixture('xfinity_network_setup_sample.html'))
    # 13, 14, 15 and the OFDM channel 33.  17 is not locked and 16 only
    # repeats the OFDM channel's counters (the XB7 quirk).
    assert sorted(freqs) == ['477000000 Hz', '483000000 Hz',
                             '489000000 Hz', '693000000 Hz']
    assert freqs['477000000 Hz'] == {
        'Channel ID': 13, 'Power': 2.1, 'SNR': 38.9,
        'Correctable Err': 22, 'Uncorrectable Err': 3}
    assert freqs['489000000 Hz']['Power'] == -0.4
    assert freqs['489000000 Hz']['Uncorrectable Err'] == 97
    assert freqs['693000000 Hz']['Channel ID'] == 33
    assert freqs['693000000 Hz']['Correctable Err'] == 171402318
    assert uptime == 21 * 86400 + 18 * 3600 + 43 * 60 + 24


def test_upstream_table_is_not_mistaken_for_downstream():
    freqs, _ = ModemCheck.parse_xfinity_page(
        fixture('xfinity_network_setup_sample.html'))
    assert '16000000 Hz' not in freqs


def test_codewords_matched_by_position_without_channel_ids():
    page = b'''<table>
      <tr><th>Index</th><td>1</td><td>2</td></tr>
      <tr><th>Lock Status</th><td>Locked</td><td>Locked</td></tr>
      <tr><th>Frequency</th><td>609 MHz</td><td>615 MHz</td></tr>
      <tr><th>SNR</th><td>37.0 dB</td><td>36.5 dB</td></tr>
      <tr><th>Power Level</th><td>-3.1 dBmV</td><td>-3.4 dBmV</td></tr>
      <tr><th>Modulation</th><td>256 QAM</td><td>256 QAM</td></tr>
    </table>
    <table>
      <tr><td>Unerrored Codewords</td><td>100</td><td>200</td></tr>
      <tr><td>Correctable Codewords</td><td>1,234</td><td>5</td></tr>
      <tr><td>Uncorrectable Codewords</td><td>7</td><td>0</td></tr>
    </table>'''
    freqs, uptime = ModemCheck.parse_xfinity_page(page)
    assert freqs['609000000 Hz']['Correctable Err'] == 1234
    assert freqs['609000000 Hz']['Uncorrectable Err'] == 7
    assert freqs['615000000 Hz']['Channel ID'] == 2
    assert uptime is None


def test_login_page_is_recognised():
    assert ModemCheck._looks_like_login_page(
        fixture('xfinity_login_sample.html').decode())
    assert not ModemCheck._looks_like_login_page(
        fixture('xfinity_network_setup_sample.html').decode())


def test_login_page_is_not_parsed_as_stats():
    with pytest.raises(ValueError):
        ModemCheck.parse_xfinity_page(fixture('xfinity_login_sample.html'))


def test_blank_tables_raise_value_error():
    # Some XB8 firmware shows the tables with no numbers in router mode
    page = b'''<table>
      <tr><th>Channel ID</th><td></td></tr>
      <tr><th>Lock Status</th><td></td></tr>
      <tr><th>Frequency</th><td></td></tr>
      <tr><th>SNR</th><td></td></tr>
      <tr><th>Power Level</th><td></td></tr>
    </table>
    <table>
      <tr><td>Correctable Codewords</td><td></td></tr>
      <tr><td>Uncorrectable Codewords</td><td></td></tr>
    </table>'''
    with pytest.raises(ValueError):
        ModemCheck.parse_xfinity_page(page)


@pytest.mark.parametrize('text,expected', [
    ('477 MHz', '477000000 Hz'),
    ('477.0 MHz', '477000000 Hz'),
    ('693000000', '693000000 Hz'),
    ('693000000 Hz', '693000000 Hz'),
    ('690 - 880 MHz', '690000000 Hz'),
    ('957', '957000000 Hz'),
    ('', None),
    ('0 MHz', None),
])
def test_frequency_key(text, expected):
    assert ModemCheck._frequency_key(text) == expected


@pytest.mark.parametrize('text,expected', [
    ('21 days 18h: 43m: 24s', 21 * 86400 + 18 * 3600 + 43 * 60 + 24),
    ('0 days 0h: 5m: 0s', 300),
    ('3 days 04:05:06', 3 * 86400 + 4 * 3600 + 5 * 60 + 6),
    ('04:05:06', 4 * 3600 + 5 * 60 + 6),
    ('1 day', 86400),
    ('unknown', None),
])
def test_parse_uptime(text, expected):
    assert ModemCheck._parse_uptime(text) == expected


def test_error_message_says_login_page():
    with pytest.raises(ValueError, match='login page'):
        ModemCheck.parse_xfinity_page(fixture('xfinity_login_sample.html'))


def test_error_message_says_javascript():
    page = (b'<html><body><div>Downstream</div>'
            b'<div id="cw">CM Error Codewords</div></body></html>')
    with pytest.raises(ValueError, match='JavaScript'):
        ModemCheck.parse_xfinity_page(page)


# What a real gateway returned for network_setup.jst when not logged in
ACCESS_DENIED = (
    '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">\n'
    '<script type="text/javascript">alert("Access Denied!"); '
    'location.href="../index.jst";</script>\n')
# The notice the same gateway's front page shows instead of a login form
APP_ONLY = (
    '<h3><span>To manage your gateway settings and other features, '
    'please download the</span> <span>Xfinity</span><span> app.</span></h3>')


def test_access_denied_script_means_not_logged_in():
    assert ModemCheck._looks_like_login_page(ACCESS_DENIED)
    assert ModemCheck._alert_text(ACCESS_DENIED) == 'Access Denied!'


def test_alert_text_reads_translated_messages():
    page = '<script>alert($.i18n("Access level is none!"));</script>'
    assert ModemCheck._alert_text(page) == 'Access level is none!'
    assert ModemCheck._alert_text('<p>no script</p>') is None


def test_app_only_notice_is_told_apart_from_login_form():
    assert ModemCheck._is_app_only_page(APP_ONLY)
    assert ModemCheck._looks_like_login_page(APP_ONLY)
    assert not ModemCheck._is_app_only_page(
        fixture('xfinity_login_sample.html').decode())


class _Reply:
    ok = True
    status_code = 200

    def __init__(self, text, history=(), location=None):
        self.text = text
        self.history = list(history)
        self.headers = {'Location': location} if location else {}


@pytest.mark.parametrize('history,expected', [
    ([_Reply('', location='at_a_glance.jst')],
     'seemed to accept the password'),
    ([], 'refused the login'),
])
def test_denied_page_logs_in_once_then_explains(monkeypatch, history,
                                                expected):
    gateway = ModemCheck.XfinityGateway('secret')
    posts = []

    def get(url, **kwargs):
        return _Reply(APP_ONLY if url.endswith('/') else ACCESS_DENIED)

    def post(url, **kwargs):
        posts.append(url)
        return _Reply(ACCESS_DENIED, history)

    monkeypatch.setattr(gateway.session, 'get', get)
    monkeypatch.setattr(gateway.session, 'post', post)
    with pytest.raises(ModemCheck.LoginError, match=expected) as err:
        gateway.status_page()
    assert posts == ['http://10.0.0.1/check.jst']
    assert 'Xfinity app' in str(err.value)
    assert 'secret' not in str(err.value)
