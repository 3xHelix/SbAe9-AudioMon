# Changelog

SbAe9-AudioMon: PipeWire VU meters and a dropout watch for the Creative Sound
Blaster AE-9. A debugging companion to
[SbAe9-Drv](https://github.com/3xHelix/SbAe9-Drv) and
[SbAe9-SBC](https://github.com/3xHelix/SbAe9-SBC).

## 0.5.9 (2026-12-30)

For driver 0.15.2.

### Added

- Driver 0.15.2 keeps an AE-7 / AE-5 on the kernel's driver while its
  support is on but the DSP firmware isn't installed. AudioMon's notice now
  says so and gives the firmware command (`sudo ae-get-firmware <Creative's
  AE-9 installer .exe>`, then reboot), instead of saying the support is
  off (kit 0.9.2's "firmware" state).

### Changed

- The AE-7 Optical Out tooltip: silent while Direct Mode plays 44.1 or
  88.2 kHz only before driver 0.15.2, which keeps it playing.
- README: pairs with driver 0.15.2 (released), with the firmware notice.

### Fixed

- The AE-5's "where the command comes from" note (when `ae-ae5-enable`
  isn't installed) now shows only when its support is off, not next to
  the firmware command.

### Tests

- A real PipeWire restart on the kit's fake: every id changes, the meters'
  nodes and links go, and the app stream comes back by itself. AudioMon
  rewires the same meters to the new ids, once each, and links nothing else.
  The same on the kit's live AE-7 (driver 0.15.1 snapshot), which is also
  found and metered by its own four nodes.
- The "firmware" state for the AE-7 and the AE-5 on the kit's fakes.
- The notices take `which=` for the driver's commands, and tests that
  answered `shutil.which` or `subprocess.run` for the whole process now
  answer them in the kit's module only (`support.kit_which`,
  `support.kit_run`).

### Changed (kit)

- SbAe9-Kit 0.9.1: PCM and DSD helpers, the fake PipeWire's `restart()`,
  and a stricter fake card. Nothing AudioMon reads changes.
- SbAe9-Kit 0.9.2: the live AE-7 fake, the "firmware" waiting state, and
  fake meters that reconnect after a PipeWire restart (the test harness's
  own stand-in for that is gone).

## 0.5.8 (2026-12-27)

For driver 0.15.1.

### Added

- An AE-5 / AE-5 Plus on the kernel's own driver gets a notice like the
  AE-7's: "Sound BlasterX AE-5 Plus found. The AE-5 is on the kernel's own
  driver…", that AudioMon meters it only on SbAe9-Drv, and the command that
  turns the driver's AE-5 support on (`sudo ae-ae5-enable`, or
  `ae9-ae5-enable` before driver 0.15.1), then reboot. When neither is
  installed, it says where the command comes from. Only with a driver that
  can run the AE-5 (its `ae5` option, 0.15.0+). Before, AudioMon showed six
  "not found" meters and no reason.

### Changed

- With no card on the driver but an AE-7 / AE-5 waiting on another driver,
  the meters are that card's, by its name ("AE-5 Plus Output", "AE-5 Plus
  Mic / Aux"), not the AE-9's six with a Head Unit, Optical In and Rear RCA
  In.
- Free router slots on the AE-7 / AE-5: the driver measures them only when a
  debug dump reads its state (the AE-9 re-measures every 30 s). The status
  bar reads "measured only by a debug dump" until then, and the count after
  it "from the last debug dump, may be old"; a low kept count isn't flagged.
- README: pairs with driver 0.15.1 (released), with the `ae-*` names first.

### Fixed (newer PipeWire)

- PipeWire's next `pw-dump` (on its master branch) puts a `,` line between
  updates: read as a separator, instead of logging each update as
  unreadable.
- It also writes an empty string as `null`: read as unset, so a node's name
  can't come out as None.
- `pw-link --wait` for a port that went away (a short desktop sound
  ending) held the link queue for 5 s and logged a failure: 2 s at most
  now, and quiet, like a port that's gone.

### Changed (kit)

- SbAe9-Kit 0.9.0, for driver 0.15.1: the AE-5's stock-driver sentence says
  the kernel's driver runs it well, and the AE-5 test fake matches 0.15.1
  (79 controls, "Card Headphone Plugged"). Nothing AudioMon reads changes.

## 0.5.7 (2026-12-26)

### Fixed

- After letting go of the card (it stopped answering, or an `ae-reload`
  started), a Driver Health read that had started just before could still
  hold the card's control device for a moment. The let-go now waits for it
  to finish.
- A backed-up link queue could run the same `pw-link` twice and log a
  harmless "File exists". The same command is now queued once, and a link
  that's already there doesn't count as a failure.

## 0.5.6 (2026-12-25)

### Added

- The status line names playback outside PipeWire: while the sink is
  suspended and a player has opened the card's `hw:…,0` itself (mpd,
  Cantata), it reads "Native DSD64" for a native DSD stream (the AE-9, and
  the AE-7 with `ae7_dsd=1`) or "Direct playback" for PCM, with the format
  in its tooltip. The Output meter reads "not metered", and the log notes
  when it starts and ends. Read from the stream's settings in
  `/proc/asound` only (DSD by its format, never by the rate: 88.2 kHz PCM
  has the same), and not while AudioMon has let go of the card.

