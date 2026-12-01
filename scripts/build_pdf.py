"""Build a branded learning PDF from verified structured content; never manufactures exam content."""
import argparse,html,json,hashlib,re,uuid
from pathlib import Path
from io import BytesIO
import fitz
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.colors import HexColor,white
from reportlab.platypus import SimpleDocTemplate,Paragraph,Table,TableStyle,Spacer,PageBreak,Flowable,KeepTogether,Image
from runtime import ROOT,resource,config,write_json
from analysis_depth import validate as validate_depth, module_blocks
from library import fingerprint
from online_library import prepare_pdf_assets
from paper_analysis import from_spec as reusable_analysis, load as load_paper_analysis, store as store_paper_analysis
from pdf_footer import ADDRESS_BASELINE, ADDRESS_BOTTOM, ADDRESS_TOP, address_boxes, address_strip, is_blank, normalize_address
from source_clip import CLIP_DENSITY, SourceClips, reading_slices
MODULES=[('repetition','命题重复性分析'),('textbook','教材关联性分析'),('hotspots','时政热点侧重板块分析'),('chapters','各板块重点章节分析'),('memory','常识记忆类占比分析'),('application','灵活案例类占比分析'),('traps','常见陷阱类表述分析'),('weekly_plan','近一周学习计划安排')]
REQUIRED={k for k,t in MODULES if k!='hotspots'}
W,H=595.276,841.89
G=HexColor('#16863d');INK=HexColor('#183528');GRAY=HexColor('#617267');LINE=HexColor('#c7ddcc')

SUBSCRIPT_CHARS = '₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ'
SUPERSCRIPT_CHARS = '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁱⁿᵀᵗ'
SUBSCRIPT_TO_TEXT = str.maketrans(SUBSCRIPT_CHARS, '0123456789+−=()aehijklmnoprstuvx')
SUPERSCRIPT_TO_TEXT = str.maketrans(SUPERSCRIPT_CHARS, '0123456789+−=()inTt')
INLINE_SCRIPTS = re.compile(
    rf'(?P<sub>[{SUBSCRIPT_CHARS}]+)|(?P<super>[{SUPERSCRIPT_CHARS}]+)'
    r'|(?<=[A-Za-z0-9\u0370-\u03ff)\]}])(?P<marker>[_^])'
    r'\{(?P<term>[A-Za-z0-9\u0370-\u03ff+−=(),. \-]+)\}'
)


def paragraph_markup(value, escape=html.escape):
    """Typeset simple subscripts and exponents using ordinary font glyphs."""
    value = str(value)
    output = []
    start = 0
    for match in INLINE_SCRIPTS.finditer(value):
        output.append(escape(value[start:match.start()]))
        if match['sub']:
            tag, literal = 'sub', match['sub'].translate(SUBSCRIPT_TO_TEXT)
        elif match['super']:
            tag, literal = 'super', match['super'].translate(SUPERSCRIPT_TO_TEXT)
        else:
            tag = 'sub' if match['marker'] == '_' else 'super'
            literal = match['term']
        output.append(f'<{tag}>{escape(literal)}</{tag}>')
        start = match.end()
    output.append(escape(value[start:]))
    return ''.join(output).replace('\n','<br/>')


def register_text_fonts(font_path):
    if font_path.is_file():
        pdfmetrics.registerFont(TTFont('CN', str(font_path)))
        return html.escape

    # Both font sources are already supplied by the PDF dependencies.
    from matplotlib import get_data_path

    chinese = TTFont('CN', BytesIO(fitz.Font('cjk').buffer))
    symbols = TTFont('MathSymbols', str(Path(get_data_path()) / 'fonts/ttf/DejaVuSans.ttf'))
    pdfmetrics.registerFont(chinese)
    pdfmetrics.registerFont(symbols)

    def escape(value):
        output = []
        for char in value:
            escaped = html.escape(char)
            if ord(char) in chinese.face.charToGlyph or char in '\n\r\t':
                output.append(escaped)
            elif ord(char) in symbols.face.charToGlyph:
                output.append(f'<font name="MathSymbols">{escaped}</font>')
            else:
                raise ValueError(f'运行环境字体缺少字符 {char!r}（U+{ord(char):04X}），请用 equation 排数学符号或配置支持该字符的字体')
        return ''.join(output)

    return escape


