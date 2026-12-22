# ClassGuard

ClassGuard is a privacy-oriented classroom safety monitoring prototype developed for the CAT304 Group Innovation Project at Universiti Sains Malaysia (USM).

It detects potentially concerning sounds and speech through a two-tier detection pipeline, with local AI inference, secure MQTT communication, PostgreSQL storage and an authenticated staff dashboard.

## Key Features

- Acoustic detection using YAMNet and Silero VAD.
- Local speech recognition and semantic screening using Whisper Small and deterministic rules.
- Candidate-based audio transmission over mutually authenticated MQTT.
- AES-256-GCM encrypted incident evidence and configurable retention.
- Real-time dashboard with teacher and administrator roles.
- Incident review, audio playback, audit logging and system health monitoring.

## System Architecture

```text
Audio Input
    |
Edge Device
(Acoustic Gate + Optional Speech Gate)
    |
Private MQTT Broker (Mutual TLS)
    |
Verification Server
(Whisper Small + Rules)
    |
    +----> PostgreSQL (Encrypted Evidence)
    |
    +----> FastAPI / WebSocket
                |
          Staff Dashboard
```

Audio is processed locally at the edge. Only flagged candidates are transmitted for further verification. Associated evidence is requested when an event satisfies the configured alert policy.

Ordinary speech is not continuously transmitted or persistently stored, although incident evidence may contain surrounding speech.

The local demonstration runs both tiers on a single computer. See [ARCHITECTURE.md](ARCHITECTURE.md) for details.

## Requirements

| Component | Requirement |
|---|---|
| Operating System | Linux x86-64 / Windows WSL2 |
| Ubuntu | 24.04 LTS (recommended) |
| Python | 3.12 with venv |
| Node.js | 24 with npm |
| System Dependencies | Git, curl, OpenSSL, FFmpeg, PortAudio |
| Raspberry Pi | Not required for local demo |
| Internet | Dependency installation and model provisioning |

## 1. Setup

### Windows: Install or Check WSL2

Open PowerShell:

```powershell
wsl -l -v
```

If Ubuntu 24.04 is not installed:

```powershell
wsl --install -d Ubuntu-24.04
```

Ensure the distribution uses WSL Version 2, then launch Ubuntu:

```powershell
wsl -d Ubuntu-24.04
```

If your distribution is named `Ubuntu`, use `wsl -d Ubuntu` instead.

All following commands should be run inside Ubuntu. Native Linux users can skip this step.

### Install Dependencies

```bash
sudo apt update
sudo apt install -y git curl python3-venv openssl ffmpeg libportaudio2
```

### Install Node.js 24

```bash
curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash

export NVM_DIR="$HOME/.nvm"
source "$NVM_DIR/nvm.sh"

nvm install 24
nvm use 24
nvm alias default 24
```

Verify the environment:

```bash
python3 --version
node -v
npm -v
which node
which npm
```

Node.js and npm should point to the Linux NVM directory, not a Windows installation.

### Clone the Repository

```bash
cd ~
git clone -b selina https://github.com/SelinaTan05/CAT304.git classguard-review
cd classguard-review
```

The current dashboard release is published on the SelinaTan05 fork. The upstream GSheng05 branch may lag. For WSL2 users, keep the repository inside the Linux home directory rather than `/mnt/c/`.

## 2. Run ClassGuard

The quickstart script installs application dependencies, creates a Python virtual environment, builds the dashboard and prepares a temporary PostgreSQL instance and private MQTT broker.

Run all project commands from the repository root as a non-root user.

### Option A — Acoustic Demo

Recommended for first-time setup. No additional speech recognition model is required.

```bash
sh deploy/quickstart.sh
```

1. Open the dashboard URL displayed in the terminal.
2. Sign in using the provided temporary credentials.
3. Press Enter to replay a generated acoustic event.
4. Review the event in the dashboard as harmless.
5. Enter `q` to stop the demonstration.

This mode uses the current two-tier architecture with the historical `legacy` acoustic profile and `rules` verifier. It deliberately generates a false alarm to demonstrate the incident review workflow.

### Option B — Semantic Demo

Uses local Whisper Small speech recognition and deterministic verification rules.

Download the model once:

```bash
python3 -m deploy.provision_asr small "$HOME/classguard-models/whisper-small"
```

Configure the model path:

```bash
export CLASSGUARD_WHISPER="$HOME/classguard-models/whisper-small"
```

