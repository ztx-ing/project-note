"""
报告生成器 - 生成Excel格式的评估报告
"""
import os
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Optional

from openpyxl import Workbook, load_workbook
from openpyxl.drawing.image import Image as OpenpyxlImage
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font, Alignment, PatternFill

from .base import EvalResult
from .json_evaluator import JSONEvaluator
from ..utils.logger import get_logger

logger = get_logger(__name__)


class ReportGenerator:
    def __init__(self, output_path: str, image_dir: Optional[str] = None):
        self.output_path = Path(output_path)
        self.image_dir = Path(image_dir) if image_dir else None
        self._wb: Optional[Workbook] = None
    
    def generate(
        self,
        inference_results: List[Dict[str, Any]],
        eval_results: List[EvalResult],
        evaluator: JSONEvaluator
    ) -> str:
        logger.info("开始生成报告...")
        
        self._wb = Workbook()
        self._wb.remove(self._wb.active)
        
        self._create_summary_sheet(inference_results, eval_results, evaluator)
        
        type_results = self._group_by_type(inference_results, eval_results)
        for type_key, items in type_results.items():
            self._create_type_sheet(type_key, items, evaluator)
        
        self._create_eval_report_sheet(evaluator)
        
        self._wb.save(self.output_path)
        logger.info(f"报告已生成: {self.output_path}")
        
        return str(self.output_path)
    
    def _group_by_type(
        self,
        inference_results: List[Dict[str, Any]],
        eval_results: List[EvalResult]
    ) -> Dict[str, List[tuple]]:
        grouped = {}
        
        for inf, evl in zip(inference_results, eval_results):
            type_key = inf.get('type_key', 'unknown')
            if type_key not in grouped:
                grouped[type_key] = []
            grouped[type_key].append((inf, evl))
        
        return grouped
    
    def _create_summary_sheet(
        self,
        inference_results: List[Dict[str, Any]],
        eval_results: List[EvalResult],
        evaluator: JSONEvaluator
    ) -> None:
        ws = self._wb.create_sheet("推理结果汇总", 0)
        
        headers = [
            "序号", "图纸名称", "图片名称", "类型", "推理状态",
            "JSON解析状态", "总字段数", "匹配字段数", "匹配率",
            "字段验证详情", "错误信息"
        ]
        ws.append(headers)
        
        for idx, (inf, evl) in enumerate(zip(inference_results, eval_results), start=1):
            ws.append([
                idx,
                inf.get('drawing_name', ''),
                inf.get('image_filename', ''),
                inf.get('type_key', ''),
                "成功" if inf.get('success') else "失败",
                "成功" if evl.success else "失败",
                evl.metrics.get('total_fields', 0),
                evl.metrics.get('matched_fields', 0),
                evl.metrics.get('match_rate', '0%'),
                self._format_field_details(evl.field_results),
                evl.error or ""
            ])
        
        self._style_header(ws)
        self._adjust_columns(ws, [8, 30, 35, 15, 10, 12, 10, 12, 10, 60, 30])
    
    def _create_type_sheet(
        self,
        type_key: str,
        items: List[tuple],
        evaluator: JSONEvaluator
    ) -> None:
        sheet_name = type_key.replace("产品-", "")
        ws = self._wb.create_sheet(sheet_name)
        
        fields = evaluator.get_expected_fields(type_key)
        
        headers = ["序号", "图纸名称", "图片名称", "图片", "原始JSON(GT)", "模型输出", "状态"]
        for f in fields:
            headers.extend([f"{f}_模型输出", f"{f}_匹配(Y/N)"])
        
        ws.append(headers)
        
        for idx, (inf, evl) in enumerate(items, start=1):
            row = [
                idx,
                inf.get('drawing_name', ''),
                inf.get('image_filename', ''),
                "",
                inf.get('gt_json_str', ''),
                inf.get('model_output', ''),
                "成功" if inf.get('success') else "失败"
            ]
            
            for f in fields:
                field_info = evl.field_results.get(f, {'pred': '', 'match': False})
                row.extend([
                    field_info['pred'],
                    "Y" if field_info['match'] else "N"
                ])
            
            ws.append(row)
            
            current_row = ws.max_row
            if self.image_dir:
                img_path = self.image_dir / inf.get('image_filename', '')
                if img_path.exists():
                    try:
                        img = OpenpyxlImage(str(img_path))
                        img.width = 150
                        img.height = 150
                        ws.add_image(img, f"D{current_row}")
                    except Exception as e:
                        logger.warning(f"图片添加失败: {e}")
        
        self._style_header(ws)
        self._adjust_columns(ws, [8, 30, 35, 20, 50, 80, 10] + [20, 12] * len(fields))
    
    def _create_eval_report_sheet(self, evaluator: JSONEvaluator) -> None:
        metrics = evaluator.get_metrics()
        
        ws = self._wb.create_sheet("评估报告", 0)
        
        ws.append(["推理框架评估报告"])
        ws.append([])
        ws.append(["总体统计"])
        ws.append(["总测试数量", metrics.get('total_items', 0)])
        ws.append(["推理成功数量", metrics.get('inference_success', 0)])
        ws.append(["推理成功率", metrics.get('inference_success_rate', '0%')])
        ws.append(["JSON解析成功数量", metrics.get('json_parse_success', 0)])
        ws.append(["JSON解析成功率", metrics.get('json_parse_success_rate', '0%')])
        ws.append(["字段匹配总数", f"{metrics.get('total_matched_fields', 0)}/{metrics.get('total_fields', 0)}"])
        ws.append(["字段匹配率", metrics.get('field_match_rate', '0%')])
        
        ws.append([])
        ws.append(["各类型详细统计"])
        ws.append(["类型", "总数", "推理成功", "推理成功率", "匹配字段", "总字段", "字段匹配率"])
        
        for type_key, stats in metrics.get('type_statistics', {}).items():
            total = stats.get('total', 0)
            success = stats.get('success', 0)
            matched = stats.get('matched', 0)
            fields = stats.get('fields', 0)
            
            ws.append([
                type_key,
                total,
                success,
                f"{success/total*100:.2f}%" if total > 0 else "0%",
                matched,
                fields,
                f"{matched/fields*100:.2f}%" if fields > 0 else "0%"
            ])
        
        ws.append([])
        ws.append(["各字段详细统计"])
        ws.append(["类型.字段", "总数", "匹配数", "匹配率"])
        
        for full_field, stats in metrics.get('field_statistics', {}).items():
            total = stats.get('total', 0)
            matched = stats.get('matched', 0)
            ws.append([
                full_field,
                total,
                matched,
                f"{matched/total*100:.2f}%" if total > 0 else "0%"
            ])
        
        ws.column_dimensions['A'].width = 35
        ws.column_dimensions['B'].width = 15
        ws.column_dimensions['C'].width = 15
        ws.column_dimensions['D'].width = 15
        ws.column_dimensions['E'].width = 15
        ws.column_dimensions['F'].width = 15
        ws.column_dimensions['G'].width = 15
    
    def _format_field_details(self, field_results: Dict[str, Dict]) -> str:
        details = []
        for field, info in field_results.items():
            mark = "✓" if info['match'] else "✗"
            details.append(f"{field}:{mark}")
        return " | ".join(details)
    
    def _style_header(self, ws) -> None:
        header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF")
        
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal='center', vertical='center')
    
    def _adjust_columns(self, ws, widths: List[int]) -> None:
        for idx, width in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(idx)].width = width
