"""Enforce PDF content-depth floors; semantic truth and usefulness still need review."""
import argparse,json
from pathlib import Path
from runtime import ROOT
POLICY=json.loads((ROOT/'references/depth-policy.json').read_text(encoding='utf-8'))
FINDING_FIELDS = ('conclusion', 'evidence', 'reasoning')
PAPER_FACT_IDS = {'repetition','textbook','chapters','memory','application','traps'}

def char_count(text):return sum(c.isalnum() for c in str(text))
def block_text(block):
    typ=block.get('type','p')
    if typ=='p':return str(block.get('text',''))
    if typ=='table':return '\n'.join(' '.join(str(x) for x in row) for row in block.get('rows',[])[1:])
    if typ=='equation':return str(block.get('latex',''))
    if typ == 'finding':
        return '\n'.join(str(block.get(key, '')) for key in FINDING_FIELDS)
    return ''


def finding_issues(finding, source_page_count):
    fields = [finding.get(key) for key in FINDING_FIELDS]
    if any(not isinstance(value, str) or not char_count(value) for value in fields):
        return ['A finding requires a stated conclusion, original question evidence and reasoning']
    normalized = [''.join(c for c in value if c.isalnum()) for value in fields]
    if len(set(normalized)) != len(fields):
        return ['State what the evidence establishes; the conclusion, evidence and reasoning must be distinct']
    pages = finding.get('source_pages')
    if (not isinstance(pages, list) or not pages
            or any(type(page) is not int or page < 1 for page in pages)
            or len(pages) != len(set(pages))):
        return ['A finding needs unique positive PDF page numbers in source_pages']
    if source_page_count is not None and max(pages) > source_page_count:
        return [f'Finding cites PDF page {max(pages)}, outside the {source_page_count}-page combined source']
    return []


def evidence_issues(finding, sources):
    refs = finding.get('source_refs')
    if not isinstance(refs, list) or not refs:
        return ['Cite at least one source index, original page and question number']
    pages = []
    for ref in refs:
        if not isinstance(ref, dict):
            return ['Each citation requires source, page and questions']
        index, page, questions = ref.get('source'), ref.get('page'), ref.get('questions')
        if (type(index) is not int or not 1 <= index <= len(sources)
                or type(page) is not int or page not in sources[index - 1].get('pages', [])):
            return ['Citation must point to a listed source and page']
        if (not isinstance(questions, list) or not questions
                or any(type(q) is not int or q < 1 for q in questions)
                or len(questions) != len(set(questions))):
            return ['Citation must identify unique positive question numbers']
        pages.append(page)
    return finding_issues({**finding, 'source_pages': sorted(set(pages))}, None)


def flatten_blocks(blocks):
    for block in blocks:
        if block.get('type')=='group':yield from flatten_blocks(block.get('blocks',[]))
        else:yield block

def module_blocks(module):
    # Weekly PDFs render only the seven structured days, including for legacy
    # specs containing introductory or closing prose in blocks.
    result=[] if module.get('id')=='weekly_plan' else list(module.get('blocks',[]))
    if module.get('id')=='weekly_plan':
        for day in module.get('days',[]):
            result.append({'type':'group','blocks':[{'type':'h','text':'第%s天 · %s'%(day.get('day','?'),day.get('duration',''))},
                {'type':'p','text':'学习任务：'+'；'.join(str(a) for a in (day.get('actions') if isinstance(day.get('actions'),list) else []) if a is not None)},
                {'type':'p','text':'当日产出：'+str(day.get('output',''))},
                {'type':'p','text':'完成标准：'+str(day.get('check',''))}]})
    return result

