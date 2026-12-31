#!/usr/bin/env python
#
# ModemCheck.py - A simple script to monitor cable modem error counters.
#                 Originally written for a Netgear CM1150V Cable Modem (it
#                 may or may not work for other Netgear Cable Modems).
#                 Xfinity gateway support (XB6 / XB7 / XB8 and other RDK-B
#                 gateways that serve /network_setup.jst) was added in 2026.
#
# Copyright (c) 2020 Howard Holm
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#
import argparse
import copy
import getpass
import json
import logging
import re
import sys
import time
from datetime import timedelta
from html.parser import HTMLParser
from time import gmtime, mktime, sleep, strftime, strptime

import requests
from requests.auth import HTTPBasicAuth

version = '1.1'

MODEM_TYPES = ('netgear', 'xfinity')
DEFAULT_URLS = {
    'netgear': 'http://192.168.100.1',
    'xfinity': 'http://10.0.0.1',
}

# Xfinity (RDK-B) gateways report 32 bit codeword counters that can wrap
# on a busy, noisy channel.  The Netgear counters are treated as never
# wrapping, which is how the original script behaved.
XFINITY_COUNTER_WRAP = 2 ** 32

prev_run = 0       # Global - retain data between runs to avoid disk read
prev_boot = 0      # Global - retain data between runs to avoid disk read
prev_uptime = 0    # Global - retain data between runs to avoid disk read
running_data = {}  # Global - retain data between runs to avoid disk read
logger = logging.getLogger(__name__)


class LoginError(Exception):
    """ The gateway refused the user name / password. """


def ISO_time(epochtime):
    """  Essentially shorthand for datetime.isoformat() without having to
         import datetime or deal with the vagaries of datetime objects
         when they're otherwise unneeded.
    """
    return strftime('%Y-%m-%dT%H:%M:%SZ', gmtime(epochtime))


# ---------------------------------------------------------------------------
# Netgear CM1150V collector (the original behaviour)
# ---------------------------------------------------------------------------

def fetch_netgear(password, user='admin', base_url=DEFAULT_URLS['netgear']):
    """ Pull the DOCSIS status page from a Netgear CM1150V and return
        (freqs, sys_time, uptime).
        We can't just parse the HTML because for some unfathamable reason
        the data we need is in string arrays in the JavaScript functions.
    """
    # Only the Netgear page needs pytimeparse, so Xfinity users don't
    # have to install it.
    from pytimeparse.timeparse import timeparse

    # A dictionary of dictionaries indexed by channel number of current
    # downstream channel data in form {'status':, 'modulation':, 'channel ID':,
    # 'Frequency':, 'Power':, 'SNR':, 'Correctable Err':, 'Uncorrectable Err':}
    channels = {}

    # get the page of data (and JavaScript) from the modem
    while(1):
        try:
            # I usually wouldn't hard code URLs, but they're hard coded in the
            # modem, so why not. The while loop is because if the modem is
            # rebooting the script aborts unless we "keep trying" until page.ok
            page = requests.get(f'{base_url}/',
                                auth=HTTPBasicAuth(user, password))
            jar = page.cookies
            page = requests.get(f'{base_url}/DocsisStatus.htm',
                                cookies=jar,
                                auth=HTTPBasicAuth(user, password))
        except Exception:
            logger.error('Error(s) trying to access modem URL')
            sleep(30)
            continue
        if page.ok:
            break
        sleep(30)

    # scrape the page.content for the "interesting" downstream channel data
    downstream = re.search(
        b'InitDsTableTagValue.*var tagValueList = \'32[|]' +
        b'(.*)\';.*function InitCmIpProvModeTag', page.content, re.DOTALL)
    if downstream is not None:
        downstream_data = downstream.group(1).split(b'|')
        downstream_data.pop()  # remove extraneous end field
        while downstream_data:
            channel_num = int(downstream_data.pop(0))
            channels[channel_num] = {}
            channels[channel_num][
                'Status'] = downstream_data.pop(0).decode('utf-8')
            channels[channel_num][
                'Modulation'] = downstream_data.pop(0).decode('utf-8')
            channels[channel_num][
                'Channel ID'] = int(downstream_data.pop(0))
            channels[channel_num][
                'Frequency'] = downstream_data.pop(0).decode('utf-8')
            channels[channel_num][
                'Power'] = float(downstream_data.pop(0).decode('utf-8'))
            channels[channel_num][
                'SNR'] = float(downstream_data.pop(0))
            channels[channel_num][
                'Correctable Err'] = int(downstream_data.pop(0))
            channels[channel_num][
                'Uncorrectable Err'] = int(downstream_data.pop(0))
        logger.debug(f'Channels dict: {channels}')
    else:
        logger.error(
            f'Web page contained bogus data: {page.content}')
        raise ValueError('Web page contained bogus status data.')

    # scrape the page.content for the current modem uptime
    boot_data = re.search(
        b'InitTagValue.*var tagValueList = \'(.*)\';.*function InitUpdateView',
        page.content, re.DOTALL)
    if boot_data is not None:
        boot_list = boot_data.group(1).split(b'|')
        # Convert the "Current System Time" to seconds since epoch
        sys_time = int(mktime(strptime((boot_list[10].decode('utf-8')))))
        # Convert the "Uptime" to seconds since epoch
        uptime = timeparse(boot_list[14].decode('utf-8'))
        logger.debug(f'SysTime::{ISO_time(sys_time)}  ' +
                     f'Uptime::{timedelta(seconds=uptime)}')
    else:
        logger.error(f'Web page contained bogus data: {page.content}')
        raise ValueError('Web page contained bogus time data.')

    # Create a frequency vs. channel number based structure
    # We won't need to save everything we have for the channel
    freqs = {}
    for chan_idx in channels:
        chan_dict = channels[chan_idx]
        freqs[chan_dict['Frequency']] = {
            'Channel ID': chan_dict['Channel ID'],
            'Power': chan_dict['Power'],
            'SNR': chan_dict['SNR'],
            'Correctable Err': chan_dict['Correctable Err'],
            'Uncorrectable Err': chan_dict['Uncorrectable Err'],
        }
    return freqs, sys_time, uptime


