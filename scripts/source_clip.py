"""Render verified source excerpts without copying marked page watermarks."""

import math
import re
from contextlib import ExitStack
from io import BytesIO

import fitz
from PIL import Image as RasterImage

from runtime import resource


NUMBER = rb'[+-]?(?:\d+(?:\.\d*)?|\.\d+)'
# Match only a marked pagination watermark that draws one Form XObject.
# The surrounding graphics-state scope is removed with the mark.
MARKED_WATERMARK = re.compile(
    rb'/Artifact\s*<<\s*(?:/Subtype\s*/Watermark\s*/Type\s*/Pagination'
    rb'|/Type\s*/Pagination\s*/Subtype\s*/Watermark)\s*>>\s*BDC\s*'
    rb'q\s*(?:/[^\s/<>()\[\]]+\s+gs\s+)?'
    rb'(?:' + NUMBER + rb'\s+){6}cm\s+'
    rb'/(?P<form>[^\s/<>()\[\]]+)\s+Do\s+Q\s+EMC(?=\s|$)'
)
WATERMARK_MARK = re.compile(rb'/Subtype\s*/Watermark\b')
CLIP_DENSITY = 3


def reading_slices(pixmap, width_scale, protected_rows):
    """Yield contiguous, full-width strips cut in whitespace between source lines."""
    image = RasterImage.frombytes('RGB', (pixmap.width, pixmap.height), pixmap.samples)
    pixels_per_point = CLIP_DENSITY / width_scale
    target = round(96 * pixels_per_point)
    minimum = round(36 * pixels_per_point)
    if image.height <= target + minimum:
        yield pixmap.height, BytesIO(pixmap.tobytes('png'))
        return

    ink = image.convert('L').point([255] * 252 + [0] * 4)
    _, ink_rows = ink.getprojection()
    cuts = [(match.start() + match.end()) // 2
            for match in re.finditer(rb'\x00{5,}', bytes(ink_rows))]
    cuts = [cut for cut in cuts if not any(start <= cut <= stop for start, stop in protected_rows)]
    top = 0
    while top < image.height:
        stop = image.height
        if stop - top > target + minimum:
            upper = min(top + target + minimum, stop - minimum)
            nearby = [cut for cut in cuts if top + minimum <= cut <= upper]
            if nearby:
                stop = min(nearby, key=lambda cut: abs(cut - top - target))
            else:
                # A large indivisible diagram may push the first safe gap lower.
                stop = next((cut for cut in cuts if upper < cut <= stop - minimum), stop)
        buffer = BytesIO()
        image.crop((0, top, image.width, stop)).save(buffer, format='PNG')
        buffer.seek(0)
        yield stop - top, buffer
        top = stop


def exclude_footer_address(page, rect):
    """Avoid slicing through the source address beside a long excerpt."""
    footer_band = page.rect.height * 0.85
    if rect.y1 <= footer_band or page.rotation:
        return rect
    lines = []
    addresses = []
    text = page.get_text('dict', flags=fitz.TEXTFLAGS_TEXT)
    for block in text['blocks']:
        for line in block.get('lines', []):
            box = fitz.Rect(line['bbox'])
            if box.x1 <= rect.x0 or box.x0 >= rect.x1:
                continue
            words = ''.join(span['text'] for span in line['spans'])
            if box.y0 >= footer_band and ''.join(words.split()).startswith(('总部地址：', '总部地址:')):
                baselines = {round(span['origin'][1], 2) for span in line['spans']}
                addresses.append((box, baselines))
            elif words.strip():
                lines.append((words.strip(), box))
    if not addresses:
        return rect
    address_top = min(address.y0 for address, _ in addresses)
    bottom = address_top - 1
    if rect.y1 <= bottom:
        return rect
    body_lines = [line for words, line in lines if line.y0 < rect.y1
                  and not (words.isdecimal() and line.y0 > address_top
                           and abs((line.x0 + line.x1) / 2 - page.rect.width / 2) <= 15)]
    if any(line.y1 > bottom for line in body_lines):
        # WPS text extraction can overstate line heights. Locate the address glyphs
        # by their source baselines before treating the last text line as a collision.
        glyph_tops = [
            char[3][1]
            for span in page.get_texttrace()
            for char in span['chars']
            if any(box.x0 - 0.5 <= char[2][0] <= box.x1 + 0.5 and round(char[2][1], 2) in baselines
                   for box, baselines in addresses)
        ]
        if glyph_tops:
            bottom = min(rect.y1, min(glyph_tops) - 0.5)
    if bottom <= rect.y0 or any(line.y1 > bottom for line in body_lines):
        raise ValueError(f'Cannot separate the footer address without cutting body text on PDF page {page.number + 1}')
    return fitz.Rect(rect.x0, rect.y0, rect.x1, bottom)


