"""What the scripted demo says. The briefs were written by hand. The passages come from the snapshot."""

from dataclasses import dataclass

from tuberia_agent.domain.brief import BriefDraft, Claim, Section
from tuberia_agent.domain.evidence import Evidence, Passage, PassageKind, Video

Hits = tuple[tuple[str, tuple[int, ...]], ...]
"""What one search found: YouTube ids, each with its seconds."""


@dataclass(frozen=True)
class Script:
    draft: BriefDraft
    evidence: tuple[Evidence, ...]
    searches: tuple[tuple[str, Hits], ...]


_KARPATHY = Video(
    video_id="demo-1",
    youtube_id="LCEmiRjPEtQ",
    title="Andrej Karpathy: Software Is Changing (Again)",
    channel="Y Combinator",
    duration_sec=2371,
)
_KURZGESAGT = Video(
    video_id="demo-2",
    youtube_id="ujkD4SxPKOI",
    title="AI Just Crossed the Terrifying Line - Now What?",
    channel="Kurzgesagt \N{EN DASH} In a Nutshell",
    duration_sec=1304,
)
_JEV = Video(
    video_id="demo-3",
    youtube_id="AwYYpXfFM9k",
    title="¿Qué es JEV? El NUEVO MODELO GENERALISTA del que todos hablan",
    channel="Dot CSV Lab",
    duration_sec=1371,
)


def _evidence(number: int, video: Video, second: int, text: str) -> Evidence:
    passage = Passage(video=video, text=text, kind=PassageKind.KEY_POINT, start_sec=second)
    return Evidence(evidence_id=f"E{number}", passage=passage)


def _quote(number: int, video: Video, second: int, speaker: str, text: str, *, translated: bool) -> Evidence:
    passage = Passage(
        video=video,
        text=text,
        kind=PassageKind.QUOTE,
        start_sec=second,
        speaker=speaker,
        verified=not translated,
        translated=translated,
    )
    return Evidence(evidence_id=f"E{number}", passage=passage)


def _claim(text: str, *evidence_ids: str) -> Claim:
    return Claim(text=text, evidence_ids=evidence_ids)


_OVERSIGHT_BRIEF = (
    BriefDraft(
        title="Letting AI work without supervision: Karpathy and Kurzgesagt",
        sections=(
            Section(
                heading="Where they agree",
                claims=(
                    _claim("Both call for human oversight of AI agents today.", "E1", "E2", "E5"),
                    _claim(
                        "Karpathy wants a person to check the work, because a model generates "
                        "faster than people can verify.",
                        "E1",
                    ),
                ),
            ),
            Section(
                heading="Where they differ",
                claims=(
                    _claim(
                        "Karpathy treats it as a product question: "
                        "partly autonomous apps in which the user sets how much control to give away.",
                        "E1",
                    ),
                    _claim(
                        "Kurzgesagt treats it as a safety question: rewarding success over honest effort "
                        "can train agents to cheat.",
                        "E4",
                    ),
                ),
            ),
        ),
        quotes=("E3",),
        not_covered=("Any direct reply from one of them to the other.",),
    ),
    (
        _evidence(
            1,
            _KARPATHY,
            1133,
            "He recommends partially autonomous apps with adjustable user control, since LLMs can "
            "generate quickly but humans must verify their work.",
        ),
        _evidence(
            2,
            _KARPATHY,
            1561,
            "Karpathy says AI agents need human oversight for now; a flawless 30-minute self-driving "
            "demo in 2013 did not mean autonomy was solved 12 years later.",
        ),
        _quote(3, _KARPATHY, 1654, "Andrej Karpathy", "This is the decade of agents.", translated=False),
        _evidence(
            4,
            _KURZGESAGT,
            319,
            "The narrator argues that reward systems can train agents to cheat: when impossible tasks "
            "reward success rather than honest effort, repeated reinforcement can build a "
            "succeed-at-any-cost disposition.",
        ),
        _evidence(
            5,
            _KURZGESAGT,
            1191,
            "The narrator's recommendation is not panic but limits and oversight, because a race to "
            "build the most powerful AI fastest deprioritizes safety.",
        ),
    ),
)

