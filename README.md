# CATui Bot

Private Discord control for CATui emulator updates.

Checks upstream commits against the source bases in the CATui store, shows the latest release when available, and asks for approval before updating a core. Supports PCSX2, Eden, RPCS3, shadPS4, PPSSPP, Cemu and Flycast; comparisons require a saved source baseline.

The bot also checks the releases of `catui-plataform/catui` every five minutes and posts new ones to the announcement channel, always as a single message laid out from the release notes themselves. Each tag is posted once: it is recorded in the state database and looked for in the channel before posting, so restarts and releases published again do not repeat. On the first start, the existing releases are recorded without posting. Cores live in `catui-plataform/catui-store`.

The core status channel has one card for each platform of the store, with its cores and emulators. It is checked every ten minutes against `catalog.json` and the latest release, and the bot edits its own cards when something changes. The icons come from the store (or from CATui, when that one is an SVG or too big) and are uploaded as emojis of the bot, again when they change.

New commits on the main branch of `catui-plataform/catui` are checked every two minutes and posted to the commits channel, the ones of a push together in one card, with a button to their changes. Merges are left out, and a commit that was only rebased is not posted again.

- `/cores-panel` - choose which cores to monitor.
- `/cores-check` - check commits and review available updates.
- `/chat` - talk to the CATui assistant.
- `/issue` - convert a Discord issue gallery post into a simplified GitHub issue on `catui-plataform/catui` (supports optional message IDs / links for screenshots and extra comments).
- `/release` - format the latest CATui release into the official Discord release announcement template.
- `/commit-preview` - see, only you, how the latest commits look in the commits channel.
- `/status-preview` - see, only you, the cards of cores and emulators of each platform.
- `/admin-add` - add an administrator to the bot (Owner only).
- `/admin-remove` - remove an administrator from the bot (Owner only).
- `/admins` - list current bot administrators.
