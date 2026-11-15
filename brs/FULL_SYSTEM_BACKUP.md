# Restore the BRS full-system archive

This private backup contains the current BRS application, all field-guide photos,
the current species information database, the bird detector, and the exact
selected DINOv3 backbone and augmented MLP classifier. Its folder layout preserves
the model paths expected by the app. The original project remains unchanged.

## Restore on this computer

1. Extract the ZIP into a new folder with enough free space. Open its
   `BRS_Full_System` folder. Keep its internal folder layout together.
2. Open PowerShell in that folder. Use the existing working BRS Python environment:

```powershell
.\START_BRS.ps1 -PythonExecutable 'C:\Users\User\Desktop\Bird Recog Project\combined_birds\experiments\dinov3\.venv\Scripts\python.exe'
```

3. Open `http://127.0.0.1:8000`. Stop any other local BRS instance first if port
   8000 is already in use. The first identification loads the saved model.
4. To enable creator editing, create a fresh password with the same Python
   executable and restart the app:

```powershell
& 'C:\Users\User\Desktop\Bird Recog Project\combined_birds\experiments\dinov3\.venv\Scripts\python.exe' brs/setup_app.py --set-password
```

The previous password, session secret and access tokens are deliberately absent.
The species database contains the saved names and catalogue edits.

## Restore on another computer

Install a compatible Python and PyTorch/torchvision pair for that computer's
hardware. The recorded working package versions are in `ENVIRONMENT.json`;
`requirements-system.txt` lists the other dependencies. Virtual environments
are not copied because they depend on the original installation paths. Use the
new environment's Python executable with `START_BRS.ps1`. Use `-Cpu` if needed;
recognition can be considerably slower without a suitable GPU.

The model files are included, so the restored app does not need to download its
backbone. Map records and map tiles still require internet access. The exported
web dependencies in `brs/.vendor` are included as well.

## Public demo access

The Cloudflare Worker source is under `brs/deploy/cloudflare-worker`. Start a
Cloudflare tunnel separately, then pass its current hostname to the launcher:

```powershell
.\START_BRS.ps1 -PythonExecutable 'PATH_TO_YOUR_PYTHON.exe' -TunnelHost 'CURRENT-HOSTNAME.trycloudflare.com'
```

Update the Worker's `UPSTREAM_ORIGIN` to the current tunnel address as described
in the deployment guide. The laptop, app and tunnel must stay running. The
archive does not include Cloudflare credentials or an authenticated tunnel.

## Archive contents and verification

`PACKAGE_MANIFEST.json` records the SHA-256 and size of each included file.
The packaging tool verifies every ZIP entry before declaring the archive ready.
Training datasets, historical experiment checkpoints, temporary uploads, cache
files, passwords, tokens, and Git history are excluded. This is the current
application backup, rather than an archive of the complete research workspace.

Keep this ZIP as a private backup. Model weights are kept outside the GitHub
repository; their original model licence and the individual photo licences
continue to apply. Source credits are retained with the reference images.
