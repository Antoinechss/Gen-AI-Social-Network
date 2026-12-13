"""The house-style LoRA scripts (scripts/style/): no network, no key, nothing paid."""

import contextlib
import io
import json
import os
import struct
import sys
import tempfile
import unittest
import zipfile
import zlib
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional
from unittest import mock

STYLE = Path(__file__).parents[1] / "style"
sys.path.insert(0, str(STYLE))

import caption  # noqa: E402
import check_dataset  # noqa: E402
import compare  # noqa: E402
import make_zip  # noqa: E402
import stylelib  # noqa: E402
import train  # noqa: E402

KEY = "test-key-not-a-real-secret"


def chunk(kind: bytes, data: bytes) -> bytes:
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))


def png(width: int, height: int, shade: int = 0) -> bytes:
    """A valid grayscale PNG, one flat shade (small once compressed)."""
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    rows = (b"\x00" + bytes([shade]) * width) * height
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def jpeg_header(width: int, height: int) -> bytes:
    """Enough of a JPEG to read its size."""
    frame = struct.pack(">BHHB", 8, height, width, 3) + b"\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    return b"\xff\xd8" + b"\xff\xc0" + struct.pack(">H", len(frame) + 2) + frame + b"\xff\xd9"


def make_dataset(folder: Path, count: int = 10, size: int = 1024) -> list[Path]:
    paths = []
    for number in range(count):
        path = folder / f"img{number:02d}.png"
        path.write_bytes(png(size, size, shade=number * 7))
        paths.append(path)
    return paths


def write_captions(folder: Path) -> None:
    for image in stylelib.list_images(folder):
        stylelib.caption_path(image).write_text(
            f"{stylelib.TRIGGER}, a tired man in a raincoat waits at a bus stop at night, mid shot.\n"
        )


def run_quiet(function: Any, *args: Any, **kwargs: Any) -> tuple[Any, str]:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        result = function(*args, **kwargs)
    return result, buffer.getvalue()


class FakeFal:
    """fal's queue: every job completes at once."""

    def __init__(self, result: Optional[dict[str, Any]] = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self.bodies: list[Any] = []
        self.submit_error: Optional[Exception] = None
        self.result = result or {"images": [{"url": "https://v3b.fal.media/files/a.png"}]}

    def __call__(self, method: str, url: str, **kwargs: Any) -> stylelib.Answer:
        self.calls.append((method, url))
        base = "https://queue.fal.run/x/requests/r1"
        if method == "POST":
            self.bodies.append(kwargs.get("body"))
            if self.submit_error:
                raise self.submit_error
            refs = {"request_id": "r1", "status_url": base + "/status", "response_url": base,
                    "cancel_url": base + "/cancel"}
            return stylelib.Answer(200, refs, {})
        if url.endswith("/status"):
            return stylelib.Answer(200, {"status": "COMPLETED"}, {})
        return stylelib.Answer(200, self.result, {"x-fal-billable-units": "1"})

    def posts(self) -> int:
        return sum(1 for method, _ in self.calls if method == "POST")


class ImageTest(unittest.TestCase):
    def test_reads_png_and_jpeg_sizes_from_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder, "a.png"), Path(folder, "b.jpg")
            a.write_bytes(png(1280, 1024))
            b.write_bytes(jpeg_header(900, 1600))
            self.assertEqual(stylelib.read_image_info(a).short_side, 1024)
            info = stylelib.read_image_info(b)
            self.assertEqual((info.kind, info.width, info.height), ("jpeg", 900, 1600))

    def test_refuses_what_is_not_an_image(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "x.png")
            path.write_bytes(b"GIF89a....")
            with self.assertRaises(stylelib.StyleError):
                stylelib.read_image_info(path)


