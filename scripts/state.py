"""Session-isolated learning records. References remain tool-side until the agent may reveal them."""
import argparse,copy,json,datetime
from runtime import SUBJECTS, session_path, write_json, resource

def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def load(session):
    p=session_path(session)
    if not p.exists():raise ValueError('Unknown session; initialize this student/task explicitly')
    return json.loads(p.read_text(encoding='utf-8'))
def normalized(value):
    v=value.strip().upper()
    return ''.join(sorted(set(v))) if v and all(c in 'ABCD' for c in v) else value.strip()
def stats(s):
    q=list(s['questions'].values());return {'shown':len(q),'answered':sum(x['answer'] is not None for x in q),'verified':sum(x['verdict'] in ['correct','assisted_correct','incorrect'] for x in q),'wrong':sum(x['verdict']=='incorrect' for x in q),'skipped':sum(x['skipped'] for x in q),'assisted_correct':sum(x['verdict']=='assisted_correct' for x in q)}
def update(session,action,question=None,**kw):
    p=session_path(session)
    if action!='init' and not question:raise ValueError('question is required for this action')
    if action=='show':
        required=['source_file','source_page','subject','year','number']
        if any(kw.get(k) is None for k in required):raise ValueError('show requires source-file, source-page, subject, year and number')
    if action in ['answer','correct'] and not str(kw.get('value') or '').strip():raise ValueError('A non-empty answer is required')
    if action=='init':
        if p.exists():raise ValueError('Session already exists; choose a different ID or inspect it')
        mode=kw.get('mode','practice');limit=kw.get('limit')
        if mode not in ['practice','microcheck']:raise ValueError('Unsupported practice mode')
        if mode=='microcheck':
            if limit is None:limit=3
            if limit not in [3,4]:raise ValueError('A short starter check must contain 3 or 4 questions, never an automatic long test')
        s={'session_id':session,'course':kw.get('course'),'mode':mode,'question_limit':limit if mode=='microcheck' else None,'questions':{},'events':[]}
    else:
        s=load(session)
        if action=='show':
            if s.get('mode')=='microcheck' and len(s['questions'])>=s['question_limit']:raise ValueError('Short check limit reached: finish the current set and deliver its PDF; do not auto-add questions')
            if question in s['questions']:raise ValueError('Question already shown; do not duplicate its record')
            src=resource(kw['source_file']);page=kw['source_page']
            import fitz
            if page<1 or page>len(fitz.open(src)):raise ValueError('Invalid question source page')
            if kw.get('reference_answer'):
                if not kw.get('answer_source_file') or not kw.get('answer_source_page'):raise ValueError('A reference answer needs its real file and page')
                ansdoc=fitz.open(resource(kw['answer_source_file']))
                if kw['answer_source_page']<1 or kw['answer_source_page']>len(ansdoc):raise ValueError('Invalid answer source page')
            s['questions'][question]={'id':question,'subject':kw['subject'],'year':kw['year'],'number':kw['number'],'source_file':str(src),'source_page':page,'reference_answer':kw.get('reference_answer'),'answer_source_file':kw.get('answer_source_file'),'answer_source_page':kw.get('answer_source_page'),'answer':None,'history':[],'hint_level':0,'skipped':False,'verdict':'unanswered','answer_type':kw.get('answer_type','choice')}
        else:
            if question not in s['questions']:raise ValueError('Question has not been shown in this session')
            q=s['questions'][question]
            if action in ['answer','correct']:
                if action=='correct' and q['answer'] is None:raise ValueError('No prior answer to correct; clarify the question instead')
                if q['answer'] is not None and action=='answer':raise ValueError('Use correct to revise an existing answer')
                for h in q['history']:
                    if h['status']=='active':h['status']='withdrawn_by_correction'
                q['answer']=normalized(kw['value']);q['history'].append({'answer':q['answer'],'status':'active','at':now()});q.update(verdict='unverified',skipped=False)
            elif action=='withdraw':
                if q['answer'] is None:raise ValueError('There is no current answer to withdraw')
                for h in q['history']:
                    if h['status']=='active':h['status']='withdrawn_by_student'
                q.update(answer=None,verdict='unanswered',skipped=False)
            elif action=='hint':q['hint_level']+=1
            elif action=='skip':
                if q['answer'] is not None:raise ValueError('Answered questions cannot be silently changed to skipped')
                q.update(skipped=True,verdict='unanswered')
            elif action=='grade':
                if q['answer'] is None:raise ValueError('Cannot grade an unanswered or skipped question')
                if not q['reference_answer']:raise ValueError('No verified reference attached; do not invent a verdict')
                if kw.get('disputed'):q['verdict']='disputed'
                elif q['answer_type']!='choice':
                    if kw.get('verdict') not in ['correct','incorrect'] or not kw.get('reasoning'):raise ValueError('Text answers require a reasoned verdict, not raw string comparison')
                    q['verdict']='assisted_correct' if kw['verdict']=='correct' and q['hint_level'] else kw['verdict'];q['grading_reasoning']=kw['reasoning']
                else:q['verdict']=('assisted_correct' if q['hint_level'] else 'correct') if normalized(q['answer'])==normalized(q['reference_answer']) else 'incorrect'
            else:raise ValueError('Unsupported action')
    if s.get('mode')=='microcheck':
        finished=len(s['questions'])>=s['question_limit'] and all(q['skipped'] or q['verdict'] in ['correct','assisted_correct','incorrect','disputed'] for q in s['questions'].values())
        s['next_step']='deliver_pdf' if finished else 'complete_current_set_without_expanding'
    s['events'].append({'action':action,'question':question,'at':now()});s['stats']=stats(s);write_json(p,s);return s

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['init','show','answer','correct','hint','skip','withdraw','grade','inspect']);p.add_argument('--session',required=True);p.add_argument('--question');p.add_argument('--course',choices=SUBJECTS);p.add_argument('--mode',choices=['practice','microcheck'],default='practice');p.add_argument('--limit',type=int);p.add_argument('--source-file');p.add_argument('--source-page',type=int);p.add_argument('--answer-source-file');p.add_argument('--answer-source-page',type=int);p.add_argument('--reference-answer');p.add_argument('--subject',choices=SUBJECTS);p.add_argument('--year',type=int);p.add_argument('--number',type=int);p.add_argument('--answer-type',choices=['choice','text'],default='choice');p.add_argument('--value');p.add_argument('--disputed',action='store_true');p.add_argument('--verdict',choices=['correct','incorrect']);p.add_argument('--reasoning');a=p.parse_args()
    if a.action=='inspect':s=load(a.session)
    else:
        values=vars(a);action=values.pop('action');session=values.pop('session');question=values.pop('question');s=update(session,action,question,**values)
    print(json.dumps(s,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
