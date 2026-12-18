# Security

Map Forge runs on players' PCs, so its security promises are simple and kept small (constitution
Article II):

- It **never writes** to the game install, the launcher's files or the registry; maps go only to the
  player's own Maps folder.
- It is a **local app**: its server listens on the player's own machine only. No accounts, no
  telemetry, no cloud.
- Its **only network use** is to this project's own GitHub releases, and nothing else:
  - the update check: one anonymous request to GitHub's public releases API per session, and - when the
    player chooses to update - downloading the installer, which is checked against the size and the
    SHA-256 in the release notes before it runs;
  - the game engine view's engine (OpenBFME's runtime, no game files), only when the player asks for it
    in the installer or in the app: one file from a fixed address, checked against the size and the
    SHA-256 built into that version before anything is unpacked. Nothing in it runs while it installs.
- What each part of the code may do (files, network, processes) is listed in
  `security/capabilities.json`; new reach is the owner's decision, checked by `tools/pr_gate.py`.

## Reporting a problem
If you find something that breaks these promises - a way to make the app write outside the Maps folder,
reach the network unexpectedly, run something it shouldn't, or accept a tampered update - please report it
privately through GitHub's **Report a vulnerability** (the repository's Security tab) rather than a public
issue. Say what you found, how to reproduce it, and which version. You'll get an answer, and a fix in a
release with credit if you want it.

## Supported versions
The latest release. Updates are offered inside the app (from 0.9.6.1 on, also for four-part versions).
