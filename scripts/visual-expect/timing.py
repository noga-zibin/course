"""Summarize actual screenshot jobs, even when failures are nonblocking."""
from datetime import datetime, timezone
import json
import os
import subprocess
import sys

SIZES = ('phone', 'tablet', 'laptop')
REQUIRED = (
    'paired / bundle', 'chat / bundle',
    *(f'paired / capture ({platform}, {size})'
      for platform in ('ios', 'android', 'web') for size in SIZES),
    *(f'chat / device ({device})'
      for device in ('iphone', 'ipad', 'wide', 'pixel-phone', 'pixel-tablet', 'pixel-wide')),
    'chat / web', 'chat / matched', 'sheets / verify',
    *(f'compare / compare ({size})' for size in SIZES),
)


def outcome(job):
    if not job:
        return 'missing'
    if job['conclusion'] != 'success':
        return job['conclusion'] or 'incomplete'
    steps = {step['name'] for step in job['steps'] if step['conclusion'] == 'success'}
    if 'Post-release visual warning' in steps:
        return 'failure'
    if 'Report-only screenshot differences' in steps:
        return 'review'
    return 'success'


def stamp(at):
    return datetime.fromisoformat(at.replace('Z', '+00:00'))


def duration(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f'{minutes}m {seconds:02d}s'


def summary(run, jobs, now):
    by_name = {job['name']: job for job in jobs}
    end = stamp(run['updated_at']) if run['status'] == 'completed' else now
    elapsed = (end - stamp(run['created_at'])).total_seconds()
    rows = []
    issues = failures = 0
    for name in REQUIRED:
        job = by_name.get(name)
        result = outcome(job)
        issues += result != 'success'
        failures += result not in ('success', 'review')
        queue = runtime = '—'
        if job and job.get('started_at') and result != 'skipped':
            start = stamp(job['started_at'])
            queue = duration((start - stamp(job['created_at'])).total_seconds())
            if job.get('completed_at'):
                runtime = duration((stamp(job['completed_at']) - start).total_seconds())
        rows.append(f'| {name} | {result} | {queue} | {runtime} |')
    print('## Screenshot checks')
    print(f'\n**{issues} of {len(REQUIRED)} jobs need review** · {duration(elapsed)} '
          'from dispatch including queues' + (' so far' if run['status'] != 'completed' else ''))
    if run['run_attempt'] > 1:
        print('\nRerun. Exclude this result from independent timing samples.')
    print('\nReview visual-phone, visual-tablet and visual-laptop. Jobs overlap in time.')
    print('\n| Job | Result | Queue | Runtime |\n|---|---|---:|---:|')
    print('\n'.join(rows))
    return failures


if __name__ == '__main__':
    repo = os.getenv('GITHUB_REPOSITORY', 'yoav-zibin/course')
    run_id = int(sys.argv[1])
    api = f'repos/{repo}/actions/runs/{run_id}'
    run = json.loads(subprocess.check_output(['gh', 'api', api]))
    url = f"{api}/attempts/{run['run_attempt']}/jobs?per_page=100"
    jobs = json.loads(subprocess.check_output(['gh', 'api', url]))['jobs']
    if summary(run, jobs, datetime.now(timezone.utc)):
        sys.exit(1)
