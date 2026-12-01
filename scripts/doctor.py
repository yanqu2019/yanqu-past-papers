"""Read-only capability report; does not install packages or claim OCR."""
import importlib.util,json,sys
from runtime import config, resource
from online_library import base_url, bundled_font_available, bundled_papers

def inspect():
    cfg=config();dependencies={name:importlib.util.find_spec(mod) is not None for name,mod in [('PyMuPDF','fitz'),('reportlab','reportlab'),('Pillow','PIL'),('matplotlib','matplotlib'),('svglib','svglib')]}
    assets={k:{'exists':resource(cfg[k]).is_file(),'path':str(resource(cfg[k]))} for k in ['font','logo','watermark','qr','header_template']}
    if not assets['font']['exists'] and bundled_font_available(cfg):
        assets['font'] = {'exists': True, 'source': 'bundled_font'}
    if not assets['font']['exists'] and all(dependencies[key] for key in ('PyMuPDF', 'reportlab', 'matplotlib')):
        assets['font'] = {'exists': True, 'source': 'pdf_runtime'}
    paper_count = len(bundled_papers())
    return {
        'python': sys.version.split()[0],
        'python_supported': sys.version_info >= (3, 9),
        'dependencies': dependencies,
        'assets': assets,
        'online_library_configured': bool(base_url(cfg) or paper_count),
        'built_in_cos_papers': paper_count,
        'qr_is_placeholder': cfg.get('qr_is_placeholder', True),
        'ocr_engine_included': False,
        'platform_visual_and_attachment_tools': 'must be verified in host platform',
        'ready_for_basic_pdf': sys.version_info >= (3, 9)
                               and all(dependencies[key] for key in ('PyMuPDF', 'reportlab', 'Pillow'))
                               and all(value['exists'] for value in assets.values()),
        'missing_core_dependencies': [key for key in ('PyMuPDF', 'reportlab', 'Pillow') if not dependencies[key]],
        'missing_equation_dependencies': [key for key in ('matplotlib', 'svglib') if not dependencies[key]],
        'ready_for_scripts': sys.version_info >= (3, 9) and all(dependencies.values())
                             and all(value['exists'] for value in assets.values()),
    }
if __name__=='__main__':print(json.dumps(inspect(),ensure_ascii=False,indent=2))