class Equation(Flowable):
    def __init__(self,tex):
        import matplotlib;matplotlib.use('Agg')
        from matplotlib.mathtext import math_to_image
        from matplotlib.font_manager import FontProperties
        from svglib.svglib import svg2rlg
        stream=BytesIO();math_to_image('$'+tex+'$',stream,prop=FontProperties(size=13),format='svg',color='#183528');stream.seek(0);self.d=svg2rlg(stream)
        if self.d.width>1000:raise ValueError('Split a long formula into multiple equation blocks')
        scale=min(1,490/self.d.width);self.d.scale(scale,scale);self.d.width*=scale;self.d.height*=scale;self.width=self.d.width;self.height=self.d.height+16
    def draw(self):
        from reportlab.graphics import renderPDF
        renderPDF.draw(self.d,self.canv,0,7)

def watermark(c,cfg,w=W,h=H):
    c.saveState();c.setBlendMode('Multiply');c.setFillAlpha(cfg.get('watermark_opacity',.72));c.drawImage(str(resource(cfg['watermark'])),125*w/W,245*h/H,width=345*w/W,height=360*h/H,mask='auto');c.restoreState()

def draw_headquarters_address(c, cfg, width, baseline=ADDRESS_BASELINE):
    address = cfg['headquarters_address']
    size = min(8, (width - 32) / pdfmetrics.stringWidth(address, 'CN', 1))
    c.setFont('CN', size)
    c.setFillColor(GRAY)
    c.drawCentredString(width / 2, baseline, address)


def add_combined_address(page, cfg):
    if address_boxes(page, cfg['headquarters_address']):
        return False
    footer = fitz.Rect(0, page.rect.height * .85, page.rect.width, page.rect.height - ADDRESS_BOTTOM)
    if page.rotation or not is_blank(page, footer):
        raise ValueError(f'无法确认原卷第 {page.number + 1} 页的总部地址或页脚留白')
    strip = address_strip(page)
    buffer = BytesIO()
    overlay = canvas.Canvas(buffer, pagesize=(strip.width, ADDRESS_TOP - ADDRESS_BOTTOM))
    draw_headquarters_address(overlay, cfg, strip.width, ADDRESS_BASELINE - ADDRESS_BOTTOM)
    overlay.save()
    with fitz.open(stream=buffer.getvalue(), filetype='pdf') as address_pdf:
        page.show_pdf_page(strip, address_pdf, 0)
    return True


def furniture(c,cfg,label,number,w=W,h=H,add_watermark=True,mask_top=0,mask_bottom=0,add_header=True,header_rule=False,*,add_address=True):
    c.saveState();c.setFillColor(white)
    if mask_top:c.rect(0,h-mask_top,w,mask_top,fill=1,stroke=0)
    if mask_bottom:c.rect(0,0,w,mask_bottom,fill=1,stroke=0)
    if add_header:
        header_height=cfg['header_height_pt']*w/W
        c.drawImage(str(resource(cfg['header_template'])),0,h-header_height,width=w,height=header_height)
    if add_address:draw_headquarters_address(c,cfg,w)
    c.setFont('CN',8);c.setFillColor(GRAY);c.drawCentredString(w/2,22,str(number))
    if add_watermark:watermark(c,cfg,w,h)
    c.restoreState()

def cta(c,cfg,w=W):
    c.setStrokeColor(LINE);c.line(48,115,w-48,115);c.setFillColor(G);c.setFont('CN',17);c.drawString(48,65,'进群领取：考研真题解析课');c.drawImage(str(resource(cfg['qr'])),w-121,29,width=72,height=72,mask='auto')
    caption = cfg.get('qr_caption', '')
    if cfg.get('qr_is_placeholder', True) and caption:
        c.setFont('CN', 8);c.setFillColor(GRAY);c.drawString(48, 51, caption)

