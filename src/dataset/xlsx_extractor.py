"""
XLSX数据提取器 - 从Excel文件提取图片和标注数据
支持WPS格式和标准Excel格式
"""
import os
import re
import shutil
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass

from openpyxl import load_workbook

from ..utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class SheetData:
    sheet_name: str
    type_key: str
    drawing_name: str
    image_filename: str
    image_path: str
    gt_json_str: str
    row_idx: int


class XLSXExtractor:
    NS = {
        'xdr': 'http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing',
        'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
        'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
        'etc': 'http://www.wps.cn/officeDocument/2017/etCustomData'
    }
    
    DEFAULT_TYPE_MAPPING = {
        "产品-横剖图": "产品-横剖图",
        "产品-横剖图（新）": "产品-横剖图",
        "产品-竖剖图": "产品-竖剖图",
        "产品-竖剖图（新）": "产品-竖剖图",
        "产品-控制点 (三点位)": "产品-控制点",
        "产品-控制点 (三点位)（新）": "产品-控制点",
        "产品-工装图": "产品-工装图",
        "产品-工装图（新）": "产品-工装图",
        "产品-刻字信息": "产品-刻字信息",
        "产品-刻字信息（无JSON）": "产品-刻字信息",
        "产品-刻字信息（无JSON）（新）": "产品-刻字信息",
    }
    
    def __init__(
        self,
        xlsx_path: str,
        output_dir: str,
        image_dir: Optional[str] = None,
        type_mapping: Optional[Dict[str, str]] = None,
        sample_rate: int = 1
    ):
        self.xlsx_path = Path(xlsx_path)
        self.output_dir = Path(output_dir)
        self.image_dir = Path(image_dir) if image_dir else self.output_dir / "images"
        self.type_mapping = type_mapping or self.DEFAULT_TYPE_MAPPING
        self.sample_rate = sample_rate
        self.temp_dir = self.output_dir / "temp_xlsx_extract"
        
        self._image_id_to_file: Dict[str, str] = {}
        self._use_sheet_row_based = False
    
    def extract(self) -> List[SheetData]:
        logger.info(f"开始提取XLSX: {self.xlsx_path}")
        
        self._extract_images()
        data = self._parse_xlsx_data()
        
        if self.temp_dir.exists():
            shutil.rmtree(self.temp_dir)
        
        logger.info(f"提取完成: {len(data)} 条数据")
        return data
    
    def _extract_images(self) -> None:
        logger.info("正在解压xlsx文件...")
        
        if self.temp_dir.exists():
            shutil.rmtree(self.temp_dir)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        
        with zipfile.ZipFile(self.xlsx_path, 'r') as zip_ref:
            zip_ref.extractall(self.temp_dir)
        
        logger.info("正在解析图片映射关系...")
        
        self._parse_wps_format()
        
        if not self._image_id_to_file:
            self._parse_standard_format()
        
        self._copy_images()
        
        logger.info(f"找到 {len(self._image_id_to_file)} 个图片映射")
    
    def _parse_wps_format(self) -> None:
        cellimages_path = self.temp_dir / "xl/cellimages.xml"
        if not cellimages_path.exists():
            return
        
        logger.debug("检测到WPS格式(cellimages.xml)...")
        
        rid_to_image = self._parse_rels(self.temp_dir / "xl/_rels/cellimages.xml.rels")
        
        cell_tree = ET.parse(cellimages_path)
        cell_root = cell_tree.getroot()
        
        for cell_image in cell_root.findall('.//etc:cellImage', self.NS):
            pic = cell_image.find('.//xdr:pic', self.NS)
            if pic is None:
                continue
            
            image_id = None
            cnv_pr = pic.find('.//xdr:cNvPr', self.NS)
            if cnv_pr is not None:
                image_id = cnv_pr.get('name')
            
            blip = pic.find('.//a:blip', self.NS)
            if blip is not None:
                rid = blip.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed')
                if rid and image_id:
                    image_file = rid_to_image.get(rid)
                    if image_file:
                        self._image_id_to_file[image_id] = image_file
    
    def _parse_standard_format(self) -> None:
        drawings_dir = self.temp_dir / "xl/drawings"
        if not drawings_dir.exists():
            return
        
        logger.debug("检测到标准Excel格式(drawings)...")
        
        sheet_name_to_idx = self._get_sheet_indices()
        
        for sheet_name, sheet_idx in sheet_name_to_idx.items():
            sheet_file = f"sheet{sheet_idx}.xml"
            sheet_rels_path = self.temp_dir / "xl/worksheets/_rels" / f"{sheet_file}.rels"
            
            if not sheet_rels_path.exists():
                continue
            
            drawing_file = self._get_drawing_file(sheet_rels_path)
            if not drawing_file:
                continue
            
            drawing_path = self.temp_dir / "xl/drawings" / drawing_file
            drawing_rels_path = self.temp_dir / "xl/drawings/_rels" / f"{drawing_file}.rels"
            
            rid_to_image = {}
            if drawing_rels_path.exists():
                rid_to_image = self._parse_rels(drawing_rels_path)
            
            if drawing_path.exists():
                self._parse_drawing(drawing_path, rid_to_image, sheet_name)
        
        self._use_sheet_row_based = True
    
    def _parse_rels(self, rels_path: Path) -> Dict[str, str]:
        rid_to_target = {}
        if not rels_path.exists():
            return rid_to_target
        
        rels_tree = ET.parse(rels_path)
        rels_root = rels_tree.getroot()
        
        for rel in rels_root.findall('.//{http://schemas.openxmlformats.org/package/2006/relationships}Relationship'):
            rid = rel.get('Id')
            target = rel.get('Target')
            if target and rid:
                target = target.replace('/xl/media/', '').replace('media/', '')
                rid_to_target[rid] = target
        
        return rid_to_target
    
    def _get_sheet_indices(self) -> Dict[str, int]:
        sheet_name_to_idx = {}
        workbook_path = self.temp_dir / "xl/workbook.xml"
        
        if not workbook_path.exists():
            return sheet_name_to_idx
        
        wb_tree = ET.parse(workbook_path)
        wb_root = wb_tree.getroot()
        ns_wb = {'main': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
        
        for idx, sheet in enumerate(wb_root.findall('.//main:sheet', ns_wb), start=1):
            name = sheet.get('name')
            if name:
                sheet_name_to_idx[name] = idx
        
        return sheet_name_to_idx
    
    def _get_drawing_file(self, sheet_rels_path: Path) -> Optional[str]:
        rels_tree = ET.parse(sheet_rels_path)
        rels_root = rels_tree.getroot()
        
        for rel in rels_root.findall('.//{http://schemas.openxmlformats.org/package/2006/relationships}Relationship'):
            rel_type = rel.get('Type')
            if 'drawing' in rel_type:
                target = rel.get('Target')
                if target:
                    return target.replace('/xl/drawings/', '').replace('drawings/', '')
        return None
    
    def _parse_drawing(self, drawing_path: Path, rid_to_image: Dict[str, str], sheet_name: str) -> None:
        drawing_tree = ET.parse(drawing_path)
        drawing_root = drawing_tree.getroot()
        
        for anchor in drawing_root.findall('.//xdr:oneCellAnchor', self.NS):
            from_elem = anchor.find('xdr:from', self.NS)
            row = 0
            if from_elem is not None:
                row_elem = from_elem.find('xdr:row', self.NS)
                if row_elem is not None and row_elem.text:
                    row = int(row_elem.text)
            
            pic = anchor.find('xdr:pic', self.NS)
            if pic is None:
                continue
            
            blip = pic.find('.//a:blip', self.NS)
            if blip is None:
                continue
            
            rid = blip.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed')
            if not rid:
                continue
            
            image_file = rid_to_image.get(rid)
            if image_file:
                key = f"{sheet_name}_row_{row + 1}"
                self._image_id_to_file[key] = image_file
    
    def _copy_images(self) -> None:
        self.image_dir.mkdir(parents=True, exist_ok=True)
        
        media_dir = self.temp_dir / "xl/media"
        
        for image_id, image_file in self._image_id_to_file.items():
            src_path = media_dir / image_file
            if src_path.exists():
                ext = Path(image_file).suffix
                dst_filename = f"{image_id}{ext}"
                dst_path = self.image_dir / dst_filename
                shutil.copy2(src_path, dst_path)
                self._image_id_to_file[image_id] = dst_filename
        
        logger.info(f"图片已提取到: {self.image_dir}")
    
    def _parse_xlsx_data(self) -> List[SheetData]:
        logger.info("正在解析xlsx数据...")
        
        wb = load_workbook(self.xlsx_path)
        all_data = []
        global_row_counter = 0
        
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            
            type_key = self.type_mapping.get(sheet_name)
            if not type_key:
                logger.debug(f"跳过未知的sheet: {sheet_name}")
                continue
            
            logger.info(f"处理sheet: {sheet_name} -> {type_key}")
            
            for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
                if not row or not row[0]:
                    continue
                
                global_row_counter += 1
                if global_row_counter % self.sample_rate != 1:
                    continue
                
                drawing_name = row[0]
                image_formula = row[1] if len(row) > 1 else None
                json_str = row[2] if len(row) > 2 else None
                
                if not json_str:
                    continue
                
                image_filename = self._find_image(sheet_name, row_idx, image_formula)
                if not image_filename:
                    continue
                
                image_path = str(self.image_dir / image_filename)
                
                if not Path(image_path).exists():
                    logger.warning(f"图片不存在: {image_filename}")
                    continue
                
                all_data.append(SheetData(
                    sheet_name=sheet_name,
                    type_key=type_key,
                    drawing_name=drawing_name,
                    image_filename=image_filename,
                    image_path=image_path,
                    gt_json_str=json_str,
                    row_idx=row_idx
                ))
        
        wb.close()
        return all_data
    
    def _find_image(self, sheet_name: str, row_idx: int, image_formula: Optional[str]) -> Optional[str]:
        if self._use_sheet_row_based:
            key = f"{sheet_name}_row_{row_idx}"
            return self._image_id_to_file.get(key)
        else:
            if image_formula:
                match = re.search(r'DISPIMG\("([^"]+)"', str(image_formula))
                if match:
                    image_id = match.group(1)
                    return self._image_id_to_file.get(image_id)
        return None
