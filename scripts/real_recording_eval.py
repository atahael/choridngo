"""Optional evaluation of a public-domain real singing performance.

Downloads only the explicitly public-domain Wikimedia-hosted recording, never
extracts media from YouTube. Source provenance and scope are recorded with output.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
SOURCE='https://commons.wikimedia.org/wiki/File:Auld_Lang_Syne_-_Nelly_Melba_(1905).ogg'
AUDIO='https://upload.wikimedia.org/wikipedia/commons/4/44/Auld_Lang_Syne_-_Nelly_Melba_%281905%29.ogg'

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'.tmp'/'real-singing')
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    audio=args.output/'melba-1905.ogg'
    if not audio.exists():
        request=urllib.request.Request(AUDIO,headers={'User-Agent':'ChoridngoEvaluation/1.0 (public domain audio validation)'})
        with urllib.request.urlopen(request,timeout=60) as response:
            content=response.read(4_000_001)
        if len(content)>4_000_000:raise RuntimeError('Unexpected source size.')
        audio.write_bytes(content)
    from backend.audio.pipeline import analyze_audio
    start=time.monotonic();analysis=analyze_audio(audio,transcribe=True,language='en')
    from backend.api.schemas import ChordEvent,LyricSegment,validate_segments
    validate_segments([ChordEvent.model_validate(e) for e in analysis['chords']],analysis['duration'])
    validate_segments([LyricSegment.model_validate(e) for e in analysis['lyrics']['segments']],analysis['duration'])
    result={'recording':'Auld Lang Syne, Nellie Melba, 9 April 1905','source_page':SOURCE,'audio_url':AUDIO,'license':'Public Domain Mark 1.0; source page identifies public domain in origin country and life+70 territories','sha256':hashlib.sha256(audio.read_bytes()).hexdigest(),'scope':'Real historical singing functional evaluation. No hand-aligned ground-truth transcript or chord labels; no WER or chord-accuracy metric is asserted. Surface model failures and confidence honestly.','processing_seconds':round(time.monotonic()-start,3),'analysis':analysis}
    (args.output/'results.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    summary={k:v for k,v in result.items() if k!='analysis'}
    summary.update(duration=analysis['duration'],classification=analysis['classification'],chord_count=len(analysis['chords']),lyrics_status=analysis['lyrics']['status'],phrases=len(analysis['lyrics']['segments']),words=sum(len(p.get('words',[])) for p in analysis['lyrics']['segments']))
    print(json.dumps(summary,indent=2,ensure_ascii=False))

if __name__=='__main__':main()
