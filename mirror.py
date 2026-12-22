"""Publish or anonymously verify the Inkling SQ20 data image."""

import argparse
import hashlib
import json
import os
import subprocess
import tarfile
import tempfile
from pathlib import Path

REPO = "ghcr.io/djosh34/strata-mirror/inkling-2-mini"
TAG = "sq20-1"
UPSTREAM = ("https://huggingface.co/strata-engine/Inkling-2-Mini-Strata/resolve/"
            "5623ceb47d7a01db827460ce1c23e7818a75661b")
MODEL = "inkling-2-mini-sq20.strata"
SOURCE = "Inkling-2-Mini-SQv2-20.strata"
SIZE = 19_374_768_128
SHA = "429671f8eb5b50e593856e6eb82ebb7da9d1f07e99b553438b196f72cc86a6d6"
TOKENIZER = "tokenizer.json"
TOKENIZER_SIZE = 26_178_678
TOKENIZER_SHA = "7f332727f9a3f093dd452a39cc978e6757627e5dad1b0673aa4e75174f236dd6"
TEMPLATE = "chat_template.jinja"
TEMPLATE_SIZE = 6_868
TEMPLATE_SHA = "53a9035f3255945704b5857657cfb00c1165090c0641c4f782a0cbf268cc16dc"
LICENSE_SHA = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
POLICY = "https://thinkingmachines.ai/model-acceptable-use-policy/"
MANIFEST = "application/vnd.oci.image.manifest.v1+json"
CONFIG = "application/vnd.oci.image.config.v1+json"
LAYER = "application/vnd.oci.image.layer.v1.tar"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def files(part_size):
    for i, offset in enumerate(range(0, SIZE, part_size)):
        yield f"{MODEL}.part-{i:03d}", min(part_size, SIZE - offset), offset
    yield MODEL + ".sha256", len(checksum()), None
    yield TOKENIZER, TOKENIZER_SIZE, None
    yield TEMPLATE, TEMPLATE_SIZE, None


def checksum():
    return f"{SHA}  {MODEL}\n".encode()


def download(path, name, size, offset):
    if name == MODEL + ".sha256":
        path.write_bytes(checksum())
        return
    args = ["curl", "-fsSL", "--retry", "4", "--max-filesize", str(size), "-o", path]
    if offset is not None:
        args.extend(["--range", f"{offset}-{offset + size - 1}"])
    source = SOURCE if offset is not None else name
    subprocess.run([*args, f"{UPSTREAM}/{source}"], check=True)
    require(path.stat().st_size == size, f"wrong download size for {name}")


def check_payload(src, name, joined):
    if name == TOKENIZER:
        require(hashlib.file_digest(src, "sha256").hexdigest() == TOKENIZER_SHA, "bad tokenizer")
    elif name == TEMPLATE:
        require(hashlib.file_digest(src, "sha256").hexdigest() == TEMPLATE_SHA, "bad chat template")
    elif name == MODEL + ".sha256":
        require(src.read() == checksum(), "wrong checksum line")
    else:
        while chunk := src.read(1024 * 1024):
            joined.update(chunk)


def put_blob(path, media_type):
    with path.open("rb") as blob:
        digest = subprocess.check_output(["regctl", "blob", "put", REPO], stdin=blob, text=True)
    return {"mediaType": media_type, "size": path.stat().st_size, "digest": digest.strip()}


def get_blob(path, descriptor, media_type):
    require(descriptor["mediaType"] == media_type, f"expected {media_type}")
    with path.open("wb") as blob:
        subprocess.run(["regctl", "blob", "get", REPO, descriptor["digest"]], stdout=blob, check=True)
    require(path.stat().st_size == descriptor["size"], "wrong blob size")
    with path.open("rb") as blob:
        digest = hashlib.file_digest(blob, "sha256").hexdigest()
    require("sha256:" + digest == descriptor["digest"], "wrong blob digest")


