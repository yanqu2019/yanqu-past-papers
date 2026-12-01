"""Find headquarters addresses and reserve space for their footer placement."""
import fitz

ADDRESS_TOP = 51
ADDRESS_BOTTOM = 30
ADDRESS_BASELINE = 38


def normalize_address(text):
    return ''.join(text.split()).replace('：', ':')


def address_boxes(page, address):
    footer = fitz.Rect(0, page.rect.height * 0.85, page.rect.width, page.rect.height)
    wanted = normalize_address(address)
    content = page.get_text('dict', clip=footer, flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
    return [fitz.Rect(line['bbox']) for block in content['blocks'] for line in block.get('lines', [])
            if wanted == normalize_address(''.join(span['text'] for span in line['spans']))]


def address_strip(page):
    return fitz.Rect(0, page.rect.height - ADDRESS_TOP, page.rect.width, page.rect.height - ADDRESS_BOTTOM)


def is_blank(page, rect):
    if rect.is_empty:
        return True
    return min(page.get_pixmap(clip=rect, colorspace=fitz.csGRAY, alpha=False).samples, default=255) >= 250
