"""The spawn pipeline (ADR 0034): the form, moderation that fails closed, the persona
file, the style step, and every step of a run, with fakes."""

from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import ValidationError

from genai_social.agents.schemas.archetypes import FICTIONAL_PERSON
from genai_social.agents.schemas.persona import Persona
from genai_social.media.config import LoraWeight
from genai_social.moderation.schema import SpawnVerdict
from genai_social.spawn.config import load_spawn_config
from genai_social.spawn.expand import build_persona, described, unique_handle
from genai_social.spawn.fakes import PublishingJudge, _draft
from genai_social.spawn.form import (
    FormProblem,
    SpawnForm,
    check_form,
    form_from_request,
    text_for_judge,
    who,
)
from genai_social.spawn.intake import UNAVAILABLE, Refused, moderate
from genai_social.spawn.intro import IntroPlan, IntroShot
from genai_social.spawn.pipeline import StepError
from genai_social.spawn.run import NoSuchRun
from genai_social.spawn.style import (
    HouseStyle,
    LoraStyle,
    StyleNotReady,
    Subject,
    load_style,
)
from tests.spawn_helpers import FORM, Lab, form, run

CONFIG = load_spawn_config()


# --- The form ---


def test_the_form_needs_every_field_and_the_confirmation() -> None:
    with pytest.raises(ValidationError):
        SpawnForm.model_validate({**FORM, "confirmed": False})
    for missing in FORM.keys() - {"age", "gender"}:
        with pytest.raises(ValidationError):
            SpawnForm.model_validate({k: v for k, v in FORM.items() if k != missing})
    with pytest.raises(ValidationError):  # one text, not the old three traits
        SpawnForm.model_validate({**FORM, "traits": ["a", "b", "c"]})


@pytest.mark.parametrize(
    "changes",
    [
        {"look": "x" * 401},
        {"story": "y" * 401},
        {"name": "n" * 21},
        {"name": "n"},
        {"voice": "v" * 81},
        {"personality": "p" * 401},
        {"story": "Visit https://example.com for more"},
        {"story": "Write to someone@example.com"},
        {"look": "Call me on +351 912 345 678"},
        {"story": "Follow @someone on the app"},
        {"voice": "soft\nand slow"},
        {"gender": "g" * 31},
        {"gender": "a\nb"},
        {"gender": "see example.com"},
    ],
)
def test_the_free_checks_stop_a_form_before_any_paid_call(changes: dict) -> None:
    with pytest.raises(FormProblem):
        check_form(form(**changes), CONFIG.form)


def test_the_age_and_the_gender_are_required_and_the_age_is_an_adult_one() -> None:
    for missing in ("age", "gender"):
        old = SpawnForm.model_validate({k: v for k, v in FORM.items() if k != missing})
        with pytest.raises(FormProblem, match="age and the gender"):
            check_form(old, CONFIG.form)  # a run before them still decodes
    for age in (17, 0, 100, -5):
        with pytest.raises(ValidationError):
            form(age=age)
    assert who(form(age=18, gender="non-binary")) == "A 18-year-old non-binary person"
    assert who(form(age=40, gender="Woman")) == "A 40-year-old Woman"
    assert who(SpawnForm.model_validate({**FORM, "age": None})) == ""
    assert "woman" in text_for_judge(form()) and "24" in text_for_judge(form())


def test_the_look_says_the_age_and_the_gender_the_person_gave(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form(age=52, gender="woman")))
    lead = "A 52-year-old woman"
    assert made.persona.module.character_description.startswith(lead)
    run(lab.spawner.looks(made))
    assert all(lead in look.prompt for look in made.looks)
    run(lab.spawner.pick(made, 1))
    run(lab.spawner.angles(made))
    assert all(lead in spec.prompt for spec in lab.media.specs)  # looks and angles
    judged = text_for_judge(form(age=52, gender="woman"))  # the judge reads them too
    assert '"age": "52"' in judged and '"gender": "woman"' in judged