### Changed

- Driver 0.15.1's command names: the "card stopped answering" notice names
  `ae-reload` when it's installed, else `ae9-reload`, and the AE-7 notice
  `sudo ae-ae7-enable` or `ae9-ae7-enable` the same way. The old names stay
  as links in 0.15.1, so every driver works. The reload notice file keeps
  its name.
- README: pairs with driver 0.15.0 (the AE-5 / AE-5 Plus are no longer
  waiting on it) and uses the `ae-*` names, with the old ones noted.

### Fixed (from a review of the whole app)

- A settings change or card rebuild landing while `amixer events` was
  starting left that amixer running for good, holding the card's control
  device and blocking `modprobe -r` at the next reload. The same for
  `pw-dump`.
- `pw-link` commands name our own meter's input port
  (`sbae9-audiomon.ae9.wuh:input_FL`), and disconnect by port pair instead
  of link id, so a command that runs a moment after it was decided can't
  touch another program's port after PipeWire reuses the id. A link whose
  input isn't one of our meters is refused and logged. Commands still
  queued when PipeWire restarts are dropped.
- After the card stopped answering, a fast `ae-reload` (unloading and
  loading between two looks) was missed and the notice stayed up until
  AudioMon restarted: the reload's notice now counts as the driver going
  away.
- The status bar kept the old sink's "Running" after a rebuild that found
  no sink. It reads "Not found".
- With a second card on the driver that detection didn't recognise, only
  the detected card's nodes are metered. Before, the other card's could be,
  while the driver state came from the detected one.
- A driver update applied with `ae-reload` that adds or drops a PCM (an
  Optical Out) keeps the card's id and number: the meters now follow it
  within 2 seconds instead of at the next start. Not checked while the card
  is let go or mid-reload.
- One AudioMon at a time: a second copy says "Audio Mon is already running"
  and quits, instead of making the same meter nodes and leaving its meters
  silent and its dropout checks blind. A Glass or scale restart hands over
  the lock.
- One unreadable `pw-dump` update is skipped and logged, instead of
  stalling the meters until 64 MiB had piled up behind it.
- "answering again (driver reloaded)" is logged only after the card had
  stopped answering, not each time amixer restarts.
- A meter entry of the wrong type in the settings file (a number for a
  name) keeps the default instead of stopping the app at start.

### Tests

- Driver 0.15.1's 5 ms of zeros at the start of What U Hear and mic
  recordings: not a dropout (What U Hear is ignored for its first second
  after wiring), and silence past that is still flagged.

### Changed (kit)

- SbAe9-Kit 0.8.2: the live AE-9 test fake is snapshotted on driver 0.14.2,
  with the card's real dB scales. Only the kit's test fakes change.
- SbAe9-Kit 0.8.3: finds the driver's commands by their 0.15.1 names
  (`ae-<x>`), falling back to `ae9-<x>`, and builds the AE-7 / AE-5 opt-in
  lines from the installed name.

## 0.5.5 (2026-12-21)

### Changed

- On an AE-7 the Let-idle note and tooltip name native DSD again, with the
  option that turns it on: "native DSD with ae7_dsd=1" (driver 0.14.2,
  opt-in). AudioMon doesn't meter a DSD stream; with Let idle on (the
  default) the player can open `hw:AE7,0`.
- README: pairs with driver 0.14.2; the AE-7's native DSD64.

### Changed (kit)

- SbAe9-Kit 0.8.1: the AE-7's row names its DSD option (`dsd_option`,
  "ae7_dsd"); the test mixer refuses out-of-range enum writes, as the
  driver does. AudioMon never uses the mixer.

## 0.5.4 (2026-12-20)

For [driver 0.14.1](https://github.com/3xHelix/SbAe9-Drv/releases/tag/v0.14.1); every card name follows the card found, and ready for the AE-5 / AE-5 Plus on driver 0.15.0.

### Changed

- The top-left corner reads "Audio Mon", with every card found under it:
  "AE-9", "AE-7", "AE-9 + AE-7" (by card number) or "No card found". Before,
  it always said "AE-9" when no card was found, and named only the first of
  two cards. The sidebar heading names the card metered ("AE-7 Monitoring").
- Every card name follows the card found, never a fixed "AE-9": the Settings
  page (Auto-wire, Let idle, Always capture and their notes, which now list
  only the inputs the card has and its own `hw:` device), the quick toggles'
  hover text, the Auto-wire-off banner, the Manual Meters note, the log's
  mode lines and `--help`. With no card found they say "Sound Blaster".

### Added

- The AE-5 and AE-5 Plus (driver 0.15.0, experimental, opt-in with
  `sudo ae9-ae5-enable`): detected and named by the card ("AE-5 Plus"), with
  the meters its PCMs allow: Output, Optical Out, What U Hear and Mic / Aux
  (no optical in, rear RCA in or head unit), and their own hover text.
  Provisional: tested on a real AE-5 Plus's controls and PipeWire nodes
  (driver 0.15.0-rc1); the plain AE-5 is expected to match.

### Tests

- The tests' settings, debug log and icons go to a temp folder as soon as
  `tests/support.py` is imported, and `setup()` stops if the app's paths
  aren't in it, nor does any later `setup()` in the same run. Before, a
  test module that imported the app before `setup()` and ran first could
  write the real config.
- The listen-only check follows the app's imports through the kit's source,
  so tests that load the kit's mixer fakes can't hide or fake a failure. It
  also fails on the kit's update checker (AudioMon makes no network
  requests) and on dynamic imports of the kit.