# ---------------------------------------------------------------------------
# Xfinity gateway collector (XB6 / XB7 / XB8, RDK-B web UI)
# ---------------------------------------------------------------------------

class _TableGrabber(HTMLParser):
    """ Collects every <table> on a page as a list of rows, each row a list
        of the text in its <th>/<td> cells, plus all of the page's text.
        Only the standard library is used, so no BeautifulSoup is needed.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.text = []
        self._tables = []   # stack of tables being built (nested tables)
        self._cell = None   # list of text fragments of the current cell
        self._skip = 0      # inside <script> or <style>

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self._skip += 1
        elif tag == 'table':
            self._tables.append([])
        elif tag == 'tr' and self._tables:
            self._end_cell()
            self._tables[-1].append([])
        elif tag in ('td', 'th') and self._tables:
            self._end_cell()
            if not self._tables[-1]:
                self._tables[-1].append([])
            self._cell = []
        elif tag == 'br':
            self.text.append('\n')
            if self._cell is not None:
                self._cell.append(' ')
        elif tag in ('div', 'p', 'li', 'span'):
            # keep separate pieces of page text apart
            self.text.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self._skip = max(0, self._skip - 1)
        elif tag in ('td', 'th'):
            self._end_cell()
        elif tag == 'table' and self._tables:
            self._end_cell()
            self.tables.append(self._tables.pop())
        elif tag in ('div', 'p', 'li', 'span', 'tr'):
            self.text.append('\n')

    def handle_data(self, data):
        if self._skip:
            return
        self.text.append(data)
        if self._cell is not None:
            self._cell.append(data)

    def _end_cell(self):
        if self._cell is not None and self._tables and self._tables[-1]:
            cell = ' '.join(''.join(self._cell).split())
            self._tables[-1][-1].append(cell)
        self._cell = None


def _label(text):
    """ Normalise a row label: lower case, no trailing colon, single spaces """
    return ' '.join(text.replace(':', ' ').lower().split())


def _table_rows(table):
    """ Turn a table into {row label: [values...]} using the first cell of
        each row as its label.  Later duplicate labels are ignored.
    """
    rows = {}
    for row in table:
        if len(row) < 2:
            continue
        label = _label(row[0])
        if label and label not in rows:
            rows[label] = row[1:]
    return rows


_NUMBER = re.compile(r'[-+]?\d[\d,]*(?:\.\d+)?')


def _number(text):
    """ First number in a cell ('38.6 dB' -> 38.6) or None """
    match = _NUMBER.search(text or '')
    if match is None:
        return None
    return float(match.group(0).replace(',', ''))


def _count(text):
    """ A codeword counter cell as an int, or None """
    value = _number(text)
    return None if value is None else int(value)


def _frequency_key(text):
    """ Turn a gateway frequency cell into the 'NNNNNNNNN Hz' key that the
        Netgear collector (and ModemDisplay.py) use.  The gateways show
        '477 MHz' for SC-QAM channels and '693000000' (no unit) for OFDM.
        A range such as '690 - 880 MHz' is keyed by its lower edge.
    """
    value = _number(text)
    if value is None or value <= 0:
        return None
    lower = text.lower()
    if 'ghz' in lower:
        value *= 1e9
    elif 'mhz' in lower:
        value *= 1e6
    elif 'khz' in lower:
        value *= 1e3
    elif value < 10000:
        # A bare small number has to be MHz; nothing in cable is below 5 MHz
        value *= 1e6
    return f'{int(round(value))} Hz'


def _parse_uptime(text):
    """ Seconds from an uptime string such as '21 days 18h: 43m: 24s',
        '3 days 04:05:06' or '04:05:06'.  None if nothing sensible is found.
    """
    if not text:
        return None
    days = re.search(r'(\d+)\s*d(?:ays?)?\b', text, re.IGNORECASE)
    clock = re.search(r'(\d+):(\d{1,2}):(\d{1,2})(?!\d)', text)
    hours = re.search(r'(\d+)\s*h', text, re.IGNORECASE)
    minutes = re.search(r'(\d+)\s*m(?:in)?', text, re.IGNORECASE)
    seconds = re.search(r'(\d+)\s*s(?:ec)?', text, re.IGNORECASE)
    total = int(days.group(1)) * 86400 if days else 0
    if clock:
        total += (int(clock.group(1)) * 3600 + int(clock.group(2)) * 60 +
                  int(clock.group(3)))
    elif hours or minutes or seconds:
        total += int(hours.group(1)) * 3600 if hours else 0
        total += int(minutes.group(1)) * 60 if minutes else 0
        total += int(seconds.group(1)) if seconds else 0
    elif not days:
        return None
    return total


def _find_uptime(page_text):
    """ Look for the gateway's 'System Uptime' line in the page text """
    match = re.search(r'(?:System\s+)?Up\s*time\s*:?\s*([^\n]{0,60})',
                      page_text, re.IGNORECASE)
    if match is None:
        return None
    return _parse_uptime(match.group(1))


