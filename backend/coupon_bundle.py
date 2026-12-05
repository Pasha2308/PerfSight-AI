"""Package saved AI QA evidence for review without changing proof claims."""
import json
from zipfile import ZipFile, ZIP_DEFLATED
from coupon_report import evidence_summary, csv_text, html_report
from pathlib import PurePosixPath


def write_bundle(report_path):
    report = json.loads(report_path.read_text(encoding='utf-8'))
    audit = report.get('coupon_audit')
    if not audit:
        return
    summary=evidence_summary(report)
    missing=[]
    for row in summary['rows']:
        for proof in row['evidence']:
            filename=PurePosixPath(proof['screenshot']).name
            proof['available']=(report_path.parent/filename).is_file()
            if not proof['available']:missing.append(proof['id'])
    summary['missing_screenshots']=missing
    if missing:summary['limitations'].append('Missing screenshot files: '+', '.join(missing))
    artifacts={'audit.csv':csv_text(summary),'summary.json':json.dumps(summary,indent=2,ensure_ascii=False),
               'summary.txt':'\n'.join(summary['statements']+['']+summary['limitations']),
               'report.html':html_report(report,summary)}
    for name,value in artifacts.items():
        artifact=report_path.parent/name
        pending=artifact.with_suffix(artifact.suffix+'.tmp')
        pending.write_text(value,encoding='utf-8',newline='')
        pending.replace(artifact)
    target = report_path.parent / 'coupon-audit.zip'
    temporary = target.with_suffix('.tmp')
    with ZipFile(temporary, 'w', ZIP_DEFLATED) as bundle:
        bundle.write(report_path, 'report.json')
        for name in artifacts:
            bundle.write(report_path.parent/name,name)
        bundle.writestr('REVIEW.txt', 'Review report.json and the screenshots before using any result.\nThis bundle does not establish public link accessibility, device-clock visibility, or a narrated recording.\nScreenshot filenames correspond to the artifact paths recorded in report.json.\n')
        for screenshot in sorted(report_path.parent.glob('step-*.png')):
            bundle.write(screenshot, screenshot.name)
    temporary.replace(target)
