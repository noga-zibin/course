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


def unassigned(job):
    # Hosted capacity failures can have started_at == created_at even
    # though the job was never picked up and no driver actually ran.
    return (job['conclusion'] in ('cancelled', 'failure') and job.get('runner_id') == 0
            and not job.get('runner_name') and not job.get('steps'))


def outcome(job):
    if not job:
        return 'missing'
    if unassigned(job):
        return job['conclusion'] + ' before runner assignment'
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
    if seconds < 0:
        return '—'
    minutes, seconds = divmod(int(seconds), 60)
    return f'{minutes}m {seconds:02d}s'


def capture_results(jobs):
    by_name = {job['name']: job for job in jobs}
    fixture = by_name.get('fixtures / bundle')
    if not fixture or fixture['conclusion'] == 'skipped':
        return by_name
    # The shared-simulator workflow uses three fewer Mac jobs. Report
    # each inventory separately and require both capture and upload. The
    # full device row already accounts for its queue and total runtime.
    by_name['paired / bundle'] = fixture
    chat = by_name.get('chat-fixtures / bundle')
    if chat and chat['conclusion'] != 'skipped':
        by_name['chat / bundle'] = chat
    if any(name.startswith('paired / capture (ios,') for name in by_name):
        # Independent Mac jobs include skipped inventory steps on chat runners.
        # Never replace their real queue times or results with those steps.
        return by_name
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
        if job and unassigned(job) and job.get('completed_at'):
            queue = duration((stamp(job['completed_at']) - stamp(job['created_at'])).total_seconds())
        elif job and job.get('started_at') and result != 'skipped':
            start = stamp(job['started_at'])
            queue = duration((start - stamp(job['created_at'])).total_seconds())
            if job.get('completed_at'):
                runtime = duration((stamp(job['completed_at']) - start).total_seconds())
        rows.append(f'| {name} | {result} | {queue} | {runtime} |')
    print('## Screenshot checks')
    print(f'\n**{issues} of {len(REQUIRED)} jobs need review** · {duration(elapsed)} '
          'from dispatch including queues' + (' so far' if run['status'] != 'completed' else ''))
    unavailable = [name for name in REQUIRED if name in by_name and unassigned(by_name[name])]
    if unavailable:
        print('\n**Incomplete capture coverage.** No runner picked up ' + ', '.join(unavailable)
              + '. Missing images from these jobs are infrastructure gaps. '
              'Inspect any differences in the available captures separately.')
    if run['run_attempt'] > 1:
        print('\nRerun. Exclude this result from independent timing samples.')
    if any(job['name'].startswith('paired / capture (ios,') for job in jobs):
        print('\nSeparate simulators. Chat and inventory use independent Mac jobs.')
    elif by_name.get('fixtures / bundle', {}).get('conclusion') == 'success':
        print('\nShared simulators. Chat device times include the paired iOS steps shown separately.')
    print('\nReview visual-phone, visual-tablet and visual-laptop. Jobs overlap in time.')
    print('\n| Job | Result | Queue | Runtime |\n|---|---|---:|---:|')
    print('\n'.join(rows))
    return failures


def sample(run, jobs):
    """Check a completed first attempt, including the final summary job."""
    seconds = (stamp(run['updated_at']) - stamp(run['created_at'])).total_seconds()
    by_name = capture_results(jobs)
    reasons = []
    if run['run_attempt'] != 1:
        reasons.append('rerun')
    if run['status'] != 'completed' or run['conclusion'] != 'success':
        reasons.append(run['conclusion'] or run['status'])
    if seconds >= 1800 or seconds <= 0:
        reasons.append('outside time target')
    for name in (*REQUIRED, 'Visual expectations'):
        result = outcome(by_name.get(name))
        if result != 'success':
            reasons.append(f'{name} ({result})')
    return duration(seconds), reasons


def jobs_for(api, run):
    def fetch(attempt):
        url = f"{api}/{run['id']}/attempts/{attempt}/jobs?per_page=100"
        return json.loads(subprocess.check_output(['gh', 'api', url]))['jobs']

    jobs = fetch(run['run_attempt'])
    # A partial rerun copies the original start/end but replaces created_at.
    # Recover only the queue timestamp for the same execution. Never inherit
    # another attempt's outcomes, or count a missing job as present.
    def execution(job):
        return job['name'], job.get('started_at'), job.get('completed_at')

    copied = {execution(job): job for job in jobs
              if job.get('started_at') and stamp(job['started_at']) < stamp(job['created_at'])}
    for attempt in range(run['run_attempt'] - 1, 0, -1):
        if not copied:
            break
        for original in fetch(attempt):
            job = copied.get(execution(original))
            if job and stamp(original['created_at']) <= stamp(job['started_at']):
                job['created_at'] = original['created_at']
                del copied[execution(original)]
    return jobs


def recent(repo, limit):
    if not 1 <= limit <= 100:
        sys.exit('Choose between 1 and 100 completed runs')
    url = f'repos/{repo}/actions/workflows/post-release-visuals.yml/runs?branch=main&status=completed&per_page={limit}'
    runs = json.loads(subprocess.check_output(['gh', 'api', url]))['workflow_runs']
    print('| Completed run | Elapsed | Review |')
    print('|---|---:|---|')
    for run in runs:
        elapsed, reasons = sample(run, jobs_for(f'repos/{repo}/actions/runs', run))
        title = run['display_title']
        review = ', '.join(reasons) or 'Clean under 30 minutes'
        print(f"| [{title}]({run['html_url']}) | {elapsed} | {review} |")


if __name__ == '__main__':
    repo = os.getenv('GITHUB_REPOSITORY', 'yoav-zibin/course')
    if sys.argv[1] == '--recent':
        recent(repo, int(sys.argv[2]) if len(sys.argv)>2 else 5)
        sys.exit(0)
    run_id = int(sys.argv[1])
    api = f'repos/{repo}/actions/runs'
    run = json.loads(subprocess.check_output(['gh', 'api', f'{api}/{run_id}']))
    jobs = jobs_for(api, run)
    if summary(run, jobs, datetime.now(timezone.utc)):
        sys.exit(1)
