# Bird Recognition System

BRS identifies a bird in a photo and shows its species information, Dhivehi names, and sourced observations.

This repository contains the application and catalogue. The Windows demo runs the Flask interface and API on the laptop. A Cloudflare Quick Tunnel forwards a temporary HTTPS address to that app. Keep both processes running while demonstrating BRS.

## Run from the existing project

From the Bird Recog Project root in PowerShell, start the tunnel:

```powershell
.\tmp\brs-tunnel\cloudflared.exe tunnel --url http://127.0.0.1:8000 --protocol http2
```

Copy the hostname printed by Cloudflare. In a second PowerShell window at the same project root, substitute that hostname below:

```powershell
.\combined_birds\experiments\dinov3\.venv\Scripts\python.exe .\brs\app.py --tunnel-host YOUR-HOSTNAME.trycloudflare.com
```

Open the HTTPS link on your phone. The hostname changes when the Quick Tunnel restarts. Creator sign-in is available on localhost.

## Model files

For a fresh clone, install the Python dependencies described in the app guide and provision the exact detector, selected classifier checkpoint, and gated DINOv3 backbone. The expected artifact paths and checksum verification are in brs/combined_model.py and brs/inference.py. The weights and local runtime database are kept separately from Git.

See [the app guide](brs/README.md) for additional details.