def _channel_ids(rows, count):
    """ Channel IDs from a 'Channel ID' or 'Index' row, else 1..count """
    for name in ('channel id', 'channel', 'index'):
        if name in rows:
            ids = [_count(v) for v in rows[name][:count]]
            if len(ids) == count and all(i is not None for i in ids):
                return ids
    return list(range(1, count + 1))


def _value(rows, label, col):
    """ rows[label][col], or '' when the row or column is missing """
    values = rows.get(label, [])
    return values[col] if col < len(values) else ''


def describe_page(content, grabber, page_text):
    """ A one-line description of a page the parser couldn't use, to tell
        a login page, a page filled in by JavaScript, blank tables and a
        different layout apart.
    """
    lower = content.lower()
    title = re.search(r'<title[^>]*>(.*?)</title>', content,
                      re.IGNORECASE | re.DOTALL)
    labels = []
    for table in grabber.tables:
        labels.extend(_label(row[0]) for row in table if row and row[0])
    hints = []
    if 'type="password"' in lower or "type='password'" in lower:
        hints.append('it has a password box, so it looks like the login '
                     'page (check the password, or that check.jst is the '
                     'login form on this firmware)')
    if 'codewords' in lower and not grabber.tables:
        hints.append('it mentions codewords but has no tables, so the '
                     'numbers may be filled in by JavaScript')
    elif grabber.tables and not any(_count(c) for t in grabber.tables
                                    for r in t for c in r[1:]):
        hints.append('its tables have no numbers in them (some XB8 '
                     'firmware only fills them in bridge mode)')
    if 'downstream' not in page_text.lower():
        hints.append('the word Downstream is not on it')
    return (f'Page: {len(content)} characters, title '
            f'{" ".join(title.group(1).split()) if title else "none"!r}, '
            f'{len(grabber.tables)} tables, row labels '
            f'{labels[:12]}. ' + ('; '.join(hints) if hints else
                                  'Layout not recognised') + '.' +
            ' The saved page (--save-page) shows what the gateway sent.')


