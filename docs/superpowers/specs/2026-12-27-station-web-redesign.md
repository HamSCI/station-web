# station-web: six places instead of twelve

> **Audience:** contributor
> **Status:** direction decided by Michael, 2026-12-27; one step waits for Rob's review.  No code yet.
> **Goes with:** sigmond's `tasks/plan-station-console.md`, which holds the sign-in, the job service and
> the list of actions.

## What we want, and why

Someone opens the station's page to ask a question.  Is it working?  What can we hear right now?
Did something happen in the ionosphere this morning?  Today the page answers with a menu of twelve
names, and behind each name stands a stack of charts.  The answer often lies in there, but the
reader has to know which product to open and how to read it.

We want the page to answer first and show its evidence second.  We also want fewer places to look.

For instance, a visitor opens Science and reads: "The Sun and the magnetic field are quiet."  Below
that sit the readings and the two charts that say so.

## What we have

**Three entries answer one question.**  Station, Check and Status each tell part of "is it
working?"  A fourth page, System Health, repeats the freshness table from Status.

**Some pages only point elsewhere.**  Five of the sixteen page files say that their contents moved.

**The science pages follow the data products.**  Propagation has six sections, Ionosphere four,
Timing ten and Test signal sixteen.  Test signal draws its own SNR, scintillation and path charts,
apart from the ones on Propagation and Ionosphere.

**Other programs' pages leave the frame.**  Contesting, Magnetometer and ka9q-web open without
station-web's menu, so the reader needs the Back button to return.

**The science pages come from one client.**  station-web grew out of hf-timestd, so its pages show
time stations and timing.  WSPR, FT8, meteor scatter, chirps and aircraft signals fill the station's
store every minute, and station-web shows none of them.

**Some code serves no page.**  No page in station-web calls the five `/api/correlations` addresses.

I don't know how many people read these pages.  In the web logs of AC0G-ND and W2NAF I found no
visits to the science pages, but those logs may cover only a few days of station-web.  Step 1 below
starts a count, so that later choices can rest on more than my reading of the code.

The approved console plan adds restart buttons, logs and settings.  Laid beside today's pages, its
eight areas and the new Listen page would make the menu harder to use, not easier.

## The principle

Every page opens with a sentence that answers its question.  Charts follow as evidence.  Detail
stays one click further down.

Three rules keep the sentences honest:

1. A sentence comes from measured data by a written rule, and links to the chart that shows it.
2. It gives the age of the data.  When the data is old or missing, it says that and claims nothing.
3. It says what we measured, not what we hope.  "FT8 from Europe on 20 meters in the last 15
   minutes" can become "20 meters is open to Europe."  Silence can't become "closed," because
   perhaps nobody transmitted.

## The six places

| Place | Question it answers | What it holds |
|---|---|---|
| **Station** | Is it working, and if not, what do I do? | Station, Check, Status and System Health, as one page |
| **Listen** | What can I hear, and from where? | the new listening app |
| **Contesting** | Where are the bands open? | the FRC dashboard, unchanged |
| **Science** | What do our measurements show? | a page for each client, in four groups |
| **This machine** | What runs here, and how do I change it? | updates, adding a client, receivers, network, disk, backup, remote access |
| **Docs** | How does it work? | Documentation and Commands, with one search box |

A place appears only where the station has something to put in it.  A magnetometer-only station
shows Station, Science, This machine and Docs.

### Station

One sentence at the top: "Working.  Everything has reported within its usual time," or "Two things
need attention."  Then each problem, with what it affects and what to do.  Then four short lines:
receiver, clock, uploads, disk.  The link to ka9q-web stays on this page.  Everything else folds away: the client table, the freshness table,
the registration, the storage ledger and the configuration check.

The sentence must be fresh when the page opens.  Today the client table, the release comparison and
the check get refreshed only when somebody opens the page.  On 2026-12-27 a first visit to AC0G-ND showed
data three days old, and the new data took 26 seconds to come.  So the station should refresh the few
facts behind the sentence on a schedule.  We measure what that costs before we choose how often.

