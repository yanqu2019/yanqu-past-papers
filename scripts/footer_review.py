"""Render every output page and record a separate, explicit visual footer review."""
import argparse,hashlib,json
from pathlib import Path
import fitz

def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def prepare(pdf,out):
    pdf=Path(pdf).resolve();out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True);doc=fitz.open(pdf);pages=[]
    for i,page in enumerate(doc):
        png=out/('page-%04d.png'%(i+1));page.get_pixmap(matrix=fitz.Matrix(1.5,1.5),alpha=False).save(png)
        pages.append({'page':i+1,'rendered_image':str(png),'rendered_sha256':digest(png),'one_page_number':None,'correct_sequence':None,'no_old_number':None,'body_unobscured':None,'notes':''})
    doc.close();review={'pdf':str(pdf),'pdf_sha256':digest(pdf),'pages':pages,'visual_review_completed':False,'note':'Inspect every rendered page. Automated checks cannot see old numbers embedded in scans.'}
    target=out/'footer-review.json';target.write_text(json.dumps(review,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');return review

def verify(review_path):
    review=json.loads(Path(review_path).read_text(encoding='utf-8'));pdf=Path(review['pdf']);doc=fitz.open(pdf);pages=review['pages'];issues=[]
    if digest(pdf)!=review['pdf_sha256']:issues.append('PDF changed after rendering')
    if review.get('visual_review_completed') is not True:issues.append('Visual review is not marked completed')
    if [x.get('page') for x in pages]!=list(range(1,len(doc)+1)):issues.append('Review must include every PDF page exactly once in order')
    for row in pages:
        p=Path(row['rendered_image'])
        if not p.is_file() or digest(p)!=row['rendered_sha256']:issues.append('Rendered image missing or changed for page '+str(row.get('page')))
        for key in ['one_page_number','correct_sequence','no_old_number','body_unobscured']:
            if row.get(key) is not True:issues.append('Visual review incomplete or failed: page %s / %s'%(row.get('page'),key))
    doc.close();return {'passed':not issues,'issues':issues,'note':'Verifies review records and matching files; it cannot prove that a human or model viewed the images.'}
if __name__=='__main__':
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='action',required=True);a=sub.add_parser('prepare');a.add_argument('--pdf',required=True);a.add_argument('--out-dir',required=True);b=sub.add_parser('verify');b.add_argument('--review',required=True);args=p.parse_args()
    result=prepare(args.pdf,args.out_dir) if args.action=='prepare' else verify(args.review);print(json.dumps(result,ensure_ascii=False,indent=2));raise SystemExit(0 if args.action=='prepare' or result['passed'] else 1)