def parse_xfinity_page(content):
    """ Parse the Xfinity gateway's network_setup.jst page.

        Returns (freqs, uptime): freqs is {'NNNNNNNNN Hz': {'Channel ID':,
        'Power':, 'SNR':, 'Correctable Err':, 'Uncorrectable Err':}} for
        each locked downstream channel that has codeword counters, the same
        shape the Netgear collector produces.  uptime is seconds or None if
        the page does not show it.

        The gateway lays its tables out sideways: one row per statistic,
        one column per channel.  The downstream table has 'Lock Status',
        'Frequency', 'SNR', 'Power Level' and 'Modulation' rows; the
        codeword table has 'Unerrored', 'Correctable' and 'Uncorrectable
        Codewords' rows.  The upstream table has no SNR row, which is how
        we tell it from the downstream one.
    """
    if isinstance(content, bytes):
        content = content.decode('utf-8', errors='replace')
    grabber = _TableGrabber()
    grabber.feed(content)
    grabber.close()
    page_text = '\n'.join(' '.join(line.split())
                          for line in ''.join(grabber.text).split('\n'))

    downstream = None
    codewords = None
    for table in grabber.tables:
        rows = _table_rows(table)
        snr_label = next((k for k in rows if k.startswith('snr')), None)
        if (downstream is None and snr_label and 'frequency' in rows and
                any(k.startswith('power') for k in rows)):
            downstream = (rows, snr_label)
        if (codewords is None and 'correctable codewords' in rows and
                'uncorrectable codewords' in rows):
            codewords = rows
    if downstream is None:
        raise ValueError('No downstream channel table found on the page. ' +
                         describe_page(content, grabber, page_text))
    if codewords is None:
        raise ValueError('No codeword (error) table found on the page. ' +
                         describe_page(content, grabber, page_text))

    ds_rows, snr_label = downstream
    power_label = next(k for k in ds_rows if k.startswith('power'))
    ds_ids = _channel_ids(ds_rows, len(ds_rows['frequency']))

    cw_ids = _channel_ids(codewords, len(codewords['correctable codewords']))
    cw_by_id = {}
    for col, chan_id in enumerate(cw_ids):
        cw_by_id[chan_id] = (
            _count(_value(codewords, 'unerrored codewords', col)),
            _count(_value(codewords, 'correctable codewords', col)),
            _count(_value(codewords, 'uncorrectable codewords', col)))

    channels = []
    for col, chan_id in enumerate(ds_ids):
        lock = _value(ds_rows, 'lock status', col).lower()
        if lock and ('not' in lock or 'unlock' in lock):
            continue
        freq = _frequency_key(_value(ds_rows, 'frequency', col))
        counters = cw_by_id.get(chan_id)
        if freq is None or counters is None or None in counters[1:]:
            logger.debug(f'Skipping downstream column {col + 1} '
                         f'(channel {chan_id}): no frequency or counters')
            continue
        channels.append({
            'Channel ID': chan_id,
            'Frequency': freq,
            'OFDM': 'ofdm' in _value(ds_rows, 'modulation', col).lower(),
            'Power': _number(_value(ds_rows, power_label, col)),
            'SNR': _number(_value(ds_rows, snr_label, col)),
            'Counters': counters,
        })

    # Some XB7 firmware repeats the OFDM channel's counters in the primary
    # SC-QAM channel's column.  Don't count those errors twice.
    ofdm_counters = {c['Counters'] for c in channels if c['OFDM']}
    freqs = {}
    for chan in channels:
        if (not chan['OFDM'] and chan['Counters'] in ofdm_counters and
                any(chan['Counters'])):
            logger.info(f'Channel {chan["Channel ID"]} repeats the OFDM '
                        'channel\'s counters - skipping it')
            continue
        freqs[chan['Frequency']] = {
            'Channel ID': chan['Channel ID'],
            'Power': chan['Power'] if chan['Power'] is not None else 0.0,
            'SNR': chan['SNR'] if chan['SNR'] is not None else 0.0,
            'Correctable Err': chan['Counters'][1],
            'Uncorrectable Err': chan['Counters'][2],
        }
    if not freqs:
        raise ValueError('Downstream table had no locked channels')
    return freqs, _find_uptime(page_text)


