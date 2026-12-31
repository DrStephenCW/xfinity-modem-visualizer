# Xfinity Modem Visualizer

Logs the error counters of an Xfinity gateway (XB6, XB7, XB8) every few
minutes and draws a chart of when and on which frequency the errors
happened, so a flaky cable line shows up as a picture instead of a
since-the-last-reboot total.  The original Netgear CM1150V support still
works.

> **Status, December 2026: the Xfinity part does not work, because Xfinity
> has disabled access to the gateway's local admin pages.**  On the real
> gateway this was tried on, http://10.0.0.1 no longer has a login form, only
> a notice to download the Xfinity app.  The gateway appears to accept the
> admin password, then answers "Access Denied!" for every page tried,
> including the one with the channel and error tables.  There is nothing for
> the script to read.  The code is kept in case access comes back, or for a
> gateway that still shows the login form.  To see these numbers, use your
> own modem, such as the Netgear CM1150V that ModemCheck was written for.

## Credit

This project is a fork of
[ModemCheck by Howard Holm (hdholm)](https://github.com/hdholm/ModemCheck),
which did all of the original work: the polling loop, the
error-difference bookkeeping, the data file and the plotly chart.  His
MIT license and copyright notice are kept as they were (see
[LICENSE](LICENSE)).  The Xfinity gateway reader was added on top of his
code.  His original README follows the Xfinity section below.

## Xfinity gateways

### What it reads

The gateway's admin site (the one you get at http://10.0.0.1 in a
browser) has a page at `/network_setup.jst`
(**Gateway > Connection > XFINITY Network**).  After logging in with the
admin user name and password, that page shows three tables, laid out
sideways with one column per channel:

- **Downstream**: Channel ID, Lock Status, Frequency, SNR, Power Level,
  Modulation
- **Upstream**: Channel ID, Lock Status, Frequency, Symbol Rate, Power
  Level, Modulation, Channel Type
- **CM Error Codewords**: Unerrored, Correctable and Uncorrectable
  Codewords per downstream channel

`ModemCheck.py -m xfinity` logs in, reads that page, and records each
locked downstream channel's correctable and uncorrectable counts by
frequency, exactly as it does for the Netgear modem, so
`ModemDisplay.py` charts both the same way.  The OFDM (DOCSIS 3.1)
channel is included.

### Which gateways

This table is what was expected from the gateways' web pages before the
access problem described at the top of this file turned up.

| Gateway | Models | Expected to work |
|---|---|---|
| XB6 | Arris TG3482G, Technicolor CGM4140COM | yes, same RDK-B web pages |
| XB7 | Technicolor CGM4331COM, CommScope TG4482A | yes, same RDK-B web pages |
| XB8 | Technicolor CGM4981COM | yes, but some firmware leaves the tables blank unless the gateway is in bridge mode |

Rogers, Cox, Shaw and Videotron use the same RDK-B gateways and should
work too.  The one real gateway tried so far denied access, so the parser
has only been tested against constructed sample pages in `tests/fixtures/`.

Things the gateways do that the script handles:

- Frequencies are shown as `477 MHz` for normal channels and as a bare
  `693000000` for the OFDM channel; both become `477000000 Hz` style keys.
- Some XB7 firmware repeats the OFDM channel's counters in the column of
  the primary channel.  That column is skipped so errors aren't counted
  twice.
- The codeword counters are 32 bit and can wrap on a noisy channel; a
  wrap is counted as a wrap, not as a reset.
- If the page shows a "System Uptime" line it's used to spot reboots;
  otherwise a reboot is spotted by the counters going backwards.
- The login session is reused between polls.  A wrong password stops
  the polling for 15 minutes at a time so the gateway isn't hammered.

### Running it on Linux (Raspberry Pi OS / Debian / Ubuntu)

1. Clone the repository:

   ```bash
   git clone https://github.com/DrStephenCW/xfinity-modem-visualizer.git
   ```

2. Go into it:

   ```bash
   cd xfinity-modem-visualizer
   ```

3. Install the two libraries it needs (plotly is only for the chart):

   ```bash
   sudo apt install python3-requests python3-plotly
   ```

4. Put the gateway's admin password in a file by itself, on one line:

   ```bash
   nano ~/.xfinity-password
   ```

5. Make that file readable only by you:

   ```bash
   chmod 600 ~/.xfinity-password
   ```

