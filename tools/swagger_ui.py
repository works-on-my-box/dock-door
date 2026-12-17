"""The files of Swagger UI that the API docs page (ApiDocs.Page) serves, packed into the class ApiDocs.SwaggerUI.

Usage: python3 -B tools/swagger_ui.py PACKAGE
PACKAGE is the folder of the npm package swagger-ui-dist (npm pack swagger-ui-dist@5.36.0, then tar -xzf the .tgz:
the folder package/). The script writes src/ApiDocs/SwaggerUI.cls: one XData block for each file the docs page
uses - the bundle, its stylesheet, the license of Swagger UI (Apache License 2.0), its NOTICE and the notices of the
libraries inside the bundle - gzip-compressed and in base64, with the SHA-256 of the file as it is in the package.
It also copies the license, the NOTICE and the notices into src/swagger-ui/, next to the app's sources. Nothing is
downloaded and the files are not changed: the page gets them byte for byte.
"""
import base64
import gzip
import hashlib
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLASS = os.path.join(ROOT, "src", "ApiDocs", "SwaggerUI.cls")
NOTICES = os.path.join(ROOT, "src", "swagger-ui")
# the name the page asks for, the XData block, the Content-Type
FILES = [
    ("swagger-ui-bundle.js", "BundleJs", "application/javascript"),
    ("swagger-ui.css", "Css", "text/css"),
    ("LICENSE", "License", "text/plain"),
    ("NOTICE", "Notice", "text/plain"),
    ("swagger-ui-bundle.js.LICENSE.txt", "BundleNotices", "text/plain"),
]
COPIED = ("LICENSE", "NOTICE", "swagger-ui-bundle.js.LICENSE.txt")


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    package = sys.argv[1]
    with open(os.path.join(package, "package.json"), encoding="utf-8") as f:
        meta = json.load(f)
    if meta.get("name") != "swagger-ui-dist":
        sys.exit("{}: not the package swagger-ui-dist".format(package))
    version = meta["version"]
    out = ["/// The files of Swagger UI {} (npm package swagger-ui-dist; Apache License 2.0, by SmartBear Software) that".format(version),
           "/// the API docs page (ApiDocs.Page) serves under &lt;app&gt;/docs/: each file gzip-compressed and in base64, with the SHA-256",
           "/// of the file in the package. Written by tools/swagger_ui.py; the license and the notices are also in src/swagger-ui/.",
           "Class ApiDocs.SwaggerUI [ Abstract ]",
           "{",
           "",
           "Parameter VERSION = \"{}\";".format(version),
           ""]
    for name, block, ctype in FILES:
        with open(os.path.join(package, name), "rb") as f:
            data = f.read()
        packed = base64.b64encode(gzip.compress(data, 9, mtime=0)).decode("ascii")
        out.append("/// {}, {} bytes".format(name, len(data)))
        out.append("XData {}".format(block))
        out.append("{")
        out.append('<file name="{}" type="{}" sha256="{}">'.format(name, ctype, hashlib.sha256(data).hexdigest()))
        out.extend(packed[i:i + 76] for i in range(0, len(packed), 76))
        out.append("</file>")
        out.append("}")
        out.append("")
    out.append("}")
    with open(CLASS, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    os.makedirs(NOTICES, exist_ok=True)
    for name in COPIED:
        shutil.copyfile(os.path.join(package, name), os.path.join(NOTICES, name))
    print("{}: Swagger UI {}; {} copied to {}".format(os.path.relpath(CLASS, ROOT), version, ", ".join(COPIED),
                                                     os.path.relpath(NOTICES, ROOT)))


if __name__ == "__main__":
    main()
