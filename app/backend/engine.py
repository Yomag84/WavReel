"""Job queue and parallel runner shared by every kind of job. Subclasses implement process()."""
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from ffmpeg import NO_WINDOW, kill_tree, silent_remove

TEMP_TAG = '.converting'


def path_key(path):
    """Same key for names that are the same file: Windows and (normally) macOS disks ignore case."""
    return path.lower() if sys.platform == 'darwin' else os.path.normcase(path)


def _is_media(name, extensions):
    # macOS leaves "._name" companions, which aren't media, on USB sticks and network drives
    return os.path.splitext(name)[1].lower() in extensions and not name.startswith('._')


def scan_folder(folder, recursive=True, extensions=()):
    if not recursive:
        try:
            return sorted(e.path for e in os.scandir(folder)
                          if e.is_file() and _is_media(e.name, extensions))
        except OSError:
            return []
    found = []
    for root, dirs, files in os.walk(folder):
        dirs.sort()
        for name in sorted(files):
            if _is_media(name, extensions) and TEMP_TAG not in name:
                found.append(os.path.join(root, name))
    return found


class Job:
    __slots__ = ('id', 'src', 'root', 'size', 'status', 'progress', 'message',
                 'dest', 'rev', 'mode', 'elapsed')

    def __init__(self, job_id, src, root, size):
        self.id = job_id
        self.src = src
        self.root = root          # folder it was added from (for keeping structure), or None
        self.size = size
        self.status = 'queued'    # queued|running|done|skipped|error|cancelled
        self.progress = 0.0
        self.message = ''
        self.dest = ''
        self.mode = ''            # 'copy' or 'encode'
        self.elapsed = 0.0
        self.rev = 0

    def to_dict(self):
        folder = os.path.dirname(self.src)
        return {
            'id': self.id, 'name': os.path.basename(self.src), 'folder': folder,
            'src': self.src, 'size': self.size, 'status': self.status,
            'progress': round(self.progress, 4), 'message': self.message,
            'dest': self.dest, 'mode': self.mode, 'elapsed': round(self.elapsed, 1),
        }