def validate_full_paper_pages(spec, actual=None):
    """Compare inserted pages with the separately reviewed source-page inventory."""
    if spec.get('kind')!='full_paper' and not (spec.get('kind')=='questions_only' and spec.get('analysis_scope')=='full_paper'):return None
    inventory=spec.get('full_paper_inventory')
    if not isinstance(inventory,dict) or inventory.get('reviewed') is not True:
        raise ValueError('A complete paper requires a separately reviewed source-page inventory')
    entries=inventory.get('question_pages',[])
    if not isinstance(entries,list) or not entries:raise ValueError('The reviewed question-page inventory is empty')
    expected=[]
    for item in entries:
        source=resource(item['file']);pages=item.get('pages',[])
        if not pages:raise ValueError('Inventory source pages are empty')
        doc=fitz.open(source)
        try:
            if doc.is_encrypted and not doc.authenticate(''):raise ValueError('Unreadable inventory source PDF')
            for page in pages:
                if not isinstance(page,int) or isinstance(page,bool) or page<1 or page>len(doc):raise ValueError('Inventory page outside source PDF')
                expected.append((str(source),page))
        finally:doc.close()
    if len(expected)!=len(set(expected)):raise ValueError('Duplicate pages in the reviewed inventory')
    documents=inventory.get('original_documents')
    if not isinstance(documents,list) or not documents:
        raise ValueError('Complete paper needs source document inventory including cover and instructions')
    complete=[];seen_docs=set()
    for item in documents:
        source=resource(item['file']);kind=item.get('source_type')
        if str(source) in seen_docs:raise ValueError('Source document listed more than once')
        seen_docs.add(str(source))
        if kind not in ['questions_only','combined']:raise ValueError('Source type must be questions_only or combined')
        doc=fitz.open(source)
        try:
            if doc.is_encrypted and not doc.authenticate(''):raise ValueError('Unreadable original PDF')
            count=len(doc)
        finally:doc.close()
        excluded=item.get('excluded_answer_only_pages',[])
        if not isinstance(excluded,list) or len(excluded)!=len(set(excluded)):raise ValueError('Excluded pages must be a unique page list')
        if kind=='questions_only' and excluded:raise ValueError('A question-only source must include every page including cover')
        if excluded and (kind!='combined' or item.get('answer_only_pages_reviewed') is not True or not str(item.get('exclusion_reason','')).strip()):
            raise ValueError('Only separately reviewed answer-only pages from a combined source may be excluded')
        if any(not isinstance(n,int) or isinstance(n,bool) or n<1 or n>count for n in excluded):raise ValueError('Excluded answer page out of range')
        if 1 in excluded:raise ValueError('Keep the original first page and cover in a complete paper')
        complete.extend((str(source),n) for n in range(1,count+1) if n not in excluded)
    if expected!=complete:raise ValueError('Complete original paper must retain every original page including cover and instructions in order; only reviewed answer-only pages may be excluded')
    if actual is None:
        actual=[(str(resource(item['file'])),page) for item in spec.get('native_question_pages',[]) for page in item.get('pages',[])]
    if actual!=expected:raise ValueError('Original question pages are missing, repeated or out of order compared with the reviewed inventory')
    return expected

def validate_header_observations(item):
    pages=item.get('pages',[]);rows=item.get('header_observations',[])
    if item.get('header_reviewed') is not True or 'mask_top_pt' not in item:
        raise ValueError('Visually inspect each source header and specify header_reviewed and a safe mask_top_pt')
    mask=item['mask_top_pt'];mode=item.get('header_mode','rebuild')
    if mode not in ['preserve','rebuild']:raise ValueError('header_mode must be preserve or rebuild')
    if mode=='preserve' and mask!=0:raise ValueError('Preserved original header cannot be masked')
    if not isinstance(mask,(int,float)) or isinstance(mask,bool) or mask<0:
        raise ValueError('mask_top_pt must be a nonnegative number')
    if not isinstance(rows,list) or [row.get('page') for row in rows]!=pages:
        raise ValueError('Header observations must cover source pages in order')
    for row in rows:
        old=row.get('old_header_present')
        if old is not True and old is not False:raise ValueError('Record whether an old header is present on every page')
        if row.get('body_clearance_checked') is not True:raise ValueError('Check header clearance on every page')
        if old and not str(row.get('old_header_location','')).strip():raise ValueError('Record the original header location')
        if mode=='preserve' and (not old or row.get('original_header_matches') is not True):raise ValueError('Original header can be preserved only when its logo and slogan were visually verified')
        if mode=='rebuild' and old and not mask:raise ValueError('Rebuilding an existing header requires a nonzero safe mask')
    return rows

def validate_footer_observations(item):
    pages=item.get('pages',[]);observations=item.get('footer_observations',[])
    if not isinstance(observations,list) or len(observations)!=len(pages):
        raise ValueError('Record a footer observation for each original page')
    if [row.get('page') for row in observations]!=pages:
        raise ValueError('Footer observations must match source pages in order')
    for row in observations:
        present=row.get('old_page_number_present')
        if present is not True and present is not False:raise ValueError('Record whether an old page number is present on every page')
        if row.get('body_clearance_checked') is not True:raise ValueError('Check body clearance on every page before masking')
        if present and (not str(row.get('old_page_number_location','')).strip() or not item.get('mask_bottom_pt',0)):
            raise ValueError('Record the old page number location and a nonzero safe mask')
    return observations