def _is_app_only_page(text):
    """ True for the notice some gateways serve instead of a login form:
        'To manage your gateway settings ... please download the Xfinity
        app.'
    """
    lower = text.lower()
    return ('to manage your gateway settings' in lower and
            'type="password"' not in lower and
            "type='password'" not in lower)


def _looks_like_login_page(text):
    """ True for anything the gateway sends when we aren't logged in: the
        login form, the app-only notice, or (what network_setup.jst itself
        returns) a tiny page that is only a script saying
        alert("Access Denied!") and sending the browser to index.jst.
    """
    lower = text.lower()
    if 'codewords' in lower:
        return False
    return ('type="password"' in lower or "type='password'" in lower or
            'check.jst' in lower or 'access denied' in lower or
            _is_app_only_page(text))


def _alert_text(text):
    """ The message of the page's alert("...") or alert($.i18n("...")), or
        None.  check.jst answers a refused login with one of these.
    """
    match = re.search(r'''alert\(\s*(?:\$\.i18n\(\s*)?(["'])(.*?)\1''', text)
    return match.group(2) if match else None


class XfinityGateway:
    """ Logs in to the gateway's admin web UI (the same page you get at
        http://10.0.0.1 in a browser) and fetches network_setup.jst, the
        'Gateway > Connection > XFINITY Network' page.  The session is kept
        between polls and only logs in again when the gateway asks.
    """

    def __init__(self, password, user='admin',
                 base_url=DEFAULT_URLS['xfinity'], verify=True, timeout=30):
        self.password = password
        self.user = user
        self.base_url = base_url.rstrip('/')
        self.verify = verify
        self.timeout = timeout
        self.session = requests.Session()
        self.login_reply = None
        self.app_only = False
        self.login_redirected = False

    def _get(self, path):
        return self.session.get(self.base_url + path, timeout=self.timeout,
                                verify=self.verify)

    def login(self):
        # The first page load hands out the session cookie and, on firmware
        # that uses CSRF protection, a csrfp_token cookie that must be
        # posted back with the form.
        front = self._get('/')
        form = {'username': self.user, 'password': self.password}
        token = self.session.cookies.get('csrfp_token')
        if token:
            form['csrfp_token'] = token
        reply = self.session.post(self.base_url + '/check.jst', data=form,
                                  timeout=self.timeout, verify=self.verify)
        # Kept to explain the failure if the status page is still refused
        self.login_reply = _alert_text(reply.text)
        self.app_only = _is_app_only_page(front.text)
        # An accepted login is redirected to the gateway's home page
        self.login_redirected = any(
            'at_a_glance' in r.headers.get('Location', '')
            for r in reply.history)
        logger.debug(f'Login: HTTP {reply.status_code}, gateway message '
                     f'{self.login_reply!r}, app-only front page: '
                     f'{self.app_only}, cookies: '
                     f'{sorted(self.session.cookies.keys())}')

    def _refusal(self):
        """ Why the status page is still refused after logging in """
        said = (f' (it said "{self.login_reply}")' if self.login_reply
                else '')
        if self.app_only:
            return ('The gateway ' +
                    ('seemed to accept the password but still denied its '
                     'status page' if self.login_redirected else
                     'refused the login') + said + '. Its web page has no '
                    'login form, only a notice to use the Xfinity app, so '
                    'its local admin page is probably turned off')
        return ('The gateway did not accept the user name and password' +
                said + '. Check the password file')

    def status_page(self):
        """ The raw network_setup.jst page, logging in if needed """
        page = self._get('/network_setup.jst')
        if not page.ok or _looks_like_login_page(page.text):
            logger.debug('Not logged in (or session expired) - logging in')
            self.login()
            page = self._get('/network_setup.jst')
            if _looks_like_login_page(page.text):
                raise LoginError(self._refusal())
        page.raise_for_status()
        return page.content


