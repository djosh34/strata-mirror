# Strata mirror

`ghcr.io/djosh34/strata-mirror/inkling-2-mini:sq20-1` is a public `linux/amd64` data image for offline text inference. It contains [Strata's Inkling 2 Mini SQv2-20 weights, tokenizer and chat template](https://huggingface.co/strata-engine/Inkling-2-Mini-Strata/tree/5623ceb47d7a01db827460ce1c23e7818a75661b), not a runtime.

## Copy the files

Start with an empty working directory and an empty, writable `/models`. Allow about 80 GB for Docker's containerd image store, the copied parts and the joined file. The container never starts. `docker cp` may also copy `.dockerenv` and empty system directories that Docker adds to the container. Ignore those entries.

```sh
set -eu
image=ghcr.io/djosh34/strata-mirror/inkling-2-mini:sq20-1
id=$(docker create --platform linux/amd64 "$image" /unused)
docker cp "$id:/." .
docker rm "$id"
model=inkling-2-mini-sq20.strata
LC_ALL=C cat "$model".part-??? > "$model"
sha256sum -c "$model.sha256"
echo '7f332727f9a3f093dd452a39cc978e6757627e5dad1b0673aa4e75174f236dd6  tokenizer.json' | sha256sum -c
echo '53a9035f3255945704b5857657cfb00c1165090c0641c4f782a0cbf268cc16dc  chat_template.jinja' | sha256sum -c
mv "$model" tokenizer.json chat_template.jinja /models/
export MODEL_PATH=/models/inkling-2-mini-sq20.strata
export VISION=off
```

The joined file is upstream `Inkling-2-Mini-SQv2-20.strata` under a shorter name. It has 19,374,768,128 bytes and SHA-256 `429671f8eb5b50e593856e6eb82ebb7da9d1f07e99b553438b196f72cc86a6d6`. Use `MODEL_PATH` because Strata's automatic lookup expects the upstream name. Allow `tokenizer.json` and `chat_template.jinja` alongside the parts and checksum. Copy both beside the joined file. Strata needs the tokenizer to convert text to token IDs and back.

The [Apache 2.0 license](MODEL-LICENSE.txt) and [model use policy](https://thinkingmachines.ai/model-acceptable-use-policy/) apply. Read the full license from the pulled image with:

```sh
docker image inspect "$image" --format '{{ index .Config.Labels "io.strata-mirror.license" }}'
```

## Publish and verify

The manual **Inkling SQ20** workflow on `master` uses a standard Ubuntu runner. `publish` uploads one uncompressed tar layer per root file, refuses an existing tag and triggers a fresh anonymous pull. Parts start at `000` and end at `009` for 2 GiB parts. Only if the upload times out before publication, retry with 1 GiB parts ending at `018`. Use a new tag for changed content.

To repeat the anonymous pull, choose `verify` or run `python3 mirror.py verify` with Python 3.11+ and regctl 0.12.0. Use `--part-gib 1` for the fallback layout. Verification downloads about 19.4 GB, one layer at a time. It checks the platform, license, filenames, modes, layer digests, checksum line and the upstream SHA-256 values for the model, tokenizer and chat template.

Run `python3 -m unittest -v` with curl and regctl installed to test the layout and round-trip a small local OCI image.