6. Poll the gateway once, with full logging, keeping a copy of the page:

   ```bash
   python3 ModemCheck.py -m xfinity -p ~/.xfinity-password -d ModemData.json --once -vvv --save-page network_setup.html
   ```

   The last lines should say `Data refreshed System Time`.  If it says
   the gateway did not accept the password, check the file from step 4.

7. If step 6 fails with an HTTPS or redirect error, the gateway only
   serves HTTPS with its own certificate.  Run it this way instead:

   ```bash
   python3 ModemCheck.py -m xfinity --url https://10.0.0.1 --insecure -p ~/.xfinity-password -d ModemData.json --once -vvv --save-page network_setup.html
   ```

8. Leave it polling every 5 minutes (Ctrl+C to stop):

   ```bash
   python3 ModemCheck.py -m xfinity -p ~/.xfinity-password -d ModemData.json -l ModemCheck.log -vv
   ```

9. Draw the chart (any time, while step 8 keeps running):

   ```bash
   python3 ModemDisplay.py -d ModemData.json -o xfinity-errors.html -t "Xfinity Packet Errors"
   ```

10. Open `xfinity-errors.html` in a browser.  It needs the
    `plotly.min.js` file written next to it.

### Running it on Windows (PowerShell)

1. Clone the repository:

   ```powershell
   git clone https://github.com/DrStephenCW/xfinity-modem-visualizer.git
   ```

2. Go into it:

   ```powershell
   cd xfinity-modem-visualizer
   ```

3. Install the two libraries it needs (plotly is only for the chart):

   ```powershell
   py -m pip install requests plotly
   ```

4. Put the gateway's admin password in a file by itself, on one line
   (Notepad offers to create the file; say yes, type the password, save):

   ```powershell
   notepad $HOME\.xfinity-password
   ```

5. Poll the gateway once, with full logging, keeping a copy of the page:

   ```powershell
   py ModemCheck.py -m xfinity -p $HOME\.xfinity-password -d ModemData.json --once -vvv --save-page network_setup.html
   ```

6. If step 5 fails with an HTTPS or redirect error, run it this way:

   ```powershell
   py ModemCheck.py -m xfinity --url https://10.0.0.1 --insecure -p $HOME\.xfinity-password -d ModemData.json --once -vvv --save-page network_setup.html
   ```

7. Leave it polling every 5 minutes (Ctrl+C to stop):

   ```powershell
   py ModemCheck.py -m xfinity -p $HOME\.xfinity-password -d ModemData.json -l ModemCheck.log -vv
   ```

8. In a second PowerShell window, in the same folder, draw the chart:

   ```powershell
   py ModemDisplay.py -d ModemData.json -o xfinity-errors.html -t "Xfinity Packet Errors"
   ```

9. Open the chart in your browser:

   ```powershell
   Invoke-Item xfinity-errors.html
   ```

The password file can be saved from Notepad (with or without a byte order
mark) or written with PowerShell's `>`; either is read correctly.

On Linux, to run it as a service instead of step 8 of the Linux steps, use `ModemCheck-xfinity.service`
the same way as the Netgear steps below (it expects the script in
`/usr/local/lib/ModemCheck/` and the password in
`/usr/local/lib/ModemCheck/ModemPassword`).

### Reaching the gateway

The script has to run on a computer that can open the gateway's admin
page.  Check that first in a browser on the same network.  If your own
router sits behind the gateway (gateway in bridge mode), http://10.0.0.1
may not answer; try http://192.168.100.1 and pass it with `--url`.

### If the numbers look wrong

The parser was written from public descriptions of the page, not from a
capture of a real one.  If step 6 says it couldn't read the status page,
or the channels look wrong, the saved `network_setup.html` is what's
needed to fix it.  It may contain your gateway's MAC and IP addresses,
so look it over before posting it anywhere public.

### Tests

```bash
python3 -m pytest
```

## Original README (ModemCheck by Howard Holm)
Simple python scripts to monitor a Netgear CM1150V Cable
Modem. They may or may not work for other Netgear Cable Modems.

Bottom Line Up Front, the scripts to pull the data off the modem, run
that as a Linux server, and display the results are here and use and
installation below has pretty much everything you need.  If you can't
stand seeing the sausage get made, you may want to avoid the rest

Comments and improvements are most welcome, but it's doubtful I'll
spend much more time on this unless circumstances change.  For the
record, since I created this my network performance has been great
so there's very little for it to do.

### Use and Installation

If you have a compatible modem you can query it and display the results
with ModemCheck.py and ModemDisplay.py fire them up with --help
for some basic command line help.

