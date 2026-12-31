""" Check that the original Netgear CM1150V path still parses its page. """
import pytest

import ModemCheck

pytest.importorskip('pytimeparse')

# A cut-down, constructed DocsisStatus.htm with the two JavaScript strings
# the scraper looks for (2 downstream channels).
PAGE = (b"<html><script>\n"
        b"function InitDsTableTagValue() {\n"
        b"var tagValueList = '32|1|Locked|QAM256|17|477000000 Hz|2.3|38.9|"
        b"12|3|2|Locked|QAM256|18|483000000 Hz|-1.0|38.1|0|0|';\n"
        b"}\nfunction InitCmIpProvModeTag() {}\n"
        b"function InitTagValue() {\n"
        b"var tagValueList = '0|1|2|3|4|5|6|7|8|9|"
        b"Thu Dec 31 12:00:00 2026|11|12|13|1 days 02:00:00|';\n"
        b"}\nfunction InitUpdateView() {}\n"
        b"</script></html>")


class FakeResponse:
    ok = True
    cookies = {}
    content = PAGE


def test_netgear_page(monkeypatch):
    monkeypatch.setattr(ModemCheck.requests, 'get',
                        lambda *a, **k: FakeResponse())
    freqs, sys_time, uptime = ModemCheck.fetch_netgear('pw')
    assert freqs['477000000 Hz'] == {
        'Channel ID': 17, 'Power': 2.3, 'SNR': 38.9,
        'Correctable Err': 12, 'Uncorrectable Err': 3}
    assert freqs['483000000 Hz']['Power'] == -1.0
    assert uptime == 26 * 3600
