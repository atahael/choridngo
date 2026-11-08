"""Validate deployment manifests against provider-published schemas."""
import json
from pathlib import Path
import httpx
import jsonschema
import yaml
ROOT=Path(__file__).resolve().parents[1]
def main():
    failed=False
    for path,url in [(ROOT/'render.yaml','https://render.com/schema/render.yaml.json'),(ROOT/'frontend'/'vercel.json','https://openapi.vercel.sh/vercel.json')]:
        schema=httpx.get(url,timeout=30,follow_redirects=True).json()
        value=yaml.safe_load(path.read_text(encoding='utf-8'))
        # Some provider schemas contain nonstandard definitions; validate the
        # actual instance without treating unused schema metadata as app errors.
        errors=list(jsonschema.Draft202012Validator(schema).iter_errors(value))
        for error in errors:
            failed=True;print(f'FAIL {path.name}: {list(error.path)}: {error.message[:300]}')
        if not errors:print(f'PASS {path.name}: matches the provider schema')
    return int(failed)
if __name__=='__main__':raise SystemExit(main())
