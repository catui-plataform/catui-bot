# CATui Bot

Private Discord control for CATui emulator updates.

Checks upstream commits against the source bases in the CATui store, shows the latest release when available, and asks for approval before updating a core. Supports PCSX2, Eden, RPCS3, shadPS4, PPSSPP, Cemu and Flycast; comparisons require a saved source baseline.

The bot also checks the releases of `catui-plataform/catui` every five minutes and posts new ones to the announcement channel, always as a single message laid out from the release notes themselves. Each tag is posted once: it is recorded in the state database and looked for in the channel before posting, so restarts and releases published again do not repeat. On the first start, the existing releases are recorded without posting. Cores live in `catui-plataform/catui-store`.

The core status channel has one message with the consoles CATui runs, drawn like one of its screens (`catui_bot/poster.py`) in pictures of the shape Discord shows the largest. The button under them opens the list of the emulators for anyone in the server. It all comes from the store and the latest release, checked every ten minutes, and the bot edits its own message when something changes. The consoles that are not in the store yet are faded: the list is in `catui_bot/core_status.py`. The pictures in `assets/` are credited in `assets/credits.txt`.

When the bot cannot post in one of these channels, or a check keeps failing for ten minutes, it says so in the private channel, with the permission that is missing, once for each problem and once when it is over.

New commits on the main branch of `catui-plataform/catui` are checked every two minutes and posted to the commits channel, the ones of a push together in one card, with a button to their changes. Merges are left out, and a commit that was only rebased is not posted again.

- `/cores-panel` - choose which cores to monitor.
- `/cores-check` - check commits and review available updates.
- `/chat` - talk to the CATui assistant.
- `/issue` - convert a Discord issue gallery post into a simplified GitHub issue on `catui-plataform/catui` (supports optional message IDs / links for screenshots and extra comments).
- `/release` - format the latest CATui release into the official Discord release announcement template.
- `/commit-preview` - see, only you, how the latest commits look in the commits channel.
- `/status-preview` - see, only you, the pictures of the consoles and the list of emulators.
- `/admin-add` - add an administrator to the bot (Owner only).
- `/admin-remove` - remove an administrator from the bot (Owner only).
- `/admins` - list current bot administrators.