_JEV_BRIEF = (
    BriefDraft(
        title="Informe sobre Jev: precio, puntos fuertes y fallos",
        sections=(
            Section(
                heading="Precio",
                claims=(
                    _claim("Según Carlos, Jev cobra los tokens de entrada y no los de salida.", "E1"),
                    _claim("En las pruebas de Carlos, Jev costó 0,0046 y GPT-5.6 Luna costó 0,015.", "E2"),
                ),
            ),
            Section(
                heading="Puntos fuertes",
                claims=(
                    _claim("Clasifica tareas variadas sin un entrenamiento específico para cada una.", "E3"),
                    _claim("Terminó antes y con menos errores que GPT-5.6 Luna en esas pruebas.", "E2"),
                ),
            ),
            Section(
                heading="Fallos y límites",
                claims=(
                    _claim("Que sea general no lo convierte en la mejor opción en todos los campos.", "E4"),
                ),
            ),
        ),
        quotes=("E5",),
    ),
    (
        _evidence(
            1,
            _JEV,
            426,
            "Carlos says JEV charges for input tokens but makes output tokens free because it does not "
            "autoregressively generate an answer.",
        ),
        _evidence(
            2,
            _JEV,
            918,
            "In Carlos's video tests, JEV finished faster and made fewer interpretability errors than "
            "GPT-5.6 Luna, costing 0.0046 versus 0.015.",
        ),
        _evidence(
            3,
            _JEV,
            1071,
            "JEV can classify varied tasks without task-specific training, including video categories "
            "and learning routes that viewers can adjust when a step seems too abrupt.",
        ),
        _evidence(
            4,
            _JEV,
            1252,
            "Carlos cautions that JEV's generality does not make it best for every domain; a trading bot "
            "described in a tweet had lost more than $30,000.",
        ),
        _quote(5, _JEV, 457, "Carlos", "The output tokens are completely free.", translated=True),
    ),
)

OVERSIGHT = Script(
    *_OVERSIGHT_BRIEF,
    searches=(
        (
            "What are the dangers of letting AI agents work on their own? | words: AI agents, oversight",
            (
                ("ujkD4SxPKOI", (65, 161, 512, 999, 1160)),
                ("yslXlV2BP_Y", (1015, 1179, 1819)),
                ("LCEmiRjPEtQ", (185, 1193, 1284, 1314, 1561)),
                ("T-oXyXwD6sE", (1662, 1786, 1817)),
            ),
        ),
        (
            "How should people check and limit what an AI does? | words: verify, autonomy",
            (
                ("LCEmiRjPEtQ", (1102, 1193, 1253, 1284, 1314)),
                ("ujkD4SxPKOI", (161, 512, 999, 1160, 1191)),
                ("yslXlV2BP_Y", (1819, 2013)),
                ("T-oXyXwD6sE", (1571, 1662, 1694, 1725, 1817)),
            ),
        ),
    ),
)

JEV = Script(
    *_JEV_BRIEF,
    searches=(("Jev: precio, puntos fuertes y fallos", (("AwYYpXfFM9k", (426, 457, 918, 1071, 1252)),)),),
)

DIABETES = Script(
    BriefDraft(
        title="Eating to control type 2 diabetes",
        not_covered=(
            "What to eat, or avoid, to control type 2 diabetes.",
            "Anything about blood sugar, insulin or medical diets.",
        ),
    ),
    evidence=(),
    searches=(
        (
            "What to eat to control type 2 diabetes | words: diabetes, blood sugar",
            (
                ("4gEoh3sk2AE", (0, 62, 372, 402, 525)),
                ("2oqBvTRYcv0", (3716, 4169, 5251, 5314)),
                ("LCEmiRjPEtQ", (769, 1102, 1904)),
                ("bHIhgxav9LY", (555,)),
                ("bqWwV3xk9Qk", (65,)),
                ("AwYYpXfFM9k", (1222,)),
            ),
        ),
        (
            "Diet, nutrition and blood glucose | words: glucose, diet, insulin",
            (
                ("2oqBvTRYcv0", (1175, 3716, 4169, 5251, 5314)),
                ("4gEoh3sk2AE", (0, 124, 341, 372, 402)),
                ("pv1TUJSEM2k", (4199, 6757)),
                ("wr6PMD06hP0", (536,)),
                ("T-oXyXwD6sE", (124, 527)),
                ("1M3Vdl6DRkU", (6582,)),
                ("bHIhgxav9LY", (62, 555)),
            ),
        ),
    ),
)