_gateways = {}  # one logged-in session per gateway, kept between polls


def fetch_xfinity(password, user='admin', base_url=DEFAULT_URLS['xfinity'],
                  verify=True, save_page=None):
    """ Fetch and parse the Xfinity gateway status page and return
        (freqs, sys_time, uptime).  The gateway's own clock is not used;
        sys_time is this computer's clock.
    """
    key = (base_url, user)
    if key not in _gateways:
        _gateways[key] = XfinityGateway(password, user, base_url, verify)
    gateway = _gateways[key]
    while(1):
        try:
            content = gateway.status_page()
            break
        except LoginError:
            raise
        except Exception as err:
            # The gateway may be rebooting; keep trying like the original
            logger.error(f'Error(s) trying to access gateway URL: {err}')
            sleep(30)
    if save_page:
        with open(save_page, 'wb') as f:
            f.write(content)
        logger.info(f'Saved the raw status page to {save_page}')
    freqs, uptime = parse_xfinity_page(content)
    if uptime is None:
        logger.debug('No uptime on the page; reboots are spotted by the '
                     'counters going backwards')
    return freqs, int(time.time()), uptime


# ---------------------------------------------------------------------------
# Shared bookkeeping: work out new errors since the last poll and save them
# ---------------------------------------------------------------------------

def _delta(now, before, wrap):
    """ now - before, allowing for a counter that wrapped once """
    diff = now - before
    if diff < 0 and wrap and before > wrap // 2:
        diff += wrap
    return diff


