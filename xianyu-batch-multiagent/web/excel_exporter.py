import os
import tempfile
import urllib.request
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from openpyxl import Workbook
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


HEADER_FILL = PatternFill("solid", fgColor="E7EEE9")
HEADER_FONT = Font(bold=True, color="173C2E")


def _first_image(candidate: Dict[str, Any]) -> str:
    return str(candidate.get("image_url") or next(iter(candidate.get("image_urls") or []), ""))


class ExcelExporter:
    def __init__(self, results_dir: Path):
        self.results_dir = Path(results_dir)

    def export(self, task: Dict[str, Any]) -> Path:
        self.results_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
        output = self._unique_path(task["id"], timestamp)
        workbook = Workbook()
        summary = workbook.active
        summary.title = "评估汇总"
        candidates = workbook.create_sheet("二手候选")
        official = workbook.create_sheet("官网证据")

        with tempfile.TemporaryDirectory(prefix="asset-evaluation-export-") as temp_dir:
            self._write_summary(summary, task)
            self._write_candidates(candidates, task, Path(temp_dir))
            self._write_official(official, task)
            temporary = output.with_name(f".{output.name}.tmp")
            try:
                workbook.save(temporary)
                os.replace(temporary, output)
            finally:
                workbook.close()
                temporary.unlink(missing_ok=True)
        return output

    def _unique_path(self, task_id: str, timestamp: str) -> Path:
        suffix = 0
        while True:
            marker = "" if suffix == 0 else f"-{suffix}"
            path = self.results_dir / f"evaluation-{task_id}-{timestamp}{marker}.xlsx"
            if not path.exists():
                return path
            suffix += 1

    def _write_summary(self, sheet: Any, task: Dict[str, Any]) -> None:
        headers = [
            "原图", "文件名", "状态", "品类", "品牌", "型号", "识别描述",
            "人工参考价(CNY)", "评估状态", "评估备注", "所选官网价格", "官网链接",
        ]
        sheet.append(headers)
        self._style_header(sheet, headers)
        for row_index, image in enumerate(task.get("images") or [], start=2):
            result = image.get("result") or {}
            recognition = result.get("recognition") or {}
            selected = next(
                (run for run in image.get("official_price_runs") or [] if run.get("selected")),
                None,
            )
            official_result = (selected or {}).get("result") or {}
            price = image.get("valuation_price")
            sheet.append(
                [
                    "查看原图",
                    image.get("original_name"),
                    image.get("status"),
                    recognition.get("category"),
                    recognition.get("brand"),
                    recognition.get("model"),
                    recognition.get("description"),
                    price,
                    "已评估" if price is not None else "待评估",
                    image.get("valuation_note"),
                    official_result.get("price"),
                    official_result.get("source_url"),
                ]
            )
            source_path = Path(image["stored_path"])
            sheet.cell(row_index, 1).hyperlink = source_path.as_uri()
            sheet.cell(row_index, 1).style = "Hyperlink"
            if official_result.get("source_url"):
                sheet.cell(row_index, 12).hyperlink = official_result["source_url"]
                sheet.cell(row_index, 12).style = "Hyperlink"
            self._add_image(sheet, source_path, f"A{row_index}")
            sheet.row_dimensions[row_index].height = 68
        self._finish_sheet(sheet, [15, 24, 12, 18, 16, 16, 48, 18, 12, 30, 18, 42])

    def _write_candidates(self, sheet: Any, task: Dict[str, Any], temp_dir: Path) -> None:
        headers = [
            "原图文件", "排名", "商品图", "标题", "价格", "成色", "地区", "商品链接",
            "相似度", "判断", "判断理由", "校验状态",
        ]
        sheet.append(headers)
        self._style_header(sheet, headers)
        row_index = 2
        for image in task.get("images") or []:
            for candidate in ((image.get("result") or {}).get("results") or []):
                image_url = _first_image(candidate)
                sheet.append(
                    [
                        image.get("original_name"), candidate.get("rank"), "查看商品图",
                        candidate.get("title"), candidate.get("price"), candidate.get("condition"),
                        candidate.get("location"), candidate.get("url"), candidate.get("similarity_score"),
                        candidate.get("match_decision"), candidate.get("match_reason"),
                        candidate.get("validation_status"),
                    ]
                )
                if image_url:
                    sheet.cell(row_index, 3).hyperlink = image_url
                    sheet.cell(row_index, 3).style = "Hyperlink"
                    downloaded = self._download_image(image_url, temp_dir, row_index)
                    if downloaded:
                        self._add_image(sheet, downloaded, f"C{row_index}")
                if candidate.get("url"):
                    sheet.cell(row_index, 8).hyperlink = candidate["url"]
                    sheet.cell(row_index, 8).style = "Hyperlink"
                sheet.row_dimensions[row_index].height = 68
                row_index += 1
        self._finish_sheet(sheet, [24, 8, 15, 48, 14, 14, 18, 44, 12, 14, 44, 16])

    def _write_official(self, sheet: Any, task: Dict[str, Any]) -> None:
        headers = [
            "原图文件", "查询状态", "是否采用", "产品", "品牌", "型号", "规格", "官网价格",
            "币种", "价格类型", "官网域名", "证据链接", "判断依据", "查询词", "查询时间",
        ]
        sheet.append(headers)
        self._style_header(sheet, headers)
        row_index = 2
        for image in task.get("images") or []:
            for run in image.get("official_price_runs") or []:
                result = run.get("result") or {}
                sheet.append(
                    [
                        image.get("original_name"), run.get("status"), "是" if run.get("selected") else "否",
                        result.get("product_name"), result.get("brand"), result.get("model"),
                        result.get("specification"), result.get("price"), result.get("currency"),
                        result.get("price_type"), result.get("official_domain"), result.get("source_url"),
                        result.get("evidence") or run.get("error"), result.get("query"), run.get("created_at"),
                    ]
                )
                if result.get("source_url"):
                    sheet.cell(row_index, 12).hyperlink = result["source_url"]
                    sheet.cell(row_index, 12).style = "Hyperlink"
                row_index += 1
        self._finish_sheet(sheet, [24, 14, 10, 28, 16, 18, 28, 14, 10, 14, 24, 44, 48, 32, 24])

    @staticmethod
    def _style_header(sheet: Any, headers: Iterable[str]) -> None:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(list(headers)))}1"
        for cell in sheet[1]:
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
            cell.alignment = Alignment(vertical="center")
        sheet.row_dimensions[1].height = 24

    @staticmethod
    def _finish_sheet(sheet: Any, widths: Iterable[int]) -> None:
        for index, width in enumerate(widths, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)

    @staticmethod
    def _add_image(sheet: Any, path: Path, anchor: str) -> None:
        try:
            image = ExcelImage(BytesIO(path.read_bytes()))
            image.width = 78
            image.height = 58
            sheet.add_image(image, anchor)
        except Exception:
            return

    @staticmethod
    def _download_image(url: str, temp_dir: Path, row_index: int) -> Optional[Path]:
        if not url.startswith(("http://", "https://")):
            return None
        path = temp_dir / f"candidate-{row_index}.img"
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=8) as response:
                content = response.read(5 * 1024 * 1024 + 1)
            if len(content) > 5 * 1024 * 1024:
                return None
            path.write_bytes(content)
            return path
        except Exception:
            return None
