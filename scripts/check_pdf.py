"""Structural output checks. A successful result is not a visual review."""
import argparse,hashlib,json,re
from pathlib import Path
import fitz
from PIL import Image, ImageDraw
from io import BytesIO
from library import fingerprint
from runtime import config,resource
from online_library import prepare_pdf_assets
from pdf_footer import address_boxes, address_strip

def pixels(data):
    im=Image.open(data).convert('RGB');return im.size,hashlib.sha256(im.tobytes()).hexdigest()

def verify_combined_prefix(doc, manifest, issues):
    source = manifest.get('combined_source', {})
    if not source.get('file') or not source.get('sha256'):
        issues.append('Missing combined source in manifest')
        return 0
    path = resource(source['file'])
    if not path.is_file() or fingerprint(path) != source['sha256']:
        issues.append('The combined source PDF is missing or has a different SHA-256')
        return 0
    with fitz.open(path) as original:
        if original.is_encrypted and not original.authenticate(''):
            issues.append('The original combined PDF cannot be read')
            return 0
        count = len(original)
        if count != manifest.get('native_pages') or not 0 < count < len(doc):
            issues.append('Output must have every combined source page followed by an appendix')
            return 0
        added = set(manifest.get('address_added_pages', []))
        for index, page in enumerate(original):
            kept = doc[index]
            if (kept.mediabox != page.mediabox or kept.cropbox != page.cropbox
                    or kept.rotation != page.rotation):
                issues.append('Original page geometry changed: '+str(index+1))
            elif index+1 not in added:
                if kept.read_contents() != page.read_contents():
                    issues.append('Original page was altered: '+str(index+1))
            else:
                strip = address_strip(page)
                clips = (fitz.Rect(0, 0, page.rect.width, strip.y0),
                         fitz.Rect(0, strip.y1, page.rect.width, page.rect.height))
                if (address_boxes(page, manifest['headquarters_address'])
                        or any(kept.get_pixmap(clip=clip).samples != page.get_pixmap(clip=clip).samples
                               for clip in clips)):
                    issues.append('Original page changed beyond adding the address: '+str(index+1))
    return count

