import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mirror


class MirrorTests(unittest.TestCase):
    def test_layout(self):
        for gib, count in [(2, 10), (1, 19)]:
            parts = list(mirror.files(gib * 1024**3))
            self.assertEqual(len(parts), count + 3)
            self.assertEqual(parts[count - 1][:2],
                             (f"inkling-2-mini-sq20.strata.part-{count - 1:03d}", 47_415_296))
            self.assertEqual(parts[-2], ("tokenizer.json", 26_178_678, None))
            self.assertEqual(parts[-1], ("chat_template.jinja", 6_868, None))
        self.assertEqual(mirror.checksum(),
                         b"429671f8eb5b50e593856e6eb82ebb7da9d1f07e99b553438b196f72cc86a6d6  "
                         b"inkling-2-mini-sq20.strata\n")

    def test_local_image(self):
        model = b"model" * 1024
        tokenizer = b'{"version":"1.0"}'
        template = b"{{ messages }}"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / mirror.SOURCE).write_bytes(model)
            (root / mirror.TOKENIZER).write_bytes(tokenizer)
            (root / mirror.TEMPLATE).write_bytes(template)
            repo = f"ocidir://{root}/image"
            ref = f"{repo}:test"
            with patch.multiple(mirror, UPSTREAM=root.as_uri(), REPO=repo, SIZE=len(model),
                                SHA=hashlib.sha256(model).hexdigest(), TOKENIZER_SIZE=len(tokenizer),
                                TOKENIZER_SHA=hashlib.sha256(tokenizer).hexdigest(),
                                TEMPLATE_SIZE=len(template), TEMPLATE_SHA=hashlib.sha256(template).hexdigest()):
                # An empty OCI directory has no HTTP status code.
                with patch.object(mirror, "require_unused_tag"):
                    mirror.publish(ref, 2048)
                mirror.verify(ref, 2048)
                with self.assertRaisesRegex(ValueError, "overwrite"):
                    mirror.publish(ref, 2048)
                with (patch.object(mirror, "TOKENIZER_SHA", "0" * 64),
                      self.assertRaisesRegex(ValueError, "bad tokenizer")):
                    mirror.verify(ref, 2048)
                with (patch.object(mirror, "TEMPLATE_SHA", "0" * 64),
                      self.assertRaisesRegex(ValueError, "bad chat template")):
                    mirror.verify(ref, 2048)