The console plan already puts the fixing action beside each problem.  That fits here without change.

### Listen

This has its own design, which waits for a day of spectrum measurements on AC0G-B1.  In short, a waterfall and a
map stand side by side and show which broadcast stations we can hear now.  It runs as a separate
service, as the FRC dashboard does.  station-web only frames it.

The page opens with what the bands do: "20 meters is open to Europe."  That sentence comes from the
stations we decoded in the last 15 minutes.  When the FT8 recorder has stopped, it says when the band
was last open and claims nothing about now.

### Science

Science gives every client a page, and clients that share a decoder share one.  The front page opens
with the Sun and the magnetic field, because they shape everything we measure.  Below that it lists
the clients in four groups, each with its one sentence.  A station lists only what it runs.

**The front page** begins with a sentence such as "The Sun and the magnetic field are quiet," and
then shows:

- Kp, which measures how much the magnetic field moves, worldwide
- solar flux
- X-rays from NOAA's GOES satellites, and the day's largest flare
- the solar wind's speed, and which way its magnetic field points
- protons
- NOAA's three scales: R for radio blackouts, S for radiation storms, G for geomagnetic storms

Two charts follow, X-rays and Kp over the last 24 hours.  Where the station has a magnetometer, the
page also says whether our own reading agrees.

**These readings already reach the station.**  The FRC dashboard's server fetches all of them from NOAA
and offers one summary at `/api/spacewx`.  From v3.103 every station carries the dashboard.  Science
can read that summary, so nothing new has to call NOAA.  hamsci-physics also fetches Kp and solar
flux for its own models, and a station without the dashboard shows those two alone.  Each reading
shows its age, and an old one says so.  The dashboard fetches only 6 hours of X-rays, so a
24-hour chart needs a small change there, which goes to Nathaniel.

**The event response already watches GOES.**  Every hour wd30 reads NOAA's list of flares.  When a flare
of class M1 or stronger strikes a sunlit path, wd30 orders the enrolled stations to save their
recordings around it.  The front page should show that beside the flare: "M2.3 at 14:30 UTC.  This
station saved its recordings from 13:50 to 16:20."  The station learns this from the orders it
receives.  The list names each flare and its times, not the X-ray level through the day, so the
chart still needs the dashboard's readings.

We write "GOES" and no satellite number.  NOAA changes which satellite it uses; on 2026-12-27 GOES-18
supplied the X-rays.

| Group | Page | Fed by | What it answers |
|---|---|---|---|
| **Time** | Timing | hf-timestd | Which clock do we trust, and how far off could it be? |
| | WWV/H | hf-timestd, hamsci-physics | How do WWV, WWVH, BPM and WWVB arrive here? |
| **Spots** | WSPR | wspr-recorder | Which beacons do we hear, and how strong? |
| | FT8, FT4 and MSK144 | psk-recorder, meteor-scatter | Who do we hear, and from where?  Who came by way of a meteor? |
| **Soundings** | Chirps | chirp-recorder | Which CODAR sweeps do we hear, and with what delays? |
| | HFDL | hfdl-recorder | Which aircraft ground stations do we hear, and with what delay? |
| | Digisonde | digisonde-recorder | What did each sounder's sweep show? |
| | HF-TEC | hf-tec | How many electrons lie along each beacon's path? |
| **Sky and field** | GNSS VTEC | hamsci-physics | How many electrons stand overhead? |
| | Magnetometer | mag-recorder | What did the magnetic field do today? |
| | GRAPE | hamsci-physics | Did yesterday's Doppler data arrive? |

A row of tabs can't hold eleven names on a phone.  A grouped list can, and it takes a twelfth
without a new layout.

**FT8, FT4 and MSK144** share a page.  MSK144 is the mode hams use to bounce signals off meteor
trails.  The same program, jt9, decodes all three, and each spot has the same form: a callsign, a
place, a strength and a time.  The page can show the three together or one alone.  meteor-scatter
keeps recordings only during a Meteor Scatter QSO Party, so the page says when the next party comes
and, during one, how many recordings the station holds.

