"""Publish metrics/provenance only; keep external recording caches ignored."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def aggregate(data):
    fixtures=[]
    for item in data['fixtures']:
        m={k:v for k,v in item['metrics'].items() if k!='detected'}
        if 'model' in m['classification']:m['classification']['model']='AudioSet AST'
        fixtures.append({'audio':item['audio'],**m})
    def weighted(key):
        seconds=sum(f[key]['scored_seconds'] for f in fixtures)
        correct=sum(f[key]['scored_seconds']*(f[key]['duration_weighted_accuracy'] or 0) for f in fixtures)
        return {'scored_seconds':round(seconds,3),'duration_weighted_accuracy':round(correct/seconds,4) if seconds else None}
    return {'duration_seconds':round(sum(f['duration'] for f in fixtures),3),'root':weighted('performed_root'),'supported_quality':weighted('performed_supported_quality'),'fixtures':fixtures}
def main():
    before=json.loads((ROOT/'.tmp/guitarset/provenance.json').read_text())
    after=json.loads((ROOT/'.tmp/guitarset/results-current.json').read_text())
    singing=json.loads((ROOT/'.tmp/real-singing-base-ast/results.json').read_text())
    result={'guitarset':{'source':before['source'],'license':before['license'],'attribution':before['attribution'],'selection':after['selection'],'scope':'Six accompaniment recordings, one per performer. Inspected during development to address excessive no-chord gating; not held out or full corpus. Root scores ignore inversion; exact quality scores exclude unsupported extensions/omissions and report scored duration. The configuration comparison changes classifier and gating together, not an isolated ablation.','dsp_baseline':aggregate(before),'ast_music_conditioned':aggregate(after)},'historical_singing':{k:singing[k] for k in ['recording','source_page','audio_url','license','sha256','scope','processing_seconds']}}
    lyrics=singing['analysis']['lyrics']
    result['historical_singing'].update({'model':'Whisper base + AST','duration_seconds':singing['analysis']['duration'],'lyrics_status':lyrics['status'],'phrases':len(lyrics['segments']),'result':'No reliable transcript returned for this degraded historical recording; no lyric accuracy claim.'})
    (ROOT/'docs/real-recording-evaluation.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result['guitarset']['ast_music_conditioned'].items() if k!='fixtures'},indent=2))
if __name__=='__main__':main()
