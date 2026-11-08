"""Verify production configuration without printing secret values.

Run after setting the backend's real environment variables:
  python scripts/release_check.py --backend https://... --frontend https://...
"""
import argparse
import json
from pathlib import Path
import sys
import urllib.request
from urllib.parse import urlparse

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def check_configuration():
    from backend.config import Settings
    settings=Settings()
    errors=[]
    if settings.app_env!='production':errors.append('APP_ENV must be production.')
    try:settings.ensure_directories()
    except (ValueError,RuntimeError,OSError) as error:errors.append(str(error))
    if not settings.public_api_url:errors.append('PUBLIC_API_URL is required for direct uploads from Vercel.')
    if not settings.whisper_model:errors.append('WHISPER_MODEL must be configured for the transcription-enabled release.')
    if not settings.audio_classifier_model:errors.append('AUDIO_CLASSIFIER_MODEL must be configured for the classifier-enabled release.')
    return errors

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backend');parser.add_argument('--frontend');parser.add_argument('--configuration-only',action='store_true')
    args=parser.parse_args()
    errors=check_configuration()
    if not args.configuration_only:
        for name,base in [('backend',args.backend),('frontend',args.frontend)]:
            if not base or urlparse(base).scheme!='https':errors.append(f'{name} must have a real HTTPS URL.');continue
            try:
                with urllib.request.urlopen(base.rstrip('/')+'/api/ready',timeout=20) as response:
                    state=json.load(response)
                    if not state.get('ready'):errors.append(f'{name} dependencies are not ready.')
            except Exception:errors.append(f'{name} readiness could not be verified.')
    for error in errors:print('FAIL:',error)
    if not errors:print('PASS: production checks completed; no secret values were printed.')
    return int(bool(errors))
if __name__=='__main__':raise SystemExit(main())
