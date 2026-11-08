# External real-recording evaluation

External recordings are downloaded only by explicit evaluation scripts into ignored `.tmp/` directories. They are excluded from source commits and deployment images.

## GuitarSet

[GuitarSet 1.1.0, Zenodo 3371780](https://zenodo.org/records/3371780), verified through the official record API as **CC BY 4.0**. Attribution: Qingyang Xi, Rachel M. Bittner, Johan Pauwels, Xuzhou Ye, Juan P. Bello, “GuitarSet: A Dataset for Guitar Transcription,” ISMIR 2018. [License](https://creativecommons.org/licenses/by/4.0/).

`scripts/guitarset_eval.py` fetches bounded ZIP ranges from the official archives. It selects one accompaniment per performer using a diagonal position through sorted pieces. Scoring uses performed semi-automatic/manual-verified annotations; instructed labels are separate. Unsupported extended or omitted-note chord labels are excluded from the exact-quality score, with coverage explicit. Root scores ignore inversion.

This six-recording subset was inspected during development to investigate excessive `N` gating. It is not an untouched research test set. The real-recording scores are substantially below the synthetic score, and user corrections remain necessary. [Actual metrics](real-recording-evaluation.json) include both configurations and their scope.

## Historical singing

[Auld Lang Syne, Nellie Melba, recorded 9 April 1905](https://commons.wikimedia.org/wiki/File:Auld_Lang_Syne_-_Nelly_Melba_(1905).ogg). The file page identifies public-domain status in the origin country and life-plus-70 territories, with a [Public Domain Mark](https://creativecommons.org/publicdomain/mark/1.0/). Audio is retrieved directly from Wikimedia's hosted file; no YouTube extraction is performed.

Whisper base and AST returned no reliable transcript from this 205-second historical recording. That is an uncertainty/failure result, not successful singing transcription or an inferred instrumental label. There are no hand-aligned reference words/chords for this fixture, so no WER, lyric timing accuracy, or chord accuracy score is claimed.