def update_stats(freqs, sys_time, uptime, datafile_name, counter_wrap=None):
    """ Compare the current counters with the previous run, record any new
        errors in running_data and save everything to datafile_name.
        uptime may be None when the modem doesn't report it, in which case
        reboots are only noticed by the counters going backwards.
        Returns the new errors found this run, {freq: (correctable,
        uncorrectable)}.
    """
    global prev_run  # holds the previous run version of freqs
    global prev_boot
    global prev_uptime
    global running_data

    # Check for SNR and power outside range while we have the data
    for chan_freq, chan_dict in freqs.items():
        if chan_dict['SNR'] < 36.0:
            logger.warning(f'{ISO_time(sys_time)}: Channel {chan_freq} ' +
                           f'SNR too low: {chan_dict["SNR"]}')
        if abs(chan_dict['Power']) > 7.0:
            logger.warning(f'{ISO_time(sys_time)}: Channel {chan_freq} ' +
                           f' Power too high: {chan_dict["Power"]}')
    logger.debug(f'Frequency dict: {freqs}')

    boot_time = None if uptime is None else sys_time - uptime

    # prev_run is defined from the previous globals run then use it for
    # efficiency  otherwise, pull it from the data file, if no data file
    # then must be new installation
    if not prev_run:
        try:
            # Check to see if we have saved stats stored on disk
            with open(datafile_name, encoding='utf-8') as f:
                (prev_run, running_data, prev_boot, prev_uptime) = json.load(f)
                logger.debug(f'Recovered Prev_run dict: {prev_run}')
                logger.debug(f'Recovered Running dict: {running_data}')
                logger.debug(f'Recovered Previous Boot: {prev_boot}')
                logger.debug(f'Recovered Previous Uptime: {prev_uptime}')
        except IOError:
            # Assume the file doesn't exist
            # initialize prev_run so the compares don't traceback
            prev_run = copy.deepcopy(freqs)
            prev_boot = boot_time if boot_time is not None else 0
            prev_uptime = uptime or 0
            logger.debug(
                'No existing prev_run. Setting prev_run to current data.')
    if boot_time is None:
        # No uptime from the modem, so we can't see a reboot directly
        boot_time = prev_boot
        uptime = 0

    # Sometimes on critical modem errors boot_time moves back a few seconds
    # and there seems to a a one or two second "jitter" in the uptime.
    if boot_time > prev_boot + 2:
        # Error rates must have been reset to zero by a reboot,
        # so baseline every frequency as zero
        prev_run = copy.deepcopy(freqs)
        for channel in prev_run:
            prev_run[channel]['Correctable Err'] = 0
            prev_run[channel]['Uncorrectable Err'] = 0
        logger.info(f'Modem Rebooted at {ISO_time(boot_time)} ' +
                    f'Currently up {timedelta(seconds=uptime)}')
        logger.info(f'Previous boot at {ISO_time(prev_boot)} ' +
                    f'Last up {timedelta(seconds=prev_uptime)}')

    # see if we have any new errors to report/keep track of
    # If the modem sees enough critial errors it will reset without
    # "rebooting" so uptime looks good, even though all the counters
    # have reset.  This is hard to detect, but we do our best.
    for chan_freq in prev_run:
        if chan_freq in freqs:
            new_correctable = _delta(
                freqs[chan_freq]['Correctable Err'],
                prev_run[chan_freq]['Correctable Err'], counter_wrap)
            new_uncorrectable = _delta(
                freqs[chan_freq]['Uncorrectable Err'],
                prev_run[chan_freq]['Uncorrectable Err'], counter_wrap)
            # if any channel goes bad, reset them all and break out
            if new_correctable < 0 or new_uncorrectable < 0:
                logger.info(f'Channel: {chan_freq} Negative errors'
                            ' - resetting previous counters')
                for old_freq in prev_run:
                    prev_run[old_freq]['Correctable Err'] = 0
                    prev_run[old_freq]['Uncorrectable Err'] = 0
                break

    new_data = {}
    for chan_freq in prev_run:
        if chan_freq in freqs:
            new_correctable = _delta(
                freqs[chan_freq]['Correctable Err'],
                prev_run[chan_freq]['Correctable Err'], counter_wrap)
            new_uncorrectable = _delta(
                freqs[chan_freq]['Uncorrectable Err'],
                prev_run[chan_freq]['Uncorrectable Err'], counter_wrap)
            if (new_correctable or new_uncorrectable):
                new_data[chan_freq] = (new_correctable, new_uncorrectable)
        else:
            new_data[chan_freq] = (0, 0)
            logger.info(f'Channel: {chan_freq} no longer utiltized')
            logger.debug(f'Channel: {chan_freq} Freqs keys: ' +
                         f'{list(freqs.keys())}')

    for chan_freq in freqs:
        # A frequency that wasn't in the previous run has no baseline, so
        # its current counters become the baseline for the next run.
        if chan_freq not in prev_run:
            logger.info(f'Channel: {chan_freq} newly utilized - baselining '
                        'its counters')

    if new_data:
        running_data[str(sys_time)] = new_data
        logger.info(f'New errors at {ISO_time(sys_time)}: {new_data}')
    logger.debug(f'Running data now: {running_data}')

    prev_run = copy.deepcopy(freqs)
    prev_boot = boot_time
    prev_uptime = uptime
    with open(datafile_name, 'w', encoding='utf-8') as f:
        json.dump((prev_run, running_data, boot_time, uptime), f)
    logger.debug(f'Data refreshed Boot Time ({boot_time}) ' +
                 f'{ISO_time(boot_time)}')
    logger.debug(f'Data refreshed Uptime ' +
                 f'({uptime}) {timedelta(seconds=uptime)}')
    logger.info(f'Data refreshed System Time ({sys_time}) ' +
                f'{ISO_time(sys_time)}')
    return new_data


def read_password(file_name):
    """ The first line of the password file, without its line ending.
        Copes with files written on Windows: CRLF line endings, a UTF-8
        byte order mark (Notepad) or UTF-16 (PowerShell's > and Out-File).
    """
    with open(file_name, 'rb') as pf:
        raw = pf.read()
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        text = raw.decode('utf-16')
    else:
        text = raw.decode('utf-8-sig')
    lines = text.splitlines()
    return lines[0] if lines else ''


