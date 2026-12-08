# Changelog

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