**Timing** carries over nearly all of today's Timing page.  Three things stay in view:

- "Do the clocks agree?", one bar for each clock, as wide as it could be off
- the registration chart, with its uncertainty shaded, over a day, a week or a month
- the budget

The rest folds under "How we know": the ranked clocks, time from radio alone, steadiness, the
computer's own clock, and which minute WWVB named.

**WWV/H** gathers what now lies across Propagation, Ionosphere and Test signal: signal over the day,
modes and highest usable frequency, Doppler and phase, the path map, time of flight, and the
test-signal analysis.  The first four stay in view.  The rest folds, and nothing gets deleted yet.

TEC moves to GNSS VTEC.  Space weather moves from Ionosphere to the front page of Science.

### One shape for every client

A reader who has learned one page should know them all.  Each page holds the same five parts, in the
same order:

1. **The sentence.**  "237 stations heard in the last hour, most from Europe on 20 meters."
2. **Now.**  The client's activity as it happens, drawn from `smd watch`.  See "Now" below.
3. **The last 24 hours.**  One chart.
4. **Where.**  A map, when the client knows positions.
5. **Is it working?**  Last data, days kept, uploads.  An operator who has signed in finds the
   client's buttons here.

Anything special to a client follows below: an ionogram, a budget, a list of aircraft.

### Now: what `smd watch` shows, on the page

sigmond can already show each client at work.  `smd watch psk` prints one row for every 15 seconds,
with a count for each band.  `smd watch wspr` does the same every two minutes.  The page draws those
same rows as a table, and its controls are the command's own options:

| On the page | In the command |
|---|---|
| Band: 20 m | `--band 20m` |
| Show: the first 5 | `5` |
| Show: everything | `-v` |
| Receiver, where a station has more than one | `--receiver AC0G-B4` |

A client offers only the options its command has.  `wspr` and `psk` take a band; the others don't.

| Page | Command |
|---|---|
| WSPR | `smd watch wspr` |
| FT8 and FT4; MSK144 | `smd watch psk`; `smd watch meteor` |
| Chirps, HFDL, HF-TEC, Magnetometer | `smd watch chirp`, `hfdl`, `hf-tec`, `mag` |
| SuperDARN, where a station runs it | `smd watch superdarn` |
| Timing | `smd timing`, `smd watch gpsdo` |
| Station, uploads | `smd watch uploads` |
| This machine, receivers | `smd watch radiod` |

Digisonde, WWV/H, GNSS VTEC and GRAPE have no watch command, so their pages show a short table instead.

**A new client gets this without a change to station-web.**  Each client already names its watch
command in `deploy.toml`, under `[client_features.watch]`, and says which options it takes.  The text
interface builds its Activity screen from that declaration, and the page can do the same.

**What has to change in sigmond:** `smd watch` prints colored text for people.  The page needs the
same rows as data, so each command gains `--json`: one line for each row.  The text and the data
must come from the same code, or they will drift apart.

**One run serves every reader.**  The station starts a watch when the first reader opens the page,
shares it with the rest, and stops it a minute after the last one leaves.  A station with no readers
does no extra work.

`smd watch chirp` failed on both stations we tried on 2026-12-27.  v3.103 repairs it: every 30
seconds it counts the echoes on each sweep.  chirp-recorder can't yet say which transmitter sent an
echo, only which ones share that sweep, so the Chirps page names no single transmitter and draws no
map.

### The command beside the page

Each display and each button shows the command that does the same thing.  Pick 20 meters and the
first 5, and the line reads `smd watch psk --band 20m 5`.  A reader learns the terminal by using the
page, and someone asking for help can say exactly what they saw.

Two rules keep the line honest:

1. The page builds the line from the same values it runs, so the two can't differ.
2. A test runs every command we show through sigmond's own reader of commands, and fails on one that
   doesn't exist.

### How a new client gets its page

A new client should bring its page along, with no change to station-web.  The console plan has each
client declare its pages in `deploy.toml`.  Here is what stands behind that declaration.

