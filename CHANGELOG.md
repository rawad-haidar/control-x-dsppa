# Changelog

## 1.0.14

- Fix "Zone N did not switch" when the leave source is SD/USB: the amplifier reports that input as 0xD1, which was taken for a refusal. Leaving a group and parking rooms are also faster, because they no longer wait for a reply that never comes.
- Say clearly when the DLNA player is unavailable, before any room is switched, instead of leaving the rooms silent.
- Undo the playback changes of 1.0.12, which could make a stop fail with an error, and so block Music Assistant from starting new music, when the amplifier did not confirm an input change. Play, stop, join and leave work as in 1.0.11 again. The volume sync switch of 1.0.13 stays.
- Add a diagnostics download (Settings, Devices & services, Control-X, three dots, Download diagnostics) with the room states, the linked players and the latest commands and amplifier replies, to find out why a room is silent. Logins and query strings are removed from stream addresses.

## 1.0.13

- New **Sync group volume** switch on the amplifier's device, off by default. With it on, changing the volume of any grouped room, or Music Assistant's group slider, sets every room in the group to the same level. With it off, each room keeps its own level as before. The choice is kept after a restart.

## 1.0.12

- Adding a room to a group or removing one no longer stops the music in the other rooms. If the shared DLNA player is interrupted when a room changes input, it is resumed for the rooms still listening (with a log warning). Music that was stopped or paused on purpose stays stopped.
- Stopping a room that is not in the group, but still listens to the shared DLNA player, now takes only that room off the player instead of stopping it for everyone.

## 1.0.11

- Grouped rooms keep their own volume. A room's slider and volume buttons now change only that room, and Music Assistant's group slider moves every room while keeping their balance. Before, each room's level was copied to the whole group, so all rooms ended up at the last level sent and the group slider jumped back.
- The volume slider no longer goes up and down while a change settles: a room shows the level you asked for until the amplifier confirms it, instead of an older reading. When a slider is dragged, only its latest position is sent instead of replaying every step.

## 1.0.10

- Fix rooms staying silent while their DLNA renderer plays: starting playback now checks with the amplifier that each room really switched on and moved to DLNA, and repeats the command if it did not. Before, the command was sent once, or skipped when the integration wrongly believed the room was already on DLNA. A warning is logged if a room still does not switch.
- Fix "Zone N did not switch to the leave source" when a room leaves a group: the amplifier gets more time to report the change, another unused input (AUX2 or DVD) is tried if it does not take the leave source, and any silent input is accepted. The error now says which source the amplifier reports. Parking rooms uses the same check.
- Playing to Gym while DLNA rooms (Pool, BBQ, Pergola, Bar) are grouped with it now also plays on their DLNA renderer; pause, play and stop follow too.
- Rooms joining Gym while it plays go to their own DLNA renderer instead of Gym's AUX1 input, when the stream address is known.

## 1.0.9

- Fix rooms that leave a group (or are parked) still hearing music: the leave input defaulted to AUX1, which is Gym's VLC input. The default is now AUX2, a leave input that collides with a line-in input is replaced automatically (with a log warning), and line-in inputs are no longer offered in the options.
- Resolve line-in inputs (AUX1) even when the amplifier's source table is missing or renamed, so Gym keeps working after a slow start-up.
- Retry reading zone names and source names when the amplifier did not answer at start-up, instead of keeping them empty until a restart.
- Announcements no longer replace the zone's last media, so joining a room after a TTS announcement replays the music, not the announcement.
- A line-in zone whose input cannot be resolved is left alone when its group wakes, instead of being switched to the DLNA input.
- Over-long SD/USB folder or track names now give a clear error instead of an unexpected exception.
- Remove a duplicate attribute and dead code; add unit tests for source handling.

## 1.0.8

- Fix joining a line-in zone (Gym on AUX1/VLC) to a DLNA group: it no longer fails with "DLNA renderer None is unavailable". The zone switches to its line input and its player gets the leader's stream.
- Grouped line-in zones follow the leader's new tracks and play/pause/stop.
- When the line-in player starts, rooms in the group that are on DLNA stay on DLNA.
- Leaving the group stops the line-in player, so the room goes quiet.

## 1.0.7

- Package supplied version 1.0.6 as Control-X for DSPPA AM8328.
- Add HACS metadata, installation and update instructions, and a brand icon.
- Preserve the dsppa_am8328 domain and device-control logic.
- Exclude backup files and compiled caches.
- Add syntax, JSON and package layout checks.
- Document source/license status without assigning an unsupported license.
