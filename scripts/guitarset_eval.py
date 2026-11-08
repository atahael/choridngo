"""Small real-performance GuitarSet evaluation, fetched from the CC-BY 4.0 release.

Uses HTTP byte ranges to read a few ZIP members rather than the full audio archive.
Audio and annotations stay in the ignored evaluation cache; source attribution is
included in the metric output. No model is tuned by this script.
"""
import argparse
import io
import json
from pathlib import Path
import re
import sys
import zipfile
import requests

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
RECORD='https://zenodo.org/records/3371780'

class RangeFile(io.RawIOBase):
    def __init__(self,url):
        self.url=url;self.position=0;self.downloaded=0
        response=requests.get(url,headers={'Range':'bytes=0-0','Accept-Encoding':'identity'},timeout=60,stream=True)
        try:
            if response.status_code!=206:raise RuntimeError('The official archive endpoint does not support bounded byte-range access.')
            self.size=int(response.headers['Content-Range'].split('/')[-1])
        finally:response.close()
    def seekable(self):return True
    def readable(self):return True
    def tell(self):return self.position
    def seek(self,offset,whence=0):
        self.position=offset if whence==0 else self.position+offset if whence==1 else self.size+offset
        return self.position
    def read(self,size=-1):
        size=min(self.size-self.position,size if size>=0 else self.size-self.position)
        if size<=0:return b''
        if size>25_000_000:raise RuntimeError('Unexpectedly large archive range; stopping bounded download.')
        end=self.position+size-1
        response=requests.get(self.url,headers={'Range':f'bytes={self.position}-{end}','Accept-Encoding':'identity'},timeout=120,stream=True)
        try:
            if response.status_code!=206:raise RuntimeError('Byte-range access was not honored.')
            data=response.raw.read(size+1)
            if len(data)!=size:raise RuntimeError('Archive range size mismatch.')
            self.position+=size;self.downloaded+=size
            return data
        finally:response.close()

def fetch_member(archive,name,target):
    info=archive.getinfo(name)
    if info.file_size>25_000_000:raise RuntimeError('Unexpected large fixture member.')
    if not target.exists():target.write_bytes(archive.read(name))

NOTES=['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']
def canonical_root(value):
    match=re.match(r'^([A-G])([#b]?)',value)
    if not match:return None
    index=NOTES.index(match[1])+({'#':1,'b':-1}.get(match[2],0))
    return NOTES[index%12]

def simple_label(value):
    base=value.split('/')[0]
    if base=='N':return 'N'
    match=re.fullmatch(r'([A-G][#b]?):(maj|min|7|maj7|min7|sus2|sus4)',base)
    if not match:return None
    return canonical_root(match[1])+{'maj':'','min':'m','min7':'m7'}.get(match[2],match[2])

