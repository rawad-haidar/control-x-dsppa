# Changelog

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
