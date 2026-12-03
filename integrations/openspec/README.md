# OpenSpec with trk

[OpenSpec](https://github.com/Fission-AI/OpenSpec) (npm `@fission-ai/openspec`, command `openspec`) keeps a project's specs and proposed changes as files in the repo. trk reads those files and shows progress. What trk does and does not do is in [docs/OPENSPEC.md](../../docs/OPENSPEC.md). OpenSpec is optional: trk works without it.

## Start a new project

1. Add the workstream. The repo must be a local path.

   ```
   trk add ws "My app" repo=~/src/my-app
   ```

2. Make the folder and set up OpenSpec in it. Turn telemetry off first.

   ```
   mkdir -p ~/src/my-app && cd ~/src/my-app && git init
   export DO_NOT_TRACK=1
   openspec init --tools claude --scope project .
   ```

3. Copy [config.yaml](config.yaml) over `openspec/config.yaml`. Replace `__PROJECT__`, `__TRK_WS__` (the workstream id from `trk ls`) and `__OWNER__`.

4. In Claude Code, in that folder, run `/openspec-propose <change-name>`. Then check the files:

   ```
   openspec validate <change-name> --strict
   ```

5. The owner reads the proposal, design, specs and tasks before any code is written. Then run `/openspec-apply-change`.

6. Follow progress with `trk spec <id>`, or open the workstream in `trk ui` and read the Spec section. `trk tick` raises `spec_ready` when every task of a change is done.

7. Archive with `/openspec-archive-change` only when the acceptance evidence exists. Ticked boxes are not evidence.

## Safety notes

- Never run `openspec init --scope global`. It writes into your home folder and so changes every project.
- `openspec feedback` posts to the internet. `openspec install` downloads code. `openspec store` manages stores outside the repo. Do not run them from an agent. To block them, add deny rules to `.claude/settings.json`:

  ```json
  {"permissions": {"deny": ["Bash(*openspec feedback*)", "Bash(*openspec install*)", "Bash(*openspec store remove*)"]}}
  ```

- Set `DO_NOT_TRACK=1` in your shell profile so OpenSpec sends no telemetry.
- The `openspec` command looks for its folder in the parent folders. Run it from the repo root.
- Keep real customer and personal data out of specs. Use synthetic examples.
- trk only reads the files, and runs `openspec validate` when you ask for `trk spec --validate`. It never runs any other `openspec` command.