def check(path):
    cfg=config();doc=fitz.open(path);issues=[]
    manifest_path=Path(path).with_suffix('.manifest.json');manifest=json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() else {};native_sources=manifest.get('native_sources',[])
    combined = manifest.get('delivery_role') == 'combined_paper'
    original_count = verify_combined_prefix(doc, manifest, issues) if combined else 0
    texts = [doc[i].get_text() for i in range(original_count, len(doc))]
    cta_pages=[i+1 for i,t in enumerate(texts, start=original_count) if '进群领取：考研真题解析课' in t]
    question_part=manifest.get('delivery_role')=='questions_only'
    if cta_pages!=([] if question_part else [len(doc)]):issues.append('CTA must be absent from split question PDFs and appear once on other PDFs')
    assets = ['header_template', 'watermark']
    if not question_part:
        assets.append('qr')
    cfg = prepare_pdf_assets(cfg, assets)
    target = None if question_part else pixels(str(resource(cfg['qr'])))
    watermark_target = pixels(str(resource(cfg['watermark'])))
    header_target=pixels(str(resource(cfg['header_template'])));qr_pages=[]
    native_count = manifest.get('native_pages', len(native_sources))
    address = manifest.get('headquarters_address')
    if address:
        for page in doc:
            boxes = address_boxes(page, address)
            if not boxes or (page.number >= native_count and len(boxes) != 1):
                issues.append('Expected a headquarters address in the footer on page '+str(page.number+1))
    for i in range(original_count, len(doc)):
        page=doc[i]
        template_found=False
        watermark_count = 0
        preserved_scan=i<len(native_sources) and native_sources[i].get('header_mode')=='preserve'
        for xref in set(row[0] for row in page.get_images(full=True)):
            image_pixels=pixels(BytesIO(doc.extract_image(xref)['image']))
            if image_pixels==header_target:
                wanted=fitz.Rect(0,0,page.rect.width,cfg['header_height_pt']*page.rect.width/595.276)
                template_found=template_found or any(max(abs(a-b) for a,b in zip(rect,wanted))<1 for rect in page.get_image_rects(xref))
            if image_pixels==target:
                rects = page.get_image_rects(xref)
                qr_pages.extend([i+1]*len(rects))
                if address and any(rect.intersects(box) for rect in rects for box in address_boxes(page, address)):
                    issues.append('QR overlaps the headquarters address on page '+str(i+1))
            if image_pixels==watermark_target:
                watermark_count += len(page.get_image_rects(xref))
        if manifest_path.exists() and i >= native_count and watermark_count != 1:
            issues.append('Expected one complete watermark on newly typeset page '+str(i+1))
        if not template_found and not preserved_scan:issues.append('Original-header template missing or misplaced on page '+str(i+1))
        if not preserved_scan:
            for drawing in page.get_drawings():
                for item in drawing.get('items',[]):
                    if item[0]=='l' and abs(item[1].y-item[2].y)<1 and 0<item[1].y<85 and abs(item[1].x-item[2].x)>page.rect.width/2:issues.append('Unexpected header divider line on page '+str(i+1))
        footer=page.get_text(clip=fitz.Rect(0,page.rect.height-32,page.rect.width,page.rect.height)).strip()
        if footer!=str(i+1):issues.append('Missing or nonsequential footer at page '+str(i+1))
        if not page.get_images():issues.append('No brand image resources on page '+str(i+1))
    if qr_pages!=([] if question_part else [len(doc)]):issues.append('QR must be absent from split question PDFs and appear once on other PDFs')
    caption = cfg.get('qr_caption', '')
    if not question_part and cfg.get('qr_is_placeholder', True) and caption and caption not in texts[-1]:
        issues.append('Configured QR caption is missing')
    full = '\n'.join(texts)
    plan_days = []
    if combined:
        plan_days = [int(day) for day in re.findall(r'^\s*第([0-9]+)天\s*·', full, re.MULTILINE)]
        if plan_days != list(range(1, 8)):
            issues.append('Whole-paper learning PDF must show plan days 1 through 7 in order')
    if manifest_path.exists():
        if manifest.get('sha256')!=hashlib.sha256(Path(path).read_bytes()).hexdigest():issues.append('PDF does not match its manifest hash')
        for title in manifest.get('module_titles',[]):
            if title not in full:issues.append('Missing module: '+title)
    result={'file':str(Path(path).resolve()),'pages':len(doc),'cta_pages':cta_pages,'qr_pages':qr_pages,'issues':issues,'structural_checks_passed':not issues,'visual_review_completed':False,'header_visual_review_required':True,'header_note':'Visually inspect every rendered page for slogan, no year or subject in header, duplicates and no obscured body.','footer_visual_review_required':True,'footer_note':'Text extraction cannot detect original page numbers in scanned images; inspect every rendered page visually.'}
    if combined:
        result['preserved_source_pages'] = original_count
        result['plan_days'] = plan_days
        result['header_note'] = 'Visually inspect new appendix pages for the prescribed header and clear body.'
        result['footer_note'] = 'Inspect new appendix page numbers and the last-page QR. The original page layout keeps its existing numbering.'
    doc.close()
    return result


def review_sheets(path, first_page, directory):
    """Group the pages that need visual inspection into readable sheets."""
    directory = Path(directory).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    width, height = 535, 760
    with fitz.open(path) as doc:
        for start in range(first_page - 1, len(doc), 4):
            stop = min(start + 4, len(doc))
            rows = (stop - start + 1) // 2
            sheet = Image.new('RGB', (2 * (width + 16), rows * (height + 34)), '#e7ebe9')
            draw = ImageDraw.Draw(sheet)
            for offset, page_number in enumerate(range(start, stop)):
                page = doc[page_number]
                scale = min(width / page.rect.width, height / page.rect.height)
                raster = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                x = 8 + offset % 2 * (width + 16)
                y = 20 + offset // 2 * (height + 34)
                draw.text((x, y - 15), str(page_number + 1), fill='#263a31')
                sheet.paste(Image.frombytes('RGB', (raster.width, raster.height), raster.samples), (x, y))
            target = directory / f'review-{start + 1:03d}-{stop:03d}.png'
            sheet.save(target)
            paths.append(str(target))
    return paths


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('pdf');a=p.parse_args();r=check(a.pdf);print(json.dumps(r,ensure_ascii=False,indent=2));raise SystemExit(0 if r['structural_checks_passed'] else 1)