Things you may not already have in your python implemenation that
you'll need.  If you pip install remember you may want to do that
as superuser so that the modules will be available to whatever
user you ultimately use to run the modules. 

1. plotly - which requires pandas.  This is needed by ModemDisplay.
'pip install plotly' On Fedora 33 I simpy used `dnf install
python3-pandas` to get the pandas prequisite, but you should be able
to pip install as well.
2. pytimeparse - needed for some deltatime manipulation.  Again `pip
install pytimeparse` should do the job. 


Steps that work for Linux Fedora 33. Others hosts may vary.

1. `mkdir /usr/local/lib/ModemCheck/` and `mkdir /var/log/ModemCheck/`
2. `cp ModemCheck.py /usr/local/lib/ModemCheck/`
3. Create a file `/usr/local/lib/ModemCheck/ModemPassword` containnig
the password to the modem.  Make sure permissions are restrictive with
`chmod 700 /usr/local/lib/ModemCheck/ModemPassword`
4. `cp ModemCheck.service /etc/systemd/system/`
5. `cp modemcheck.rotate /etc/logrotate.d/modemcheck`
6. `systemctl enable ModemCheck`
7. `systemctl start ModemCheck`

### How the Sausage Gets Made: A Tale of Comcast, Netgear, and Python Hackery.

### Backstory