**The client writes a small summary file, and station-web draws it.**  Once a minute the client
writes a file of at most about 200 KB: the facts for the sentence, one day of chart points, and the
positions.  The recent rows come from `smd watch`, so the file leaves them out.  station-web knows how to draw a few standard things: a line, a set of
points on a map, a time-and-frequency grid, a table.

```toml
[[web.panels]]
name = "HFDL"
area = "science"
group = "soundings"
kind = "summary"          # station-web draws it
path = "/var/lib/hfdl-recorder/web/summary.json"
```

Why not let station-web read the clients' data itself?  On AC0G-ND the shared store holds 1.3 GB,
and FT8 alone adds more than 20,000 rows an hour.  A page that searched it for every visitor would
slow the station.  And station-web would need new code each time a client changed its rows.  The
client already holds the last day's results as it makes them.

A client that wants its own page and its own server can still have one, in the shared frame, as the
FRC dashboard does (`kind = "socket"`).

**A client that declares nothing still gets a page.**  sigmond already knows its state, its version,
its last data and its uploads.  station-web shows part 5 alone and says that the client offers no
summary yet.

This adds a section to the client contract, which Rob should review.

### Where each client stands today

I looked at AC0G-ND on 2026-12-27.

| Client | What it has to show |
|---|---|
| wspr-recorder, psk-recorder | thousands of rows an hour, with callsigns, grids and strengths |
| hfdl-recorder | timed signals from ground stations, 233 in about four hours |
| chirp-recorder | arrival rows for each transmitter, and daily phase files |
| mag-recorder | one reading a second since October 7 |
| hamsci-physics | GRAPE and VTEC, which have pages now |
| meteor-scatter | spots, few outside a shower.  None stood among the latest 150,000 rows, about six hours |
| hf-tec | nothing on this station yet; its beacons transmit from Alaska |
| digisonde-recorder | a capture tool and a decoder; the running client comes later |
| superdarn-sounder | nothing on this station yet; it stays optional |

So the first six rows can have full pages, with meteor-scatter's spots beside FT8 and FT4.  HF-TEC
and Digisonde get theirs when they have data, and until then their pages say so.

### Magnetometer

gmag-webui shows live readings, and it starts empty each time it opens.  The station already keeps
more: mag-recorder writes one reading a second to a file for each day.  AC0G-ND holds every day
since October 7, at about 9.5 MB a day, and other programs may read the files.

So mag-recorder can put the last 24 hours in its summary file as one-minute averages, 1,440 points,
and station-web draws them.  The live page stays Dave Witten's and ContinuumLS's
work, and changes inside it go to them.

### This machine, and the buttons

Everyone sees the same pages.  Signing in makes buttons appear on them, beside the facts they
concern.  A client's buttons (Restart, Stop, Settings, Uploads, Logs, Remove) stand in part 5 of its own
page, "Is it working?"  A problem's button stands beside it on Station.

What belongs to no single client goes on one page, This machine: updates, adding a client, each
radiod and its receiver, network, disk, CPU placement, backup, remote access, who has signed in, and
the record of changes.  It has no tabs.  Each item folds open.

A visitor who hasn't signed in can read This machine and finds no buttons there.  On a public site the
local network sees neither the page nor the sign-in.

## One frame

Contesting, Magnetometer and Listen keep their own code and look.  station-web gives each
one a page that holds the shared header and, below it, the other program's page in a frame.  Neither
of the two existing programs forbids framing, and both share the station's address, so
their live feeds and saved settings should work as before.  Step 1 has to show that they do.

Two costs come with it.  The header takes a strip of the screen, so it shrinks to one line on these
pages.  And sound stops when the reader moves to another place, because the frame goes away.  An
"open in its own window" link covers someone who wants to keep listening.

ka9q-web stays separate for now.  It opens on its own, as it does today, and joins neither the menu
nor the frame.  It can retune the receiver and asks for no sign-in, and that question belongs to
Michael and Rob.

I considered letting nginx write our header into the other programs' pages.  That would break
whenever one of them changed its page, so I'd rather not.

## Where each page goes

