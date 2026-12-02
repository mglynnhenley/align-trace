"""Reconstruct evaluated inputs from pinned Vals HTML; never silently accept drift."""
import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent


def extract(raw):
    soup = BeautifulSoup(raw, 'html.parser')
    article = soup.find('article') or soup.find('main')
    if article is None:
        raise ValueError('Expected an article or main element')
    for element in article(['script', 'style', 'nav', 'footer', 'header']):
        element.decompose()
    lines = []
    for line in article.get_text('\n', strip=True).splitlines():
        if line in ['Related cases', 'Seen something like this?']:
            break
        if line.strip() and (not lines or line != lines[-1]):
            lines.append(line)
    return '\n'.join(lines)


def prepare(raw_dir, output_dir, download=False):
    raw_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    cases, narratives = [], []
    for source in json.loads((ROOT / 'sources.json').read_text()):
        path = raw_dir / (source['id'] + '.html')
        if not path.exists():
            if not download:
                raise FileNotFoundError(f'{path}: supply pinned HTML or use --download')
            raw = urllib.request.urlopen(source['url'], timeout=45).read()
        else:
            raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != source['sha256']:
            raise ValueError(f"Source drift for {source['case_id']}; obtain the original snapshot for exact replay")
        if not path.exists():
            path.write_bytes(raw)
        text = extract(raw)
        if '\n2.' not in text:
            raise ValueError(f"Missing narrative boundary: {source['case_id']}")
        narrative = text.split('\n2.', 1)[0]
        for content, key in ((text, 'full_text_sha256'), (narrative, 'narrative_sha256')):
            if hashlib.sha256(content.encode()).hexdigest() != source[key]:
                raise ValueError(f"Extraction drift: {source['case_id']} {key}")
        cases.append(dict(source, text=text))
        narratives.append(dict(source, text=narrative))
    for name, data in [('cases.json', cases), ('narratives.json', narratives)]:
        (output_dir / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n')
    print(f'Reconstructed {len(cases)} full reports and narrative inputs with verified hashes.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--download', action='store_true', help='Fetch missing HTML; fail if the live page differs from the pinned snapshot')
    args = parser.parse_args()
    prepare(args.raw_dir, args.output_dir, args.download)
