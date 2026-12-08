# Oneframe Lab

Make 3D from a single photo, on your own PC. Oneframe Lab is a playground: you pick a photo, wire
up models as nodes in a graph (depth, points, masks and more), press Run, and compare what each one
makes side by side. Everything runs locally; nothing is uploaded, and nothing downloads unless you
press Install or Download.

![The first page: a photo, MoGe-2 and its results side by side](docs/images/first-page.png)

Every command here works in PowerShell and in bash. A command's own options go after `--`, as in
`npm run models:download -- depth.moge2`; that rule holds for every `npm run` command.

## Quick start (Windows, PowerShell)

```powershell
winget install -e --id Git.Git; winget install -e --id OpenJS.NodeJS.LTS; winget install -e --id astral-sh.uv
# then open a new PowerShell window, so it finds them
git clone https://github.com/cbgithub7/oneframe-lab; cd oneframe-lab
npm install
npm start
```

On Linux (bash), install Git, [Node](https://nodejs.org) and [uv](https://docs.astral.sh/uv/)
your usual way, then:

```bash
git clone https://github.com/cbgithub7/oneframe-lab && cd oneframe-lab
npm install
npm start
```

`npm install` and the first `npm start` fetch about 0.5 GB: Electron, and the Python 3.15 and
packages the engine runs on, which uv fetches by itself. A Python already on your PC is not used,
and there is no separate setup step.

## Your first run

1. The app opens "A first look: MoGe-2's depth and points". Press **Pick a photo** on the Photo
   card and choose any photo.
2. Press **Install everything this graph needs**. It shows what it will fetch and how big it is,
   and checks your drive has room first:
    - the MoGe runtime, the Python environment the model runs in: about 4.7 GB with an NVIDIA card,
      about 0.8 GB without one;
    - MoGe-2's weights: 1.3 GB (`1,323,815,904` bytes).

   Each card also has its own Install or Download button, for one thing at a time.
3. Press **Run**. The points and the depth appear on the right; drag the points to turn them.

MoGe-2 is under the MIT licence, so the first graph is free to use for anything. Other models keep
their own licences, which each card shows; some are for non-commercial use only. The app never
bundles a model's weights: they come from the model's own page when you press Download.

## Settings you can change

Set these before `npm start`. In PowerShell they last for that window; in bash, for that shell.

| What | PowerShell | bash |
| --- | --- | --- |
| Where everything is kept: runtimes, weights, results, logs (default: `%LOCALAPPDATA%\OneframeLab-dev`, or `~/.local/share/oneframe-lab-dev`) | `$env:ONEFRAME_DATA = "D:\OneFrame"` | `export ONEFRAME_DATA=/data/oneframe` |
| The uv to use, when it is not on your `PATH` | `$env:ONEFRAME_UV = "C:\Tools\uv.exe"` | `export ONEFRAME_UV=/opt/uv/uv` |
| Folders of your own nodes ([writing a node](docs/nodes.md#folders-of-your-own)); several are separated by `;` on Windows, `:` on Linux | `$env:ONEFRAME_NODES = "D:\my-nodes"` | `export ONEFRAME_NODES=/home/me/my-nodes` |
| Folders of your own graphs | `$env:ONEFRAME_GRAPHS = "D:\my-graphs"` | `export ONEFRAME_GRAPHS=/home/me/my-graphs` |
| Only in a container that runs as root, where Chromium's sandbox cannot start | `$env:ONEFRAME_NO_SANDBOX = "1"` | `export ONEFRAME_NO_SANDBOX=1` |
| A mirror of Hugging Face to download weights from, if you use one | `$env:HF_ENDPOINT = "https://hf-mirror.example"` | `export HF_ENDPOINT=https://hf-mirror.example` |

To unset one: `Remove-Item Env:ONEFRAME_DATA` in PowerShell, `unset ONEFRAME_DATA` in bash.

## When something goes wrong

- **The drive is full.** Install and Download check first, and say how much they need, how much is
  free and on which drive. Free some space, or set `ONEFRAME_DATA` to a folder on another drive.
- **"uv was not found".** Install uv (above), open a new window, or set `ONEFRAME_UV` to its path.
- **PowerShell says running scripts is disabled.** Type `npm.cmd` where it says `npm`, or allow
  your own scripts once: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.
- **Anything else.** `npm run diagnose` writes one file, with your user name taken out of every
  path, to attach to an issue; it says where.

## For developers

How it is built, the checks, the developer tools and their exit codes are in
[docs/development.md](docs/development.md). Start with [AGENTS.md](AGENTS.md) for the rules and
[docs/handoff.md](docs/handoff.md) for where the work stands.

## Licence

The app's own code is under the [MIT licence](LICENSE). Each model a node runs keeps its own
licence for its code and its weights, which the node's manifest states and the app shows; some
are for non-commercial use only.
