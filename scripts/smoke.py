"""Exercise a running Choridngo server without additional Python dependencies."""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import ssl
from pathlib import Path
import time
import urllib.error
import urllib.request
import uuid


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='http://localhost:3000')
    parser.add_argument('--upload', action='store_true', help='Analyze the original demo through the actual upload endpoint.')
    parser.add_argument('--audio',type=Path,help='Optional authorized recording to exercise the direct-upload path.')
    parser.add_argument('--timeout', type=int, default=180, help='Maximum analysis wait in seconds.')
    parser.add_argument('--ca-file',type=Path,help='Optional trusted CA file for an isolated HTTPS integration stack.')
    args = parser.parse_args()
    base = args.base_url.rstrip('/')
    handlers=[urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())]
    if args.ca_file:handlers.append(urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(args.ca_file))))
    opener = urllib.request.build_opener(*handlers)

    def request(path: str, *, body: bytes | None = None, headers: dict | None = None):
        url=path if path.startswith(('https://','http://')) else base+path
        req = urllib.request.Request(url, data=body, headers={'Origin': base, **(headers or {})})
        with opener.open(req, timeout=30) as response:
            raw = response.read()
            return json.loads(raw) if 'json' in response.headers.get('Content-Type', '') else raw

    health = request('/api/health')
    print('PASS: API health', health)
    request('/api/session')
    demo = request('/api/demo')
    assert demo['duration'] > 0 and demo['chords'], 'Demo must contain a real timeline.'
    audio = request(demo.get('audio_url', '/api/demo/audio'))
    assert len(audio) > 1000 and audio[:4] in (b'RIFF', b'RF64'), 'Expected playable WAV demo.'
    print('PASS: original playable demo and annotated timeline')
    invalid_rejected = False
    try:
        request('/api/youtube/resolve', body=json.dumps({'url': 'https://example.org/watch?v=dQw4w9WgXcQ'}).encode(), headers={'Content-Type': 'application/json'})
    except urllib.error.HTTPError as exc:
        invalid_rejected = exc.code in (400, 422)
    assert invalid_rejected, 'Invalid YouTube host was not rejected.'
    print('PASS: invalid YouTube host rejection')
    if not args.upload:
        return 0
    sample_path = args.audio or Path(__file__).resolve().parents[1] / 'sample-data' / 'demo.wav'
    ticket=request('/api/analysis/prepare-upload',body=json.dumps({'filename':'original'+sample_path.suffix.lower(),'size':sample_path.stat().st_size,'rights_confirmed':True,'transcribe':False,'title':'Smoke test original'}).encode(),headers={'Content-Type':'application/json'})
    boundary = 'choridngo-' + uuid.uuid4().hex
    parts = []
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="original{sample_path.suffix.lower()}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + sample_path.read_bytes() + b'\r\n')
    parts.append(f'--{boundary}--\r\n'.encode())
    job = request(ticket['upload_url'], body=b''.join(parts), headers={'Content-Type': f'multipart/form-data; boundary={boundary}','Authorization':'Bearer '+ticket['token']})
    job_id = job['id']
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        job = request('/api/jobs/' + job_id)
        if job['status'] == 'completed':
            analysis = request('/api/analysis/' + job['analysis_id'])
            assert analysis['chords'] and analysis['duration'] > 0
            events = analysis['chords']
            assert all(0 <= chord['start'] < chord['end'] <= analysis['duration'] + 0.02 for chord in events)
            assert all(left['end'] <= right['start'] + 0.002 for left, right in zip(events, events[1:]))
            print('PASS: upload -> background analysis -> persisted non-overlapping timeline', len(events), 'segments')
            private_audio=request(analysis['audio_url'])
            assert len(private_audio)>1000 and private_audio[:4]==b'RIFF'
            print('PASS: private normalized playback through the authorized redirect')
            # Leave this original analysis in personal history for manual review.
            print('Review:', base + '/studio?id=' + analysis['id'])
            return 0
        if job['status'] == 'failed':
            raise RuntimeError('Real analysis failed: ' + str(job.get('error', 'Unknown error')))
        time.sleep(1)
    raise TimeoutError(f'Job {job_id} did not finish within {args.timeout}s.')


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (AssertionError, RuntimeError, TimeoutError, OSError, urllib.error.URLError) as exc:
        print('FAIL:', exc)
        raise SystemExit(1)
