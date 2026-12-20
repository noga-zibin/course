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


def capture_results(jobs):
    by_name = {job['name']: job for job in jobs}
    fixture = by_name.get('fixtures / bundle')
    if not fixture or fixture['conclusion'] == 'skipped':
        return by_name
    # The shared-simulator benchmark uses three fewer Mac jobs. Report
    # each inventory separately and require both capture and upload. The
    # full device row already accounts for its queue and total runtime.
    by_name['paired / bundle'] = fixture
    chat = by_name.get('chat-fixtures / bundle')
    if chat and chat['conclusion'] != 'skipped':
        by_name['chat / bundle'] = chat
    for size, device in zip(SIZES, ('iphone', 'ipad', 'wide')):
        parent = by_name.get(f'chat / device ({device})')
        if not parent:
            continue
        steps = {step['name']: step for step in parent['steps']}
        capture = steps.get('Capture paired iOS inventory')
        upload = steps.get('Upload paired iOS inventory')
        if not capture or not upload:
            continue
        by_name[f'paired / capture (ios, {size})'] = {
            'steps': [], 'created_at': capture['started_at'], 'started_at': capture['started_at'],
            'completed_at': upload['completed_at'],
            'conclusion': 'success' if capture['conclusion'] == upload['conclusion'] == 'success' else 'failure',
        }
    return by_name


def summary(run, jobs, now):
    by_name = capture_results(jobs)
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
    if by_name.get('fixtures / bundle', {}).get('conclusion') == 'success':
        print('\nShared simulators. Chat device times include the paired iOS steps shown separately.')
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