def validate_spec(s):
    if not s.get('title') or not s.get('label'):raise ValueError('title and real year/subject label are required')
    if s.get('kind','practice') in ['practice','full_paper','combined_paper','wrongbook','answers_only','plan']:
        coverage=s.get('coverage')
        if not isinstance(coverage,dict) or any(not isinstance(coverage.get(k),str) or not coverage[k].strip() for k in ['reviewed_scope','unreviewed_scope','gaps','count_basis']):raise ValueError('Exam PDF requires factual coverage: reviewed_scope, unreviewed_scope, gaps and count_basis')
    question_part=s.get('kind')=='questions_only'
    if s.get('kind') in ['questions_only','answers_only'] and s.get('split_answers_requested') is not True:raise ValueError('Separate question/answer PDFs require an explicit user request to split answers')
    if question_part:
        if s.get('modules') or s.get('answers') or s.get('explanations') or s.get('include_answers') is not False:raise ValueError('Split question PDF must contain only questions: no answers, explanations, analysis modules or QR')
    else:
        mods=s.get('modules',[]);ids=[m.get('id') for m in mods]
        if len(ids)!=len(set(ids)) or set(ids)-{k for k,t in MODULES} or not REQUIRED.issubset(ids):raise ValueError('Provide the seven unique required modules; hotspots is optional')
        if any(not m.get('blocks') for m in mods if m['id']!='weekly_plan'):raise ValueError('Analysis modules need substantive content')
        hot=next((m for m in mods if m['id']=='hotspots'),None)
        label=s.get('label','')
        if '政治' in label and hot is None:raise ValueError('Politics learning PDFs must include a grounded hotspots section')
        if any(x in label for x in ('数学','数一','数二','数三')) and hot is not None:raise ValueError('Mathematics learning PDFs must not include a hotspots section')
        if hot and not hot.get('relevance'):raise ValueError('Hotspots requires an actual relevance explanation; omit irrelevant zero-count padding')
    if s.get('kind') == 'combined_paper':
        source = s.get('combined_source')
        if not isinstance(source, dict) or source.get('kind') != 'combined' or not all(source.get(key) for key in ('file', 'sha256')):
            raise ValueError('combined_source must be the combined PDF record returned by fetch')
        if s.get('include_answers', True) is not True or any(s.get(key) for key in ('questions', 'answers', 'explanations', 'native_question_pages', 'full_paper_inventory')):
            raise ValueError('A combined paper keeps the complete source and adds only analysis and plan modules')
        validate_depth(s)
        return True
    if s.get('kind')=='answers_only' and (s.get('questions') or s.get('native_question_pages') or s.get('include_answers',True) is not True):raise ValueError('answers_only must show answers, without attached question pages')
    if s.get('kind','practice') not in ['syllabus','answers_only'] and not (s.get('native_question_pages') or s.get('questions')):raise ValueError('Exam material requires complete questions or original pages')
    if (s.get('kind')=='full_paper' or (question_part and s.get('analysis_scope')=='full_paper')) and not s.get('native_question_pages'):raise ValueError('A full paper must preserve native original question pages')
    if s.get('kind')=='wrongbook':
        from state import load
        state=load(s['state_session']);ids=s.get('question_ids',[])
        if not ids or any(i not in state['questions'] or state['questions'][i]['verdict']!='incorrect' for i in ids):raise ValueError('Wrongbooks may contain only confirmed current errors in the specified session')
    original_explanations = (
        s.get('kind') == 'practice' and s.get('answers_include_source_explanations') is True
        and any(block.get('type') == 'source_clip' for block in s.get('answers', []))
    )
    if s.get('include_answers',True) and (not s.get('answers') or not (s.get('explanations') or original_explanations)):raise ValueError('A learning pack with answers needs reference answers and explanations')
    sources=s.get('sources',[])
    if s.get('kind','practice') not in ['syllabus'] and not sources:raise ValueError('Exam material needs real source files and PDF pages')
    for src in sources:
        if 'sha256' in src and fingerprint(resource(src['file'])) != src['sha256']:
            raise ValueError('原卷指纹已变化，请只重新核对受影响卷的题面与解析位置')
        doc=fitz.open(resource(src['file']))
        if doc.is_encrypted and not doc.authenticate(''):raise ValueError('Unreadable source PDF')
        if not src.get('pages') or any(n<1 or n>len(doc) for n in src['pages']):raise ValueError('Source PDF page out of range')
        doc.close()
    validate_full_paper_pages(s)
    if not question_part:validate_depth(s)
    return True

