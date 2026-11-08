"""One-time detector download and interactive creator password setup."""
import argparse
import getpass
import json
import secrets
from pathlib import Path
import urllib.request

import bootstrap

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-detector",action="store_true")
    parser.add_argument("--set-password",action="store_true")
    args=parser.parse_args()
    if args.download_detector:
        from torchvision.models.detection import SSDLite320_MobileNet_V3_Large_Weights
        url=SSDLite320_MobileNet_V3_Large_Weights.DEFAULT.url
        folder=HERE/"models";folder.mkdir(exist_ok=True)
        target=folder/url.rsplit("/",1)[1]
        if target.exists():
            print("Detector already installed:",target)
        else:
            import hashlib
            temporary=target.with_suffix(".download")
            print("Downloading official Torchvision detector (about 13 MB)...",flush=True)
            urllib.request.urlretrieve(url, temporary)
            expected=target.stem.rsplit("-",1)[1]
            if not hashlib.sha256(temporary.read_bytes()).hexdigest().startswith(expected):
                temporary.unlink()
                raise RuntimeError("Downloaded detector failed its checksum")
            temporary.replace(target)
            print("Detector installed.")
    if args.set_password:
        from werkzeug.security import generate_password_hash
        password=getpass.getpass("Create a creator password (at least 12 characters): ")
        if len(password)<12:
            raise SystemExit("Use at least 12 characters.")
        if password!=getpass.getpass("Repeat password: "):
            raise SystemExit("Passwords do not match.")
        runtime=HERE/".runtime";runtime.mkdir(exist_ok=True)
        config={"password_hash":generate_password_hash(password,method="scrypt"),"secret_key":secrets.token_hex(32)}
        (runtime/"owner.json").write_text(json.dumps(config),encoding="utf-8")
        print("Creator account configured. Restart the server if it is running.")
    if not args.set_password and not args.download_detector:
        parser.print_help()


if __name__=="__main__":
    main()
