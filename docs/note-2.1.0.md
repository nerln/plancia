Today becomes a page: the one thing that matters, the questions your agents ask you, things to
try, deadlines, what moved and what it cost. You answer with a tap and the answer goes back to
the chat that asked.

## What changes for you

- **Update and open Today.** It is the new page, filled from the data you already have. Nothing
  to set up.
- **Summaries are off after the update.** Before 2.1 the text at the top of Today was written by
  a model every time the day had changed. Now that happens only if you turn it on in Settings,
  where you pick the model and see what each summary cost. Everything else on the page costs nothing.
- **Agents can ask you things.** The `plancia` tool has a new action, `pagina`, for Claude Code
  and Codex. There is no extra tool, so sessions do not get heavier.
- **Pages for the week and for each project**, with blocks you choose, and a small JSON format to
  export and import them.

## Also

- Resume delivers a task to a Claude Code session that is still open, as a message in the same
  conversation.
- Mac app: notifications are signed by Plancia instead of Script Editor. The new page is in the
  browser; in the Mac app Today stays as it was, with the Summaries switch in Settings.
- "Ask Plancia" in the Mac app is now something you type: no microphone, and the answer is
  written. The spoken recap is still there when you ask for it.
- Token counts on the page count each answer once. The totals in Archive still repeat some
  answers and read higher than they should.
- The voice panel (Jarvis) is off: no shortcut, no menu entry, no microphone. The code is still
  there, behind `"jarvis": true` in config.json. Without it Option+Space goes back to your other apps.
- The overview no longer rereads the whole conversation index: on a large archive that took
  tens of seconds at every refresh.
- The hooks stay silent on turns no person wrote, and stay under a size limit
  (`plancia misura-hook` shows it).

## Security

- The local server now answers only requests addressed to this computer (`127.0.0.1`, `localhost`
  or `[::1]`, on its own port), refuses anything sent by another web page, and cannot be shown
  inside one. Earlier versions did not check this. **If you use 2.0.0 or older, update.**

## Known limits

- The switch and the page were tested with a stand-in for the `claude` command. The cost line
  shows what the real command reports, and has not been seen yet on a paid summary.
- The disk image is not signed by Apple: macOS asks you to allow the app once, in System
  Settings, Privacy & Security.
- On a phone the page is laid out for small screens, but Plancia still answers only on the
  computer it runs on.

## Installing

New: `claude plugin marketplace add nerln/plancia && claude plugin install plancia@plancia`, or

```bash
git clone https://github.com/nerln/plancia.git ~/dev/plancia
cd ~/dev/plancia
./bin/plancia install
./bin/plancia init
./mac/build.sh --install
```

Upgrading: pull, run `./bin/plancia install` again, then `./mac/build.sh --install`. The archive
gets its new tables by itself the first time it opens. Python 3.9 or later; the Mac app needs
macOS 26. On Windows and Linux use `python bin/plancia serve --open`.

GPL-3.0-or-later. No licence keys and no activation.