def build(spec,output):
    output=Path(output).expanduser().resolve()
    if output.suffix.lower()!='.pdf':raise ValueError('Student learning materials must be a PDF, not an XLSX/CSV/Word file or a renamed non-PDF')
    question_part=spec.get('kind')=='questions_only'
    validate_spec(spec)
    combined = spec['combined_source'] if spec.get('kind') == 'combined_paper' else None
    compact = bool(combined) or spec.get('kind', 'practice') in {'practice', 'wrongbook', 'plan', 'answers_only'}
    identity = (spec['title'] + ' ' + spec['label']).casefold()
    reading_pack = ('英语' in identity or 'english' in identity) and ('阅读' in identity or 'reading' in identity)
    source_refs = spec.get('sources', []) + spec.get('native_question_pages', [])
    if combined:
        source_refs = source_refs + [combined]
    if any(output == resource(src['file']) for src in source_refs):
        raise ValueError('Output must not overwrite a source file')
    asset_keys = ['font', 'header_template', 'watermark']
    if not question_part:
        asset_keys.append('qr')
    cfg = prepare_pdf_assets(config(), asset_keys, allow_runtime_font=True)
    escape = register_text_fonts(resource(cfg['font']))
    body=ParagraphStyle('body',fontName='CN',fontSize=10.5,leading=17,wordWrap='CJK',textColor=INK,spaceAfter=8)
    small=ParagraphStyle('small',parent=body,fontSize=8.5,leading=14,textColor=GRAY)
    heading=ParagraphStyle('heading',parent=body,fontSize=11.5,leading=18,textColor=G,spaceBefore=5,spaceAfter=5,keepWithNext=True)
    title=ParagraphStyle('title',parent=heading,fontSize=18,leading=28,spaceAfter=17)
    cell=ParagraphStyle('cell',parent=body,fontSize=9.2,leading=15,spaceAfter=0)
    def text(t,style=body):return Paragraph(paragraph_markup(t, escape),style)
    def blocks(items, clips, first_clip_max_height=None):
        result=[]
        for it in items:
            typ=it.get('type','p')
            if typ in ['p','h']:result.append(text(it['text'],heading if typ=='h' else body))
            elif typ=='group':result.append(KeepTogether(blocks(it.get('blocks',[]), clips)))
            elif typ == 'finding':
                evidence = it['evidence']
                if combined:
                    pages = '、'.join(str(page) for page in it['source_pages'])
                    evidence = f'{evidence}（原卷 PDF 第 {pages} 页）'
                result.extend([text(it['conclusion'], heading), text(evidence), text(it['reasoning'])])
            elif typ=='equation':result.append(Equation(it['latex']))
            elif typ=='pagebreak':result.append(PageBreak())
            elif typ == 'source_clip':
                reading_layout = reading_pack or it.get('layout') == 'reading'
                for index, (pixmap, protected_rows) in enumerate(clips.render(it, reading=reading_layout)):
                    width = pixmap.width / CLIP_DENSITY
                    width_scale = min(1, (W - 108) / width)
                    max_height = H - 266
                    if index == 0:
                        # Reserve space for headings that ReportLab keeps with this excerpt.
                        for previous in reversed(result):
                            if not previous.getKeepWithNext():
                                break
                            _, heading_height = previous.wrap(W - 108, H)
                            max_height -= heading_height + previous.getSpaceBefore() + previous.getSpaceAfter()
                        if first_clip_max_height is not None:
                            max_height = min(max_height, first_clip_max_height)
                        first_clip_max_height = None
                    parts = (reading_slices(pixmap, width_scale, protected_rows) if reading_layout
                             else ((pixmap.height, BytesIO(pixmap.tobytes('png'))),))
                    for pixel_height, buffer in parts:
                        height = pixel_height / CLIP_DENSITY
                        scale = min(width_scale, max_height / height)
                        image = Image(buffer, width * scale, height * scale)
                        image.hAlign = 'CENTER'
                        result.append(image)
                        max_height = H - 266
            elif typ == 'image':
                raise ValueError('Use source_clip with verified PDF pages for excerpts, not pre-cropped screenshots')
            elif typ=='table':
                rows=it['rows'];widths=it.get('widths',[499/len(rows[0])]*len(rows[0]))
                if len(widths)!=len(rows[0]) or sum(widths)>500:raise ValueError('Table columns must fit content width')
                table=Table([[text(v,cell) for v in row] for row in rows],colWidths=widths,repeatRows=1)
                table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),HexColor('#e1f0e5')),('ROWBACKGROUNDS',(0,1),(-1,-1),[white,HexColor('#f4f8f5')]),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),7),('RIGHTPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7),('LINEBELOW',(0,0),(-1,-1),.4,LINE)]));result.extend([table,Spacer(1,12)])
            else:raise ValueError('Unknown block type: '+str(typ))
        return result
    if combined:
        combined_path = resource(combined['file'])
        source_bytes = combined_path.read_bytes()
        if hashlib.sha256(source_bytes).hexdigest() != combined['sha256']:
            raise ValueError('Combined source does not match the downloaded SHA-256')
        # Open the original document as the base, preserving the original page tree and content.
        native = fitz.open(stream=source_bytes, filetype='pdf')
        if (native.is_encrypted and not native.authenticate('')) or not len(native):
            native.close()
            raise ValueError('Unreadable or empty combined source PDF')
    else:
        native = fitz.open()
    native_records=[]
    for item in spec.get('native_question_pages',[]):
        if item.get('footer_reviewed') is not True or 'mask_bottom_pt' not in item:
            raise ValueError('Visually inspect every original page footer; set footer_reviewed=true and a safe mask_bottom_pt, using 0 only where no original page number exists')
        if not isinstance(item['mask_bottom_pt'], (int,float)) or isinstance(item['mask_bottom_pt'], bool) or item['mask_bottom_pt']<0:
            raise ValueError('mask_bottom_pt must be a nonnegative number verified against the source page')
        header_observations=validate_header_observations(item)
        observations=validate_footer_observations(item)
        source=resource(item['file']);doc=fitz.open(source)
        if doc.is_encrypted and not doc.authenticate(''):raise ValueError('Unreadable source')
        if item.get('watermark','preserve') not in ['preserve','add']:raise ValueError('watermark must be preserve or add')
        for n in item['pages']:
            if n<1 or n>len(doc):raise ValueError('Native page out of range')
            native.insert_pdf(doc,from_page=n-1,to_page=n-1,links=False)
            pg = native[-1]
            mask_bottom = item['mask_bottom_pt']
            mask_top_edge = pg.rect.height - mask_bottom
            addresses = address_boxes(pg, cfg['headquarters_address'])
            if any(box.y0 < mask_top_edge < box.y1 for box in addresses):
                raise ValueError(f'原卷第 {n} 页的页脚遮盖会裁断总部地址')
            needs_address = not any(box.y1 <= mask_top_edge for box in addresses)
            if needs_address:
                strip = address_strip(pg)
                uncovered = strip & fitz.Rect(0, 0, pg.rect.width, mask_top_edge)
                if not is_blank(pg, uncovered):
                    raise ValueError(f'原卷第 {n} 页的页脚没有安全的总部地址位置')
            mark_mode = item.get('watermark', 'preserve')
            header_mode = item.get('header_mode', 'rebuild')
            buffer = BytesIO()
            overlay = canvas.Canvas(buffer, pagesize=(pg.rect.width, pg.rect.height))
            furniture(overlay, cfg, spec['label'], len(native), pg.rect.width, pg.rect.height,
                      add_watermark=mark_mode == 'add', mask_top=item['mask_top_pt'],
                      mask_bottom=mask_bottom, add_header=header_mode != 'preserve',
                      add_address=needs_address)
            overlay.save()
            with fitz.open(stream=buffer.getvalue(), filetype='pdf') as decoration:
                pg.show_pdf_page(pg.rect, decoration, 0)
            native_records.append({
                'file': str(source), 'source_page': n, 'watermark': mark_mode,
                'header_mode': header_mode, 'header_reviewed': True,
                'mask_top_pt': item['mask_top_pt'], 'footer_reviewed': True,
                'mask_bottom_pt': mask_bottom,
                'header_observation': next(row for row in header_observations if row['page'] == n),
                'footer_observation': next(row for row in observations if row['page'] == n),
            })
    validate_full_paper_pages(spec,[(row['file'],row['source_page']) for row in native_records])
    if not combined and len(native)!=len(native_records):raise ValueError('Inserted original-page count does not match source records')
    output=Path(output).expanduser().resolve();output.parent.mkdir(parents=True,exist_ok=True);temp=output.with_name('.'+output.stem+'.'+uuid.uuid4().hex+'.body.tmp.pdf')
    def decorate(c,doc):furniture(c,cfg,spec['label'],len(native)+doc.page,add_watermark=False)
    class BrandedDoc(SimpleDocTemplate):
        def afterPage(self):watermark(self.canv,cfg)
    appendix=None
    try:
        native_count=len(native)
        address_added_pages = [page.number + 1 for page in native if add_combined_address(page, cfg)] if combined else []
        depth_report = (
            {'not_applicable': 'explicitly split question-only PDF'} if question_part
            else validate_depth(spec, source_page_count=native_count if combined else None)
        )
        story=[];sections=[]
        if not native_count:
            story=[text(spec['title'],title)]
        with SourceClips(spec.get('sources', [])) as clips:
            answer_title = '参考答案及原解析' if spec.get('answers_include_source_explanations') else '参考答案'
            for label,key in [('真题','questions'),(answer_title,'answers'),('本次讲解','explanations')]:
                if key=='questions' and native_count:continue
                if key in ['answers','explanations'] and not spec.get('include_answers',True):continue
                if not spec.get(key):continue
                if sections:
                    story.append(Spacer(1, 10) if compact and key == 'explanations' else PageBreak())
                first_clip_max_height = {'questions': 450, 'answers': 490, 'explanations': 490}[key]
                story.extend([text(label,title)]+blocks(spec[key], clips, first_clip_max_height));sections.append(label)
            byid={m['id']:m for m in spec.get('modules',[])};module_titles=[]
            for ident,name in MODULES:
                if ident not in byid:continue
                caption=f'{len(module_titles)+1:02d} {name}'
                if story:
                    story.append(Spacer(1, 10) if compact else PageBreak())
                intro = [text(caption, title)]
                if not module_titles:
                    intro.append(text('资料提供：研趣', small))
                module_titles.append(caption)
                content = module_blocks(byid[ident])
                if compact and ident == 'weekly_plan':
                    first_day, *content = content
                    story.append(KeepTogether(intro + blocks(first_day['blocks'], clips)))
                else:
                    story.extend(intro)
                story.extend(blocks(content, clips))
        if story:
            BrandedDoc(str(temp),pagesize=(W,H),leftMargin=48,rightMargin=48,topMargin=108,bottomMargin=145,title=spec['title'],author='研趣').build(story,onFirstPage=decorate,onLaterPages=decorate)
            appendix=fitz.open(temp);native.insert_pdf(appendix)
        if not len(native):raise ValueError('The PDF contains no pages')
        last=native[-1]
        if native_count and not combined and spec.get('include_answers',True):
            first=native[native_count];head=first.get_text(clip=fitz.Rect(40,90,first.rect.width-40,190))
            if '参考答案' not in head:raise ValueError('The page immediately following the original paper must start with reference answers, without inserted title, navigation or coverage pages')
        if not question_part:
            bottom_text = last.get_text(clip=fitz.Rect(0,last.rect.height-130,last.rect.width,last.rect.height-33))
            address = normalize_address(cfg['headquarters_address'])
            if any(line.strip() and normalize_address(line) != address for line in bottom_text.splitlines()):
                raise ValueError('Final CTA would overlap existing body text')
            b=BytesIO();c=canvas.Canvas(b,pagesize=(last.rect.width,last.rect.height));cta(c,cfg,last.rect.width);c.save();ov=fitz.open(stream=b.getvalue(),filetype='pdf');last.show_pdf_page(last.rect,ov,0)
        if combined:
            toc = native.get_toc(simple=False) or [[1, '原卷及参考答案', 1]]
        else:
            toc = [[1, '完整真题原页', 1]] if native_count else []
        for caption in sections+module_titles:
            for i in range(native_count,len(native)):
                blocks_text=[b[4].strip().replace(' ','').replace('\n','') for b in native[i].get_text('blocks')]
                if caption.replace(' ','') in blocks_text:toc.append([1,caption,i+1]);break
        native.set_toc(toc);native.set_metadata({'title':spec['title'],'author':'研趣','subject':spec['label']});native.save(output,garbage=4,deflate=True)
        manifest={'output':str(output),'pages':len(native),'native_pages':native_count,'native_sources':native_records,'full_paper_inventory':spec.get('full_paper_inventory'),'sources':spec.get('sources',[]),'module_titles':module_titles,'delivery_role':spec.get('kind','practice'),'qr_is_placeholder':cfg.get('qr_is_placeholder',True),'analysis_depth':depth_report,'visual_review_completed':False,'sha256':hashlib.sha256(output.read_bytes()).hexdigest()}
        manifest['headquarters_address'] = cfg['headquarters_address']
        if combined:
            manifest['combined_source'] = {'file': str(combined_path), 'sha256': combined['sha256']}
            manifest['address_added_pages'] = address_added_pages
        write_json(output.with_suffix('.manifest.json'),manifest)
        return manifest
    finally:
        if appendix is not None:appendix.close()
        native.close()
        if temp.exists():temp.unlink()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--spec', required=True, type=Path)
    parser.add_argument('--output', required=True)
    parser.add_argument('--analysis', type=Path, help='Add analysis to an indexed topic prepared by topic_index.py')
    reuse = parser.add_mutually_exclusive_group()
    reuse.add_argument('--use-paper-analysis', action='store_true', help='Merge verified whole-paper facts with this request’s plan and any revised modules')
    reuse.add_argument('--cache-paper-analysis', action='store_true', help='Cache neutral whole-paper analysis after a checked build')
    parser.add_argument('--check', action='store_true', help='Check the resulting PDF and return a compact receipt')
    parser.add_argument('--review-dir', type=Path, help='Optional maintenance diagnostics: render page previews with --check')
    args = parser.parse_args()
    if args.review_dir and not args.check:
        parser.error('--review-dir requires --check')
    if args.cache_paper_analysis and not args.check:
        parser.error('--cache-paper-analysis requires --check')
    spec = json.loads(args.spec.expanduser().read_text(encoding='utf-8'))
    if args.analysis:
        if spec.get('kind') != 'practice' or 'answers_include_source_explanations' not in spec:
            parser.error('--analysis requires an indexed topic input')
        analysis = json.loads(args.analysis.expanduser().read_text(encoding='utf-8'))
        allowed = {'title', 'label', 'coverage', 'modules', 'detail_level', 'summary_request', 'analysis_format'}
        if not isinstance(analysis, dict) or set(analysis) - allowed:
            parser.error('--analysis accepts title, label, coverage, modules and detail settings')
        spec.update(analysis)
    if args.use_paper_analysis or args.cache_paper_analysis:
        if (spec.get('kind') != 'combined_paper' or spec.get('analysis_format') != 'grounded'
                or spec.get('detail_level', 'detailed') != 'detailed'):
            parser.error('Paper analysis reuse requires a detailed grounded combined paper')
    if args.use_paper_analysis:
        record = load_paper_analysis(spec['combined_source']['sha256'])
        if record is None:
            parser.error('Paper analysis unavailable; provide the full analysis for this source PDF')
        supplied = spec.get('modules', [])
        supplied_ids = {module['id'] for module in supplied}
        spec['modules'] = [module for module in record['modules'] if module['id'] not in supplied_ids] + supplied
        spec.setdefault('coverage', record['coverage'])
    result = build(spec, args.output)
    if args.check:
        from check_pdf import check, review_sheets

        checked = check(result['output'])
        if not checked['structural_checks_passed']:
            parser.exit(1, '\n'.join(checked['issues']) + '\n')
        combined = result['delivery_role'] == 'combined_paper'
        first_review_page = result['native_pages'] + 1 if combined else 1
        module_count = len(result['module_titles'])
        result = {'output': result['output'], 'pages': result['pages'], 'structural_checks_passed': True}
        if combined:
            result.update(delivery_state='ready', original_pages=checked['preserved_source_pages'],
                          appendix_pages=result['pages'] - checked['preserved_source_pages'],
                          module_count=module_count, plan_days=checked['plan_days'], last_page_qr=True)
        if args.review_dir:
            result['review_sheets'] = review_sheets(result['output'], first_review_page, args.review_dir)
        if args.cache_paper_analysis:
            try:
                result['paper_analysis_file'] = str(store_paper_analysis(reusable_analysis(spec)))
            except OSError as error:
                result['paper_analysis_cache_error'] = str(error)
    print(json.dumps(result, ensure_ascii=False, indent=2))
if __name__=='__main__':main()