def inspect(spec, source_page_count=None, *, paper_facts_only=False):
    if spec.get('kind')=='questions_only':
        issues=[]
        if spec.get('split_answers_requested') is not True:issues.append('Question-only split requires an explicit request to separate questions and answers')
        if spec.get('modules') or spec.get('answers') or spec.get('explanations') or spec.get('include_answers') is not False:issues.append('Split question PDF must not include analysis, answers or explanations')
        return {'passed':not issues,'scope':spec.get('analysis_scope'),'detail_level':'not_applicable','issues':issues,'modules':[],'semantic_review_required':True,'note':'No analysis or QR belongs in the explicitly split question PDF.'}
    whole_paper = spec.get('kind') in {'full_paper', 'combined_paper'}
    issues=[];scope=spec.get('analysis_scope','full_paper' if whole_paper else 'topic')
    if scope not in POLICY['scopes']:return {'passed':False,'issues':['analysis_scope must be single, topic or full_paper'],'modules':[]}
    if whole_paper and scope!='full_paper':issues.append('A whole paper cannot use a reduced analysis_scope')
    analysis_format = spec.get('analysis_format')
    evidence_based = analysis_format == 'evidence'
    requirements = (
        POLICY['combined_paper'] if spec.get('kind') == 'combined_paper'
        else POLICY['evidence'] if evidence_based
        else {**POLICY, **POLICY['scopes'][scope]}
    )
    if analysis_format not in (None, 'grounded', 'evidence'):
        issues.append('analysis_format must be grounded or evidence when provided')
    if evidence_based and (spec.get('kind') == 'combined_paper' or not spec.get('sources')):
        issues.append('Use grounded for a combined paper; evidence format requires listed source PDFs')
    if evidence_based and any(not source.get('sha256') for source in spec.get('sources', [])):
        issues.append('Each source PDF in evidence format needs the fingerprint returned by fetch')
    require_findings = analysis_format in ('grounded', 'evidence')
    style=spec.get('detail_level','detailed')
    if style not in ['detailed','summary']:issues.append('detail_level must be detailed or summary')
    if style=='summary' and not str(spec.get('summary_request','')).strip():issues.append('A summary requires the actual explicit user request; do not downgrade for convenience')
    required_ids = PAPER_FACT_IDS if paper_facts_only else PAPER_FACT_IDS | {'weekly_plan'}
    allowed_ids = required_ids | {'hotspots'}
    module_ids=[m.get('id') for m in spec.get('modules',[])]
    if not required_ids.issubset(module_ids) or len(module_ids)!=len(set(module_ids)) or (paper_facts_only and set(module_ids)-allowed_ids):issues.append('Provide the required modules exactly once; hotspots is optional')
    rows=[]
    conclusions = set()
    for module in spec.get('modules',[]):
        ident=module.get('id');blocks=list(flatten_blocks(module_blocks(module)));texts=[block_text(b) for b in blocks];count=sum(char_count(t) for t in texts)
        heading_count=len({str(b.get('text','')).strip() for b in blocks if b.get('type')=='h' and str(b.get('text','')).strip()})
        body_count=sum(bool(char_count(t)) for t in texts)
        required=requirements['weekly_min_chars' if ident=='weekly_plan' else 'analysis_min_chars']
        errors=[]
        findings = [block for block in blocks if block.get('type') == 'finding']
        if require_findings and ident != 'weekly_plan' and not findings:
            errors.append('Provide at least one finding with a conclusion, original question evidence and reasoning')
        for finding in findings:
            if evidence_based:
                errors.extend(evidence_issues(finding, spec.get('sources', [])))
                conclusion = ''.join(c for c in str(finding.get('conclusion', '')) if c.isalnum())
                if conclusion in conclusions:
                    errors.append('Develop a distinct conclusion for each finding')
                conclusions.add(conclusion)
            else:
                errors.extend(finding_issues(finding, source_page_count))
        normalized=[''.join(c for c in t if c.isalnum()) for t in texts if char_count(t)>20]
        if len(normalized)!=len(set(normalized)):errors.append('Repeated body blocks do not count as developed analysis')
        if ident=='weekly_plan':
            days=module.get('days',[])
            if len(days)!=7 or [d.get('day') for d in days]!=list(range(1,8)):errors.append('Provide seven ordered structured days, 1 through 7')
            for d in days:
                if not isinstance(d.get('actions'),list) or not d.get('actions') or any(not isinstance(a,str) or not a.strip() for a in d['actions']):errors.append('Day %s needs concrete action strings'%d.get('day'))
                if any(not str(d.get(k,'')).strip() for k in ['duration','output','check']):errors.append('Day %s needs duration, output and completion check'%d.get('day'))
                daily=' '.join(str(d.get(k,'')) for k in ['output','check'])+' '.join(str(a) for a in (d.get('actions') if isinstance(d.get('actions'),list) else []))
                if style!='summary' and char_count(daily)<requirements['day_min_chars']:errors.append('Day %s is too vague or short'%d.get('day'))
        if style!='summary':
            if count<required:errors.append('body has %s meaningful characters; minimum %s'%(count,required))
            if ident!='weekly_plan':
                min_findings = requirements.get('analysis_min_findings', 1 if require_findings else 0)
                if len(findings) < min_findings:
                    errors.append(f'Provide at least {min_findings} distinct findings with question evidence and reasoning')
                min_headings = requirements['analysis_min_subheadings']
                min_body_blocks = requirements['analysis_min_body_blocks']
                if heading_count<min_headings:errors.append(f'Provide at least {min_headings} developed subtopics')
                if body_count<min_body_blocks:errors.append(f'Provide at least {min_body_blocks} substantive paragraphs/table/formula blocks')
        rows.append({'id':ident,'body_chars':count,'required_min_chars':required,'subheadings':heading_count,'body_blocks':body_count,'issues':errors})
        issues.extend('%s: %s'%(ident,e) for e in errors)
    return {'passed':not issues,'scope':scope,'detail_level':style,'issues':issues,'modules':rows,'semantic_review_required':True}

def validate(spec, source_page_count=None):
    report=inspect(spec, source_page_count)
    if not report['passed']:raise ValueError('PDF analysis is incomplete; expand using verified material and concrete findings and supporting derivations, never filler or invented evidence.\n'+'\n'.join(report['issues']))
    return report
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--spec',required=True);args=parser.parse_args();report=inspect(json.loads(Path(args.spec).read_text(encoding='utf-8')));print(json.dumps(report,ensure_ascii=False,indent=2));raise SystemExit(0 if report['passed'] else 1)