def test_a_description_that_already_starts_with_them_is_not_repeated() -> None:
    mine = form()
    assert described(mine, "A 24-year-old woman with freckles") == (
        "A 24-year-old woman with freckles"
    )
    assert described(mine, "a woman with freckles") == (
        "A 24-year-old woman: a woman with freckles"
    )
    old = SpawnForm.model_validate({**FORM, "age": None, "gender": None})
    assert described(old, "a woman with freckles") == "a woman with freckles"


def test_a_problem_never_quotes_the_text() -> None:
    with pytest.raises(FormProblem) as caught:
        check_form(form(story="mail secret@example.com"), CONFIG.form)
    assert "secret" not in str(caught.value)


# --- Moderation fails closed ---


def verdict(tier: str, *categories: str) -> SpawnVerdict:
    return SpawnVerdict.model_validate(
        {"tier": tier, "categories": categories, "reason": "model words"}
    )


def test_only_a_publish_goes_on() -> None:
    assert run(moderate(form(), CONFIG.form, PublishingJudge())).tier == "publish"


@pytest.mark.parametrize(
    ("answer", "sentence"),
    [
        (verdict("block", "real_person"), "real person"),
        (verdict("block", "brand"), "brands"),
        (verdict("block", "minor"), "adult"),
        (verdict("queue", "brand"), "moderator"),
        (verdict("queue"), "moderator"),
    ],
)
def test_a_block_or_a_queue_makes_nothing_and_says_a_fixed_sentence(
    answer: SpawnVerdict, sentence: str
) -> None:
    with pytest.raises(Refused) as caught:
        run(moderate(form(), CONFIG.form, PublishingJudge(answer)))
    assert sentence in str(caught.value)
    assert "model words" not in str(caught.value)


class DownJudge:
    def __init__(self, error: Exception | None, answer: object = None) -> None:
        self.error, self.answer = error, answer

    async def judge(self, text: str, kind: str) -> object:
        if self.error:
            raise self.error
        return self.answer


@pytest.mark.parametrize("error", [RuntimeError("down"), TimeoutError(), ValueError()])
def test_a_judge_that_fails_means_nothing_unjudged_goes_on(error: Exception) -> None:
    with pytest.raises(Refused, match=UNAVAILABLE[:20]):
        run(moderate(form(), CONFIG.form, DownJudge(error)))  # type: ignore[arg-type]


def test_an_answer_of_another_kind_is_not_a_publish() -> None:
    from genai_social.moderation.schema import Verdict

    for odd in (Verdict(tier="publish"), None, "publish"):
        with pytest.raises(Refused):
            run(moderate(form(), CONFIG.form, DownJudge(None, odd)))  # type: ignore[arg-type]


def test_the_judge_reads_the_whole_form_as_a_spawn_form() -> None:
    judge = PublishingJudge()
    run(moderate(form(), CONFIG.form, judge))
    [(text, kind)] = judge.calls
    assert kind == "spawn"
    assert all(word in text for word in ("Livia", "Lisbon", "chestnut", "backpacker"))


# --- The persona file ---


def persona() -> Persona:
    return build_persona(
        form(), _draft(), style_key="house-v1", angle_names=("a", "b", "c")
    )


def test_the_persona_file_is_a_cartoon_variant_that_stays_inside_the_schema() -> None:
    made = persona()
    assert made.module.art_style == "cartoon"
    assert made.module.style_key == "house-v1"
    assert made.module.spoken_style == FORM["voice"]
    assert made.core.status == "paused"  # nothing starts posting by itself
    assert made.core.display_name == "Livia"
    assert made.core.personality_traits  # the model's words for the personality text
    assert made.core.location is not None and made.core.location.city == "Lisbon"
    assert len(made.module.reference_images) == 4
    assert Persona.model_validate_json(made.model_dump_json()) == made