def fetch_stats(password, user='admin', datafile_name='modem_stats.json',
                modem='netgear', url=None, verify=True, save_page=None):
    """ Call the modem and compare statistics to its current set. """
    base_url = url or DEFAULT_URLS[modem]
    if modem == 'xfinity':
        freqs, sys_time, uptime = fetch_xfinity(
            password, user, base_url, verify, save_page)
        wrap = XFINITY_COUNTER_WRAP
    else:
        freqs, sys_time, uptime = fetch_netgear(password, user, base_url)
        wrap = None
    return update_stats(freqs, sys_time, uptime, datafile_name, wrap)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=('A script to monitor the signal quality of a Netgear '
                     'CM1150V cable modem or an Xfinity (XB6/XB7/XB8) '
                     'gateway'),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument('-q', '--quiet', action='store_true',
                        default=None, help='display only critical errors')
    parser.add_argument('-v', '--verbose', action='count', default=None,
                        help='optional multiple increases in logging')
    parser.add_argument('-V', '--version', action='version',
                        version=f'{parser.prog} {version}')
    parser.add_argument('-l', '--log',
                        help='optional log file (will be appended)')
    parser.add_argument('-d', '--datafile', help='file name of data store',
                        default='ModemData.json')
    parser.add_argument('-p', '--passfile',
                        help='specify file to read modem password from')
    parser.add_argument('-m', '--modem', choices=MODEM_TYPES,
                        default='netgear',
                        help='kind of modem or gateway to read')
    parser.add_argument('-u', '--user', default='admin',
                        help='modem or gateway admin user name')
    parser.add_argument('--url',
                        help='modem address (default http://192.168.100.1 '
                        'for netgear, http://10.0.0.1 for xfinity)')
    parser.add_argument('-i', '--interval', type=int, default=300,
                        help='seconds between polls')
    parser.add_argument('--once', action='store_true',
                        help='poll one time and exit (handy for testing)')
    parser.add_argument('--save-page', metavar='FILE',
                        help='xfinity only: save the raw status page to FILE '
                        'each poll, to help fix the parser')
    parser.add_argument('--insecure', action='store_true',
                        help='do not check the HTTPS certificate (the '
                        'gateway\'s own certificate is self-signed)')
    args = parser.parse_args()

    # set up log destination and verbosity from the command line
    logger.setLevel(logging.DEBUG)
    # create formatter
    stamped_formatter = logging.Formatter(
        '%(asctime)s::%(levelname)s::%(name)s::%(message)s')
    unstamped_formatter = logging.Formatter(
        '%(levelname)s:%(name)s:%(message)s')
    if args.log:
        # set up a log file and stderr
        fh = logging.FileHandler(args.log)
        fh.setFormatter(stamped_formatter)
        ch = logging.StreamHandler()
        ch.setFormatter(unstamped_formatter)
        if not args.quiet:
            ch.setLevel(logging.WARNING)
        else:
            ch.setLevel(logging.CRITICAL)
        logger.addHandler(ch)
    elif args.quiet and args.verbose:
        parser.error('Can not have both verbose and quiet unless using a log' +
                     ' file (in which case the quiet applies to the console.)')
    else:
        # file handler is stderr
        fh = logging.StreamHandler()
        fh.setFormatter(unstamped_formatter)
    if args.quiet:
        fh.setLevel(logging.CRITICAL)
    if args.verbose is None:
        # default of error
        fh.setLevel(logging.ERROR)
    elif args.verbose == 1:
        # level up one to info
        fh.setLevel(logging.WARNING)
    elif args.verbose == 2:
        # go for our current max of debug
        fh.setLevel(logging.INFO)
    elif args.verbose >= 3:
        # go for our current max of debug
        fh.setLevel(logging.DEBUG)
    logger.addHandler(fh)

    if args.insecure:
        # Only quiet the warning the user asked for by passing --insecure
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    # Get the modem password
    if args.passfile:
        modem_password = read_password(args.passfile)
    else:
        modem_password = getpass.getpass('Modem Password: ')

    while (1):
        try:
            fetch_stats(password=modem_password, user=args.user,
                        datafile_name=args.datafile, modem=args.modem,
                        url=args.url, verify=not args.insecure,
                        save_page=args.save_page)
        except LoginError as err:
            # Don't hammer the gateway with a bad password; it may lock out
            logger.critical(f'{err}.')
            if args.once:
                sys.exit(1)
            sleep(max(args.interval, 900))
            continue
        except ValueError as err:
            logger.error(f'Could not read the status page: {err}')
            if args.once:
                sys.exit(1)
        if args.once:
            break
        sleep(args.interval)