| Today | Goes to |
|---|---|
| `/` Station | Station |
| `/check` | Station, folded section |
| `index.html` Status, `health.html` | Station, folded sections |
| `metrology.html`, `chrony.html` | Science, Timing |
| `propagation.html`, `station.html`, `ionogram.html` | Science, WWV/H |
| `ionosphere.html`, `phase.html`, `dtec.html` | Science, WWV/H (TEC goes to GNSS VTEC) |
| `test_signal.html` | Science, WWV/H, folded section |
| `grape.html` | Science, GRAPE |
| `/viewer/gmag-webui/` | Science, Magnetometer |
| `/viewer/ka9q-web/` | unchanged, on its own; linked from Station |
| `/frc/` | Contesting |
| `docs.html`, `/commands` | Docs |

Old addresses keep working and land on the right section.  A test holds this table and fails when an
address leads nowhere.

## Weight

Each science page loads about 3.6 MB, nearly all of it one charting library, which the browser then
keeps.  On a slow remote connection the first visit hurts.  Station should need none of it.  The
answer sentences come from a small request of their own, so a reader has the answer before the
charts arrive.

## Order of work

Each step ships alone.

1. **The menu, the frame and a count.**  Six places, today's pages inside them, old addresses
   redirected.  nginx's log, kept on the station, gives a count of page openings and no names.
2. **Station as one page.**
3. **Science's front page and list,** with a basic page for every client from what sigmond knows.
4. **Timing and WWV/H,** gathered from today's pages.
5. **Activity.**  `--json` for `smd watch psk` and `wspr` first, then the rest, and the "Now" part of
   each page.
6. **The summary file.**  The contract section first, then FT8 and FT4, then WSPR.  Those two prove it.
7. **Magnetometer, HFDL and Chirps,** and MSK144 on the FT8 and FT4 page.
8. **Docs with one search.**
9. **Remove what nothing uses,** beginning with `/api/correlations`, after we check that no other
   program calls it.

Digisonde, HF-TEC and later clients bring their own pages when they have data to show.

Listen and the buttons arrive on their own schedules and find their places ready.  This machine
starts as a page to read.  None of this goes into v3.103, which is nearly built.

## How we'll know it works

- Someone new to the station can say, in under a minute and without help, whether it works, which
  bands are open, and when its data last reached the server.  We ask three people.
- A made-up client with a declaration and a summary file gets a page, with no change to station-web.
- A summary file that is missing, old or broken leaves a page that says so.
- The page and the terminal show the same rows for the same command, side by side on one station.
- Every command a page shows exists in that station's release.
- Every old address leads to its content.
- Each sentence has a test with good data, old data and no data.
- FRC's click-to-listen and gmag-webui's live feed work inside the frame, on the local network and
  through remote access.
- On a phone, the menu fits and Station's answer shows without scrolling.
- station-web uses no more memory than today: 110 MB on AC0G-ND on 2026-12-27.

## What Michael decided, 2026-12-27

1. Six places, with Magnetometer and GRAPE under Science.
2. The time-station pages gather under Timing and WWV/H.  This replaces his earlier choice the same
   day, one Propagation page.  The detail folds away, and nothing gets deleted yet.
3. ka9q-web stays separate for now.
4. Every client gets a page: WSPR, FT8, Digisonde, chirps, HF-TEC, HFDL, GNSS VTEC, and new ones as
   they come.  Meteor scatter shares the FT8 page, because its spots and its decoder are the same.
5. The layout as proposed here: the four groups and their names, the five-part page, and a summary
   file from each client.

6. One set of pages for everyone; signing in adds the buttons.  Operate becomes one page, This
   machine.
7. Science opens with the Sun and the magnetic field.  "20 meters is open to Europe" belongs to
   Listen.  Much of today's timing content moves to the new pages.
8. `smd watch` and its options form the basis for showing a client's activity.  Pages show the
   matching command.

## Still open

- The summary file adds a section to the client contract.  Rob reviews that section before any
  client writes one (step 6).  Steps 1 to 5 don't wait for it.
