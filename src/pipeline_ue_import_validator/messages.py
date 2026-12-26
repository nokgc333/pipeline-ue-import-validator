"""Explain findings in English or Japanese: what is wrong, the values and the remedy."""

import ctypes
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from .core.model import AssetFacts, Finding

Language = Literal["en", "ja"]
_MAX_TEXT = 100

# Each entry holds the text and the remedy. Values are filled in by describe().
_CATALOG: dict[str, dict[Language, tuple[str, str]]] = {
    "UIV-N001": {
        "en": (
            'The name is "{measured}", but it must be "{limit}" followed by more characters.',
            'Use "{limit}" plus a name made of ASCII letters, digits and _.',
        ),
        "ja": (
            "名前が「{measured}」です（「{limit}」の後に1文字以上が必要）。",
            "「{limit}」に、半角英数字と_の名前を続けてください。",
        ),
    },
    "UIV-N001 taken": {
        "en": (
            'The name should become "{limit}", but another asset already has or gets it.',
            "Rename the source file or import into another folder.",
        ),
        "ja": (
            "名前を「{limit}」にできません（別のアセットが使っているか、同じ取り込みの中で重なっています）。",
            "元ファイルの名前を変えるか、別のフォルダーに取り込んでください。",
        ),
    },
    "UIV-N001 suggestion": {
        "en": (
            'The name is "{measured}", but it must be "{limit}" followed by more characters.',
            'Rename it to "{suggestion}".',
        ),
        "ja": (
            "名前が「{measured}」です（「{limit}」の後に1文字以上が必要）。",
            "「{suggestion}」に変えてください。",
        ),
    },
    "UIV-N002": {
        "en": (
            'The name contains "{measured}" (allowed characters: {limit}).',
            "Rename it with the allowed characters only.",
        ),
        "ja": (
            "名前に「{measured}」があります（使える文字: {limit}）。",
            "使える文字だけの名前に変えてください。",
        ),
    },
    "UIV-S001 small": {
        "en": (
            "The longest edge is {measured} cm (minimum {limit} cm).",
            "Check the units and the export scale of the source file.",
        ),
        "ja": (
            "最も長い辺が{measured} cmです（下限{limit} cm）。",
            "元ファイルの単位と、書き出しの倍率を確かめてください。",
        ),
    },
    "UIV-S001 large": {
        "en": (
            "The longest edge is {measured} cm (maximum {limit} cm).",
            "Check the units and the export scale of the source file.",
        ),
        "ja": (
            "最も長い辺が{measured} cmです（上限{limit} cm）。",
            "元ファイルの単位と、書き出しの倍率を確かめてください。",
        ),
    },
    "UIV-P001": {
        "en": (
            "It has {measured} triangles (maximum {limit}).",
            "Reduce the source mesh, or ask your technical artist for an exception.",
        ),
        "ja": (
            "三角形が{measured}あります（上限{limit}）。",
            "元のメッシュを減らすか、TAに例外を申請してください。",
        ),
    },
    "UIV-P001 polygons": {
        "en": (
            "It has at least {measured} triangles (maximum {limit}).",
            "Reduce the source mesh, or ask your technical artist for an exception.",
        ),
        "ja": (
            "三角形が{measured}以上あります（上限{limit}）。",
            "元のメッシュを減らすか、TAに例外を申請してください。",
        ),
    },
    "UIV-L001": {
        "en": (
            "The number of LODs is {measured} (minimum {limit}, including LOD0).",
            "Add LODs to the source file, or generate them in Unreal Engine.",
        ),
        "ja": (
            "LODが{measured}段です（LOD0を含めて{limit}段以上が必要）。",
            "元ファイルにLODを足すか、Unreal Engineで作ってください。",
        ),
    },
    "UIV-C001": {
        "en": (
            "The number of simple collision shapes is {measured} (minimum {limit}).",
            "Add a simple collision shape to the source file or in Unreal Engine.",
        ),
        "ja": (
            "単純なコリジョンの形が{measured}個です（{limit}個以上が必要）。",
            "元ファイルかUnreal Engineで、単純なコリジョンの形を足してください。",
        ),
    },
    "UIV-C001 complex": {
        "en": (
            "The render mesh is used as its collision (required: simple shapes).",
            "Turn off complex-as-simple collision, and add a simple shape if there is none.",
        ),
        "ja": (
            "描画用のメッシュを、そのままコリジョンに使っています（単純な形が必要）。",
            "複雑な形を単純な形として使う設定を切り、単純な形が無ければ足してください。",
        ),
    },
    "UIV-T001": {
        "en": (
            "The longest edge is {measured} px (maximum {limit} px).",
            "Export the texture at a smaller size.",
        ),
        "ja": (
            "最も長い辺が{measured} pxです（上限{limit} px）。",
            "テクスチャを小さい寸法で書き出してください。",
        ),
    },
    "UIV-T002": {
        "en": (
            "The size is {measured} px (each edge must be a power of two).",
            "Export each edge at a power of two, such as 1024 or 2048 px.",
        ),
        "ja": (
            "寸法が{measured} pxです（どちらの辺も2の累乗が必要）。",
            "それぞれの辺を、1024や2048のような2の累乗で書き出してください。",
        ),
    },
    "UIV-M001": {
        "en": (
            "The number of material slots is {measured} (maximum {limit}).",
            "Merge materials in the source file, then import it again.",
        ),
        "ja": (
            "マテリアルの枠が{measured}個あります（上限{limit}個）。",
            "元ファイルでマテリアルをまとめてから、取り込み直してください。",
        ),
    },
    "UIV-X001": {
        "en": (
            "The exception for {limit} has no effect (missing in pipeline.toml: {measured}).",
            "Ask your technical artist to complete or remove the exception.",
        ),
        "ja": (
            "{limit}の例外が効いていません（pipeline.tomlに足りない項目: {measured}）。",
            "例外の項目を埋めるか、例外を消すよう、TAに依頼してください。",
        ),
    },
    "UIV-X002": {
        "en": (
            "{limit} could not be checked because the measurement is unavailable.",
            "Import the asset again. If this repeats, ask your technical artist.",
        ),
        "ja": (
            "測定値が取れないため、{limit}を判定できません。",
            "取り込み直してください。繰り返すときは、TAに相談してください。",
        ),
    },
}