class Engine:
    extensions = ()           # file types picked up when a folder is added

    def __init__(self):
        self.lock = threading.RLock()
        self.jobs = {}            # id -> Job, insertion ordered
        self.next_id = 1
        self.rev = 0              # bumps on every job change
        self.epoch = 0            # bumps when jobs are removed (client must resync)
        self.running = False
        self.cancel_event = threading.Event()
        self.procs = set()
        self.started_at = 0.0
        self.finished_at = 0.0
        self.last_output_dir = ''

    # ---- queue management -------------------------------------------------

    def _touch(self, job):
        self.rev += 1
        job.rev = self.rev

    def add_paths(self, paths, recursive=True):
        """Add files and/or folders. Returns number of new jobs."""
        with self.lock:
            known = {os.path.normcase(j.src) for j in self.jobs.values()}
        new = []
        for p in paths:
            p = os.path.abspath(p)
            if os.path.isdir(p):
                entries = [(f, p) for f in scan_folder(p, recursive, self.extensions)]
            elif os.path.isfile(p):
                entries = [(p, None)]
            else:
                continue
            for f, root in entries:
                key = os.path.normcase(f)
                if key in known:
                    continue
                known.add(key)
                try:
                    size = os.path.getsize(f)
                except OSError:
                    size = 0
                new.append((f, root, size))
        with self.lock:
            for f, root, size in new:
                job = Job(self.next_id, f, root, size)
                self.next_id += 1
                self.jobs[job.id] = job
                self._touch(job)
        return len(new)

    def remove(self, ids):
        with self.lock:
            for i in ids:
                job = self.jobs.get(i)
                if job and job.status != 'running':
                    del self.jobs[i]
            self.epoch += 1

    def clear(self, finished_only):
        with self.lock:
            keep = ('queued', 'running') if finished_only else ('running',)
            self.jobs = {k: j for k, j in self.jobs.items() if j.status in keep}
            self.epoch += 1

    def reset_finished(self):
        """Put failed/cancelled/done jobs back in the queue (for "convert again")."""
        with self.lock:
            for j in self.jobs.values():
                if j.status in ('error', 'cancelled', 'done', 'skipped'):
                    j.status, j.progress, j.message, j.mode = 'queued', 0.0, '', ''
                    self._touch(j)

    def snapshot(self, since_rev, epoch):
        with self.lock:
            full = epoch != self.epoch
            jobs = [j.to_dict() for j in self.jobs.values() if full or j.rev > since_rev]
            counts = {}
            for j in self.jobs.values():
                counts[j.status] = counts.get(j.status, 0) + 1
            total = len(self.jobs)
            active = [j for j in self.jobs.values() if j.status != 'cancelled']
            overall = (sum(1.0 if j.status in ('done', 'skipped', 'error') else j.progress
                           for j in active) / len(active)) if active else 0
            end = time.time() if self.running else self.finished_at
            return {
                'full': full, 'epoch': self.epoch, 'rev': self.rev, 'jobs': jobs,
                'order': list(self.jobs.keys()) if full else None,
                'counts': counts, 'total': total, 'running': self.running,
                'overall': overall,
                'elapsed': (end - self.started_at) if self.started_at else 0,
                'outputDir': self.last_output_dir,
            }

    # ---- conversion -------------------------------------------------------

    def start(self, opts):
        with self.lock:
            if self.running:
                return False
            pending = [j for j in self.jobs.values() if j.status == 'queued']
            if not pending:
                return False
            self.running = True
            self.cancel_event.clear()
            self.started_at = time.time()
            self.finished_at = 0.0
        threading.Thread(target=self._run, args=(pending, opts), daemon=True).start()
        return True

    def cancel(self):
        self.cancel_event.set()
        with self.lock:
            for p in list(self.procs):
                kill_tree(p)
            for j in self.jobs.values():
                if j.status == 'queued':
                    j.status, j.message = 'cancelled', 'Cancelled'
                    self._touch(j)

    def _run(self, pending, opts):
        workers = max(1, int(opts.get('workers') or os.cpu_count() or 4))
        claimed = set()          # destination paths taken in this run (avoid collisions)
        claim_lock = threading.Lock()

        def work(job):
            if self.cancel_event.is_set():
                return
            try:
                self.process(job, opts, claimed, claim_lock)
            except Exception as e:  # never let one file kill the pool
                self._set(job, status='error', message=str(e))

        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(work, pending))
        with self.lock:
            self.running = False
            self.finished_at = time.time()

    def _set(self, job, **fields):
        with self.lock:
            for k, v in fields.items():
                setattr(job, k, v)
            self._touch(job)

    def _destination(self, job, ext, opts):
        stem = os.path.splitext(os.path.basename(job.src))[0]
        out_dir = (opts.get('outputDir') or '').strip()
        if opts.get('outputMode') == 'custom' and out_dir:
            if opts.get('keepStructure') and job.root:
                rel = os.path.relpath(os.path.dirname(job.src), job.root)
                target_dir = os.path.normpath(os.path.join(out_dir, os.path.basename(job.root), rel))
            else:
                target_dir = out_dir
        else:
            target_dir = os.path.dirname(job.src)
        return os.path.join(target_dir, f'{stem}.{ext}')

    def process(self, job, opts, claimed, claim_lock):
        raise NotImplementedError

    def _claim(self, job, dest, opts, claimed, claim_lock):
        """Reserve an output path following the "if exists" policy; None means the job was skipped."""
        policy = opts.get('ifExists', 'skip')
        if policy == 'overwrite' and path_key(dest) == path_key(job.src):
            policy = 'rename'        # never replace the source file with its own conversion
        with claim_lock:
            if os.path.exists(dest) or path_key(dest) in claimed:
                if policy == 'skip':
                    self._set(job, status='skipped', progress=1.0, dest=dest,
                              message='Output already exists')
                    return None
                if policy == 'rename':
                    base, e = os.path.splitext(dest)
                    n = 1
                    while os.path.exists(f'{base} ({n}){e}') or path_key(f'{base} ({n}){e}') in claimed:
                        n += 1
                    dest = f'{base} ({n}){e}'
            claimed.add(path_key(dest))
        return dest

    def _run_ffmpeg(self, job, cmd, duration, t0, cwd=None):
        """Run ffmpeg, reporting progress on the job. Returns (exit code, error lines)."""
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding='utf-8', errors='replace',
                                creationflags=NO_WINDOW, cwd=cwd)
        with self.lock:
            self.procs.add(proc)
        errors = []
        last_push = 0.0
        try:
            for line in proc.stdout:
                line = line.strip()
                key, sep, val = line.partition('=')
                if not sep or ' ' in key:
                    if line:
                        errors.append(line)
                    continue
                if key == 'out_time_us' and duration > 0 and val.isdigit():
                    now = time.time()
                    if now - last_push > 0.25:
                        last_push = now
                        self._set(job, progress=min(0.99, int(val) / 1e6 / duration),
                                  elapsed=now - t0)
            proc.wait()
        finally:
            with self.lock:
                self.procs.discard(proc)
        return proc.returncode, errors

    def _deliver(self, job, tmp, dest, t0, message):
        try:
            os.replace(tmp, dest)
        except OSError as e:
            silent_remove(tmp)
            self._set(job, status='error', message=f'Could not write output: {e}')
            return
        with self.lock:
            self.last_output_dir = os.path.dirname(dest)
        self._set(job, status='done', progress=1.0, elapsed=time.time() - t0, message=message)