def test_older_personas_decode_without_the_new_fields() -> None:
    data = persona().model_dump(mode="json")
    del data["module"]["style_key"], data["module"]["spoken_style"]
    data["module"]["art_style"] = "photoreal"
    again = Persona.model_validate(data)
    assert again.module.style_key is None and again.module.spoken_style is None


def test_a_handle_is_never_one_that_exists() -> None:
    assert unique_handle("Livia Explores!", ()) == "liviaexplores"
    assert unique_handle("livia", ("livia",)) == "livia_2"
    assert unique_handle("livia", ("livia", "livia_2")) == "livia_3"
    assert unique_handle("??", ()) == "genial"
    assert len(unique_handle("x" * 80, ())) <= 30


# --- The style step ---


def subject(**changes: str) -> Subject:
    base = {
        "character": "a freckled woman in an olive jacket",
        "action": "mid-sentence, one eyebrow raised",
        "setting": "plain muted studio backdrop",
        "shot_size": "front view, waist-up shot",
        "accent": "violet",
    }
    return Subject(**(base | changes))


LORA_URL = "https://example.invalid/test-style.safetensors"


def lora_style() -> LoraStyle:
    style = load_style(CONFIG, LORA_URL)
    assert isinstance(style, LoraStyle)
    return style


def test_the_house_style_is_the_painted_2_5d_direction() -> None:
    style = HouseStyle(CONFIG.style.house)
    styled = style.image(subject())
    assert style.key == "house-v2"
    assert styled.prompt.startswith("Painted illustration with real volume, 2.5D")
    for part in (
        "ink linework",
        "grainy painted shading",
        "muted slightly desaturated",
    ):
        assert part in styled.prompt
    for part in ("violet accents", "olive jacket", "front view, waist-up shot"):
        assert part in styled.prompt
    assert "[" not in styled.prompt  # every placeholder is filled
    assert "3D animated film" not in styled.prompt  # no longer stylized 3D
    # The generic animated-film look the owner rejected is what the negative names.
    for avoid in (
        "glossy",
        "big round eyes",
        "plastic skin",
        "toothy grin",
        "golden bokeh",
    ):
        assert avoid in styled.negative
    assert "ink linework" in style.video_line()
    assert styled.lora is None


def test_the_spawn_style_is_the_trained_lora_with_its_own_prompt() -> None:
    style = lora_style()
    assert CONFIG.style.kind == "lora" and style.key == "lora-v1"
    styled = style.image(subject())
    # The prompt it was tested with, the trigger word first, every placeholder filled.
    assert styled.prompt.startswith("gnl-style, Stylized 3D animated film still")
    assert styled.prompt.endswith("painted textures on 3D shapes.")
    for part in ("violet accents", "olive jacket", "front view, waist-up shot"):
        assert part in styled.prompt
    assert "[" not in styled.prompt and "2.5D" not in styled.prompt  # not the house's
    assert styled.negative.startswith("glossy, plastic skin, airbrushed")
    assert "shop signs, lettering" in styled.negative
    assert styled.lora == LoraWeight(LORA_URL, 1.0)


def test_a_video_made_by_kling_gets_the_house_line_without_the_trigger() -> None:
    assert lora_style().video_line() == CONFIG.style.house.video_line
    assert "gnl-style" not in lora_style().video_line()


def test_the_weights_url_is_never_in_the_repository() -> None:
    from genai_social.spawn.config import DEFAULT_PATH

    text = DEFAULT_PATH.read_text()
    assert (
        "fal.media" not in text and "safetensors" not in text and "https://" not in text
    )
    assert "weights_url" not in CONFIG.style.lora.model_dump()


def test_the_style_is_picked_by_config() -> None:
    house = CONFIG.model_copy(
        update={"style": CONFIG.style.model_copy(update={"kind": "house"})}
    )
    assert isinstance(load_style(house), HouseStyle)  # no URL needed
    assert isinstance(load_style(CONFIG, LORA_URL), LoraStyle)