_NOTICES: dict[str, dict[Language, str]] = {
    "stopped": {
        "en": "Import stopped: {detail}",
        "ja": "取り込みを止めました: {detail}",
    },
    "not stopped": {
        "en": "The import could not be stopped. Do not submit its assets: {detail}",
        "ja": "取り込みを止められませんでした。できたアセットを提出しないでください: {detail}",
    },
    "imported": {
        "en": "Imported with errors. Do not submit it like this: {detail}",
        "ja": "取り込みましたが、エラーがあります。このまま提出しないでください: {detail}",
    },
    "not loaded": {
        "en": "ERROR The engine cannot load this saved asset: {detail}",
        "ja": "ERROR 保存されたアセットをエンジンが読み込めません: {detail}",
    },
    "internal": {
        "en": "ERROR internal error: {detail}",
        "ja": "ERROR 内部エラー: {detail}",
    },
    "disabled": {
        "en": "WARNING The import checks are disabled by {detail}.",
        "ja": "WARNING {detail}により、取り込みの検査は無効です。",
    },
    "assigned": {
        "en": "Name for a new asset: {detail}",
        "ja": "新しいアセットの名前: {detail}",
    },
    "maybe assigned": {
        "en": "Name if this is a new asset: {detail} (a reimported asset keeps its name)",
        "ja": "新しいアセットの場合の名前: {detail}（再取り込みでは、元の名前のまま）",
    },
    "engine": {
        "en": "OK Unreal Engine {detail}",
        "ja": "OK Unreal Engine {detail}",
    },
    "old engine": {
        "en": "ERROR Unreal Engine 5.4 or later is required. This is {detail}.",
        "ja": "ERROR Unreal Engine 5.4以上が必要です。現在は{detail}です。",
    },
    "python": {
        "en": "OK Python {detail}",
        "ja": "OK Python {detail}",
    },
    "plugins": {
        "en": "OK Required plugins are enabled: {detail}",
        "ja": "OK 必要なプラグインは有効です: {detail}",
    },
    "missing plugins": {
        "en": "ERROR Enable these plugins: {detail}",
        "ja": "ERROR 次のプラグインを有効にしてください: {detail}",
    },
    "settings": {
        "en": "OK The settings of {detail} can be read.",
        "ja": "OK {detail}の設定を読み込めます。",
    },
    "no settings": {
        "en": "ERROR pipeline.toml has no {detail} table, so nothing is checked.",
        "ja": "ERROR pipeline.tomlに{detail}の表が無いため、何も検査しません。",
    },
    "gate": {
        "en": "OK The pipeline that stops imports is the last one of: {detail}. "
        "Assets that were imported without it are also reimported without it.",
        "ja": "OK 取り込みを止めるパイプラインは、次の列の最後にあります: {detail}。"
        "これを使わずに取り込んだアセットは、再取り込みでも使われません。",
    },
    "no gate": {
        "en": "ERROR Imports are NOT stopped before creation. In the Interchange project "
        "settings, add the pipeline as the last one of each list in: {detail}",
        "ja": "ERROR 取り込みは入口では止まりません。Interchangeのプロジェクト設定で、"
        "次の列にある全ての一覧の最後にパイプラインを足してください: {detail}",
    },
    "no stacks": {
        "en": "ERROR Imports are NOT stopped before creation. Config/DefaultEngine.ini has no "
        "readable pipeline stacks for: {detail}. In the Interchange project settings, add the "
        "pipeline as the last one of each stack.",
        "ja": "ERROR 取り込みは入口では止まりません。Config/DefaultEngine.iniから、"
        "次のパイプラインの列を読み取れません: {detail}。"
        "Interchangeのプロジェクト設定で、各列の最後にパイプラインを足してください。",
    },
    "bypass": {
        "en": "ERROR Some files are not stopped before creation, because Interchange does not "
        "import them. Turn on: {detail}",
        "ja": "ERROR Interchangeで取り込まれないため、入口で止まらないファイルがあります。"
        "次を有効にしてください: {detail}",
    },
    "connected": {
        "en": "OK Connected: {detail}",
        "ja": "OK 接続済み: {detail}",
    },
    "no import check": {
        "en": "ERROR The check after an import is not connected. Call {detail} at startup.",
        "ja": "ERROR 取り込んだ後の検査が接続されていません。起動時に{detail}を呼んでください。",
    },
    "no validation": {
        "en": "ERROR The Data Validation check is not connected. Call {detail} at startup.",
        "ja": "ERROR データ検証の検査が接続されていません。起動時に{detail}を呼んでください。",
    },
    "no report": {
        "en": "WARNING The report file could not be written: {detail}",
        "ja": "WARNING 結果のファイルを書けませんでした: {detail}",
    },
}