def measure(source,annotation):
    from backend.audio.pipeline import analyze_audio
    start=__import__('time').monotonic();detected=analyze_audio(source)
    annotations=[a for a in annotation['annotations'] if a['namespace']=='chord']
    performed=next(a for a in annotations if 'manual verification' in a.get('annotation_metadata',{}).get('data_source',''))
    instructed=annotations[0]
    def score(reference,root_only=False):
        total=correct=0.0
        for event in reference['data']:
            label=canonical_root(event['value']) if root_only else simple_label(event['value'])
            if label is None:continue
            a,b=event['time'],min(detected['duration'],event['time']+event['duration'])
            total+=max(0,b-a)
            for guess in detected['chords']:
                prediction=canonical_root(guess['chord']) if root_only else guess['chord']
                if prediction==label:correct+=max(0,min(b,guess['end'])-max(a,guess['start']))
        return {'scored_seconds':round(total,3),'coverage':round(total/detected['duration'],4),'duration_weighted_accuracy':round(correct/total,4) if total else None}
    boundaries=[e['time'] for e in performed['data'][1:]]
    predicted=[e['start'] for e in detected['chords'][1:]]
    errors=[min(abs(t-p) for p in predicted) for t in boundaries] if predicted else []
    return {'duration':detected['duration'],'processing_seconds':round(__import__('time').monotonic()-start,3),'classification':detected['classification'],'detected_segments':len(detected['chords']),'no_chord_seconds':round(sum(c['end']-c['start'] for c in detected['chords'] if c['chord']=='N'),3),'performed_root':score(performed,True),'performed_supported_quality':score(performed),'instructed_supported_quality':score(instructed),'boundary_recall_within_250ms':sum(e<=.25 for e in errors)/len(boundaries) if boundaries else None,'detected':detected['chords']}

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--count',type=int,default=6);parser.add_argument('--output',type=Path,default=ROOT/'.tmp'/'guitarset');parser.add_argument('--cached',action='store_true');args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    if args.cached:
        output=json.loads((args.output/'provenance.json').read_text())
        for fixture in output['fixtures']:
            source=args.output/fixture['audio'];annotation=json.loads((args.output/(source.stem.removesuffix('_mic')+'.jams')).read_text())
            fixture['metrics']=measure(source,annotation)
        output['evaluation_note']='This development subset was inspected to identify excessive no-chord gating. It is not an untouched test set.'
        (args.output/'results-current.json').write_text(json.dumps(output,indent=2),encoding='utf-8')
        for fixture in output['fixtures']:
            print(fixture['audio'],fixture['metrics']['performed_root'],fixture['metrics']['performed_supported_quality'])
        return
    metadata=requests.get('https://zenodo.org/api/records/3371780',timeout=30).json()
    if metadata['metadata']['license']['id']!='cc-by-4.0':raise RuntimeError('Unexpected dataset license; review before downloading.')
    urls={f['key']:f['links']['self'] for f in metadata['files']}
    audio_remote=RangeFile(urls['audio_mono-mic.zip']);annotation_remote=RangeFile(urls['annotation.zip'])
    with zipfile.ZipFile(audio_remote) as audio_zip,zipfile.ZipFile(annotation_remote) as annotation_zip:
        names=sorted(n for n in audio_zip.namelist() if n.endswith('_comp_mic.wav'))
        if not names:names=sorted(n for n in audio_zip.namelist() if '_comp' in n and n.endswith('.wav'))
        performers=sorted({Path(n).name.split('_')[0] for n in names})[:args.count]
        chosen=[]
        for i,performer in enumerate(performers):
            group=[n for n in names if Path(n).name.startswith(performer+'_')]
            chosen.append(group[round(i*(len(group)-1)/max(1,len(performers)-1))])
        results=[]
        for name in chosen:
            source=args.output/Path(name).name;fetch_member(audio_zip,name,source)
            stem=source.stem.removesuffix('_mic')
            annotation_name=next(n for n in annotation_zip.namelist() if Path(n).name==stem+'.jams')
            annotation=args.output/(stem+'.jams');fetch_member(annotation_zip,annotation_name,annotation)
            data=json.loads(annotation.read_text())
            chord_annotations=[a for a in data['annotations'] if 'chord' in a['namespace']]
            # Keep annotation provenance explicit before computing any score.
            results.append({'audio':source.name,'metrics':measure(source,data),'annotation_source':'Performed chord annotation: semi-automatic transcription with manual verification; instructed score reported separately.'})
        output={'dataset':'GuitarSet 1.1.0','source':RECORD,'license':'CC-BY-4.0','attribution':'Qingyang Xi, Rachel M. Bittner, Johan Pauwels, Xuzhou Ye, Juan P. Bello, GuitarSet (ISMIR 2018), Zenodo 3371780','selection':'One accompaniment per performer, diagonal position through sorted pieces; no accuracy-driven selection. Small functional subset, not full-corpus benchmark.','metric_scope':'Exact supported chord-quality vocabulary excludes extensions/omissions and reports time coverage. Root-only scores all recognized roots, ignores inversion. Boundary recall uses ±250ms and performed reference; not a note-accuracy metric.','downloaded_bytes':audio_remote.downloaded+annotation_remote.downloaded,'fixtures':results}
        (args.output/'provenance.json').write_text(json.dumps(output,indent=2),encoding='utf-8');print(json.dumps(output,indent=2))
if __name__=='__main__':main()