I have a
[Netgear CM1150V Cable Modem](https://www.netgear.com/home/products/networking/cable-modems-routers/CM1150V.aspx)
on the Comcast, or Xfinity, or whatever the monopolistic entity is
calling itself today, network. It's been a bumpy ride.  Leaving for
another time the stories (yes, more than one) of Comcast installation
fails, today I'll describe a seemingly simple problem with a less than
simple solution.  Because, well, things...

So my cable service had been sketchy for a while, but roughly a
month-and-a-half ago a miracle happened.  Right when I was thinking my
service was so crappy that it was time to bite the bullet and call
Comcast service, it got better. Not just a little better.  Television
pixelated far less; Internet seemed snappier, and most reassuring from
an objective point of view, the statistics on my cable modem's
downstream channel bonding were orders of magnitude better.  Signal to
noise ratios (SNR) went from just barely acceptable to great.  The
same with power levels.  And packet errors dropped to zero - absolute
zero - for weeks at a time.  But, alas, it was too good to last. SNR
and power are still acceptable, but not what they were.  There are
increasely disturbing numbers of packet errors.  Unfortunately, the
CM1150V only reports those as number of correctable and uncorrectable
errors on each frequency since the modem last booted. That's not really
helpfull for registering complaints with Comcast, who I'm sure will be
anxious to "close" intermittent issues as resolved without investigation.

Overall I've been pleased with the CM1150V.  It's triple-play voice
feature works (but only with Comcast.)  After some poking around I've
discovered that both voice ports (RJ11 jacks) on the modem are active
and that one has precedence; picking up that line will disconnect the
other line.  A perfect setup for connecting the alarm system.  I only
have 200 Mb/s cable service because that's the best Comcast can seem
to manage in my neighborhood.  However the modem would support multi-gig
and has LAGG ports to support multiple bonded 1 Gb/s connections.
Because I could, I enabled the LAGG ports to my OPNsense firewall. That
resulted in connection speeds that would drop percipitiously after a
day or so. After far too much troubleshooting I discoverd it's a known,
but obscure, issue with the LAGG ports.  For more see
[here](https://community.netgear.com/t5/Cable-Modems-Routers/CM1150V-LACP-LAGG-Firmware-Issue-Comcast-V2-02-04-and-V2-02-03/td-p/1792853)
Netgear has reportedly fixed that issue, but, in true Comcast
fashion, they won't/haven't pushed the updated firmware to the modems.
I'm sure they're busy.  It's only been *more than a year.*
And like the vast majority of DOCSIS compatible equipment, it can *only*
be updated by Comcast.  Despite being "customer owned" it's still completely
controlled by the cable company.  All this just to provide some background
that maybe I should have expected this journey to be less
straightforward than expected.

#### We'll Call it an Opportunity

I have, from time to time, participated in teaching a Python class for
beginners.  It's mostly geared toward getting people to the point
where they can build some useful scripts for themselves.  It is not
CompSci 101.  But it seemed like this would be a good example to have
laying around of how scratching your own itch with your own script
works.  Fortunately or unfortunately, it turned out to be a really
excellent example of how this really works in practice.

So, aim your broswer at 192.168.100.1, authenticate to the modem, and
a "basic" configuration page is shown.

![CM1150V WebPage][CM1150V-Page]

Click on the "Cable Connection" and a useful page of statistics is
presented. Assuming you only care about the total since the modem last booted.

![CM1150V Cable Status][CM1150V-Status]

The data seems to be in a bunch of HTML tables.  An excellent adventure.
We'll fire up Python with some [BeautifulSoup](https://www.crummy.com/software/BeautifulSoup/bs4/doc/)
and be done in a flash.  So lets take a look at the page source to
see what we really need to scrape.

It's an HTML frame-based page. Well isn't that very 1999.  But a quick
look at that page source and clearly we want the frame produced by
http://192.168.100.1/DocsisStatus.htm - the source of the
interesting frame.  Pop that into Chrome's view-source and ... W.T.F.
That's a LOT of JavaScript for such a simple page.

![view-source page][CM1150V-Data]

So much JavaScript.  They must be using it to reach back to the modem
to get the data to display.  That could be a royal pain to reverse
engineer.  But... W.T.F. again. You would expect that if the data is produced
when the page is being created you would generate HTML directly.
What's happening here, though, is the data is pushed as strings into
the JavaScript code which then parses the strings and stuffs the data
back into the HTML for display.  The JavaScript includes lots of
comments including bugs fixed and what looks like someone trying to
document the strings with example data.  It looks vaguely like this
may all be some odd way of reusing SNMP data, but I'm feeling kind
of nauseated looking at it. Something about how sausage and laws get
made comes to mind.  The data we're looking for is highlighted in
the screenshot.  Note the line-number sidebar, we're almost 300 lines
of mostly JavaScript into this file.

But the news isn't all bad.  Since the strings are static data in the
JavaScript, we don't really need to reverse engineer JavaScript, and
generate callbacks, we just need to find the data in the page.  I was
expecting to use BeautifulSoup, but I guess the re regular expression
module will be called upon instead.  But the Netgear developers have
cleverly given all the strings the same name.  They're just local to
different functions.  And for extra fun, even in those functions, we
have multiple assignments to those string variables - and even more
than once in comments that look very close to the string we need.

Let's start putting some code together.  We'll use the requests module
to get the data from the modem.  That should be simple.  Run the request,
see the 401 authentication error that's requesting HTTPBasicAuth.  Not
ideal from a security standpoint, but nice and simple.  

```python
>>> import requests
>>> page = requests.get('http://192.168.100.1/DocsisStatus.htm')
>>> page
<Response [401]>
>>> page.headers
{'Content-type': 'text/html', 'WWW-Authenticate': 'Basic realm="Netgear"', 'Connection': 'close', 'Pragma': 'no-cache', 'Set-Cookie': 'XSRF_TOKEN=22948532; Path=/'}
```

Except trying to get the page with HTTPBasicAuth doesn't seem to work.
What about that cookie in there.  Hmm. Some cross site request forgery
defense.  OK.  A request to pull that cookie back, pull it out of the headers,
and ask for the page we really want with HTTPBasicAuth AND the cookie.

```python
>>> import requests
>>> from requests.auth import HTTPBasicAuth
>>> page = requests.get('http://192.168.100.1/',auth=HTTPBasicAuth('admin', 'A password'))
>>> jar = page.cookies
>>> page = requests.get('http://192.168.100.1/DocsisStatus.htm', cookies=jar, auth=HTTPBasicAuth('admin', 'A password'))
>>> page.ok
True
>>> page.content
b'\xef\xbb\xbf<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Transitional//EN" ...
```

Success.  We have page data. Some trial and error, and we have the string for
the regular expression parser from our page content

```python
>>> re.search(b'InitDsTableTagValue.*vartagValueList = \'32[|](.*)\';.*function InitCmIpProvModeTag',page.content, re.DOTALL)
```

The data is a little messy, but a little simple manipulation
and it's all nice and cozy in a dict.  It seems like there should be a
more elegant way, that I'll probably think of later, but the string
has the data colated by channel number, and I'd really rather deal
with it by frequency.  Since frequency is far from the first thing in
the list of channel data, I'm going to wind up storing partial results
until we get it, so we may as well, just store the whole thing by
channel number and then traverse that data storing it differently.
Not great for our runtime efficiency, but it doesn't need to be
**that** fast.  Since we're traversing the data anyway, let's report
anomalous SNR and Power values while we're doing that.  I suppose we
should store the anomolies for later analysis, but at the moment, just
noting them in output is fine.

So that was a lot of work, but now we have... well, nothing more than
was originally displayed.  But it's in a data structure.  Good start.
Since we want to have some resolution on the time of the errors, we'll
need to do this frequently - every five minutes for example.  But if
we store all the numbers from all those runs, that's going to be a lot
of data, and a lot of hard to parse data.  Remember the counters get
reset to zero on a modem reboot, so they'll be going (mostly) up, and
sometimes down.  Better to keep just the differences.  So we'll need
to keep the previous run's data to compare.  In retrospect, perhpas we
should have just grabbed the time on the local box and used that.  But
it seemed like having the time the modem last rebooted would be
useful.  If the numbers change for some other reason, maybe there's
another problem.  I'm not positive, but I think if the modem
completely looses connection it also resets the counters.  And there's
the reboot time right there at the bottom of the page!  Don't see it?
There's the current system time and there's the time since last
reboot.  Simple math.

We wish it were simple.  That information isn't really at the bottom of
the HTML page.  You guessed it.  Burried in a JavaScript string set
statically in the page JavaScript.  So another round of regular
expression building.  Now it's just math... but no.  Even though those
are provided as raw data to the JavaScript which could then do
anything to them, they're coded in as strings.  A date time string
with no timezone information.  Look up at the wall clock, and yup,
it's local time - as set by Comcast.  No user control for timezone.
So it's ambiguous local time - especially during daylight savings time
changes.  Yea.

So we'll look into the Python time functions.  A more wretched hive of
scum and villany... or something like that.  So import the time
module.  Oh, and that doesn't handle "time deltas" like "1 hour ago",
but we have a time delta for the uptime of the cable modem.  So we'll
need timedelta from the datetime module.  And for maximum fun, the
built-in libraries have a way to create a human readable time delta,
but not a way to get back from human readable to some canonical time
delta.  So we need timeparse from the pytimeparse module.  pip install
pytimeparse and we're getting close.  Now a few manipulations and
we're there.

```python
>>> boot_data = re.search(b'InitTagValue.*var tagValueList = \'(.*)\';.*function InitUpdateView', page.content, re.DOTALL)
>>> boot_list = boot_data.group(1).split(b'|')
>>> sys_time = int(time.mktime(time.strptime((boot_list[10].decode('utf-8')))))
>>> uptime = timeparse(boot_list[14].decode('utf-8'))
```
and, of course,
```python
boot_time = sys_time - uptime
```
and we can check with

```python
print(f'Modem Rebooted at {time.asctime(time.gmtime(boot_time))} Currently up {timedelta(seconds=uptime)}')
```

And the rest is really fluff.  Save the (sometimes intermediate)
result data as json for use by a reporting script and when the script
needs to restart.  Trivial with the json module.

And we'll need to get and keep it started.  Enter systemd (on a linux
system) See:
<https://medium.com/@benmorel/creating-a-linux-service-with-systemd-611b5c8b91d6>
and
<https://www.freedesktop.org/software/systemd/man/systemd.unit.html>

We'll put our service in `/etc/systemd/system/ModemCheck.service`
and `mkdir /usr/local/lib/ModemCheck` and put our ModemCheck.py there.

And finally, the point of the exercise was to see the errors as time
series data.  ModemDisplay uses the json module to pull the data from
the store created by ModemCheck.  Although the [plotly](https://plotly.com/python/) module does A
LOT and therefore is a little complicated to get into, it's really
pretty straightforward for simple graphs like ours even though it
produces really amazing ouput.  So a quick cron job to rsync the
resulting html output to a server from time to time and we can easily
track the state of the cable modem over time.

```bash
06 */2 * * * /usr/local/lib/ModemCheck/ModemDisplay.py -d /var/log/ModemCheck/ModemData.json -o /var/log/ModemCheck/ModemData.html && rsync /var/log/ModemCheck/ModemData.html /var/log/ModemCheck/plotly.min.js hholm@holmgrown.com:secure_html/ModemCheck/ && rm -f /var/log/ModemCheck/*.{html,js}
```

Sample results can be seen at <https://holmgrown.com/ModemCheck/> which
is produced by just such a cron job.

[CM1150V-Page]: https://raw.githubusercontent.com/hdholm/ModemCheck/main/CM1150V-Page.png "http://192.168.100.1/"
[CM1150V-Status]: https://raw.githubusercontent.com/hdholm/ModemCheck/main/CM1150V-Status.png "http://192.168.100.1/"
[CM1150V-Data]: https://raw.githubusercontent.com/hdholm/ModemCheck/main/CM1150V-Data.png "view-source://192.168.100.1/DocsisStatus.htm"
