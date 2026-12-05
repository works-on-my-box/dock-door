"""The CrunchCo data of the app, fetched and checked: the 17 CSV files of the contest snapshot of Friday 11 Dec 2026.

Usage: python3 tools/fetch_dataset.py DEST [LOCAL]
DEST/dataset/ gets the snapshot. Every file is checked against its SHA-256 in tools/dataset.sha256 before it is
written. A snapshot file already in DEST/dataset/
or in LOCAL (a folder with the snapshot, such as dataset/ of the clone) with the right SHA-256 is used as it is;
any other is downloaded from DATASET_URL + its name, three tries 5 s apart. DATASET_URL defaults to the dataset/ folder
of the contest template sc-developer-contest-setup on GitHub, at the commit the app is tested on. Only the 17 file
names of tools/dataset.sha256 are fetched, and nothing fetched is run.
Exit code 0 when the dataset is in DEST and checked; otherwise one line says what failed and what to do.
"""
import hashlib
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
# https://github.com/isc-chlangle/sc-developer-contest-setup, commit of 24 Nov 2026
DEFAULT_URL = ("https://raw.githubusercontent.com/isc-chlangle/sc-developer-contest-setup/"
               "90f15b90705043aab2cd79092db925acc3604a62/dataset/")
TRIES, PAUSE = 3, 5
TO_DO = ("Put the 17 CSV files of the contest snapshot into dataset/ of the folder you install from "
         "(or set DATASET_URL to an address that has them) and run again.")


class Failed(Exception):
    pass


def sums(name):
    """{file name: SHA-256} of tools/<name>, in the format of sha256sum."""
    with open(os.path.join(HERE, name), encoding="ascii") as f:
        return {file: digest for digest, file in (line.split() for line in f if line.strip())}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def write(folder, name, data):
    os.makedirs(folder, exist_ok=True)
    part = os.path.join(folder, name + ".part")
    with open(part, "wb") as f:
        f.write(data)
    os.replace(part, os.path.join(folder, name))


def download(url, name, want):
    why = ""
    for i in range(TRIES):
        if i:
            time.sleep(PAUSE)
        try:
            with urllib.request.urlopen(url + name, timeout=60) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            why = "HTTP {}".format(e.code)
            continue
        except Exception as e:  # any other failure of the address: no answer, a cut answer, not a URL
            why = str(getattr(e, "reason", None) or e) or type(e).__name__
            continue
        if sha(data) == want:
            return data
        why = "SHA-256 {} instead of {}: not the contest snapshot".format(sha(data), want)
    raise Failed("Dataset: {}{} failed {} times ({}). {}".format(url, name, TRIES, why, TO_DO))


def fetch(dest, local=""):
    """The dataset into dest, checked; returns "" or the line that says what failed and what to do."""
    url = os.environ.get("DATASET_URL") or DEFAULT_URL
    url += "" if url.endswith("/") else "/"
    folder, found, downloaded = os.path.join(dest, "dataset"), 0, 0
    try:
        for name, want in sorted(sums("dataset.sha256").items()):
            data = None
            for place in (folder, local):
                here = read(os.path.join(place, name)) if place else None
                if here is not None and sha(here) == want:
                    data, found = here, found + 1
                    break
            if data is None:
                data, downloaded = download(url, name, want), downloaded + 1
            if read(os.path.join(folder, name)) != data:
                write(folder, name, data)
    except Failed as e:
        return str(e)
    print("Dataset: the 17 files of the contest snapshot checked by SHA-256 ({} found locally, {} downloaded{})."
          .format(found, downloaded, " from " + url if downloaded else ""))
    return ""


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    failed = fetch(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "")
    if failed:
        print(failed, file=sys.stderr)
    sys.exit(1 if failed else 0)