Start the demonstration:

```bash
sh deploy/quickstart.sh \
  --semantic-model "$CLASSGUARD_WHISPER" \
  --semantic-threads 4
```

The demo evaluates generated ordinary speech and a generated concerning speech event. Open the dashboard using the URL and credentials displayed in the terminal.

Speech screening and independent server-side verification run locally without uploading audio to external AI services.

### Demo Comparison

| Feature | Acoustic | Semantic |
|---|---|---|
| Edge profile | Legacy | Balanced |
| Acoustic detection | Yes | Yes |
| Speech recognition | No | Yes |
| Semantic verification | No | Yes |
| MQTT and PostgreSQL | Yes | Yes |
| Authenticated dashboard | Yes | Yes |
| Additional ASR model download | No | Yes |
| Physical hardware required | No | No |

Both modes use synthetic audio, temporary accounts and temporary storage. Demo records are not intended to persist after shutdown.

Internet access may be required when running quickstart to install dependencies. Model inference itself runs locally.

For persistent installation and Raspberry Pi deployment, refer to [HARDWARE-HANDOFF.md](HARDWARE-HANDOFF.md).

## 3. Automated Validation

Acoustic acceptance check:

```bash
sh deploy/quickstart.sh --check
```

Semantic acceptance check:

```bash
sh deploy/quickstart.sh \
  --semantic-model "$CLASSGUARD_WHISPER" \
  --semantic-threads 4 \
  --check
```

For browser-based validation, install Playwright Chromium after preparing the demo environment:

```bash
.venv/bin/python -m playwright install chromium
```

Then run:

```bash
sh deploy/quickstart.sh \
  --semantic-model "$CLASSGUARD_WHISPER" \
  --semantic-threads 4 \
  --check --browser
```

See [TESTING.md](TESTING.md) for detailed evaluation results and performance measurements.

## 4. Update the Project

Stop the running demonstration before updating.

```bash
cd ~/classguard-review
git status
git pull --ff-only origin selina
```

Restart using either demonstration command. Previously downloaded compatible models can be reused.

## 5. Troubleshooting

| Issue | Solution |
|---|---|
| `nvm: command not found` | Install NVM and load `~/.nvm/nvm.sh` |
| `node: command not found` | Run `nvm use 24` |
| npm points to Windows | Activate Linux Node.js through NVM |
| Python venv fails | Install `python3-venv` |
| Dashboard unavailable | Check the displayed URL and terminal output |
| Whisper model unavailable | Check `CLASSGUARD_WHISPER` and provision the model |
| Model checksum mismatch | Provision into a clean directory |
| Browser validation fails | Install Chromium and required system libraries |
| Port already in use | Stop previous demo instances |

Check FFmpeg Flite support for the synthetic speech demo:

```bash
ffmpeg -hide_banner -filters 2>/dev/null | grep flite
```

## 6. Project Structure

```text
CAT304/
├── classguard/      # Detection and verification
├── dashboard/       # React staff dashboard
├── deploy/          # Setup and deployment tools
├── evaluation/      # Detection and performance evaluation
├── models/          # Bundled model assets
├── tests/           # Automated tests
└── docs/            # Supporting documentation
```

## 7. Documentation

| Document | Description |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | System architecture |
| [PROGRESS.md](PROGRESS.md) | Development progress |
| [TODO-LIST.md](TODO-LIST.md) | Remaining tasks |
| [TESTING.md](TESTING.md) | Testing and evaluation results |
| [HARDWARE-HANDOFF.md](HARDWARE-HANDOFF.md) | Hardware setup and deployment |
| [DECISIONS.md](DECISIONS.md) | Engineering decisions |
| [MODELS.md](docs/MODELS.md) | Detection models and verification |
| [DASHBOARD.md](docs/DASHBOARD.md) | Dashboard and review workflow |
| [SECURITY.md](docs/SECURITY.md) | Security and privacy |
| [REPORT.md](docs/REPORT.md) | Technical report materials |

Deployment configuration templates are available in [`deploy/.env.example`](deploy/.env.example).
## Dashboard release and existing installations

The staff workspace includes Overview, Incidents, Analytics, System Health, Audit Log and Settings. See [dashboard operation and screenshots](docs/DASHBOARD.md). Existing databases require the [dashboard migration and category backfill](docs/DASHBOARD.md#existing-database-upgrade) before starting the upgraded service. No migration is needed for a fresh installation.
