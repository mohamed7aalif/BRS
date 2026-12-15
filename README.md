# Bird Recognition System

[Open BRS-2 in your browser](https://mohamed7aalif.github.io/BRS/)

See [Download the original DINOv3 backbone](DINOV3_DOWNLOAD.md) for the official model and exact revision used in BRS.

**Start here** [READFIRST.txt](READFIRST.txt) explains where to find each version and why I added BRS-2.

BRS identifies a bird in a photo and shows its species information, Dhivehi names in Thaana, and sourced observations.

This repository contains the application and catalogue. The Windows demo runs the Flask interface and API on the laptop. A Cloudflare Quick Tunnel forwards a temporary HTTPS address to that app. Keep both processes running while demonstrating BRS.

See the [BRS-2 browser prototype](brs-2/README.md) for the GitHub Pages edition with EfficientNet-B3 and both crop options.

See [REQUIREMENTS.txt](REQUIREMENTS.txt) for hardware, software, and model files needed by each version.

## Run from the existing project

From the Bird Recog Project root in PowerShell, start the tunnel:

```powershell
.\tmp\brs-tunnel\cloudflared.exe tunnel --url http://127.0.0.1:8000 --protocol http2
```

Copy the hostname printed by Cloudflare. In a second PowerShell window at the same project root, substitute that hostname below:

```powershell
.\combined_birds\experiments\dinov3\.venv\Scripts\python.exe .\brs\app.py --tunnel-host YOUR-HOSTNAME.trycloudflare.com
```

For the stable public URL, complete the Worker configuration below and open [BRS](https://brs.mohamed7aalif.workers.dev) on your phone. The hostname changes when the Quick Tunnel restarts. Creator sign-in is available on localhost.

## Use the Field guide

Search by typing a name or select **Maldives birds only**. Open a species
entry to see its reference photograph, Status in the Maldives, and recorded
sightings. Use **Creator sign in** on localhost to edit catalogue information.

## Model files

For a fresh clone, install the Python dependencies described in the app guide and download and prepare the gated DINOv3 backbone. The repository includes the detector weights, trained classifier checkpoint and class mapping. The expected artifact paths and checksum verification are in brs/combined_model.py and brs/inference.py. The DINOv3 backbone and local runtime database are kept separately from Git.

See [the app guide](brs/README.md) for additional details.

## Stable Cloudflare Workers address

The forwarding Worker is in [brs/deploy/cloudflare-worker](brs/deploy/cloudflare-worker/README.md).
Connect this repository to Cloudflare Workers Builds with these settings:

| Setting | Value |
| --- | --- |
| Worker name | brs |
| Production branch | main |
| Root directory | brs/deploy/cloudflare-worker |
| Build command | npm test |
| Deploy command | npx wrangler deploy |

The Worker forwards the interface and API to the HTTPS Quick Tunnel configured
in that directory's wrangler.jsonc. It validates the public origin before
translating the upload request for Flask, preserves visitor sessions, and blocks
public creator editing. No model runs in Cloudflare Workers.

After restarting the Quick Tunnel, update vars.UPSTREAM_ORIGIN in wrangler.jsonc
and commit to main. The connected build redeploys without changing the address
visitors use. Keep the laptop app's --tunnel-host matched to the tunnel, not to
the Workers hostname. Visitors must refresh after the app or session restarts.

Deployment is complete only after Cloudflare shows a successful deployment and
the actual workers.dev address passes upload and prediction checks.

## Private full-system backup

The creator can build a restorable application archive using
`python brs/tools/package_system.py` from the complete local project.
See [the restoration guide](brs/FULL_SYSTEM_BACKUP.md). The ZIP includes the
selected model and a catalogue snapshot; it is a private local backup and is
kept outside this repository. Passwords, tokens and temporary uploads are
excluded. The source repository continues to exclude model weights.