@dataclass(frozen=True, slots=True)
class Message:
    """Hold one explained finding; both parts are single printable lines."""

    text: str
    remedy: str


def printable(text: str, longest: int | None = _MAX_TEXT) -> str:
    """Escape characters that could break a line, reorder text or fail to encode; cap length."""
    shown = text if longest is None or len(text) <= longest else text[: longest - 3] + "..."
    return "".join(
        char if char.isprintable() else char.encode("unicode_escape").decode("ascii")
        for char in shown
    )


def _sizes(measured: float, limit: float) -> tuple[str, str]:
    """Shorten two unequal numbers, but keep them distinct and within 0.1 percent."""
    pair = (measured, limit)
    if max(pair) < 1e15:
        for digits in range(2, 10):
            if all(abs(round(value, digits) - value) <= value * 1e-3 for value in pair):
                shown = [f"{value:,.{digits}f}".rstrip("0").rstrip(".") for value in pair]
                if shown[0] != shown[1]:
                    return shown[0], shown[1]
    exact = [f"{value:,}".removesuffix(".0") for value in pair]
    return exact[0], exact[1]


def _variant(finding: Finding, facts: AssetFacts) -> str:
    """Return the suffix of the catalog key for rules that need more than one wording."""
    match finding.rule_id:
        case "UIV-N001" if finding.limit == facts.name != finding.measured:
            return " taken"
        case "UIV-N001" if finding.suggestion is not None:
            return " suggestion"
        case "UIV-C001" if finding.measured == "complex_as_simple":
            return " complex"
        case "UIV-P001" if finding.measured != facts.triangles:
            return " polygons"
    return ""


def describe(finding: Finding, facts: AssetFacts, language: Language) -> Message:
    """Explain a finding that was made from these facts."""
    key = finding.rule_id + _variant(finding, facts)
    measured, limit = finding.measured, finding.limit
    if isinstance(measured, int | float) and isinstance(limit, int | float):
        if finding.rule_id == "UIV-S001":
            key += " small" if measured < limit else " large"
            values = _sizes(measured, limit)
        else:
            values = (f"{measured:,}", f"{limit:,}")
    elif finding.rule_id == "UIV-T002" and facts.size_px is not None:
        values = (" x ".join(f"{edge:,}" for edge in facts.size_px), str(limit))
    else:
        values = (printable(str(measured)), printable(str(limit)))
    text, remedy = _CATALOG[key][language]
    parts = {
        "measured": values[0],
        "limit": values[1],
        "suggestion": finding.suggestion or "",  # valid ASCII; a cut name would mislead
    }
    return Message(text.format(**parts), remedy.format(**parts))


def notice(key: str, language: Language, *, detail: str) -> str:
    """Return a line about the import itself, not about one asset."""
    return _NOTICES[key][language].format(detail=detail)


def format_line(finding: Finding, facts: AssetFacts, language: Language) -> str:
    """Return one printable line that starts with ERROR or WARNING, the rule and the name."""
    message = describe(finding, facts, language)
    gap = " " if language == "en" else ""
    head = f"{finding.severity.upper()} {finding.rule_id} {printable(facts.name)}: "
    return head + message.text + gap + message.remedy


def _windows_language() -> int:
    """Return the display language identifier of Windows, or 0 when it is unavailable."""
    try:
        return int(ctypes.__dict__["windll"].kernel32.GetUserDefaultUILanguage())
    except Exception:
        return 0


def resolve_language(environ: Mapping[str, str], platform: str = sys.platform) -> Language:
    """Choose the language by the same order as pipeline-init, whose helper is not public."""
    for name in ("PIPELINE_INIT_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        if value := environ.get(name, ""):
            code = value.lower().split(".")[0].split("@")[0].replace("-", "_").split("_")[0]
            return "ja" if code in ("ja", "japanese") else "en"
    japanese = platform == "win32" and _windows_language() & 0x3FF == 0x11
    return "ja" if japanese else "en"
