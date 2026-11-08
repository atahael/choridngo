"""Make a >4.5 MB upload fixture from the original CC0 demo, without new content."""
from pathlib import Path
import sys
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly
root=Path(__file__).resolve().parents[1]
audio,sr=sf.read(root/'sample-data'/'demo.wav',dtype='float32')
if sr!=44100:
    from math import gcd
    divisor=gcd(sr,44100);audio=resample_poly(audio,44100//divisor,sr//divisor)
target=Path(sys.argv[1]) if len(sys.argv)>1 else root/'.tmp'/'large-original.wav'
target.parent.mkdir(parents=True,exist_ok=True)
sf.write(target,np.column_stack([audio,audio]),44100,subtype='PCM_16')
print(f'Created original upload fixture: {target.stat().st_size} bytes')
