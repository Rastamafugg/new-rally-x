"""Check the complete Phase 1 matrix against one cartridge and two matched drives."""
import hashlib
import json
from pathlib import Path

from analyze_six_cars import analyze
from compare_gameplay_budget import compare_gameplay

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/maze-capacity'
RESERVE = 767


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def main():
    build = read(OUT/'build.json')
    digest = hashlib.sha256((OUT.parent/'nrallyx-maze-capacity.rom').read_bytes()).hexdigest()
    if digest != build['sha256']:
        raise ValueError('Capacity ROM and build manifest differ')
    runs = {}
    for route in ('combined', 'combined-reverse'):
        reference = read(OUT/route/'trace.json')
        cases = [route, route+'-512', route+'-1024']
        if route == 'combined':
            cases += ['actors', 'pickup', 'audio']
        for case in cases:
            folder = OUT/case
            report = read(folder/'report.json')
            trace = read(folder/'trace.json')
            load = int(case.split('-')[-1]) if case[-1].isdigit() else 0
            if report['rom_sha256'] != digest or report['injected_cycles'] != (load+7 if load else 0):
                raise ValueError(f'{case} has stale measurements')
            diff = compare_gameplay(reference, trace)
            if diff:
                raise ValueError(f'{case} diverged from {route} at {diff[0]}')
            metrics,_ = analyze(trace)
            if metrics['field_histogram_rounded'] != {'2':len(trace)-2}:
                raise ValueError(f'{case} missed a deadline or skipped a sample')
            for field in ('peak_active','minimum_wait','intervals'):
                if report[field] != metrics[field]:
                    raise ValueError(f'{case} report and trace disagree on {field}')
            peak = metrics['peak_active']
            runs[case] = dict(intervals=metrics['intervals'], peak=peak['cycles'],
                              peak_components=trace[peak['frame']]['cycles'],
                              wait=metrics['minimum_wait']['cycles'],
                              captures=report['capacity']['screenshots'])
    waits = {load:min(runs[f'{route}-{load}']['wait'] for route in ('combined','combined-reverse'))
             for load in (512,1024)}
    limit = max([0]+[n for n,wait in waits.items() if wait >= RESERVE])
    summary = dict(sha256=digest, reserve=RESERVE, additional_cycles=limit,
                   minimum_wait_by_load=waits, budget=build['budget'], runs=runs)
    (OUT/'summary.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    print(f'{len(runs)} matched drives. Additional tested allowance: {limit} cycles per frame.')
    if limit < 512:
        raise SystemExit('Insufficient reserve for the proposed pickup experiment')


if __name__ == '__main__':
    main()