def image_config(layers):
    license_text = Path(__file__).with_name("MODEL-LICENSE.txt").read_bytes()
    require(hashlib.sha256(license_text).hexdigest() == LICENSE_SHA, "wrong Apache 2.0 text")
    labels = {
        "org.opencontainers.image.source": "https://github.com/djosh34/strata-mirror",
        "org.opencontainers.image.description": f"Inkling 2 Mini SQ20 data mirror. Model use policy: {POLICY}",
        "org.opencontainers.image.licenses": "Apache-2.0",
        "io.strata-mirror.license": license_text.decode(),
    }
    return {
        "os": "linux", "architecture": "amd64", "config": {"Labels": labels},
        "rootfs": {"type": "layers", "diff_ids": [layer["digest"] for layer in layers]},
    }


def require_unused_tag(ref):
    head = subprocess.run(["regctl", "manifest", "head", ref], check=False, capture_output=True, text=True)
    require(head.returncode != 0, f"refusing to overwrite {ref}")
    require("[http 404]" in head.stderr, f"cannot check {ref}: {head.stderr}")


def publish(ref, part_size):
    require_unused_tag(ref)
    layers = []
    joined = hashlib.sha256()
    for name, size, offset in files(part_size):
        print(f"Uploading {name} ({size} bytes)")
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / name
            layer = Path(tmp) / "layer.tar"
            download(data, name, size, offset)
            with data.open("rb") as src:
                check_payload(src, name, joined)
                src.seek(0)
                with tarfile.open(layer, "w", format=tarfile.USTAR_FORMAT) as tar:
                    info = tarfile.TarInfo(name)
                    info.size = size
                    info.mode = 0o644
                    tar.addfile(info, src)
            layers.append(put_blob(layer, LAYER))
    require(joined.hexdigest() == SHA, "wrong joined model digest")
    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp) / "config.json"
        config.write_text(json.dumps(image_config(layers)))
        manifest = {"schemaVersion": 2, "mediaType": MANIFEST,
                    "config": put_blob(config, CONFIG), "layers": layers}
    require_unused_tag(ref)
    subprocess.run(["regctl", "manifest", "put", ref, "--content-type", MANIFEST],
                   input=json.dumps(manifest).encode(), check=True)
    print(f"Published {ref}")


def verify(ref, part_size):
    raw = subprocess.check_output(["regctl", "manifest", "get", ref, "--format", "raw-body"])
    print(f"{ref} sha256:{hashlib.sha256(raw).hexdigest()}")
    manifest = json.loads(raw)
    require(manifest["schemaVersion"] == 2 and manifest["mediaType"] == MANIFEST, "expected one OCI image")
    layers = manifest["layers"]
    expected = list(files(part_size))
    require(len(layers) == len(expected), "wrong layer count")
    joined = hashlib.sha256()
    with tempfile.TemporaryDirectory() as tmp:
        blob = Path(tmp) / "blob"
        get_blob(blob, manifest["config"], CONFIG)
        require(json.loads(blob.read_bytes()) == image_config(layers), "wrong image config")
        print(f"linux/amd64, Apache-2.0 text SHA-256 {LICENSE_SHA}, policy {POLICY}")
        for layer, (name, size, _) in zip(layers, expected):
            get_blob(blob, layer, LAYER)
            with tarfile.open(blob, "r:") as tar:
                member, = tar.getmembers()
                require(member.isfile() and member.name == name and member.size == size
                        and member.mode == 0o644, f"wrong entry for {name}")
                with tar.extractfile(member) as src:
                    check_payload(src, name, joined)
            print(f"Verified {name} ({size} bytes, 0644) {layer['digest']}")
    require(joined.hexdigest() == SHA, "wrong joined model digest")
    print(f"{SHA}  {MODEL}\n{TOKENIZER_SHA}  {TOKENIZER}\n{TEMPLATE_SHA}  {TEMPLATE}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["publish", "verify"])
    parser.add_argument("--part-gib", type=int, choices=[1, 2], default=2)
    args = parser.parse_args()
    image = f"{REPO}:{TAG}"
    part_bytes = args.part_gib * 1024**3
    if args.action == "publish":
        publish(image, part_bytes)
    else:
        with tempfile.TemporaryDirectory() as home:
            os.environ.update(HOME=home, DOCKER_CONFIG=home, REGCTL_CONFIG=f"{home}/regctl.json")
            subprocess.run(["regctl", "config", "set", "--docker-cred=false"], check=True)
            verify(image, part_bytes)