### Changed (kit)

- SbAe9-Kit 0.7.6: the AE-5 / AE-5 Plus on our driver are supported (only a
  driver that runs them binds them), and a card's short name follows the
  model ("AE-5 Plus"); the kit's mixer clears its value before each read
  and write (AudioMon never uses the mixer); ca0132 and AE-5 test fakes.
- SbAe9-Kit 0.8.0: an update checker (`sbae9kit.updates`, from SbAe9-SBC)
  that AudioMon doesn't use; the AE-5 test fakes load without the mixer.

## 0.5.3 (2026-12-16)

For [driver 0.14.1](https://github.com/3xHelix/SbAe9-Drv/releases/tag/v0.14.1); fixes from two reviews of the code, and AE-7 rules from the driver.

### Fixed

- On an AE-7, the window and the log name the AE-7: "No apps are playing to
  the AE-7.", the sink state, the stream format, "unwired (AE-7 idle)" and
  the hold reasons said "AE-9".
- A stream Direct Mode is switched off under, at a rate the DSP can't take
  (on the AE-9 anything but 48 or 96 kHz), stays direct until it closes
  (driver 0.14.1). ONE-SIDED now judges it by the direct rules, without SBX
  or the speaker setup, and the output line doesn't claim the headphone mix.
- On an AE-7, a multichannel stream counts as in the DSP whatever Direct
  Mode says (driver 0.14.1): Direct Mode is stereo there, so a 6-channel
  stream can't open while it's on, and one playing when it's switched on
  stays in the DSP until it stops (logged). This holds across a meter
  rebuild and when a player reopens the stream between files.
- When a meter's source moves to another node while the old one stays (such
  as an old hand-installed What U Hear node next to the driver's), the links
  AudioMon made from the old node are removed. Before, the meter added both
  together, which skewed SILENT, ONE-SIDED and GATED, and could hold the old
  node open while the card should idle. Links made by hand are still left
  alone, even on a port id PipeWire reused from a node AudioMon had linked,
  and a link that lands late from the old node is still removed.
- A new app stream that PipeWire gives a just-freed node id is shown and
  logged as a new stream (by its `object.serial`), not as the old app's.
  Stale link requests are forgotten after 10 s.
- No false SILENT on 5.1 when only the centre, LFE or surround channels
  play: SILENT now compares only the output channels What U Hear carries
  (the front pair with the stereo What U Hear, all six with the 5.1 duplex
  profile's).
- After a driver reload, the meters rebuilt for a card that changed no longer
  start out "let go" of it (showing "stopped answering" and never opening
  the card again until the next reload): the card is marked as held again
  before the cards are looked up.
- When the cards change while AudioMon runs (another card after a driver
  reload, a card found after none, or ALSA card numbers that moved), the
  meters are rebuilt for them and the window names the new card. Before,
  the view kept the card it started with, and with two cards a stale card
  number could match the other card's nodes.

### Changed

- SbAe9-Kit 0.4.8: the copy check fails a copy made from uncommitted kit
  files or one with stray `.pyc` files; the test mixer follows driver
  0.14.0's EQ rule (the EQ works with SBX off unless Scout Mode is on);
  AE-7 notes for driver 0.14.1.
- SbAe9-Kit 0.5.1: the kit's mixer lets go of a card that's gone and never
  reopens it; `ae9.card_present()` checks for a card without opening it;
  controls that share a name are all kept. AudioMon never uses the mixer
  (it's listen-only), so nothing it does changes.
- SbAe9-Kit 0.6.0: the kit's test fakes model the live card by default
  (its controls and PipeWire nodes). Only the tests use them; nothing
  AudioMon does changes.
- SbAe9-Kit 0.7.0: on request, card detection also finds the cards the
  kernel's own ca0132 driver runs (Sound Blaster Z, ZxR, Recon3D, AE-5,
  AE-7); the test mixer fails once closed. AudioMon doesn't ask for those
  cards and never uses the mixer, so nothing it does changes.
- SbAe9-Kit 0.7.1: `ae9.is_our_card()` can pick out a ca0132 card's own
  PipeWire nodes, when asked for that card; for our cards it's unchanged.
  A note on the AE-7's Direct Mode channels (driver 0.14.1).
- SbAe9-Kit 0.7.2: the test mixer reads and writes every channel like the
  real one. AudioMon never uses the mixer, so nothing it does changes.

### Tests

- The PipeWire restart grace, What U Hear's wiring grace, the hold while a
  stream moves into the DSP and GATED's hold during SILENT are each tested,
  and two cards are tested with the AE-7's nodes in PipeWire too. Each test
  fails with its rule taken out.

## 0.5.2 (2026-12-15)

For [driver 0.14.1](https://github.com/3xHelix/SbAe9-Drv/releases/tag/v0.14.1); fixes from a review of the code.

### Fixed

- Command-line options (`--keep-awake`, `--let-idle`, `--always-capture`,
  `--ae9`, `--manual`, `--frame`, `-c`) apply to that run only. Before, the
  next settings change saved them: one `--keep-awake` run left "Let the AE-9
  idle" off for good. `--glass` is still saved.
- A card that stopped answering stays let go when the meters are rebuilt
  (Let idle, Always capture, Auto-wire or a new palette). Before, the new
  view opened it again before the driver was reloaded.
- The SILENT, ONE-SIDED and GATED badges and the dropout count clear when the
  meters are rebuilt, not only on Auto-wire. Before, a badge could stay on
  for good.
- The SILENT line logs the output's last loud level: a full-scale output
  (0 dBFS), or a tick with no monitor data, logged as "-inf".
- Card detection is locked against the control watcher's thread: a driver
  reload can't leave the window looking for cards itself, or raise an error.
- Each meter rebuild ends its `pw-link` worker thread, after the commands it
  was asked for.
- Tests: `test_card_answering` runs on its own (it read the host's cards).

### Changed

- SbAe9-Kit 0.4.6: a node that names its ALSA card matches only that card
  (with two cards, stale card numbers after a driver reload no longer match
  the wrong one); a card name cut mid-character in `/proc/asound/cards` no
  longer stops detection; driver versions such as "v0.14.1" or "0.14.1+git5"
  are read.

## 0.5.1 (2026-12-04)

For [driver 0.14.0](https://github.com/3xHelix/SbAe9-Drv/releases/tag/v0.14.0), which gives the AE-7 an optical out.

### Changed

- SbAe9-Kit 0.3.14: the AE-7 has an optical out (PCM 4, "AE-7 Optical Out"),
  so on driver 0.14 an AE-7 gets the Optical Out meter too: Output, Optical
  Out, What U Hear and Mic / Aux. The AE-9 is unchanged.
- The meters' hover text follows the card: on an AE-7 it names the AE-7's
  devices (`hw:AE7,N`), the optical out's rates (44.1-96 kHz, silent while
  Direct Mode plays 44.1 or 88.2 kHz) and its Mic / Line-In input select. On
  an AE-9 it reads as before.
- The Optical Out meter's idle note on an AE-7: driver 0.14.0 has no Optical
  Out Mirror on the AE-7 and its idle jack is silent, so the meter says
  "idle: silent" (not "jack carries Output", which only older AE-9 drivers,
  before 0.12.1, do without the switch). From 0.14.1 it follows the switch.
- SbAe9-Kit 0.4.1: the "Card Model" read (`amixer cget`) moved into the kit
  (`detect_cards()`), the same as in SbAe9-SBC; AudioMon's own copy is gone.
- SbAe9-Kit 0.4.2: the AE-7's optical out tops out at 96 kHz (its converter
  has no 192), for driver 0.14.0. The AE-9 is unchanged.
- Tests: SbAe9-Kit 0.4.0's snapshot of the whole card on driver 0.13.1 (its
  card profile's six nodes) is metered and wired end to end, and the debug
  log's driver line comes from the kit's card snapshot.

## 0.5.0 (2026-11-25)

For [driver 0.13.0](https://github.com/3xHelix/SbAe9-Drv/releases/tag/v0.13.0),
which adds experimental AE-7 support (opt-in with `ae9-ae7-enable`). Thanks
to [s3boun3t](https://github.com/s3boun3t) for testing on an AE-7.

### Added

- Driver 0.13.0's "Card Model" control names each card on the AE driver, read
  once with `amixer cget` when AudioMon looks for its card (and again after a
  driver reload). The ALSA id, card names and PCI subsystem are still the
  fallback for older drivers. A card only "Card Model" names (a renamed ALSA
  id, say) is found too.
- An AE-7 the driver doesn't run: one left on the kernel's own driver
  (AE-7 support is off) or on no driver (enabling isn't finished). AudioMon
  finds it by its PCI ids (SbAe9-Kit's `ae7_waiting()`) and shows a notice
  beside "App streams" with the command to run, `sudo ae9-ae7-enable` (then
  reboot) or `ae9-ae7-enable --status`. Without an AE-7, nothing changes.
- A parked AE-7 (driver 0.13.0: with the support off, an AE-7 behind an
  ASMedia bridge gets no driver on purpose, as the kernel's own one can hang
  the PC) is told apart by the driver's park files, and its notice says why
  it has no driver and how to turn the support on.

### Changed

- SbAe9-Kit 0.3.12: an AE-7 has no optical out, so it gets three meters
  (Output, What U Hear, Mic / Aux). The AE-9 is unchanged.
- SbAe9-Kit 0.3.13: the AE-7 check and its notice wording come from the kit,
  the same as in SbAe9-SBC.

## 0.4.11 (2026-11-21)

For [driver 0.12.16](https://github.com/3xHelix/SbAe9-Drv/releases/tag/v0.12.16)
(nothing AudioMon reads changed in it). Also includes 0.4.10, which wasn't
released on its own.

Groundwork for more than one card model (the AE-9 now, the AE-7 later). On
an AE-9 nothing changes.

### Changed

- AudioMon finds the card with SbAe9-Kit 0.3.11's card detection, the same as
  SbAe9-SBC: by ALSA card id, then card name, then PCI subsystem, and only
  cards bound to the AE driver (never one on the in-tree snd_hda_intel). The
  `/proc/asound` paths and `amixer -c` follow the detected card, looked up
  again after a driver reload; "AE9" is still used when no card is found.
- The window title, the logo, the meter names, "App streams →" and the
  card-stopped notice show the detected model ("AE-9", later "AE-7").
- Output and What U Hear are always metered. Optical Out, Mic / Aux, Optical
  In and Rear RCA In are shown only when the driver offers their PCM (an
  AE-7 has no optical in, rear RCA in or head unit). On a driver older than
  0.12.0 the Optical Out meter is now left out instead of reading "not
  found".
- With two of our cards, AudioMon meters the first by card number.
- Driver Health accepts more than 8 values. A 9th, late DAC I2C NACKs
  (planned for driver 0.12.17), should stay 0: it's named in red and logged
  when it rises, and the tooltip shows it ("n/a" on drivers with 8). Values
  past the ones AudioMon knows are ignored, so a newer driver no longer turns
  the line into "n/a".
- Tests: card detection runs on fake `/sys/class/sound` trees (AE-9, AE-7,
  an AE-7 on the in-tree driver, no card, two cards), never the host's cards.

## 0.4.10 (2026-11-20)

For [driver 0.12.15](https://github.com/3xHelix/SbAe9-Drv/releases/tag/v0.12.15),
which turns native DSD playback on by default. Nothing in AudioMon needed to
change for it.

### Changed

- "Let idle" (Settings → Monitoring and the bottom bar) now says to keep it
  on if a player opens `hw:AE9,0` directly, such as mpd or Cantata playing
  native DSD or bit-perfect. With it off, PipeWire holds that device open
  for the meters and the player can't open it. The README and `--keep-awake`
  help say the same.

## 0.4.9 (2026-11-18)

For [driver 0.12.13](https://github.com/3xHelix/SbAe9-Drv/releases/tag/v0.12.13).

### Added

- AudioMon lets go of the card while `ae9-reload` runs, so reloading a
  working card no longer waits for AudioMon to be closed. Driver 0.12.13's
  `ae9-reload` writes its PID to `$XDG_RUNTIME_DIR/ae9-reload` while it
  reloads; AudioMon checks for it every 0.25 s, stops its `amixer` watcher and
  health reads, and opens the card again once the notice is gone (or its PID
  has exited) and the card is back. A stale notice from a killed reload is
  ignored, and an empty or unreadable one counts for at most 120 s after it
  was written (the same rule as SbAe9-SBC, from SbAe9-Kit 0.3.9). The debug
  log records "card released" and "card reopened". Older drivers don't write
  the notice: nothing changes there.

### Fixed

- The window keeps the size you give it. Switching speakers (2.0 to 5.1),
  a card reload, app streams coming and going, or a notice no longer resize
  it: the meter rows scroll sideways when they need more room, the app-stream
  area scrolls when it's short, and long format lines are cut off (the full
  text on hover). The window opens at the meters' natural size.

### Changed

- The "card stopped answering" notice sits on one line beside the App
  streams title (the full text on hover).
- SbAe9-Kit 0.3.9: the ae9-reload notice check now comes from the shared kit
  (`ae9.reload_notice_active`), and the tests use its
  `testing.write_reload_notice` and `testing.dead_pid`.

## 0.4.8 (2026-11-16)

For [driver 0.12.12](https://github.com/3xHelix/SbAe9-Drv/releases/tag/v0.12.12) (the Driver
Health control is in 0.12.11 and later).

### Added

- A "Driver health" line beside Recent events, from driver 0.12.11's
  read-only "Driver Health" control: `OK`, or the counters that should stay 0
  and didn't (verb timeouts, lost replies, other-codec replies, bad write
  pointer, BDLs kept) in red, plus the late replies, longest wait and free
  router slots (flagged under 10). The tooltip lists all eight. The debug log
  records the counters at start, each problem counter that rises, and the free
  slots running low. Older drivers show "n/a".

### Removed

- The GitHub workflow that announced releases on Discord.

## 0.4.7 (2026-11-14)

For [driver 0.12.9](https://github.com/3xHelix/SbAe9-Drv/releases/tag/v0.12.9).

### Added

- When driver 0.12.9's read-only "Card Answering" control goes off, AudioMon
  lets go of the card so the driver can be reloaded while it's open: the
  `amixer -c AE9 events` watcher exits and nothing opens the card until the
  driver has been unloaded and loaded (watched through `/sys/module` and
  `/proc/asound` only). A red notice above the meters says the card stopped
  answering and how to recover: `ae9-reload` (driver 0.12.9's tool) when it's
  installed, else the steps SbAe9-SBC shows, or a power-off. The debug log
  records it. Older drivers don't have the
  control: the card counts as answering.

## 0.4.6 (2026-11-10)

### Fixed

- PipeWire 1.0.x (Ubuntu 24.04, Linux Mint 22): the meters stayed at
  "wiring…" and pw-record kept restarting, because 1.0.x has no
  `pw-record --raw` and no `pw-link --wait`. AudioMon now checks each tool's
  `--help` once and uses those options only where they exist (1.4 and later
  need `--raw`, or pw-record writes a sound-file header to stdout). Reported
  and diagnosed by s3boun3t.
- A link to a port that went away before it was made (a short desktop sound
  ending) is no longer logged as "pw-link failed".

### Changed

- When pw-record exits, the meter shows its last error line instead of just
  "pw-record exited".

## 0.4.5 (2026-11-09)

For driver 0.12.3 and later (0.12.4 needs no other change).

### Added

- The Mic / Aux card's format line warns `⚠ broken: Mic Monitor used since
  power-up (power off to clear)` while Voice Clarity is in a recording after
  the card's hardware mic monitor has been on since power-up. The driver
  reports this with the read-only control "Mic Monitor Used Since Power-up":
  such recordings come out left about 20 dB low and right empty, and only a
  power-off (or `sudo rtcwake -m mem -s 25`) clears it.
- The debug log's driver state follows that control (read only).

## 0.4.4 (2026-11-09)

For driver 0.12.2: Voice Clarity, Mic Monitor, and Headphone / Line Out
Virtualization.

### Added

- The Output card's format line says where the output plays: `→ headphones`,
  `→ RCA out`, or `→ RCA out (headphone mix)` when Line Out Virtualization
  sends the headphone mix to the card's RCA out (Headphones, Direct Mode off).
- The Mic / Aux card's format line shows `Voice Clarity (8 kHz)` while the
  voice processor is in the recording (the master and at least one effect on,
  with a 48 kHz recording open), and `Mic Monitor on`.
- The debug log's driver state follows the new controls: Voice Clarity, Echo
  cancellation, Noise reduction, Mic Smart Volume, Mic EQ, Voice morphing,
  Mic Monitor, Headphone virtualization and Line Out virtualization (read
  only). Custom Headphone Profile names show as the driver names them.

### Changed

- ONE-SIDED uses its looser SBX rules in the DSP's headphone mode
  (Headphones, Direct Mode off, Headphone Virtualization on), where a 5.1
  source is folded into L/R, and leaves out the speaker setup there.
- ONE-SIDED isn't judged while Mic Monitor is on: What U Hear then carries
  the mic, which the output monitor doesn't.

## 0.4.3 (2026-11-08)

For driver 0.12.1: its separate optical output and 5.1 What U Hear. Thanks
to DarkNikGr for the Optical Out meter and the format line.

### Added

- **Optical Out** meter, next to Output: what PipeWire sends to the separate
  optical output (hw:AE9,4: `alsa_output.pci-….optical_out`, "AE-9 Optical
  Out", driver 0.12.0+). Passive like the Output meter: it never keeps the
  sink awake. While nothing plays to it, its
  card says "idle: jack carries Output" when the optical jack copies the
  main output (Optical Out Mirror on, driver 0.12.1+; always on older
  drivers), or "idle: silent" when the mirror is off (0.12.1's default).
  The mirror switch is also in the debug log's driver state (read only).
- What U Hear from driver 0.12.1's 5.1 duplex profile (`what_u_hear_51`,
  6 channels) gets a 6-channel meter; a stereo What U Hear is preferred if
  both are there.
- Every meter shows its stream's **rate and bit depth** under the
  Peak/RMS/Avg/Max rows, e.g. `48 kHz · 24-bit`:
  - Output: the card's live PCM Bit Depth setting;
  - Optical Out: the bits on the wire (24 for S32_LE, 16 for S16_LE), or
    `48 kHz · AC3 passthrough` for AC-3 / DTS passthrough;
  - the inputs: the driver's `cap_bits`;
  - app streams: their own format.

## 0.4.2 (2026-11-08)

A GATED flag for driver 0.10.x's half-speed fault, and the Output meter
ready for driver 0.12.0's optical output. On SbAe9-Kit 0.3.8.

### Added

- **GATED flag**, next to SILENT and ONE-SIDED: What U Hear plays in
  64-frame bursts with 64-frame gaps between (375 times a second) for over
  0.5 s. It's the driver 0.10.x fault where music plays at half speed with a
  buzz after a speakers <-> headphones switch in DSP mode (fixed in driver
  0.11.0). It shows a badge, a count and a red What U Hear card, logs a
  `GATED` line with the driver srcversion and the driver change before it,
  and saves the last 3 s as a WAV in `~/.local/state/sbae9-audiomon/captures/`.
  The output monitor is checked the same way, so music that itself repeats at
  375 Hz isn't flagged. ONE-SIDED isn't judged while GATED is up.

### Fixed

- The Output meter never takes driver 0.12.0's separate Optical Out sink
  (hw:AE9,4) for the main output. It used to pick the first AE-9 sink when
  none had "analog" in its name. Uses SbAe9-Kit 0.3.8's `ae9.output_kind()`.

## 0.4.1 (2026-11-08)

For driver 0.11.0, whose card profile opens What U Hear, Optical In and
Rear RCA In as PipeWire sources by itself. On SbAe9-Kit 0.3.7.

### Changed

- The meters' hover text and the README name the sources driver 0.11.0
  creates (`alsa_input.pci-….what_u_hear`, `….optical_in`, `….rear_rca`)
  next to the older hand-installed ones (`alsa_input.ae9_*`). AudioMon
  already found both.
- The README says to remove the old hand-installed What U Hear / Optical /
  Rear RCA confs on driver 0.11.0+, or each source shows up twice.
- Optical In with no light on the jack reads silence on driver 0.11.0+
  (older drivers: "no signal").
- SbAe9-Kit 0.3.7: the fake card's DAC Filter has driver 0.11.0's seven
  filters (tests only).

## 0.4.0 (2026-11-07)

For driver 0.10.1: the new Rear RCA In meter, a ONE-SIDED flag for one
What U Hear channel going wrong, and the driver's state in the debug log.
On SbAe9-Kit 0.3.6.

### Added

- **Rear RCA In** meter, for driver 0.10.1's new input: the head unit's rear
  RCA L/R jacks (`alsa_input.ae9_rear_rca`, hw:AE9,3, from the driver's
  `config/ae9-rear-rca-in.conf`). It's wired like Mic / Aux: only while the
  AE-9 plays, unless Always capture or Keep awake is on. Without the driver
  or the config it reads "not found".
- **ONE-SIDED flag**, next to SILENT: one What U Hear channel goes silent,
  noisy or far off in level while the other still matches the output, for
  over 0.5 s. It's for the card dropping one side's route after a stream
  restart (static on the right only, after a bit-depth change in DSP mode).
  It shows a badge, a count and a red What U Hear card, logs a
  `ONE-SIDED L|R` line with the driver srcversion, and saves the last 3 s as a
  WAV (output L/R and What U Hear L/R, lined up) in
  `~/.local/state/sbae9-audiomon/captures/`.
  In DSP mode it allows for what the card does to one side on purpose (Speaker
  Level and Distance differences, Bass Redirect), and it isn't judged on
  multichannel streams or for 3 s after a stream starts or a driver setting
  changes.
- **Driver state in the log**: Direct Mode, SBX, PCM Bit Depth, Speaker Config,
  Headphone Profile and Head Unit Output at start and on each change (read with
  `amixer`, never written), and the playback stream's format and rate when it
  opens or changes. SILENT and ONE-SIDED lines name the driver change just
  before them.

### Changed

- Switching Direct Mode (which restarts the running stream on purpose) holds
  SILENT off for 3 s, like a PipeWire restart. So does a new stream in DSP mode
  while the driver moves it into the DSP.

### Fixed

- Quitting with Ctrl-C no longer logs "PipeWire went away" after "stopped".

## 0.3.3 (2026-11-06)

Ready for driver 0.9.8: survives PipeWire restarts and ignores the voice-chat
nodes named after the card. On SbAe9-Kit 0.3.5.

### Fixed

- A PipeWire restart (Sound Blaster Command 0.11's What U Hear rate picker
  does one) is logged as "PipeWire went away" / "PipeWire restarted", and
  SILENT is held off until the meters are rewired, plus 3 s. Before, it went
  unnamed in the log and a slow rewire could look like a dropout.
- Software nodes named after the card, like a WebRTC echo-cancel pair
  ("ae9_voice" / "ae9_voice_ref"), are never taken for the AE-9. Before, if
  the card dropped out, they could stand in for its output and mic.
  (SbAe9-Kit 0.3.5.)

## 0.3.2 (2026-11-06)

Short names on screen, the detail on hover, as in Sound Blaster Command 0.9.1.

### Changed

- The meter cards show short names (Output, What U Hear, Mic / Aux, Optical In)
  and their state. Hover a card's title for the full name, the jacks it covers
  and its PipeWire node, as Sound Blaster Command does. The second line with the
  node name is gone. The meters' nodes and the debug log keep their full names.
- Settings' hints use the short names too.

## 0.3.1 (2026-11-06)

The head unit's input gets its real name, and the README gets screenshots.
On SbAe9-Kit 0.3.4.

### Added

- README screenshots (`docs/`), like Sound Blaster Command's: a real-card
  Monitor page, plus a silent restart, the Event Log, Manual Meters, Settings
  and Glass from the fake AE-9. `tools/screenshots.py` regenerates them.

### Fixed

- Settings → Device and the SILENT badge's tooltip show the SILENT timings
  the app is actually using.
- A little more space above Settings' Palette / UI scale row.
- The fake AE-9 (kit 0.3.2) plays What U Hear back at the output's level. The
  earlier -3.1 dB came from misreading a sine's RMS as an offset; the real
  card is level-exact, and AudioMon measured it within 0.1-0.3 dB.

### Changed

- The mic meter is now "AE-9 Head Unit Mic / Aux" (was "Mic / Line In"): it's
  the head unit's XLR/TRS and 3.5 mm mic jacks, which share one input. Names now
  say where each jack lives (the head unit or the card). The fake AE-9 (kit
  0.3.3) uses the driver's new name too. Node names are unchanged.
- The README's real-card screenshot is retaken with the new name.

## 0.3.0 (2026-11-06)

Built on SbAe9-Kit, the base it now shares with Sound Blaster Command.

### Added

- **Palettes**: Helix (still the default), Command, Albino and Wololo, the same
  as Sound Blaster Command (Settings → Window, or `--palette`).
- **UI scale**: 70–150% (Settings → Window, or `--scale`).

### Fixed

- The meters' colour zones come from each palette's own meter colours (kit
  0.3.1), so Albino shows green / gold / red instead of three shades of coral.
- The peak-hold line uses the palette's handle edge colour: white as before on
  the dark palettes, coral on Albino, where white vanished on the light bars.

### Changed

- The app is now a package (`audiomon/`) plus a launcher (`sbae9-audiomon`),
  like SBC. `install.sh` installs a copy in `~/.local/share/sbae9-audiomon`
  and links the command to it. The menu entry, command, settings, debug log
  and meter node names are unchanged.
- The theme, Glass, XWayland, relaunch, frameless title bar and edge grips,
  app icon and AE-9 detection now come from the shared kit (`sbae9kit/`).
- The tests run on the shared fake AE-9 (`sbae9kit.testing`). A new test
  checks the vendored kit is unchanged, and that AudioMon never loads the
  kit's mixer (it stays listen-only).
- The icon tool moved to SbAe9-Kit.
- The repo is public. The icon artwork is no longer tracked; the icons in
  `appicon/` are what the app uses.

## 0.2.1 (2026-11-06)

### Fixed

- **Optical In with no light** read "live" at -inf on the real card, which
  keeps the optical input running and sends digital silence. It now reads "no
  signal" when nothing above silence has arrived for half a second (or nothing
  at all arrives).
- The fake AE-9 rig's Optical In now does the same as the real card (silence,
  not no data), and its test covers dark → lit → dark.

## 0.2.0 (2026-11-06)

### Added

- **Glass**, from Sound Blaster Command: see-through, frosted backgrounds with
  an Opacity slider (30–95%, live) in Settings → Window, or `--glass`. On KDE
  the app runs through XWayland so KWin can blur what's behind the window.
  Switching Glass on or off reopens the window, and the debug log notes the
  brief monitoring restart.

## 0.1.0 (2026-11-06)

First release. It watches what goes into the AE-9 and what actually comes out
of it, and flags the moment they disagree. It's built to catch the rare
"silent restart" after the card idles and suspends. Tested on driver 0.9.2.

### Added

- **AE-9 monitor**, on by default. It finds the card's nodes by name (not by
  card number or PCI address) and meters:
  - the output monitor (what PipeWire sends to the card);
  - What U Hear (what the card actually plays, after its DSP);
  - Mic / Line In;
  - Optical In, which shows "no signal" without light on the jack;
  - every app playing to the AE-9, which come and go as they start and stop.

  When the card drops off and comes back (PSU cycle, driver reload, suspend),
  everything is found and rewired.
- **Listen-only.** It never changes the default output or input, never moves
  apps, and never touches the card's mixer controls. The only links it makes
  go into its own meters, and links you make by hand are left alone.
- **Let the AE-9 idle**, on by default. The meters never keep the card awake:
  - the output and app meters are passive;
  - What U Hear, Mic and Optical are only connected while the card is playing.

  The card idles and suspends exactly as it would without the app.
  **Always capture inputs** keeps the inputs connected for comparison.
  **Keep awake** keeps everything connected.
- **SILENT flag**: the output has signal (above -50 dBFS) but What U Hear stays
  below -60 dBFS for over half a second. It shows a red badge, a dropout
  count and a red What U Hear card.
- **Debug log** (`~/.local/state/sbae9-audiomon/ae9-debug.log`, plus the Event
  Log page). Times are local, to the second, so they line up with
  `journalctl -k`. It records:
  - the card's nodes coming and going;
  - running / idle / suspended changes;
  - wiring;
  - apps starting and stopping;
  - SILENT start and end.

  SILENT lines carry the driver version and srcversion.
- **Meters**: RMS with VU ballistics, sample peak, a 2 s peak hold and a clip
  light. Stats: Peak, RMS, Avg since reset, Max since reset.
- **Manual meters**: two meters with 2 / 4 / 6 / 8 unlinked ports, to wire by
  hand in Helvum, qpwgraph or pw-link.
- **Looks like Sound Blaster Command**, in its Helix palette:
  - its own title bar (or the desktop's, with `--frame`);
  - sidebar pages: Monitor, Event Log, Manual Meters and Settings;
  - SBC's status bar showing the card's state;
  - quick toggles for the three monitoring options.
- **Fake AE-9 test rig**, built like SBC's from its snapshot of the real
  machine. It runs 13 automated tests, and `tools/fake_ae9.py` shows the real
  window on a fake card going through playback, suspend, a silent restart
  and a drop-out. Nothing real is touched.
- **install.sh**: the `sbae9-audiomon` command, a menu entry and the app icon
  ("Neon VU Meter Diagnostics", cut out by `tools/make_icons.py`, adapted
  from SBC's).
