# station-web: six places instead of twelve

> **Audience:** contributor
> **Status:** decided by Michael, 2026-12-27.  No code yet.
> **Changes:** the page layout in sigmond's `tasks/plan-station-console.md` (eight areas become
> five, plus Listen).  Its sign-in, job service and roles stand as decided.

## What we want, and why

Someone opens the station's page to ask a question.  Is it working?  What can we hear right now?
Did something happen in the ionosphere this morning?  Today the page answers with a menu of twelve
names, and behind each name stands a stack of charts.  The answer often lies in there, but the
reader has to know which product to open and how to read it.

We want the page to answer first and show its evidence second.  We also want fewer places to look.

For instance, a visitor opens Science and reads: "20 meters is open to Europe.  Doppler has stayed
quiet since 12:00 UTC."  Below that sit the two charts that say so.

## What we have

**Three entries answer one question.**  Station, Check and Status each tell part of "is it
working?"  A fourth page, System Health, repeats the freshness table from Status.

**Some pages only point elsewhere.**  Five of the sixteen page files say that their contents moved.

**The science pages follow the data products.**  Propagation has six sections, Ionosphere four,
Timing ten and Test signal sixteen.  Test signal draws its own SNR, scintillation and path charts,
apart from the ones on Propagation and Ionosphere.

**Other programs' pages leave the frame.**  Contesting, Magnetometer and ka9q-web open without
station-web's menu, so the reader needs the Back button to return.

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
| **Science** | What do our measurements show? | Timing, Propagation, Magnetometer, GRAPE |
| **Operate** | How do I change something? | clients, radio, diagnosis, system (the console plan) |
| **Docs** | How does it work? | Documentation and Commands, with one search box |

A place appears only where the station has something to put in it.  A magnetometer-only station
shows Station, Science, Operate and Docs.

### Station

One sentence at the top: "Working.  Everything has reported within its usual time," or "Two things
need attention."  Then each problem, with what it affects and what to do.  Then four short lines:
receiver, clock, uploads, disk.  The link to ka9q-web stays on this page.  Everything else folds away: the client table, the freshness table,
the registration, the storage ledger and the configuration check.

The console plan already puts the fixing action beside each problem.  That fits here without change.

### Listen

This has its own design, which waits for a day of spectrum measurements on AC0G-B1.  In short, a waterfall and a
map stand side by side and show which broadcast stations we can hear now.  It runs as a separate
service, as the FRC dashboard does.  station-web only frames it.

### Science

Four pages behind one row of tabs.

- **Timing** opens with the clock the station trusts and how far off it could be.  The registration
  chart and the budget stay in view.  The other sections fold under "How we know."
- **Propagation** takes in Ionosphere and the test signal.  The reader picks a time window once, at the top, and
  every chart follows it.  In view: signal over the day, Doppler, highest usable frequency, and the
  path map.  Folded: phase, TEC, time of flight, and the test-signal analysis.
- **Magnetometer** shows the last 24 hours, then links to the live page.  See below.
- **GRAPE** opens with whether yesterday's data reached the server.

I would fold the test-signal charts before I would delete any.  When we have a month of counts, we can
ask which ones someone uses.

### Magnetometer

gmag-webui shows live readings, and it starts empty each time it opens.  The station already keeps
more: mag-recorder writes one reading a second to a file for each day.  AC0G-ND holds every day
since October 7, at about 9.5 MB a day, and other programs may read the files.

So station-web can draw the last 24 hours itself, from one-minute averages.  Each day has 1,440
of them.  It would average once, keep the result, and add to it, because reading 9.5 MB for every
visitor would waste the station's processor.  The live page stays Dave Witten's and ContinuumLS's
work, and changes inside it go to them.

### Operate

The console plan's Clients, Radio, Diagnose and System become four tabs here.  Lab joins them
later.  Everyone may look; changing needs the sign-in the plan describes.  On a public site, the
local network doesn't see this place at all.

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
| `propagation.html`, `station.html`, `ionogram.html` | Science, Propagation |
| `ionosphere.html`, `phase.html`, `dtec.html` | Science, Propagation |
| `test_signal.html` | Science, Propagation, folded section |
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
3. **Science:** the shared time window, Propagation with Ionosphere folded in, then the sentences.
4. **Magnetometer, last 24 hours.**
5. **Docs with one search.**
6. **Remove what nothing uses,** beginning with `/api/correlations`, after we check that no other
   program calls it.

Listen and Operate arrive on their own schedules and find their places ready.  Operate still waits
for the security trial on AC0G-B4.  None of this goes into v3.103, which is nearly built.

## How we'll know it works

- Someone new to the station can say, in under a minute and without help, whether it works, which
  bands are open, and when its data last reached the server.  We ask three people.
- Every old address leads to its content.
- Each sentence has a test with good data, old data and no data.
- FRC's click-to-listen and gmag-webui's live feed work inside the frame, on the local network and
  through remote access.
- On a phone, the menu fits and Station's answer shows without scrolling.
- station-web uses no more memory than today: 110 MB on AC0G-ND on 2026-12-27.

## What Michael decided, 2026-12-27

1. Six places, with Magnetometer and GRAPE under Science.
2. Propagation takes in Ionosphere and Test signal.  The detail folds away, and nothing gets deleted
   yet.
3. ka9q-web stays separate for now.