class CheckDatasetTest(unittest.TestCase):
    def check(self, folder: Path) -> check_dataset.Report:
        return check_dataset.check(folder, ocr=False)

    def test_a_good_dataset_has_no_errors(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            make_dataset(Path(folder))
            report = self.check(Path(folder))
            self.assertEqual(report.errors, [])
            self.assertEqual(report.count, 10)

    def test_small_duplicate_and_mislabelled_images_are_errors(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            make_dataset(folder)
            (folder / "small.png").write_bytes(png(1000, 1200, 99))
            (folder / "copy.png").write_bytes((folder / "img01.png").read_bytes())
            (folder / "fake.jpg").write_bytes(png(1024, 1024, 150))
            (folder / "notes.txt").write_text("a caption with no image")
            (folder / ".DS_Store").write_bytes(b"x")
            (folder / "_style").mkdir()
            text = "\n".join(self.check(folder).errors)
            self.assertIn("small.png: 1000x1200, short side under 1024", text)
            self.assertIn("img01.png: identical to copy.png", text)
            self.assertIn("fake.jpg: is a PNG", text)
            warnings = "\n".join(self.check(folder).warnings)
            self.assertIn("notes.txt: a caption with no image", warnings)
            self.assertNotIn("DS_Store", warnings + text)

    def test_too_few_images_is_an_error_and_outside_the_plan_a_warning(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            make_dataset(folder, count=4)
            self.assertTrue(any("at least 10" in e for e in self.check(folder).errors))
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            make_dataset(folder, count=12)
            report = self.check(folder)
            self.assertEqual(report.errors, [])
            self.assertTrue(any("the plan is 30 to 40" in w for w in report.warnings))

    def test_near_duplicates_need_pillow(self) -> None:
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow isn't installed")
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            for number in range(9):  # unrelated pictures: random noise
                Image.effect_noise((1100, 1100), 60).convert("RGB").save(folder / f"n{number}.png")
            base = Image.effect_noise((1100, 1100), 60).convert("RGB")
            base.save(folder / "noise_a.png")
            base.point(lambda v: min(255, v + 1)).save(folder / "noise_b.png")
            warnings = "\n".join(self.check(folder).warnings)
            self.assertIn("noise_a.png and noise_b.png: near-duplicates", warnings)


class CaptionTest(unittest.TestCase):
    def test_parse_answer(self) -> None:
        text = 'Sure: {"caption": "A man waits.  \\n", "readable_text": true, "notes": "x"} done'
        result = caption.parse_answer(text)
        self.assertEqual(result["caption"], "A man waits.")
        self.assertIs(result["readable_text"], True)
        self.assertIs(result["looks_under_18"], False)
        for bad in ("no json", '{"caption": ""}', '{"caption": 3}', "{oops}"):
            with self.assertRaises(stylelib.StyleError):
                caption.parse_answer(bad)

    def test_the_json_is_found_whatever_surrounds_it(self) -> None:
        good = '{"caption": "A woman looks up, plain grey background.", "readable_text": false}'
        for text in (
            good,
            f"Here is the caption:\n{good}\nHope that helps.",
            f"```json\n{good}\n```",
            f"{good} (see {{note}})",  # braces after the JSON
            f"{{not json}} then {good}",  # braces before it
        ):
            self.assertEqual(
                caption.parse_answer(text)["caption"], "A woman looks up, plain grey background."
            )

    def ask_with(self, data: dict) -> dict:
        reply = stylelib.Answer(200, data, {})
        with tempfile.TemporaryDirectory() as name, mock.patch.object(caption, "http", return_value=reply) as call:
            image = make_dataset(Path(name), count=1)[0]
            try:
                return {"result": caption.ask(image, KEY), "call": call}
            except stylelib.StyleError as exc:
                return {"error": str(exc), "call": call}

    def test_an_answer_cut_off_while_thinking_says_so_and_is_not_asked_again(self) -> None:
        # Recorded shape of the failure: Haiku 5.5 thinks by default and used up max_tokens.
        outcome = self.ask_with(
            {"stop_reason": "max_tokens", "content": [{"type": "thinking", "thinking": ""}]}
        )
        self.assertIn("no JSON", outcome["error"])
        self.assertIn("'max_tokens'", outcome["error"])
        self.assertIn("['thinking']", outcome["error"])
        self.assertEqual(outcome["call"].call_count, 1)  # it was billed: no second try

    def test_a_refusal_or_prose_is_explained_without_printing_its_text(self) -> None:
        prose = "I will not describe this image, secret-words"
        outcome = self.ask_with(
            {
                "stop_reason": "refusal",
                "stop_details": {"type": "refusal", "category": "general_harms"},
                "content": [{"type": "text", "text": prose}],
            }
        )
        self.assertIn("'refusal'", outcome["error"])
        self.assertIn("general_harms", outcome["error"])
        self.assertNotIn("secret-words", outcome["error"])

    def test_text_around_the_json_and_thinking_blocks_are_fine(self) -> None:
        outcome = self.ask_with(
            {
                "stop_reason": "end_turn",
                "content": [
                    {"type": "thinking", "thinking": "{}"},
                    {"type": "text", "text": 'Sure: {"caption": "A man waits, plain grey background."} {x}'},
                ],
            }
        )
        self.assertEqual(outcome["result"]["caption"], "A man waits, plain grey background.")

    def test_the_request_leaves_room_for_thinking_and_asks_for_little(self) -> None:
        outcome = self.ask_with(
            {"stop_reason": "end_turn", "content": [{"type": "text", "text": '{"caption": "A man waits."}'}]}
        )
        body = outcome["call"].call_args.kwargs["body"]
        self.assertGreaterEqual(body["max_tokens"], 2000)
        self.assertEqual(body["output_config"], {"effort": "low"})
        self.assertNotIn("assistant", [m["role"] for m in body["messages"]])  # no prefill: a 400
        text = body["messages"][0]["content"][1]["text"]
        self.assertIn("nothing else", text)
        self.assertIn("no code fence", text)

    def test_the_estimate_covers_thinking(self) -> None:
        self.assertEqual(caption.estimate(40), Decimal("0.0200"))
        self.assertLess(caption.estimate(40), Decimal("0.03"))

    def test_a_long_caption_is_cut_at_a_word(self) -> None:
        result = caption.parse_answer(json.dumps({"caption": "word " * 200}))
        self.assertLessEqual(len(result["caption"]), caption.MAX_CAPTION_CHARS)
        self.assertTrue(result["caption"].endswith("word"))

    def test_a_cut_off_caption_is_a_problem(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            image = make_dataset(Path(name), count=1)[0]
            cap = stylelib.caption_path(image)
            cap.write_text("gnl-style, A man in a coat stands on a street beside a\n")
            self.assertTrue(any("full stop" in p for p in caption.caption_problems(image)))
            cap.write_text("gnl-style, A man in a coat stands on a plain grey background.\n")
            self.assertEqual(caption.caption_problems(image), [])

    def test_style_words_are_found_whole_only(self) -> None:
        self.assertEqual(caption.style_words_in("a painted 3D render"), ["3d", "painted", "render"])
        self.assertEqual(caption.style_words_in("a man at a drink stand, thinking"), [])

    def test_dry_run_sends_nothing_and_needs_no_key(self) -> None:
        with tempfile.TemporaryDirectory() as name, mock.patch.dict(os.environ, {}, clear=True):
            folder = Path(name)
            make_dataset(folder)
            with mock.patch.object(caption, "http", side_effect=AssertionError("sent")):
                code, printed = run_quiet(
                    caption.write_captions, folder, paid=False, redo=False, limit=None
                )
            self.assertEqual(code, 0)
            self.assertIn("Dry run", printed)
            self.assertFalse(list(folder.glob("*.txt")))

    def test_paid_run_writes_captions_with_the_trigger_and_keeps_edits(self) -> None:
        answer = json.dumps({"caption": "A man in a raincoat waits at a bus stop, mid shot"})
        reply = stylelib.Answer(200, {"content": [{"type": "text", "text": answer}]}, {})
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            images = make_dataset(folder, count=3)
            edited = stylelib.caption_path(images[0])
            edited.write_text("gnl-style, my own words\n")
            with (
                mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": KEY}),
                mock.patch.object(caption, "http", return_value=reply) as call,
            ):
                code, printed = run_quiet(
                    caption.write_captions, folder, paid=True, redo=False, limit=None
                )
            self.assertEqual(code, 0)
            self.assertEqual(call.call_count, 2)  # the edited one is not asked again
            self.assertEqual(edited.read_text(), "gnl-style, my own words\n")
            self.assertTrue(
                stylelib.caption_path(images[1]).read_text().startswith("gnl-style, A man in")
            )
            self.assertNotIn(KEY, printed)
            self.assertNotIn(KEY, (folder / "_style" / "vision.json").read_text())

    def test_the_approval_needs_good_captions_and_flags_need_a_decision(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            images = make_dataset(folder, count=3)
            with self.assertRaises(stylelib.StyleError):
                caption.approve(folder, "Owner", False)  # no captions yet
            write_captions(folder)
            stylelib.caption_path(images[2]).write_text("gnl-style, a painted 3D cartoon man\n")
            with self.assertRaises(stylelib.StyleError) as raised:
                caption.approve(folder, "Owner", False)
            self.assertIn("style words", str(raised.exception))
            write_captions(folder)
            (folder / "_style").mkdir()
            flags = {images[0].name: {"readable_text": True}}
            (folder / "_style" / "vision.json").write_text(json.dumps(flags))
            with self.assertRaises(stylelib.StyleError):
                run_quiet(caption.approve, folder, "Owner", False)
            code, _ = run_quiet(caption.approve, folder, "Owner", True)
            self.assertEqual(code, 0)
            approved = json.loads(stylelib.approval_path(folder).read_text())
            self.assertEqual(approved["accepted_flagged"], [images[0].name])

    def test_review_page_escapes(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            images = make_dataset(folder, count=2)
            stylelib.caption_path(images[0]).write_text("gnl-style, <script>alert(1)</script> man\n")
            self.assertNotIn("<script>", caption.review_page(folder))


class MakeZipTest(unittest.TestCase):
    def prepared(self, folder: Path) -> None:
        make_dataset(folder)
        write_captions(folder)
        with contextlib.redirect_stdout(io.StringIO()):
            caption.approve(folder, "Owner", False)

    def test_refuses_without_approval_and_after_a_change(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            folder, target = Path(name, "data"), Path(name, "out.zip")
            folder.mkdir()
            make_dataset(folder)
            write_captions(folder)
            with self.assertRaises(stylelib.StyleError) as raised:
                make_zip.build_zip(folder, target, ocr=False)
            self.assertIn("aren't approved", str(raised.exception))
            with contextlib.redirect_stdout(io.StringIO()):
                caption.approve(folder, "Owner", False)
            stylelib.caption_path(folder / "img03.png").write_text("gnl-style, changed after\n")
            with self.assertRaises(stylelib.StyleError) as raised:
                make_zip.build_zip(folder, target, ocr=False)
            self.assertIn("changed after the approval", str(raised.exception))
            self.assertFalse(target.exists())

    def test_refuses_a_dataset_with_errors(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name, "data")
            folder.mkdir()
            self.prepared(folder)
            (folder / "extra.png").write_bytes(png(800, 800, 200))
            with self.assertRaises(stylelib.StyleError):
                make_zip.build_zip(folder, Path(name, "out.zip"), ocr=False)

    def test_the_zip_is_flat_paired_and_reproducible(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name, "data")
            folder.mkdir()
            self.prepared(folder)
            (folder / "_style" / "review.html").write_text("not zipped")
            first = make_zip.build_zip(folder, Path(name, "a.zip"), ocr=False)
            second = make_zip.build_zip(folder, Path(name, "b.zip"), ocr=False)
            self.assertEqual(first["sha256"], second["sha256"])
            with zipfile.ZipFile(Path(name, "a.zip")) as archive:
                names = archive.namelist()
                self.assertEqual(len(names), 20)
                self.assertEqual(names[0:2], ["gnl_001.png", "gnl_001.txt"])
                self.assertFalse(any("/" in n for n in names))
                self.assertTrue(archive.read("gnl_001.txt").startswith(b"gnl-style, "))
            manifest = json.loads(Path(name, "a.zip.manifest.json").read_text())
            self.assertEqual(manifest["files"]["gnl_001.png"], "img00.png")
            self.assertEqual(train.check_zip(Path(name, "a.zip")), 10)


class TrainTest(unittest.TestCase):
    def zip_file(self, folder: str) -> Path:
        path = Path(folder, "style.zip")
        with zipfile.ZipFile(path, "w") as archive:
            for number in range(10):
                archive.writestr(f"gnl_{number:03d}.png", b"x")
                archive.writestr(f"gnl_{number:03d}.txt", b"gnl-style, a man")
        return path

    def test_body_and_price(self) -> None:
        body = train.build_body("https://v3b.fal.media/files/z.zip", 1000)
        self.assertEqual(body["trigger_phrase"], "gnl-style")
        self.assertEqual(body["resolution"], 1024)
        self.assertEqual(train.cost(1000), Decimal("4.3000"))
        self.assertEqual(train.TRAINER, "blackforestlabs/flux-3/klein/base/trainer")

    def test_dry_run_sends_nothing_and_needs_no_key(self) -> None:
        with tempfile.TemporaryDirectory() as name, mock.patch.dict(os.environ, {}, clear=True):
            zip_path = self.zip_file(name)
            with mock.patch.object(stylelib, "http", side_effect=AssertionError("sent")):
                code, printed = run_quiet(train.main, [str(zip_path)])
            self.assertEqual(code, 0)
            self.assertIn("at most USD 4.30", printed)
            self.assertIn("Dry run", printed)
            self.assertFalse(Path(name, ".style-runs").exists())

    def test_steps_are_bounded_and_the_zip_checked(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            zip_path = self.zip_file(name)
            for steps in ("99", "10001"):
                self.assertEqual(run_quiet(train.main, [str(zip_path), "--steps", steps])[0], 2)
            bad = Path(name, "bad.zip")
            with zipfile.ZipFile(bad, "w") as archive:
                archive.writestr("folder/a.png", b"x")
            self.assertEqual(run_quiet(train.main, [str(bad)])[0], 2)

    def test_paid_run_saves_before_sending_and_never_sends_twice(self) -> None:
        fal = FakeFal({"lora_file": {"url": "https://v3b.fal.media/files/l.safetensors"},
                       "config_file": {"url": "https://v3b.fal.media/files/c.json"}})
        with tempfile.TemporaryDirectory() as name, mock.patch.dict(os.environ, {"FAL_KEY": KEY}):
            zip_path, run_dir = self.zip_file(name), Path(name, "run")
            fetched = []
            with (
                mock.patch.object(stylelib, "http", fal),
                mock.patch.object(train, "upload", return_value="https://v3b.fal.media/f/z.zip"),
                mock.patch.object(train, "download", lambda url, dest: fetched.append(dest.name)),
            ):
                args = [str(zip_path), "--paid", "--out", str(run_dir), "--steps", "500"]
                code, printed = run_quiet(train.main, args)
                self.assertEqual(code, 0)
                self.assertEqual(fal.posts(), 1)
                self.assertEqual(fetched, ["lora.safetensors"])
                info = json.loads((run_dir / "lora.json").read_text())
                self.assertEqual((info["steps"], info["trigger"]), (500, "gnl-style"))
                code, _ = run_quiet(train.main, ["--resume", str(run_dir), "--paid"])
                self.assertEqual(code, 0)
                self.assertEqual(fal.posts(), 1)  # resumed, not sent again
            everything = printed + (run_dir / "ledger.json").read_text() + str(info)
            self.assertNotIn(KEY, everything)

    def test_a_job_that_may_have_been_sent_is_never_sent_again(self) -> None:
        fal = FakeFal()
        fal.submit_error = ConnectionError("no answer")
        with tempfile.TemporaryDirectory() as name:
            ledger = stylelib.Ledger(Path(name, "ledger.json"))
            queue = stylelib.FalQueue(ledger, KEY)
            with mock.patch.object(stylelib, "http", fal):
                with self.assertRaises(stylelib.MaybeSent):
                    queue.submit("j", "m/x", {})
                self.assertEqual(ledger.get("j")["state"], "sending")
                fal.submit_error = None
                with self.assertRaises(stylelib.MaybeSent):
                    queue.submit("j", "m/x", {})
            self.assertEqual(fal.posts(), 1)

    def test_a_job_that_was_surely_not_queued_can_be_sent_again(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            ledger = stylelib.Ledger(Path(name, "ledger.json"))
            queue = stylelib.FalQueue(ledger, KEY)
            busy = mock.Mock(return_value=stylelib.Answer(503, {}, {}))
            with mock.patch.object(stylelib, "http", busy):
                with self.assertRaises(stylelib.StyleError):
                    queue.submit("j", "m/x", {})
            self.assertEqual(ledger.get("j")["state"], "not_sent")
            with mock.patch.object(stylelib, "http", FakeFal()):
                self.assertEqual(queue.submit("j", "m/x", {})["state"], "sent")

    def test_fal_urls_that_would_get_our_key_are_refused(self) -> None:
        class Evil(FakeFal):
            def __call__(self, method: str, url: str, **kwargs: Any) -> stylelib.Answer:
                answer = super().__call__(method, url, **kwargs)
                if method == "POST":
                    answer.data["status_url"] = "https://evil.example/status"
                return answer

        with tempfile.TemporaryDirectory() as name:
            queue = stylelib.FalQueue(stylelib.Ledger(Path(name, "l.json")), KEY)
            with mock.patch.object(stylelib, "http", Evil()):
                with self.assertRaises(stylelib.MaybeSent):
                    queue.submit("j", "m/x", {})

    def test_downloads_only_from_fal_cdn(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            for url in ("https://evil.example/a.safetensors", "http://v3b.fal.media/a",
                        "https://fal.media.evil.example/a"):
                with self.assertRaises(stylelib.StyleError):
                    stylelib.download(url, Path(name, "a"))


class CompareTest(unittest.TestCase):
    def test_the_fixed_set(self) -> None:
        data = compare.load_prompts()
        prompts = data["prompts"]
        self.assertEqual(len(prompts), 10)
        self.assertEqual(len({p["id"] for p in prompts}), 10)
        self.assertEqual(len({p["seed"] for p in prompts}), 10)
        self.assertEqual({p["source"] for p in prompts[:3]}, {f"brief example {n}" for n in (1, 2, 3)})
        scenes = [p for p in prompts if p["character"] == compare.NO_PEOPLE]
        self.assertEqual(len(scenes), 2)
        for item in prompts:
            text = compare.house_prompt(data, item)
            self.assertNotIn("[", text)
            self.assertTrue(text.startswith("Stylized 3D animated film still"))
            self.assertEqual(stylelib.FICTIONAL_PERSON in text, item not in scenes)
        for word in ("child", "kid", "teen", "boy", "girl", "baby"):
            self.assertNotIn(word, json.dumps(prompts).lower().replace("girlfriend", ""))

    def test_set_two_uses_the_same_brief(self) -> None:
        fixed = compare.load_prompts()
        data = compare.load_prompts(Path(compare.__file__).with_name("test_prompts_set2.json"))
        prompts = data["prompts"]
        self.assertEqual([p["id"] for p in prompts], ["p11", "p12", "p13"])
        self.assertEqual({p["seed"] for p in prompts} & {p["seed"] for p in fixed["prompts"]}, set())
        for key in ("template", "negative", "safeguard"):
            self.assertEqual(data[key], fixed[key])
        for item in prompts:
            self.assertNotIn("[", compare.house_prompt(data, item))
        for word in ("child", "kid", "teen", "boy", "girl", "baby"):
            self.assertNotIn(word, json.dumps(prompts).lower())
        self.assertEqual(run_quiet(compare.main, ["--prompts", "/nonexistent.json"])[0], 2)

    def test_variant_a_is_the_default_and_the_template_is_untouched(self) -> None:
        raw = json.loads(Path(compare.__file__).with_name("test_prompts.json").read_text())
        for data in (
            compare.load_prompts(),
            compare.load_prompts(Path(compare.__file__).with_name("test_prompts_set2.json")),
            compare.load_prompts(Path(compare.__file__).with_name("test_prompts_volume.json")),
        ):
            self.assertEqual(data["template"], raw["template"])
            self.assertTrue(raw["template"].startswith("Stylized 3D animated film still"))
            self.assertNotIn("3D render look", data["negative"])
            self.assertTrue(data["negative"].endswith(", shop signs, lettering"))
            self.assertEqual(
                [t.strip() for t in data["negative"].split(",")][:-2],
                [t.strip() for t in raw["negative"].split(",") if t.strip() != "3D render look"],
            )
            for item in data["prompts"]:
                text = compare.house_prompt(data, item)
                self.assertTrue(text.startswith("Stylized 3D animated film still"))
                self.assertTrue(text.endswith(", " + compare.load_prompts()["prompt_add"] + "."))
                self.assertIn(item["shot_size"] + ", three-dimensional rounded forms", text)
                self.assertNotIn("..", text)
        self.assertIn("3D render look", raw["negative"])  # the file keeps the brief's list
        self.assertEqual(raw["negative_remove"], ["3D render look"])
        volume = compare.load_prompts(Path(compare.__file__).with_name("test_prompts_volume.json"))
        self.assertEqual([p["id"] for p in volume["prompts"]], ["m1", "m4"])
        self.assertEqual([p["seed"] for p in volume["prompts"]], [4103, 4113])

    def test_the_min_set_opts_out_and_keeps_the_first_run_prompts(self) -> None:
        data = compare.load_prompts(Path(compare.__file__).with_name("test_prompts_min.json"))
        self.assertNotIn("prompt_add", data)
        self.assertIn("3D render look", data["negative"])
        self.assertNotIn("shop signs", data["negative"])
        for item in data["prompts"]:
            self.assertTrue(compare.house_prompt(data, item).endswith(item["shot_size"] + "."))

    def test_a_set_can_override_and_a_bad_removal_fails(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            path = Path(name, "s.json")
            item = {"id": "z1", "source": "t", "seed": 1, "accent": "red", "character": "no people in the frame",
                    "action": "a", "setting": "b", "shot_size": "wide shot"}
            path.write_text(json.dumps({"prompts": [item], "prompt_add": "extra words.",
                                        "negative_add": "", "negative_remove": ["glossy"]}))
            data = compare.load_prompts(path)
            self.assertTrue(compare.house_prompt(data, item).endswith("wide shot, extra words."))
            self.assertNotIn("glossy,", data["negative"])
            self.assertIn("3D render look", data["negative"])
            path.write_text(json.dumps({"prompts": [item], "negative_remove": ["no such term"]}))
            with self.assertRaises(stylelib.StyleError):
                compare.load_prompts(path)

    def test_scale_columns(self) -> None:
        self.assertEqual(compare.split_column("lora@1.2", 1.0), ("lora", 1.2))
        self.assertEqual(compare.split_column("kling", 0.8), ("kling", 0.8))
        for bad in ("lora@0", "lora@5", "lora@x", "kling@1.2", "base@1"):
            with self.assertRaises(stylelib.StyleError):
                compare.split_column(bad, 1.0)
        self.assertEqual(compare.worst_case(["lora@1.0", "lora@1.2"], 2), Decimal("0.140"))
        self.assertEqual(run_quiet(compare.main, ["--columns", "lora@1.0,lora@1.0"])[0], 2)
        self.assertEqual(run_quiet(compare.main, ["--columns", "base@1.0,kling"])[0], 2)

    def test_two_scales_and_a_previous_column_on_one_page(self) -> None:
        fal = FakeFal()
        sets = Path(compare.__file__).with_name("test_prompts_volume.json")
        with tempfile.TemporaryDirectory() as name, mock.patch.dict(os.environ, {"FAL_KEY": KEY}):
            earlier = Path(name, "earlier")
            earlier.mkdir()
            Path(earlier, "m1-lora.png").write_bytes(b"old")
            Path(earlier, "m4-lora.png").write_bytes(b"old")
            out_dir = Path(name, "cmp")

            def fake_download(url: str, dest: Path) -> None:
                dest.write_bytes(b"png")

            with (
                mock.patch.object(stylelib, "http", fal),
                mock.patch.object(compare, "download", fake_download),
            ):
                args = ["--lora-url", "https://v3b.fal.media/l.safetensors", "--paid",
                        "--prompts", str(sets), "--columns", "lora@1.0,lora@1.2",
                        "--previous", str(earlier), "--out", str(out_dir)]
                code, printed = run_quiet(compare.main, args)
            self.assertEqual(code, 0)
            self.assertEqual(fal.posts(), 4)
            index = (out_dir / "index.html").read_text()
            self.assertEqual(index.count("<img "), 6)
            for file in ("m1-previous.png", "m4-lora@1.2.png", "m1-lora@1.0.png"):
                self.assertIn(file, index)
                self.assertTrue((out_dir / file).exists())
            self.assertLess(index.index("Previous LoRA"), index.index("scale 1.0"))
            self.assertIn("scale 1.2", index)
            self.assertIn("shop signs, lettering", index)
            self.assertEqual(sorted((b["seed"], b["loras"][0]["scale"]) for b in fal.bodies),
                             [(4103, 1.0), (4103, 1.2), (4113, 1.0), (4113, 1.2)])
            for body in fal.bodies:
                self.assertTrue(body["prompt"].endswith("painted textures on 3D shapes."))
                self.assertTrue(body["negative_prompt"].endswith("shop signs, lettering"))
                self.assertNotIn("3D render look", body["negative_prompt"])
            self.assertNotIn(KEY, printed + index + json.dumps(fal.bodies))

    def test_requests(self) -> None:
        data = compare.load_prompts()
        item = data["prompts"][0]
        model, lora = compare.build_request("lora", data, item, "https://x.fal.media/l.safetensors", 0.8)
        _, base = compare.build_request("base", data, item, "https://x.fal.media/l", 0.8)
        self.assertEqual(model, "blackforestlabs/flux-3/klein/base/text-to-image/lora")
        self.assertTrue(lora["prompt"].startswith("gnl-style, Stylized 3D"))
        self.assertFalse(base["prompt"].startswith("gnl-style"))
        self.assertEqual(lora["loras"], [{"path": "https://x.fal.media/l.safetensors", "scale": 0.8}])
        self.assertNotIn("loras", base)
        self.assertEqual((lora["seed"], base["seed"]), (item["seed"], item["seed"]))
        for body in (lora, base):
            self.assertIs(body["enable_prompt_expansion"], False)
            self.assertEqual(body["negative_prompt"], data["negative"])
        kling_model, kling = compare.build_request("kling", data, item, "u", 1)
        self.assertEqual(kling_model, "fal-ai/kling-image/o3/text-to-image")
        self.assertIn("Avoid: glossy", kling["prompt"])

    def test_worst_case(self) -> None:
        self.assertEqual(compare.worst_case(["lora", "base"], 10), Decimal("0.700"))
        self.assertEqual(compare.worst_case(["lora", "base", "kling"], 10), Decimal("0.980"))

    def test_dry_run_sends_nothing_and_needs_no_lora_or_key(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch.object(stylelib, "http", side_effect=AssertionError("sent")):
                code, printed = run_quiet(compare.main, [])
        self.assertEqual(code, 0)
        self.assertIn("20 images: at most USD 0.70", printed)

    def test_columns_must_include_the_lora(self) -> None:
        self.assertEqual(run_quiet(compare.main, ["--columns", "base"])[0], 2)
        self.assertEqual(run_quiet(compare.main, ["--columns", "lora,nope"])[0], 2)

    def test_paid_run_makes_one_page(self) -> None:
        fal = FakeFal()
        with tempfile.TemporaryDirectory() as name, mock.patch.dict(os.environ, {"FAL_KEY": KEY}):
            out_dir = Path(name, "cmp")

            def fake_download(url: str, dest: Path) -> None:
                dest.write_bytes(b"png")

            with (
                mock.patch.object(stylelib, "http", fal),
                mock.patch.object(compare, "download", fake_download),
            ):
                args = ["--lora-url", "https://v3b.fal.media/l.safetensors", "--paid",
                        "--out", str(out_dir)]
                code, printed = run_quiet(compare.main, args)
                self.assertEqual(code, 0)
                self.assertEqual(fal.posts(), 20)
                run_quiet(compare.main, args)  # again: nothing is sent twice
                self.assertEqual(fal.posts(), 20)
            index = (out_dir / "index.html").read_text()
            self.assertEqual(index.count("<img "), 20)
            self.assertIn("p10-base.png", index)
            self.assertNotIn(KEY, printed + index + (out_dir / "ledger.json").read_text())


class SecretsTest(unittest.TestCase):
    def test_keys_come_from_the_environment_only(self) -> None:
        for path in STYLE.glob("*.py"):
            text = path.read_text()
            self.assertNotIn("dotenv", text, path.name)
            self.assertNotIn('open(".env', text, path.name)
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(stylelib.StyleError) as raised:
                stylelib.require_key("FAL_KEY")
        self.assertIn("never read .env", str(raised.exception))

    def test_no_script_runs_without_paid_by_default(self) -> None:
        for script in ("train", "compare"):
            self.assertIn('"--paid", action="store_true"', (STYLE / f"{script}.py").read_text())


if __name__ == "__main__":
    unittest.main()