class SourceClips(ExitStack):
    def __init__(self, sources):
        super().__init__()
        self.pages = {}
        for source in sources:
            self.pages.setdefault(resource(source['file']), set()).update(source['pages'])
        self.documents = {}
        self.cleaned = {}

    def render(self, block, *, reading=False):
        path = resource(block['file'])
        segments = block.get('segments')
        if not isinstance(segments, list) or not segments:
            raise ValueError('source_clip requires at least one verified page rectangle')
        if path not in self.pages:
            raise ValueError('source_clip PDF must be listed in sources')
        if path not in self.documents:
            # Changes to content streams stay in memory and never touch the source file.
            doc = self.enter_context(fitz.open(path))
            if doc.is_encrypted and not doc.authenticate(''):
                raise ValueError('Unreadable source_clip PDF')
            self.documents[path] = doc
        doc = self.documents[path]
        for segment in segments:
            number = segment['page']
            if type(number) is not int or number not in self.pages[path]:
                raise ValueError('source_clip page must be listed in sources')
            coords = segment['rect']
            if (not isinstance(coords, list) or len(coords) != 4
                    or any(type(c) not in (int, float) or not math.isfinite(c) for c in coords)):
                raise ValueError('source_clip requires four finite PDF coordinates')
            rect = fitz.Rect(coords)
            page = doc[number - 1]
            if rect.is_empty or not page.rect.contains(rect):
                raise ValueError(f'source_clip is empty or outside PDF page {number}')
            rect = exclude_footer_address(page, rect)
            page = self.clean_page(path, page, segment.get('verified_unwatermarked') is True)
            density = CLIP_DENSITY
            pixmap = page.get_pixmap(matrix=fitz.Matrix(density, density), clip=rect, alpha=False, annots=False)
            protected_rows = []
            if reading and page.rotation:
                protected_rows = [(0, pixmap.height)]
            elif reading:
                regions = [fitz.Rect(info['bbox']) for info in page.get_image_info()]
                regions.extend(drawing['rect'] for drawing in page.get_drawings()
                               if not (drawing['type'] == 'f' and drawing.get('fill') == (1.0, 1.0, 1.0)))
                protected_rows = [(box.y0 * density - pixmap.y, box.y1 * density - pixmap.y)
                                  for box in regions if box.intersects(rect)]
            yield pixmap, protected_rows

    def clean_page(self, path, page, verified_unwatermarked):
        key = (path, page.number)
        if key in self.cleaned:
            return self.cleaned[key][0]
        doc = page.parent
        source_content = page.read_contents()
        matches = list(MARKED_WATERMARK.finditer(source_content))
        forms = {row[1] for row in page.get_xobjects() if row[2] == 0}
        if len(matches) != len(WATERMARK_MARK.findall(source_content)) or any(
                match['form'].decode('latin-1') not in forms for match in matches):
            raise ValueError(f'Cannot isolate the marked watermark on page {page.number + 1}')
        if not matches:
            if verified_unwatermarked:
                return page
            raise ValueError(
                f'No removable page watermark identified on page {page.number + 1}. '
                'Visually verify the crop is watermark-free or re-typeset the excerpt.'
            )
        # Isolate the page before editing, even when other pages share its streams or resources.
        copy = self.enter_context(fitz.open())
        copy.insert_pdf(doc, from_page=page.number, to_page=page.number, links=False, annots=False)
        cleaned_page = copy[0]
        streams = cleaned_page.get_contents()
        copy.update_stream(streams[0], MARKED_WATERMARK.sub(b'\n', source_content))
        cleaned_page.set_contents(streams[0])
        self.cleaned[key] = copy
        return cleaned_page