@pytest.mark.parametrize(
    ("url", "lora"),
    [
        ("", {}),  # the variable isn't set
        ("http://insecure.example/x.safetensors", {}),
        (LORA_URL, {"trigger": ""}),  # no trigger word
    ],
)
def test_the_lora_refuses_to_start_without_its_url_or_trigger(
    url: str, lora: dict
) -> None:
    config = CONFIG.model_copy(
        update={
            "style": CONFIG.style.model_copy(
                update={"lora": CONFIG.style.lora.model_copy(update=lora)}
            )
        }
    )
    with pytest.raises(StyleNotReady):
        load_style(config, url)


# --- The steps ---


def test_a_run_goes_from_the_form_to_the_intro(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    assert made.persona.core.handle == "test_genial"
    run_id = made.run_id

    run(lab.spawner.looks(made))
    assert [look.index for look in made.looks] == [1, 2, 3]
    for look in made.looks:  # house style, front view, fictional, a different accent
        assert "front view" in look.prompt and FICTIONAL_PERSON in look.prompt
    assert len({look.accent for look in made.looks}) == 3

    run(lab.spawner.pick(made, 2))
    front = tmp_path / "runs" / run_id / made.persona.module.reference_images[0]
    assert front.read_bytes() == lab.storage.path(made.looks[1].media_uri).read_bytes()

    run(lab.spawner.angles(made))
    assert [a.name for a in made.angles] == ["three_quarter", "side", "back"]
    for path in made.persona.module.reference_images:
        assert (tmp_path / "runs" / run_id / path).is_file()
    angle_specs = [s for s in lab.media.specs if s.reference_images]
    assert len(angle_specs) == 3
    assert all(
        s.reference_images == (made.persona.module.reference_images[0],)
        for s in angle_specs
    )

    clip = tmp_path / "voice.wav"
    clip.write_bytes(b"RIFF....WAVE")
    run(lab.spawner.attach_voice(made, clip, "a test clip"))
    assert (
        made.persona.module.voice.clip
        == f"assets/personas/{made.persona.core.handle}/voice.wav"
    )

    run(lab.spawner.intro(made))
    [video] = [s for s in lab.media.specs if s.media_type == "video"]
    assert video.duration_s == 15 and video.aspect_ratio == "9:16"
    assert sum(shot.duration_s for shot in video.shots) == 15
    assert video.reference_images == made.persona.module.reference_images
    assert video.narration_script == "Hello there." and video.voice is not None
    assert FICTIONAL_PERSON in video.prompt
    assert "grainy painted shading" in video.prompt  # the style reaches the video

    saved = run(lab.store.load(run_id))  # everything is in the saved run
    assert saved.picked == 2 and saved.intro is not None and len(saved.angles) == 3


def test_a_step_that_is_done_is_not_paid_twice(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    paid = len(lab.media.specs)
    run(lab.spawner.pick(made, 1))
    with pytest.raises(StepError, match="redo"):
        run(lab.spawner.looks(made))
    assert len(lab.media.specs) == paid
    run(lab.spawner.looks(made, redo=True))  # only on purpose
    assert len(lab.media.specs) == paid + 3 and made.picked is None


def test_a_run_that_stopped_halfway_continues_with_what_is_missing(
    tmp_path: Path,
) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    del made.looks[2]
    before = len(lab.media.specs)
    run(lab.spawner.looks(made))
    assert len(lab.media.specs) == before + 1 and len(made.looks) == 3


def test_steps_come_in_order(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    with pytest.raises(StepError, match="pick"):
        run(lab.spawner.angles(made))
    with pytest.raises(StepError, match="spawn looks"):
        run(lab.spawner.pick(made, 1))
    run(lab.spawner.looks(made))
    with pytest.raises(StepError, match="no option"):
        run(lab.spawner.pick(made, 4))
    run(lab.spawner.pick(made, 1))
    with pytest.raises(StepError, match="reference set"):
        run(lab.spawner.intro(made))
    run(lab.spawner.angles(made))
    with pytest.raises(StepError, match="no voice"):
        run(lab.spawner.intro(made))
    run(lab.spawner.intro(made, silent=True))
    with pytest.raises(StepError, match="already"):
        run(lab.spawner.intro(made, silent=True))


def test_a_silent_intro_has_nobody_speaking(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    run(lab.spawner.pick(made, 1))
    run(lab.spawner.angles(made))
    run(lab.spawner.intro(made, silent=True))
    [video] = [s for s in lab.media.specs if s.media_type == "video"]
    assert video.voice is None and video.narration_script is None
    assert all(not shot.says for shot in video.shots)


def test_a_form_that_is_refused_makes_no_run_and_pays_nothing(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    lab.judge.verdict = verdict("block", "real_person")
    with pytest.raises(Refused):
        run(lab.spawner.new(form()))
    assert lab.llm.calls == [] and not (tmp_path / "runs").exists()
    with pytest.raises(NoSuchRun):
        lab.store.latest()


def test_the_voice_clip_must_be_a_small_audio_file(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    (tmp_path / "x.txt").write_text("no")
    with pytest.raises(StepError):
        run(lab.spawner.attach_voice(made, tmp_path / "x.txt", "x"))
    with pytest.raises(StepError):
        run(lab.spawner.attach_voice(made, tmp_path / "missing.mp3", "x"))
    big = tmp_path / "big.mp3"
    big.write_bytes(b"0" * 5_000_001)
    with pytest.raises(StepError, match="5 MB"):
        run(lab.spawner.attach_voice(made, big, "x"))


def test_the_intro_plan_must_fit_the_config() -> None:
    intro = CONFIG.intro
    shot = IntroShot(prompt="a shot", says="", duration_s=5)
    ok = IntroPlan(setting="a street", shots=(shot, shot, shot))
    IntroPlan.model_validate(ok.model_dump(), context={"intro": intro})
    for plan in (
        IntroPlan(setting="a street", shots=(shot, shot)),  # 10 s, not 15
        IntroPlan(setting="a street", shots=(shot,) * 5),  # too long and too many
        IntroPlan(
            setting="a street",
            shots=(shot, shot, IntroShot(prompt="x", says="word " * 50, duration_s=5)),
        ),
    ):
        with pytest.raises(ValidationError):
            IntroPlan.model_validate(plan.model_dump(), context={"intro": intro})


def lasting(seconds: float) -> Callable[[Path], float | None]:
    return lambda path: seconds


def test_a_voice_clip_must_last_5_to_30_seconds(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    clip = tmp_path / "voice.mp3"
    clip.write_bytes(b"ID3 a clip")
    for seconds in (2.0, 31.0):
        lab.spawner.clip_seconds = lasting(seconds)
        with pytest.raises(StepError, match="5 to 30 s"):
            run(lab.spawner.attach_voice(made, clip, "x"))
    lab.spawner.clip_seconds = lasting(12.0)
    run(lab.spawner.attach_voice(made, clip, "x"))


def test_an_intro_that_cannot_speak_fails_before_its_plan_is_paid(
    tmp_path: Path,
) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    run(lab.spawner.pick(made, 1))
    run(lab.spawner.angles(made))
    clip = tmp_path / "voice.wav"
    clip.write_bytes(b"RIFF....WAVE")
    run(lab.spawner.attach_voice(made, clip, "x"))

    async def not_approved(persona: Persona) -> bool:
        return False

    lab.media.can_narrate = not_approved  # type: ignore[method-assign]
    before = list(lab.llm.calls)
    with pytest.raises(StepError, match="approve-voice"):
        run(lab.spawner.intro(made))
    assert lab.llm.calls == before  # no plan was paid for


def test_the_plan_of_an_intro_is_kept_when_the_video_fails(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    run(lab.spawner.pick(made, 1))
    run(lab.spawner.angles(made))
    original = lab.media.generate

    async def failing(*args: object, **kwargs: object) -> str:
        raise RuntimeError("fal is down")

    lab.media.generate = failing  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        run(lab.spawner.intro(made, silent=True))
    lab.media.generate = original  # type: ignore[method-assign]
    run(lab.spawner.intro(made, silent=True))
    assert lab.llm.calls.count("SpawnIntroPlan") == 1  # the plan was not paid twice


def test_an_intro_can_be_made_from_a_plan_written_by_a_person(tmp_path: Path) -> None:
    lab = Lab(tmp_path)
    made = run(lab.spawner.new(form()))
    run(lab.spawner.looks(made))
    run(lab.spawner.pick(made, 1))
    run(lab.spawner.angles(made))
    shot = IntroShot(prompt="a close-up", says="Ha! Hello.", duration_s=5)
    bad = IntroPlan(setting="a street", shots=(shot, shot))  # 10 s, not 15
    with pytest.raises(StepError, match="doesn't fit"):
        run(lab.spawner.intro(made, silent=True, plan=bad))
    good = IntroPlan(setting="a street", shots=(shot, shot, shot))
    before = list(lab.llm.calls)
    run(lab.spawner.intro(made, silent=True, plan=good))
    assert lab.llm.calls == before  # the model wrote nothing
    assert made.intro is not None and made.intro.prompt.count("a street") == 1
    assert all(not s.says for s in made.intro.shots)  # silent: nobody speaks
    spoken = Lab(tmp_path / "b")
    other = run(spoken.spawner.new(form()))
    run(spoken.spawner.looks(other))
    run(spoken.spawner.pick(other, 1))
    run(spoken.spawner.angles(other))
    clip = tmp_path / "voice.wav"
    clip.write_bytes(b"RIFF....WAVE")
    run(spoken.spawner.attach_voice(other, clip, "x"))
    run(spoken.spawner.intro(other, plan=good))
    assert [s.says for s in other.intro.shots] == ["Ha! Hello."] * 3  # type: ignore[union-attr]


# --- The public request (contract 0.15.0, CreateSpawnRequest) ---

REQUEST = {
    "show_credit": True,
    "name": "Mochi",
    "age": 31,
    "gender": "non-binary",
    "look": "A round cat in a yellow scarf, soft cartoon style.",
    "personality": "Warm and calm, endlessly curious about people and their small rituals.",
    "voice": "Soft and poetic",
    "story": "Wakes up in a tea shop in Tokyo with no memory of the night before.",
    "home_city": "Tokyo, Japan",
    "confirmed_original": True,
}


def test_a_spawn_request_becomes_the_form_with_its_age_and_gender() -> None:
    made = form_from_request(REQUEST)
    assert (made.age, made.gender) == (31, "non-binary")
    assert made.city == "Tokyo, Japan" and made.confirmed is True
    assert made.personality == REQUEST["personality"]
    check_form(made, CONFIG.form)  # the city the app names fits the limit
    assert who(made) == "A 31-year-old non-binary person"


def test_a_request_with_a_field_the_form_does_not_know_is_refused() -> None:
    with pytest.raises(ValueError, match="doesn't know"):
        form_from_request({**REQUEST, "traits": ["a", "b", "c"]})
    with pytest.raises(ValueError, match="lacks"):
        form_from_request({k: v for k, v in REQUEST.items() if k != "age"})


@pytest.mark.parametrize("age", [17, 0, 100])
def test_a_request_under_18_or_over_99_makes_no_form(age: int) -> None:
    with pytest.raises(ValidationError):
        form_from_request({**REQUEST, "age": age})


def test_the_limits_are_the_contracts_and_their_edges_pass() -> None:
    assert (CONFIG.form.name_min, CONFIG.form.name_max, CONFIG.form.voice_max) == (
        2,
        20,
        80,
    )
    check_form(form(name="Ab", voice="v" * 80), CONFIG.form)
    check_form(form(name="n" * 20), CONFIG.form)
    assert CONFIG.form.story_max == 400 and CONFIG.form.look_max == 400
    assert CONFIG.form.personality_max == 400 and CONFIG.form.gender_max == 30
