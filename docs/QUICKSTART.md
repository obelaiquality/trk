# Quick start

Use Git and Python 3.9 or later. The web app runs on your machine. You can also use the CLI on its own. These examples use Bash or Zsh.

## 1. Try the sample board

```sh
git clone https://github.com/obelaiquality/trk.git
cd trk
python3 --version
```

Run the demo in a temporary folder. The parentheses keep the demo settings inside this block. Your existing board and default stay unchanged.

```sh
(
  demo=$(mktemp -d) || exit 1
  export TRK_DB="$demo/tracker.db" TRK_ME=Alex
  ./bin/trk demo && ./bin/trk ui --open
)
```

Open **All workstreams** and pick a ticket. Look at the next step and the history. Try the board view. If the browser does not open, use the sign-in link the command prints. Keep the link private. Press **Ctrl+C** in the terminal to stop the server.

## 2. Create your own board

Keep your work separate from the example. From the clone, choose a folder where you want to store your board. This example creates one outside the repository.

```sh
mkdir -p "$HOME/trk-project"
export TRK_DB="$HOME/trk-project/tracker.db"
./bin/trk init
./bin/trk doctor
```

Confirm the path before adding tickets. If that file already holds a board, `init` can upgrade its schema. Choose a new path if you want an empty board. Back up an existing board before an upgrade. The first `init` can record the board as your default. Use `trk init --default` to change the default deliberately.

The Claude Code hook is optional. On a machine without that hook, `doctor` can report a hook failure even when the database and schema are ready.

## 3. Work on a ticket

```sh
./bin/trk add ws "Retrying an upload creates a duplicate" priority=P1 stage=ready \
  outcome="Two retries return the same file ID" \
  next_step="Simulate a timeout after the server saves the file"
./bin/trk q ready --limit 5
```

Use the ID from `add ws` in place of `1`. An item is a smaller task on the same ticket.

```sh
./bin/trk add item 1 "Add a test for two concurrent retries"
./bin/trk set 1 stage=developing
./bin/trk show 1 --brief
./bin/trk ui --open
```

Finish the item and record the result when you have tested the fix. See the [worked example](../README.md#track-a-bug) and [delivery stages](STAGES.md).

## 4. Return to your work

Set the same `TRK_DB` in a new terminal to use this board from another folder. Use `unset TRK_DB` to resume automatic selection. Run `./bin/trk doctor` to confirm the active path.

For a command on your PATH, install from the clone with `pipx install .`. Then use `trk` in place of `./bin/trk`.

| If you want to… | Start here |
|---|---|
| Review a design or a build | [Screenshots and clips](VISUAL-REVIEW.md) · [Playtest cards](PLAYTESTS.md) |
| Pick up work with another agent | [Codex, Claude Code and OpenCode](AGENT-INTEGRATIONS.md) · [Claims and handbacks](AGENT-BOARD.md) |
| See work that needs attention | [User guide](USER-GUIDE.md) · [Autopilot](AUTOPILOT.md) · [Connectors](CONNECTORS.md) |
| Review model choice and cost | [Routing](ROUTING.md) · [Session usage](SESSION-USAGE.md) |
